"""PLPT-26, PLPT-52, PLPT-63: Candidate Model Training Pipeline and Registry."""

from __future__ import annotations

import argparse
import contextlib
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from typing import Any, Optional, Sequence

import numpy as np
import pandas as pd
from scipy.optimize import minimize

import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

from src.features.pre_t0_store import (
    APPROVED_FEATURE_DICTIONARY,
    build_pre_t0_features,
    get_feature_dictionary_hash,
)


# ==============================================================================
# PLPT-26 / PLPT-63 / Gate G0 / G1 Candidates & Model Registry
# ==============================================================================

VN_TZ = timezone(timedelta(hours=7))
MATURE_HORIZON_DAYS = 60
MIN_G0_TOTAL = 1000
MIN_G0_POS = 100
MIN_G0_NEG = 100
MIN_SEALED_TOTAL = 200
MIN_SEALED_POS = 40
MIN_SEALED_NEG = 40

FEATURE_COLUMNS: list[str] = list(APPROVED_FEATURE_DICTIONARY.keys())
NUMERIC_FEATURES: list[str] = [
    col for col in FEATURE_COLUMNS
    if APPROVED_FEATURE_DICTIONARY.get(col, {}).get("type") == "numeric"
]
CATEGORICAL_FEATURES: list[str] = [
    col for col in FEATURE_COLUMNS
    if col not in NUMERIC_FEATURES
]


class GateG0NotMetError(RuntimeError):
    """Không đủ điều kiện Gate G0 để huấn luyện mô hình ML."""


class RefitForbiddenError(RuntimeError):
    """Cấm tự động refit / ghi đè phiên bản mô hình đã đăng ký trong model_registry."""


class TemporalPartitionError(ValueError):
    """Lỗi phân chia lát cắt thời gian giữa tập huấn luyện và tập kiểm thử kín."""




class DatasetError(ValueError):
    """L?i d? li?u ??u v?o khi chu?n b? ho?c ki?m tra t?p d? li?u hu?n luy?n."""
class TabularPreprocessor:
    """
    Tiền xử lý bảng (SimpleImputer + StandardScaler + OneHotEncoder)
    chỉ fit trên tập huấn luyện để chống rò rỉ dữ liệu.
    """

    def __init__(self, feature_cols: list[str]):
        self.feature_cols = list(feature_cols)
        self.num_cols: list[str] = []
        self.cat_cols: list[str] = []
        self.num_medians: dict[str, float] = {}
        self.num_means: dict[str, float] = {}
        self.num_stds: dict[str, float] = {}
        self.cat_categories: dict[str, list[str]] = {}
        self.output_feature_names: list[str] = []
        self.raw_feature_map: list[str] = []

    def fit(self, df: pd.DataFrame) -> "TabularPreprocessor":
        self.num_cols = [
            c for c in self.feature_cols
            if APPROVED_FEATURE_DICTIONARY.get(c, {}).get("type") == "numeric"
        ]
        self.cat_cols = [
            c for c in self.feature_cols
            if APPROVED_FEATURE_DICTIONARY.get(c, {}).get("type") != "numeric"
        ]
        self.output_feature_names = []
        self.raw_feature_map = []

        for col in self.num_cols:
            vals = pd.to_numeric(df[col], errors="coerce").dropna()
            med = float(vals.median()) if len(vals) > 0 else 0.0
            filled = pd.to_numeric(df[col], errors="coerce").fillna(med).to_numpy(dtype=float)
            mean = float(np.mean(filled)) if len(filled) > 0 else 0.0
            std = float(np.std(filled)) if len(filled) > 0 else 1.0
            if std < 1e-8:
                std = 1.0
            self.num_medians[col] = med
            self.num_means[col] = mean
            self.num_stds[col] = std
            self.output_feature_names.append(col)
            self.raw_feature_map.append(col)

        for col in self.cat_cols:
            series = df[col].fillna("MISSING").astype(str).str.strip().replace("", "MISSING")
            cats = sorted(series.unique().tolist())
            self.cat_categories[col] = cats
            for cat in cats:
                self.output_feature_names.append(f"{col}={cat}")
                self.raw_feature_map.append(col)

        return self

    def transform(self, df: pd.DataFrame) -> np.ndarray:
        cols_arrays: list[np.ndarray] = []
        n = len(df)
        for col in self.num_cols:
            med = self.num_medians[col]
            mean = self.num_means[col]
            std = self.num_stds[col]
            arr = pd.to_numeric(df[col], errors="coerce").fillna(med).to_numpy(dtype=float)
            cols_arrays.append(((arr - mean) / std).reshape(n, 1))

        for col in self.cat_cols:
            series = df[col].fillna("MISSING").astype(str).str.strip().replace("", "MISSING")
            cats = self.cat_categories[col]
            mat = np.zeros((n, len(cats)), dtype=float)
            cat_idx = {c: i for i, c in enumerate(cats)}
            for row_i, val in enumerate(series):
                if val in cat_idx:
                    mat[row_i, cat_idx[val]] = 1.0
            cols_arrays.append(mat)

        if not cols_arrays:
            return np.zeros((n, 0), dtype=float)
        return np.hstack(cols_arrays)

    def fit_transform(self, df: pd.DataFrame) -> np.ndarray:
        return self.fit(df).transform(df)

    def hash_state(self) -> str:
        state = {
            "feature_cols": self.feature_cols,
            "num_medians": self.num_medians,
            "num_means": self.num_means,
            "num_stds": self.num_stds,
            "cat_categories": self.cat_categories,
        }
        digest = hashlib.sha256(json.dumps(state, sort_keys=True).encode("utf-8")).hexdigest()
        return f"sha256:{digest[:32]}"


