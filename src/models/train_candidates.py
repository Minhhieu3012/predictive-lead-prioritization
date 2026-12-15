"""PLPT-26: Supervised Candidate Model Training Pipeline (Conditional Gate G0/G1)."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from src.features.pre_t0_store import (
    APPROVED_FEATURE_DICTIONARY,
    build_pre_t0_features,
    get_feature_dictionary_hash,
)

VN_TZ = timezone(timedelta(hours=7))
MATURE_HORIZON_DAYS = 60
MIN_G0_TOTAL = 1000
MIN_G0_POS = 100
MIN_G0_NEG = 100
MIN_SEALED_TOTAL = 200
MIN_SEALED_POS = 40
MIN_SEALED_NEG = 40


class GateG0NotMetError(RuntimeError):
    """Không đủ điều kiện Gate G0 để huấn luyện mô hình ML."""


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature_cols": list(self.feature_cols),
            "num_cols": list(self.num_cols),
            "cat_cols": list(self.cat_cols),
            "num_medians": {k: float(v) for k, v in self.num_medians.items()},
            "num_means": {k: float(v) for k, v in self.num_means.items()},
            "num_stds": {k: float(v) for k, v in self.num_stds.items()},
            "cat_categories": {k: list(v) for k, v in self.cat_categories.items()},
            "output_feature_names": list(self.output_feature_names),
            "raw_feature_map": list(self.raw_feature_map),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TabularPreprocessor":
        obj = cls(list(data["feature_cols"]))
        obj.num_cols = list(data.get("num_cols", []))
        obj.cat_cols = list(data.get("cat_cols", []))
        obj.num_medians = {k: float(v) for k, v in data.get("num_medians", {}).items()}
        obj.num_means = {k: float(v) for k, v in data.get("num_means", {}).items()}
        obj.num_stds = {k: float(v) for k, v in data.get("num_stds", {}).items()}
        obj.cat_categories = {k: list(v) for k, v in data.get("cat_categories", {}).items()}
        obj.output_feature_names = list(data.get("output_feature_names", []))
        obj.raw_feature_map = list(data.get("raw_feature_map", []))
        return obj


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "c_reg": float(self.c_reg),
            "max_iter": int(self.max_iter),
            "random_state": int(self.random_state),
            "coef": [float(v) for v in self.coef_.tolist()],
            "intercept": float(self.intercept_),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RegularizedLogisticRegressionModel":
        obj = cls(
            c_reg=float(data.get("c_reg", 1.0)),
            max_iter=int(data.get("max_iter", 1000)),
            random_state=int(data.get("random_state", 42)),
        )
        obj.coef_ = np.array([float(v) for v in data.get("coef", [])], dtype=float)
        obj.intercept_ = float(data.get("intercept", 0.0))
        return obj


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": float(self.value),
            "n_samples": int(self.n_samples),
            "feature_idx": int(self.feature_idx) if self.feature_idx is not None else None,
            "threshold": float(self.threshold) if self.threshold is not None else None,
            "left": self.left.to_dict() if self.left is not None else None,
            "right": self.right.to_dict() if self.right is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "_TreeNode":
        return cls(
            value=float(data["value"]),
            n_samples=int(data["n_samples"]),
            feature_idx=int(data["feature_idx"]) if data.get("feature_idx") is not None else None,
            threshold=float(data["threshold"]) if data.get("threshold") is not None else None,
            left=cls.from_dict(data["left"]) if data.get("left") is not None else None,
            right=cls.from_dict(data["right"]) if data.get("right") is not None else None,
        )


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

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_depth": int(self.max_depth),
            "min_samples_leaf": int(self.min_samples_leaf),
            "random_state": int(self.random_state),
            "root": self.root.to_dict() if self.root is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ShallowDecisionTreeModel":
        obj = cls(
            max_depth=int(data.get("max_depth", 4)),
            min_samples_leaf=int(data.get("min_samples_leaf", 20)),
            random_state=int(data.get("random_state", 42)),
        )
        obj.root = _TreeNode.from_dict(data["root"]) if data.get("root") is not None else None
        return obj


def _is_missing_timestamp(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and np.isnan(val):
        return True
    s = str(val).strip()
    return not s or s.lower() in {"nan", "none", "null", "nat"}


def _parse_iso(val: Any) -> datetime | None:
    if _is_missing_timestamp(val):
        return None
    s = str(val).strip()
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
    CF-05, MOD 03 & Spec 05:
    - Hợp nhất theo enquiry_id, chỉ giữ nhãn POSITIVE / NEGATIVE (loại bỏ UNKNOWN).
    - Chỉ giữ các bản ghi đồng thời đạt:
      1) t0_time + 60 ngày <= training_cutoff_t0 (loại bỏ chân trời chưa chín).
      2) Nếu outcomes_df có cột event_time: parse hợp lệ và event_time <= training_cutoff_t0.
      3) Nếu outcomes_df có cột recorded_at: nếu khác rỗng thì parse hợp lệ và recorded_at <= training_cutoff_t0
         (rỗng sẽ fallback theo event_time nếu có; sai định dạng bị loại bỏ).
    """
    cutoff_dt = _parse_iso(training_cutoff_t0)
    if cutoff_dt is None:
        raise ValueError(f"Invalid training_cutoff_t0: {training_cutoff_t0}")

    has_event_time = "event_time" in outcomes_df.columns
    has_recorded_at = "recorded_at" in outcomes_df.columns
    out_cols = ["enquiry_id", "label"]
    if has_event_time:
        out_cols.append("event_time")
    if has_recorded_at:
        out_cols.append("recorded_at")

    merged = enquiries_df.merge(
        outcomes_df[out_cols],
        on="enquiry_id",
        how="inner",
        suffixes=("_enq", ""),
    )
    merged["label_norm"] = merged["label"].astype(str).str.strip().str.upper()
    merged = merged[merged["label_norm"].isin({"POSITIVE", "NEGATIVE"})].copy()

    t0_series = merged["t0_time"].tolist()
    event_series = merged["event_time"].tolist() if has_event_time else [None] * len(merged)
    recorded_series = merged["recorded_at"].tolist() if has_recorded_at else [None] * len(merged)

    keep_mask: list[bool] = []
    for t0_raw, evt_raw, rec_raw in zip(t0_series, event_series, recorded_series):
        t0_dt = _parse_iso(t0_raw)
        if t0_dt is None or (t0_dt + timedelta(days=MATURE_HORIZON_DAYS)) > cutoff_dt:
            keep_mask.append(False)
            continue
        if has_event_time:
            evt_dt = _parse_iso(evt_raw)
            if evt_dt is None or evt_dt > cutoff_dt:
                keep_mask.append(False)
                continue
        if has_recorded_at and not _is_missing_timestamp(rec_raw):
            rec_dt = _parse_iso(rec_raw)
            if rec_dt is None or rec_dt > cutoff_dt:
                keep_mask.append(False)
                continue
        keep_mask.append(True)

    return merged.loc[keep_mask].copy()