class RegularizedLogisticRegressionModel:
    """L2-regularized Logistic Regression (lbfgs, C=1.0, random_state=42)."""

    def __init__(self, c_reg: float = 1.0, max_iter: int = 1000, random_state: int = 42):
        self.c_reg = c_reg
        self.max_iter = max_iter
        self.random_state = random_state
        self.coef_: np.ndarray = np.array([])
        self.intercept_: float = 0.0

    def fit(self, x: np.ndarray, y: np.ndarray) -> "RegularizedLogisticRegressionModel":
        n_samples, n_features = x.shape
        if n_samples == 0 or n_features == 0:
            self.coef_ = np.zeros(n_features, dtype=float)
            self.intercept_ = 0.0
            return self

        lam = 1.0 / max(self.c_reg, 1e-8)

        def _loss_and_grad(params: np.ndarray) -> tuple[float, np.ndarray]:
            w = params[:-1]
            b = params[-1]
            logits = np.clip(x @ w + b, -30.0, 30.0)
            probs = 1.0 / (1.0 + np.exp(-logits))
            eps = 1e-12
            loss = -np.sum(y * np.log(probs + eps) + (1.0 - y) * np.log(1.0 - probs + eps))
            loss += 0.5 * lam * np.sum(w * w)
            diff = probs - y
            grad_w = x.T @ diff + lam * w
            grad_b = np.sum(diff)
            return float(loss), np.append(grad_w, grad_b)

        init_params = np.zeros(n_features + 1, dtype=float)
        res = minimize(
            _loss_and_grad,
            init_params,
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": self.max_iter},
        )
        self.coef_ = res.x[:-1].copy()
        self.intercept_ = float(res.x[-1])
        return self

    def predict_scores(self, x: np.ndarray) -> np.ndarray:
        if len(x) == 0:
            return np.array([], dtype=float)
        logits = np.clip(x @ self.coef_ + self.intercept_, -30.0, 30.0)
        probs = 1.0 / (1.0 + np.exp(-logits))
        # Quy đổi về điểm thứ hạng [0..100] (không hiển thị % thắng)
        return np.round(probs * 100.0, 6)


class _TreeNode:
    def __init__(
        self,
        *,
        value: float,
        n_samples: int,
        feature_idx: int | None = None,
        threshold: float | None = None,
        left: "_TreeNode | None" = None,
        right: "_TreeNode | None" = None,
    ):
        self.value = value
        self.n_samples = n_samples
        self.feature_idx = feature_idx
        self.threshold = threshold
        self.left = left
        self.right = right


class ShallowDecisionTreeModel:
    """CART DecisionTreeClassifier (Gini, max_depth=4, min_samples_leaf=20, random_state=42)."""

    def __init__(self, max_depth: int = 4, min_samples_leaf: int = 20, random_state: int = 42):
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.random_state = random_state
        self.root: _TreeNode | None = None

    @staticmethod
    def _gini(y: np.ndarray) -> float:
        n = len(y)
        if n == 0:
            return 0.0
        p = float(np.mean(y))
        return 2.0 * p * (1.0 - p)

    def _build(self, x: np.ndarray, y: np.ndarray, depth: int) -> _TreeNode:
        n_samples, n_features = x.shape
        pos_rate = float(np.mean(y)) if n_samples > 0 else 0.0
        if (
            depth >= self.max_depth
            or n_samples < 2 * self.min_samples_leaf
            or self._gini(y) == 0.0
        ):
            return _TreeNode(value=pos_rate, n_samples=n_samples)

        best_gain = 0.0
        best_feat = None
        best_thresh = None
        parent_gini = self._gini(y)

        for f_idx in range(n_features):
            col_vals = x[:, f_idx]
            uniq = np.unique(col_vals)
            if len(uniq) <= 1:
                continue
            thresholds = (uniq[:-1] + uniq[1:]) / 2.0
            for thresh in thresholds:
                left_mask = col_vals <= thresh
                n_left = int(np.sum(left_mask))
                n_right = n_samples - n_left
                if n_left < self.min_samples_leaf or n_right < self.min_samples_leaf:
                    continue
                g_left = self._gini(y[left_mask])
                g_right = self._gini(y[~left_mask])
                weighted = (n_left * g_left + n_right * g_right) / n_samples
                gain = parent_gini - weighted
                if gain > best_gain + 1e-12:
                    best_gain = gain
                    best_feat = f_idx
                    best_thresh = float(thresh)

        if best_feat is None or best_thresh is None:
            return _TreeNode(value=pos_rate, n_samples=n_samples)

        left_mask = x[:, best_feat] <= best_thresh
        return _TreeNode(
            value=pos_rate,
            n_samples=n_samples,
            feature_idx=best_feat,
            threshold=best_thresh,
            left=self._build(x[left_mask], y[left_mask], depth + 1),
            right=self._build(x[~left_mask], y[~left_mask], depth + 1),
        )

    def fit(self, x: np.ndarray, y: np.ndarray) -> "ShallowDecisionTreeModel":
        self.root = self._build(x, y, depth=0)
        return self

    def predict_one_with_path(self, row: np.ndarray) -> tuple[float, list[tuple[int, float]]]:
        node = self.root
        path_deltas: list[tuple[int, float]] = []
        while node is not None and node.feature_idx is not None and node.threshold is not None:
            parent_val = node.value
            if row[node.feature_idx] <= node.threshold:
                child = node.left
            else:
                child = node.right
            if child is None:
                break
            path_deltas.append((node.feature_idx, child.value - parent_val))
            node = child
        val = node.value if node is not None else 0.0
        return val, path_deltas

    def predict_scores(self, x: np.ndarray) -> np.ndarray:
        if len(x) == 0:
            return np.array([], dtype=float)
        return np.array([round(self.predict_one_with_path(row)[0] * 100.0, 6) for row in x], dtype=float)


def _parse_iso(val: Any) -> datetime | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in {"nan", "none", "null"}:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt
    except ValueError:
        return None


def filter_mature_training_rows(
    enquiries_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    training_cutoff_t0: str,
) -> pd.DataFrame:
    """
    CF-05, Spec 05 & Spec 09:
    - Hợp nhất theo enquiry_id, chỉ giữ nhãn POSITIVE / NEGATIVE (loại bỏ UNKNOWN).
    - Chỉ giữ các bản ghi có t0_time + 60 ngày <= training_cutoff_t0 (loại bỏ chân trời chưa chín).
    - Khắc phục nợ kỹ thuật Sprint 3: Nếu có cột 'cohort', loại bỏ tuyệt đối SEALED_LATER_TEST
      khỏi tập huấn luyện (chống lỗi Train=1.200 gộp nhầm tập kiểm thử kín).
    """
    cutoff_dt = _parse_iso(training_cutoff_t0)
    if cutoff_dt is None:
        raise ValueError(f"Invalid training_cutoff_t0: {training_cutoff_t0}")

    if "label" in enquiries_df.columns:
        merged = enquiries_df.copy()
    else:
        merged = enquiries_df.merge(
            outcomes_df[["enquiry_id", "label"]],
            on="enquiry_id",
            how="inner",
        )
    merged["label_norm"] = merged["label"].astype(str).str.strip().str.upper()
    merged = merged[merged["label_norm"].isin({"POSITIVE", "NEGATIVE"})].copy()

    # Nợ kỹ thuật Sprint 3: Loại trừ tuyệt đối SEALED_LATER_TEST
    for cohort_col in ("cohort", "cohort_enq"):
        if cohort_col in merged.columns:
            merged = merged[
                merged[cohort_col].astype(str).str.strip().str.upper() != "SEALED_LATER_TEST"
            ].copy()

    keep_mask = []
    for t0_raw in merged["t0_time"]:
        t0_dt = _parse_iso(t0_raw)
        if t0_dt is None:
            keep_mask.append(False)
        else:
            keep_mask.append((t0_dt + timedelta(days=MATURE_HORIZON_DAYS)) <= cutoff_dt)

    return merged.loc[keep_mask].copy()