def train_candidate_models(
    enquiries_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    *,
    training_cutoff_t0: str,
    model_version: str = "plpt-logreg-v1.0.0",
    artifact_dir: str | Path | None = None,
    enforce_g0_gate: bool = True,
    data_origin: str = "SYNTHETIC",
) -> dict[str, Any]:
    """
    Huấn luyện 2 mô hình ứng viên (Logistic Regression + Decision Tree) trên phân vùng lịch sử trước cutoff.
    Mặc định khóa chế độ phục vụ ở RULES_BASELINE cho đến khi dữ liệu thật qua Gate G0 & Gate G1.
    """
    train_raw = filter_mature_training_rows(enquiries_df, outcomes_df, training_cutoff_t0)
    pos_count = int((train_raw["label_norm"] == "POSITIVE").sum())
    neg_count = int((train_raw["label_norm"] == "NEGATIVE").sum())
    total_count = int(len(train_raw))
    g0_floor_met = (
        total_count >= MIN_G0_TOTAL
        and pos_count >= MIN_G0_POS
        and neg_count >= MIN_G0_NEG
    )

    if enforce_g0_gate and not g0_floor_met:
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

    train_cohort_counts = {
        "total": total_count,
        "positive": pos_count,
        "negative": neg_count,
        "mature_horizon_days": MATURE_HORIZON_DAYS,
        "g0_floor_met": g0_floor_met,
    }

    artifact_payload = {
        "model_version": model_version,
        "random_seed": 42,
        "feature_columns_used": feature_cols,
        "preprocessor": preprocessor.to_dict(),
        "logreg": logreg.to_dict(),
        "dtree": dtree.to_dict(),
    }
    artifact_bytes = json.dumps(
        artifact_payload, indent=2, sort_keys=True, ensure_ascii=False
    ).encode("utf-8")
    artifact_sha256 = f"sha256:{hashlib.sha256(artifact_bytes).hexdigest()}"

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
        "train_cohort_counts": train_cohort_counts,
        "data_origin": data_origin,
        "feature_columns_used": feature_cols,
        "feature_dictionary_hash": get_feature_dictionary_hash(feature_cols),
        "preprocessor_hash": preprocessor.hash_state(),
        "model_artifact_file": "model_artifact.json",
        "model_artifact_sha256": artifact_sha256,
        "numerical_tolerance": 1e-6,
        "approval_status": "PENDING_GATE_G1_REVIEW",
        "serving_mode_locked": "RULES_BASELINE",
    }

    if artifact_dir is not None:
        out_dir = Path(artifact_dir) / model_version
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "model_artifact.json").write_bytes(artifact_bytes)
        (out_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    return {
        "manifest": manifest,
        "preprocessor": preprocessor,
        "logreg": logreg,
        "dtree": dtree,
        "feature_columns": feature_cols,
    }


def load_model_artifact(path: str | Path) -> dict[str, Any]:
    """MOD 08: Nạp lại model_artifact.json kèm xác thực SHA-256 và preprocessor_hash."""
    target = Path(path)
    manifest_path = target / "manifest.json" if target.is_dir() else target
    if not manifest_path.exists():
        raise ValueError(f"Manifest file not found: {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifact_file = manifest.get("model_artifact_file")
    expected_sha = manifest.get("model_artifact_sha256")
    if not artifact_file or not expected_sha:
        raise ValueError("Manifest missing model_artifact_file or model_artifact_sha256")

    artifact_path = manifest_path.parent / str(artifact_file)
    if not artifact_path.exists():
        raise ValueError(f"Model artifact file not found: {artifact_path}")

    raw_bytes = artifact_path.read_bytes()
    actual_sha = f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
    if actual_sha != str(expected_sha):
        raise ValueError(
            f"Model artifact SHA-256 checksum mismatch: expected {expected_sha}, got {actual_sha}"
        )

    payload = json.loads(raw_bytes.decode("utf-8"))
    preprocessor = TabularPreprocessor.from_dict(payload["preprocessor"])
    logreg = RegularizedLogisticRegressionModel.from_dict(payload["logreg"])
    dtree = ShallowDecisionTreeModel.from_dict(payload["dtree"])

    expected_prep_hash = manifest.get("preprocessor_hash")
    if preprocessor.hash_state() != expected_prep_hash:
        raise ValueError(
            f"Preprocessor hash mismatch: expected {expected_prep_hash}, got {preprocessor.hash_state()}"
        )

    return {
        "manifest": manifest,
        "preprocessor": preprocessor,
        "logreg": logreg,
        "dtree": dtree,
        "model_artifact_sha256": actual_sha,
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
    train_target_count: int | None = 1000,
    sealed_test_count: int | None = 200,
    enforce_floors: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    PLPT-63 / 1b: Tách phân vùng TRAINING_CANDIDATE (<= cutoff - 60d, đã chín nhãn) và
    SEALED_LATER_TEST (> cutoff) theo đúng trình tự thời gian t0_time, không chồng lấn.
    - KHÔNG lọc bỏ các dòng nhãn UNKNOWN khỏi SEALED_LATER_TEST để bảo toàn tỷ lệ tự nhiên
      (natural prevalence) và độ phủ nhãn thực tế.
    - Ghi nhận đầy đủ metadata sàn mẫu tối thiểu (train_floor_met, sealed_floor_met,
      natural_prevalence_preserved) vào DataFrame.attrs["split_metadata"].
    """
    cutoff_dt = _parse_iso(training_cutoff_t0)
    if cutoff_dt is None:
        raise ValueError(f"Invalid training_cutoff_t0: {training_cutoff_t0}")

    train_mature = filter_mature_training_rows(enquiries_df, outcomes_df, training_cutoff_t0)
    if not train_mature.empty:
        train_mature = train_mature.copy()
        train_mature["_t0_utc_sort"] = [
            _parse_iso(t).astimezone(timezone.utc).timestamp() if _parse_iso(t) is not None else float("inf")
            for t in train_mature["t0_time"]
        ]
        train_mature = train_mature.sort_values(
            by=["_t0_utc_sort", "enquiry_id"], ascending=[True, True], kind="mergesort"
        ).drop(columns=["_t0_utc_sort"])
        if train_target_count is not None:
            train_mature = train_mature.head(train_target_count).copy()
    else:
        train_mature = train_mature.copy()
    train_mature["cohort_split"] = "TRAINING_CANDIDATE"

    # Bảo toàn toàn bộ hồ sơ sau cutoff (bao gồm nhãn UNKNOWN / chưa có outcome) để giữ natural prevalence
    out_cols = outcomes_df[["enquiry_id", "label"]].drop_duplicates(subset=["enquiry_id"], keep="first")
    merged = enquiries_df.merge(out_cols, on="enquiry_id", how="left")
    merged["label"] = merged["label"].fillna("UNKNOWN")
    merged["label_norm"] = merged["label"].astype(str).str.strip().str.upper()
    merged.loc[~merged["label_norm"].isin({"POSITIVE", "NEGATIVE"}), "label_norm"] = "UNKNOWN"

    cutoff_utc_ts = cutoff_dt.astimezone(timezone.utc).timestamp()
    t0_utc_ts = [
        _parse_iso(t).astimezone(timezone.utc).timestamp() if _parse_iso(t) is not None else float("nan")
        for t in merged["t0_time"]
    ]
    merged["_t0_utc_sort"] = t0_utc_ts
    later = merged[merged["_t0_utc_sort"].notna() & (merged["_t0_utc_sort"] > cutoff_utc_ts)].copy()
    if not later.empty:
        later = later.sort_values(
            by=["_t0_utc_sort", "enquiry_id"], ascending=[True, True], kind="mergesort"
        )
        if sealed_test_count is not None:
            later = later.head(sealed_test_count).copy()
    later = later.drop(columns=["_t0_utc_sort"])
    later["cohort_split"] = "SEALED_LATER_TEST"

    train_total = int(len(train_mature))
    train_pos = int((train_mature["label_norm"] == "POSITIVE").sum()) if train_total > 0 else 0
    train_neg = int((train_mature["label_norm"] == "NEGATIVE").sum()) if train_total > 0 else 0
    train_floor_met = (
        train_total >= MIN_G0_TOTAL
        and train_pos >= MIN_G0_POS
        and train_neg >= MIN_G0_NEG
    )

    sealed_total = int(len(later))
    sealed_pos = int((later["label_norm"] == "POSITIVE").sum()) if sealed_total > 0 else 0
    sealed_neg = int((later["label_norm"] == "NEGATIVE").sum()) if sealed_total > 0 else 0
    sealed_unk = int((later["label_norm"] == "UNKNOWN").sum()) if sealed_total > 0 else 0
    sealed_floor_met = (
        sealed_total >= MIN_SEALED_TOTAL
        and sealed_pos >= MIN_SEALED_POS
        and sealed_neg >= MIN_SEALED_NEG
    )
    sealed_cov_pct = (
        round(((sealed_pos + sealed_neg) / sealed_total) * 100.0, 2) if sealed_total > 0 else 0.0
    )

    split_metadata = {
        "training_cutoff_t0": training_cutoff_t0,
        "mature_horizon_days": MATURE_HORIZON_DAYS,
        "train_floor_met": train_floor_met,
        "sealed_floor_met": sealed_floor_met,
        "natural_prevalence_preserved": True,
        "train_cohort_counts": {
            "total": train_total,
            "positive": train_pos,
            "negative": train_neg,
            "mature_horizon_days": MATURE_HORIZON_DAYS,
            "g0_floor_met": train_floor_met,
        },
        "sealed_cohort_counts": {
            "total": sealed_total,
            "positive": sealed_pos,
            "negative": sealed_neg,
            "unknown": sealed_unk,
            "outcome_coverage_pct": sealed_cov_pct,
            "sealed_floor_met": sealed_floor_met,
        },
    }
    train_mature.attrs["split_metadata"] = split_metadata
    later.attrs["split_metadata"] = split_metadata
    train_mature.attrs["train_floor_met"] = train_floor_met
    train_mature.attrs["sealed_floor_met"] = sealed_floor_met
    train_mature.attrs["natural_prevalence_preserved"] = True
    later.attrs["train_floor_met"] = train_floor_met
    later.attrs["sealed_floor_met"] = sealed_floor_met
    later.attrs["natural_prevalence_preserved"] = True

    if enforce_floors and not (train_floor_met and sealed_floor_met):
        raise GateG0NotMetError(
            f"Cohort floors not met: train=({train_total}/{train_pos}P/{train_neg}N, met={train_floor_met}), "
            f"sealed=({sealed_total}/{sealed_pos}P/{sealed_neg}N/{sealed_unk}U, met={sealed_floor_met})."
        )

    return train_mature, later