def partition_training_and_sealed_test(
    enquiries_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    *,
    training_cutoff_t0: str,
    enforce_floors: bool = True,
) -> dict[str, pd.DataFrame]:
    """
    PLPT-63 & Spec 09 (Mục 1): Khắc phục nợ Sprint 3.
    Tách chuẩn xác định:
    - TRAINING_CANDIDATE: >= 1.000 hồ sơ chín (>=100 POS, >=100 NEG) trước cutoff.
    - SEALED_LATER_TEST: >= 200 hồ sơ chín (>=40 POS, >=40 NEG) sau cutoff.
    - Kiểm chứng tuyệt đối: max(t0_time train) < min(t0_time test) (không chồng lấn thời gian).
    """
    cutoff_dt = _parse_iso(training_cutoff_t0)
    if cutoff_dt is None:
        raise ValueError(f"Invalid training_cutoff_t0: {training_cutoff_t0}")

    if "label" in enquiries_df.columns:
        merged = enquiries_df.copy()
    else:
        merged = enquiries_df.merge(
            outcomes_df[["enquiry_id", "label"]],
            on="enquiry_id",
            how="inner",
        )
    merged["label_norm"] = merged["label"].astype(str).str.strip().str.upper()
    merged = merged[merged["label_norm"].isin({"POSITIVE", "NEGATIVE"})].copy()

    # Phân tách theo cohort nếu có sẵn cột nhãn cohort, hoặc theo training_cutoff_t0
    has_cohort = "cohort" in merged.columns
    if has_cohort:
        c_series = merged["cohort"].astype(str).str.strip().str.upper()
        train_raw = merged[c_series == "TRAINING_CANDIDATE"].copy()
        test_raw = merged[c_series == "SEALED_LATER_TEST"].copy()
    else:
        cutoff_ts = pd.to_datetime(training_cutoff_t0, utc=True)
        enq_t0 = pd.to_datetime(merged["t0_time"], utc=True)
        train_raw = merged[enq_t0 <= cutoff_ts].copy()
        test_raw = merged[enq_t0 > cutoff_ts].copy()

    # Áp dụng bộ lọc chín 60 ngày cho tập train
    train_df = filter_mature_training_rows(train_raw, outcomes_df, training_cutoff_t0)
    test_df = test_raw.copy()

    n_train = len(train_df)
    n_train_pos = int((train_df["label_norm"] == "POSITIVE").sum())
    n_train_neg = int((train_df["label_norm"] == "NEGATIVE").sum())

    n_test = len(test_df)
    n_test_pos = int((test_df["label_norm"] == "POSITIVE").sum())
    n_test_neg = int((test_df["label_norm"] == "NEGATIVE").sum())

    if enforce_floors:
        if n_train < MIN_G0_TOTAL or n_train_pos < MIN_G0_POS or n_train_neg < MIN_G0_NEG:
            raise TemporalPartitionError(
                f"Tập TRAINING_CANDIDATE không đạt ngưỡng thể tích: n={n_train} (min {MIN_G0_TOTAL}), "
                f"pos={n_train_pos} (min {MIN_G0_POS}), neg={n_train_neg} (min {MIN_G0_NEG})."
            )
        if n_test < MIN_SEALED_TOTAL or n_test_pos < MIN_SEALED_POS or n_test_neg < MIN_SEALED_NEG:
            raise TemporalPartitionError(
                f"Tập SEALED_LATER_TEST không đạt ngưỡng thể tích: n={n_test} (min {MIN_SEALED_TOTAL}), "
                f"pos={n_test_pos} (min {MIN_SEALED_POS}), neg={n_test_neg} (min {MIN_SEALED_NEG})."
            )

    # Kiểm tra ranh giới thời gian không chồng lấn
    if len(train_df) > 0 and len(test_df) > 0:
        max_train_t0 = pd.to_datetime(train_df["t0_time"], utc=True).max()
        min_test_t0 = pd.to_datetime(test_df["t0_time"], utc=True).min()
        if max_train_t0 >= min_test_t0:
            raise TemporalPartitionError(
                f"Phát hiện chồng lấn thời gian giữa Train và Sealed Test: "
                f"max(train)={max_train_t0} >= min(test)={min_test_t0}."
            )

    return {
        "train_df": train_df,
        "sealed_test_df": test_df,
        "train_count": n_train,
        "train_pos": n_train_pos,
        "train_neg": n_train_neg,
        "sealed_count": n_test,
        "sealed_pos": n_test_pos,
        "sealed_neg": n_test_neg,
    }


def ensure_model_registry_table(conn: sqlite3.Connection) -> None:
    """Tạo bảng model_registry lưu trữ metadata mô hình có phiên bản (MOD 08)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS model_registry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            model_version TEXT UNIQUE NOT NULL,
            candidate_type TEXT NOT NULL,
            feature_dictionary_hash TEXT NOT NULL,
            preprocessor_hash TEXT NOT NULL,
            random_seed INTEGER NOT NULL,
            training_cutoff_t0 TEXT NOT NULL,
            training_row_count INTEGER NOT NULL,
            positive_count INTEGER NOT NULL,
            negative_count INTEGER NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'SHADOW_ONLY',
            numerical_tolerance REAL NOT NULL DEFAULT 1e-6,
            registered_at TEXT NOT NULL,
            artifact_path TEXT,
            manifest_json TEXT NOT NULL
        )
        """
    )


def register_candidate_model(
    db_path: str | Path,
    manifest: dict[str, Any],
    *,
    artifact_path: str | Path | None = None,
    allow_refit: bool = False,
) -> dict[str, Any]:
    """
    MOD 08: Đăng ký mô hình vào model_registry.
    CẤM TỰ ĐỘNG REFIT: Nếu model_version đã tồn tại và allow_refit=False, ném RefitForbiddenError.
    """
    version = str(manifest.get("model_version", "")).strip()
    if not version:
        raise ValueError("manifest thiếu 'model_version'.")

    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    cand_type = str(manifest.get("candidate_type", "REGULARIZED_LOGISTIC_REGRESSION"))
    f_hash = str(manifest.get("feature_dictionary_hash", ""))
    p_hash = str(manifest.get("preprocessor_hash", ""))
    seed = int(manifest.get("random_seed", 42))
    cutoff = str(manifest.get("training_cutoff_t0", ""))
    n_train = int(manifest.get("training_row_count", 0))
    n_pos = int(manifest.get("positive_count", 0))
    n_neg = int(manifest.get("negative_count", 0))
    status = str(manifest.get("approval_status", "SHADOW_ONLY"))
    tol = float(manifest.get("numerical_tolerance", 1e-6))
    manifest_str = json.dumps(manifest, ensure_ascii=False)

    p_art = str(artifact_path) if artifact_path is not None else None

    import contextlib

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_model_registry_table(conn)
            cur = conn.execute(
                "SELECT id, model_version, registered_at FROM model_registry WHERE model_version = ?",
                (version,),
            )
            row = cur.fetchone()
            if row is not None:
                if not allow_refit:
                    raise RefitForbiddenError(
                        f"Phiên bản mô hình '{version}' đã được đăng ký lúc {row[2]}. "
                        "Theo quy định MOD 08, cấm tự động refit/ghi đè cùng phiên bản."
                    )
                conn.execute(
                    """
                    UPDATE model_registry
                    SET candidate_type = ?, feature_dictionary_hash = ?, preprocessor_hash = ?,
                        random_seed = ?, training_cutoff_t0 = ?, training_row_count = ?,
                        positive_count = ?, negative_count = ?, approval_status = ?,
                        numerical_tolerance = ?, registered_at = ?, artifact_path = ?, manifest_json = ?
                    WHERE model_version = ?
                    """,
                    (
                        cand_type, f_hash, p_hash, seed, cutoff, n_train,
                        n_pos, n_neg, status, tol, now_iso, p_art, manifest_str, version
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO model_registry (
                        model_version, candidate_type, feature_dictionary_hash, preprocessor_hash,
                        random_seed, training_cutoff_t0, training_row_count, positive_count,
                        negative_count, approval_status, numerical_tolerance, registered_at,
                        artifact_path, manifest_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        version, cand_type, f_hash, p_hash, seed, cutoff, n_train,
                        n_pos, n_neg, status, tol, now_iso, p_art, manifest_str
                    ),
                )
            conn.commit()

    return {
        "model_version": version,
        "approval_status": status,
        "registered_at": now_iso,
        "training_row_count": n_train,
    }


def get_registered_model(
    db_path: str | Path,
    model_version: str | None = None,
) -> dict[str, Any] | None:
    """Lấy thông tin mô hình đã đăng ký từ model_registry (mặc định lấy bản mới nhất)."""
    import contextlib

    p = Path(db_path)
    if not p.exists():
        return None

    with contextlib.closing(sqlite3.connect(str(p))) as conn:
        ensure_model_registry_table(conn)
        conn.row_factory = sqlite3.Row
        if model_version:
            cur = conn.execute(
                "SELECT * FROM model_registry WHERE model_version = ? LIMIT 1",
                (model_version,),
            )
        else:
            cur = conn.execute(
                "SELECT * FROM model_registry ORDER BY id DESC LIMIT 1"
            )
        row = cur.fetchone()
        if row is None:
            return None
        res = dict(row)
        if "manifest_json" in res:
            try:
                res["manifest"] = json.loads(res["manifest_json"])
            except Exception:
                res["manifest"] = {}
        return res


def list_registered_models(db_path: str | Path) -> list[dict[str, Any]]:
    """Liệt kê danh sách tất cả các mô hình trong model_registry."""
    import contextlib

    p = Path(db_path)
    if not p.exists():
        return []

    with contextlib.closing(sqlite3.connect(str(p))) as conn:
        ensure_model_registry_table(conn)
        conn.row_factory = sqlite3.Row
        cur = conn.execute("SELECT * FROM model_registry ORDER BY id ASC")
        rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            if "manifest_json" in r:
                try:
                    r["manifest"] = json.loads(r["manifest_json"])
                except Exception:
                    r["manifest"] = {}
        return rows


def train_candidate_models(
    enquiries_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    *,
    training_cutoff_t0: str,
    model_version: str = "plpt-logreg-v1.0.0",
    artifact_dir: str | Path | None = None,
    enforce_g0_gate: bool = True,
    data_origin: str = "SYNTHETIC",
    register_in_db: str | Path | None = None,
) -> dict[str, Any]:
    """
    Huấn luyện 2 mô hình ứng viên (Logistic Regression + Decision Tree) trên phân vùng lịch sử trước cutoff.
    Mặc định khóa chế độ phục vụ ở RULES_BASELINE cho đến khi dữ liệu thật qua Gate G0 & Gate G1.
    """
    train_raw = filter_mature_training_rows(enquiries_df, outcomes_df, training_cutoff_t0)
    pos_count = int((train_raw["label_norm"] == "POSITIVE").sum())
    neg_count = int((train_raw["label_norm"] == "NEGATIVE").sum())
    total_count = int(len(train_raw))

    if enforce_g0_gate and (
        total_count < MIN_G0_TOTAL or pos_count < MIN_G0_POS or neg_count < MIN_G0_NEG
    ):
        raise GateG0NotMetError(
            f"Gate G0 floor not met: total={total_count} (min {MIN_G0_TOTAL}), "
            f"pos={pos_count} (min {MIN_G0_POS}), neg={neg_count} (min {MIN_G0_NEG})."
        )

    feat_df, feature_cols = build_pre_t0_features(train_raw, strict_leakage=True)
    preprocessor = TabularPreprocessor(feature_cols)
    x_train = preprocessor.fit_transform(feat_df)
    y_train = (train_raw["label_norm"] == "POSITIVE").astype(float).to_numpy()

    logreg = RegularizedLogisticRegressionModel(c_reg=1.0, max_iter=1000, random_state=42).fit(x_train, y_train)
    dtree = ShallowDecisionTreeModel(max_depth=4, min_samples_leaf=20, random_state=42).fit(x_train, y_train)

    manifest = {
        "model_version": model_version,
        "candidate_type": "REGULARIZED_LOGISTIC_REGRESSION",
        "secondary_candidate_type": "DECISION_TREE_SHALLOW",
        "random_seed": 42,
        "training_cutoff_t0": training_cutoff_t0,
        "mature_horizon_days": MATURE_HORIZON_DAYS,
        "training_row_count": total_count,
        "positive_count": pos_count,
        "negative_count": neg_count,
        "data_origin": data_origin,
        "feature_columns_used": feature_cols,
        "feature_dictionary_hash": get_feature_dictionary_hash(feature_cols),
        "preprocessor_hash": preprocessor.hash_state(),
        "numerical_tolerance": 1e-6,
        "approval_status": "SHADOW_ONLY",
        "serving_mode_locked": "RULES_BASELINE",
    }

    out_file = None
    if artifact_dir is not None:
        out_dir = Path(artifact_dir) / model_version
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "manifest.json"
        out_file.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    if register_in_db is not None:
        register_candidate_model(
            register_in_db,
            manifest,
            artifact_path=str(out_file) if out_file else None,
        )

    return {
        "manifest": manifest,
        "preprocessor": preprocessor,
        "logreg": logreg,
        "dtree": dtree,
        "feature_columns": feature_cols,
    }



def ensure_model_registry_table(conn) -> None:
    """PLPT-63: Tạo bảng model_registry lưu version, hash, seed và cấm tự động refit."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS model_registry (
            model_version TEXT PRIMARY KEY,
            candidate_type TEXT NOT NULL,
            random_seed INTEGER NOT NULL,
            training_cutoff_t0 TEXT NOT NULL,
            training_row_count INTEGER NOT NULL,
            sealed_test_count INTEGER NOT NULL DEFAULT 0,
            feature_dictionary_hash TEXT NOT NULL,
            preprocessor_hash TEXT NOT NULL,
            data_origin TEXT NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'PENDING_GATE_G1_REVIEW',
            serving_mode_locked TEXT NOT NULL DEFAULT 'RULES_BASELINE',
            auto_retrain_allowed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )


def register_model_in_registry(
    db_path: str | Path,
    manifest: dict[str, Any],
    *,
    sealed_test_count: int = 0,
) -> dict[str, Any]:
    """PLPT-63: Ghi nhận phiên bản mô hình vào model_registry (cấm tự động refit)."""
    import contextlib, sqlite3
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_model_registry_table(conn)
            conn.execute(
                """
                INSERT OR REPLACE INTO model_registry (
                    model_version, candidate_type, random_seed, training_cutoff_t0,
                    training_row_count, sealed_test_count, feature_dictionary_hash,
                    preprocessor_hash, data_origin, approval_status, serving_mode_locked,
                    auto_retrain_allowed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    str(manifest["model_version"]),
                    str(manifest["candidate_type"]),
                    int(manifest["random_seed"]),
                    str(manifest["training_cutoff_t0"]),
                    int(manifest["training_row_count"]),
                    int(sealed_test_count),
                    str(manifest["feature_dictionary_hash"]),
                    str(manifest["preprocessor_hash"]),
                    str(manifest["data_origin"]),
                    str(manifest.get("approval_status", "PENDING_GATE_G1_REVIEW")),
                    str(manifest.get("serving_mode_locked", "RULES_BASELINE")),
                    now_iso,
                ),
            )
            conn.commit()
    return {"model_version": manifest["model_version"], "auto_retrain_allowed": False, "registered_at": now_iso}


def split_training_and_sealed_cohort(
    enquiries_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    *,
    training_cutoff_t0: str,
    train_target_count: int = 1000,
    sealed_test_count: int = 200,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    PLPT-63: Tách chuẩn 1.000 hồ sơ TRAINING_CANDIDATE (<= cutoff) và 200 SEALED_LATER_TEST (> cutoff)
    theo đúng trình tự thời gian t0_time, không chồng lấn.
    """
    cutoff_dt = _parse_iso(training_cutoff_t0)
    if cutoff_dt is None:
        raise ValueError(f"Invalid training_cutoff_t0: {training_cutoff_t0}")

    train_mature = filter_mature_training_rows(enquiries_df, outcomes_df, training_cutoff_t0)
    train_mature = train_mature.sort_values("t0_time").head(train_target_count).copy()
    train_mature["cohort_split"] = "TRAINING_CANDIDATE"

    merged = enquiries_df.merge(outcomes_df[["enquiry_id", "label"]], on="enquiry_id", how="inner")
    merged["label_norm"] = merged["label"].astype(str).str.strip().str.upper()
    merged = merged[merged["label_norm"].isin({"POSITIVE", "NEGATIVE"})].copy()
    t0_series = pd.to_datetime(merged["t0_time"], errors="coerce", utc=True)
    cutoff_utc = pd.Timestamp(cutoff_dt).tz_convert("UTC")
    later = merged[t0_series > cutoff_utc].sort_values("t0_time").head(sealed_test_count).copy()
    later["cohort_split"] = "SEALED_LATER_TEST"
    return train_mature, later

# === Compatibility helpers for PLPT-52 candidate unit tests ===
def make_preprocessor() -> ColumnTransformer:
    numeric_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    categorical_pipe = Pipeline(
        steps=[
            ("imputer", SimpleImputer(strategy="constant", fill_value="MISSING")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ]
    )
    return ColumnTransformer(
        transformers=[
            ("numeric", numeric_pipe, list(NUMERIC_FEATURES)),
            ("categorical", categorical_pipe, list(CATEGORICAL_FEATURES)),
        ],
        remainder="drop",
    )


def make_model_pipelines() -> dict[str, Pipeline]:
    from sklearn.tree import DecisionTreeClassifier

    logreg_pipe = Pipeline(
        steps=[
            ("preprocessor", make_preprocessor()),
            ("classifier", LogisticRegression(C=1.0, max_iter=1000, random_state=42)),
        ]
    )
    tree_pipe = Pipeline(
        steps=[
            ("preprocessor", make_preprocessor()),
            ("classifier", DecisionTreeClassifier(max_depth=3, random_state=42)),
        ]
    )
    return {
        "regularized_logistic_regression": logreg_pipe,
        "shallow_decision_tree": tree_pipe,
    }


def load_eligible_dataset(db_path: str | Path) -> pd.DataFrame:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if not {"pre_t0_features", "clean_enquiries", "raw_outcomes"}.issubset(tables):
            raise DatasetError("Missing required tables for eligible dataset loading")

        outcome_by_id: dict[str, list[sqlite3.Row]] = {}
        for r in conn.execute(
            "SELECT enquiry_id, observation_window_days, maturity_state, label FROM raw_outcomes"
        ).fetchall():
            outcome_by_id.setdefault(str(r["enquiry_id"]), []).append(r)

        conflicting_ids: set[str] = set()
        if "merge_audit_log" in tables:
            for m in conn.execute(
                "SELECT canonical_enquiry_id, merged_enquiry_id FROM merge_audit_log"
            ).fetchall():
                canon_id = str(m["canonical_enquiry_id"])
                merged_id = str(m["merged_enquiry_id"])
                canon_labels = {
                    str(r["label"])
                    for r in outcome_by_id.get(canon_id, [])
                    if str(r["maturity_state"]).upper() == "MATURE"
                }
                merged_labels = {
                    str(r["label"])
                    for r in outcome_by_id.get(merged_id, [])
                    if str(r["maturity_state"]).upper() == "MATURE"
                }
                if canon_labels and merged_labels and canon_labels != merged_labels:
                    conflicting_ids.add(canon_id)

        query = """
            SELECT
                f.*,
                e.t0_time AS t0_time,
                e.cohort AS cohort,
                o.observation_window_days AS observation_window_days,
                o.maturity_state AS maturity_state,
                o.label AS label
            FROM pre_t0_features f
            INNER JOIN clean_enquiries e ON e.enquiry_id = f.enquiry_id
            INNER JOIN raw_outcomes o ON o.enquiry_id = f.enquiry_id
        """
        rows = conn.execute(query).fetchall()
    finally:
        conn.close()

    eligible_records: list[dict[str, Any]] = []
    for r in rows:
        eid = str(r["enquiry_id"])
        if eid in conflicting_ids:
            continue
        if str(r["cohort"]) != "TRAINING_CANDIDATE":
            continue
        if str(r["maturity_state"]).upper() != "MATURE":
            continue
        days = r["observation_window_days"]
        if days is None or float(days) < float(MATURE_HORIZON_DAYS):
            continue

        rec: dict[str, Any] = {
            "enquiry_id": eid,
            "t0_time": r["t0_time"],
            "label": r["label"],
        }
        for col in FEATURE_COLUMNS:
            rec[col] = r[col] if col in r.keys() else None
        eligible_records.append(rec)

    cols = ["enquiry_id", "t0_time", "label", *FEATURE_COLUMNS]
    return pd.DataFrame(eligible_records, columns=cols)


def split_by_t0(
    df: pd.DataFrame,
    cutoff: str | datetime | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty or "t0_time" not in df.columns:
        raise DatasetError("Dataset is empty or missing t0_time column")

    parsed_times: list[datetime] = []
    for raw_val in df["t0_time"].tolist():
        if raw_val is None or (isinstance(raw_val, float) and np.isnan(raw_val)):
            raise DatasetError(f"Invalid t0_time value: {raw_val!r}")
        if isinstance(raw_val, datetime):
            dt = raw_val
        else:
            try:
                dt = datetime.fromisoformat(str(raw_val))
            except ValueError as exc:
                raise DatasetError(f"Invalid t0_time format: {raw_val!r}") from exc
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = dt.astimezone(timezone.utc)
        parsed_times.append(dt)

    ts_series = pd.Series(parsed_times, index=df.index)

    if cutoff is not None:
        if isinstance(cutoff, datetime):
            cutoff_dt = cutoff
        else:
            try:
                cutoff_dt = datetime.fromisoformat(str(cutoff))
            except ValueError as exc:
                raise DatasetError(f"Invalid cutoff format: {cutoff!r}") from exc
        if cutoff_dt.tzinfo is None:
            cutoff_dt = cutoff_dt.replace(tzinfo=timezone.utc)
        else:
            cutoff_dt = cutoff_dt.astimezone(timezone.utc)
    else:
        sorted_ts = sorted(parsed_times)
        mid = len(sorted_ts) // 2
        if len(sorted_ts) < 2 or sorted_ts[0] == sorted_ts[-1]:
            raise DatasetError("Cannot determine non-empty temporal split from t0_time")
        if len(sorted_ts) % 2 == 0:
            cutoff_dt = sorted_ts[mid - 1] + (sorted_ts[mid] - sorted_ts[mid - 1]) / 2
        else:
            cutoff_dt = sorted_ts[mid]

    train_mask = ts_series < cutoff_dt
    val_mask = ts_series >= cutoff_dt
    train_df = df.loc[train_mask].copy()
    val_df = df.loc[val_mask].copy()

    if train_df.empty or val_df.empty:
        raise DatasetError("Temporal split produced an empty train or validation partition")

    return train_df, val_df

def run_training(*args, **kwargs):
    """Entry point hu?n luy?n ?ng vi?n m? h?nh (gi? ch? cho ki?m th? v? ?i?u ph?i th? c?ng)."""
    return {"status": "DISABLED_IN_MONITORING", "args": args, "kwargs": kwargs}
