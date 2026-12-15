import contextlib
import hashlib
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import pandas as pd

from src.ingest.outcome_maturity import MATURE_HORIZON_DAYS, evaluate_60d_outcome_label

VN_TZ = timezone(timedelta(hours=7))
PROJECT_ROOT = Path(__file__).resolve().parents[2]

ENQUIRIES_PATH = PROJECT_ROOT / "data" / "raw" / "enquiries_snapshot.csv"
OUTCOMES_PATH = PROJECT_ROOT / "data" / "raw" / "outcome_events.csv"
QUARANTINE_PATH = PROJECT_ROOT / "data" / "quarantine" / "quarantine_rows.csv"
QUARANTINE_OUTCOMES_PATH = PROJECT_ROOT / "data" / "quarantine" / "quarantine_outcomes.csv"
DB_PATH = PROJECT_ROOT / "data" / "songnhat.db"

REQUIRED_ENQ_COLS = [
    "enquiry_id", "account_key", "t0_time", "extraction_time", "product_family"
]
REQUIRED_OUT_COLS = ["enquiry_id", "event_type", "event_time", "label", "cohort"]
VALID_PRODUCT_FAMILIES = {"Motor_DongCo", "Drive_BienTan", "Transmission_HopSo"}
VALID_OUTCOME_LABELS = {"POSITIVE", "NEGATIVE", "Unknown"}
VALID_MATURITY_STATES = {"MATURE", "IMMATURE", "INVALID_EXCLUDED", "IMMATURE_EARLY_CLOSURE"}
_TRUTHY_FLAGS = {"yes", "true", "1", "y", "confirmed"}
_NON_EVIDENCE_VALUES = {
    "", "none", "n/a", "na", "null", "unknown", "no", "false", "0",
    "missing", "unverified", "pending", "no evidence",
    "within 60-day observation window",
    "no qualifying event recorded during full 60-day window",
    "crm stage only", "crm_stage_only", "stage change only", "stage_change_only",
}
_NON_EVIDENCE_PREFIXES = (
    "no qualifying", "no evidence", "crm stage only", "stage change only", "stage only",
)


def _parse_bool_flag(value: str) -> bool:
    return str(value or "").strip().lower() in _TRUTHY_FLAGS


def _has_qualification_evidence(evidence: str) -> bool:
    norm = str(evidence or "").strip().lower()
    if norm in _NON_EVIDENCE_VALUES:
        return False
    return not any(norm.startswith(prefix) for prefix in _NON_EVIDENCE_PREFIXES)


def _normalize_observer_coverage(value: str) -> str:
    norm = str(value or "").strip().upper()
    return "FULL" if norm in {"FULL", "COMPLETE"} else norm


def _resolve_observation_time(
    t0_iso: str, event_time_iso: str, obs_days: int | None, qualified_rubric: bool
) -> str:
    if qualified_rubric or obs_days is None or obs_days >= MATURE_HORIZON_DAYS:
        return event_time_iso
    t0_dt = datetime.fromisoformat(t0_iso.replace("Z", "+00:00"))
    event_dt = datetime.fromisoformat(event_time_iso.replace("Z", "+00:00"))
    if t0_dt.tzinfo is None:
        t0_dt = t0_dt.replace(tzinfo=VN_TZ)
    if event_dt.tzinfo is None:
        event_dt = event_dt.replace(tzinfo=VN_TZ)
    window_end = t0_dt + timedelta(days=obs_days)
    return min(event_dt, window_end).astimezone(VN_TZ).replace(microsecond=0).isoformat()


def _enforce_outcome_rubric(
    conn: sqlite3.Connection,
    rows: list[tuple],
    row_hints: dict[tuple[str, str, str], tuple[str | None, bool]],
) -> tuple[list[tuple], list[tuple]]:
    if not rows:
        return [], []

    enq_meta: dict[str, tuple[str, str | None]] = {}
    ids = list({row[0] for row in rows})
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        placeholders = ",".join("?" * len(chunk))
        for eid, t0_time, wf_state in conn.execute(
            f"SELECT enquiry_id, t0_time, workflow_state FROM raw_enquiries WHERE enquiry_id IN ({placeholders})",
            chunk,
        ).fetchall():
            enq_meta[eid] = (t0_time, wf_state)

    audited_at = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    standardized: list[tuple] = []
    audit_logs: list[tuple] = []

    for row in rows:
        (
            enq_id, event_type, event_time_iso, recorded_at_iso,
            evidence, need, fit, next_step, coverage, obs_days,
            claimed_maturity, claimed_label, correction_status, cohort,
        ) = row
        meta = enq_meta.get(enq_id)
        if meta is None:
            wf_state = None
            if claimed_label == "Unknown":
                eval_label = "Unknown"
                eval_maturity = claimed_maturity or "IMMATURE"
                elapsed_days = None
                reason = ""
            else:
                eval_label = "Unknown"
                eval_maturity = "IMMATURE"
                elapsed_days = None
                reason = "Missing parent enquiry t0_time in raw_enquiries to verify 60-day rubric/maturity"
        else:
            t0_time, wf_state = meta
            crm_stage, explicit_ev_ok = row_hints.get((enq_id, event_time_iso, recorded_at_iso), (None, True))
            if crm_stage is None and "stage" in event_type.lower() and "qualified" in event_type.lower():
                crm_stage = "Qualified"
            need_ok = _parse_bool_flag(need)
            fit_ok = _parse_bool_flag(fit)
            next_ok = _parse_bool_flag(next_step)
            evidence_ok = _has_qualification_evidence(evidence) and explicit_ev_ok
            obs_time = _resolve_observation_time(
                t0_time, event_time_iso, obs_days, need_ok and fit_ok and next_ok and evidence_ok
            )
            evaluated = evaluate_60d_outcome_label(
                t0_time=t0_time,
                observation_time=obs_time,
                business_need_confirmed=need_ok,
                product_fit_confirmed=fit_ok,
                agreed_next_step_confirmed=next_ok,
                evidence_checklist_passed=evidence_ok,
                observer_coverage=_normalize_observer_coverage(coverage),
                crm_stage=crm_stage,
                workflow_state=wf_state,
            )
            eval_label = evaluated["label"]
            eval_maturity = evaluated["maturity_state"]
            elapsed_days = evaluated["elapsed_days"]
            reason = evaluated["reason"]

        label_changed = eval_label != claimed_label
        maturity_changed = bool(claimed_maturity) and eval_maturity != claimed_maturity
        if label_changed or maturity_changed:
            if label_changed:
                prefix = "RUBRIC_DOWNGRADED" if eval_label == "Unknown" else "RUBRIC_RECLASSIFIED"
                new_correction_status = f"{prefix}:{claimed_label}->{eval_label}"
            else:
                new_correction_status = f"MATURITY_ADJUSTED:{claimed_maturity}->{eval_maturity}"
            audit_logs.append((
                enq_id, event_time_iso, claimed_label, eval_label,
                claimed_maturity, eval_maturity, wf_state or "", coverage,
                elapsed_days, reason, audited_at,
            ))
        else:
            new_correction_status = correction_status

        standardized.append((
            enq_id, event_type, event_time_iso, recorded_at_iso,
            evidence, need, fit, next_step, coverage, obs_days,
            eval_maturity, eval_label, new_correction_status, cohort,
        ))

    return standardized, audit_logs


def _store_outcome_history(conn: sqlite3.Connection, rows: list[tuple]) -> None:
    conn.executemany("""
        INSERT OR IGNORE INTO raw_outcome_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, [(hashlib.sha256(json.dumps(row, ensure_ascii=False).encode("utf-8")).hexdigest(), *row)
          for row in rows])


def _safe_int(value: str) -> tuple[int | None, bool]:
    text = str(value or "").strip()
    if not text:
        return None, True
    try:
        return int(float(text)), True
    except (ValueError, TypeError, OverflowError):
        return None, False


def _is_valid_due_date(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return True
    try:
        date.fromisoformat(text[:10])
        return True
    except ValueError:
        return False


def parse_vn_iso(value: str) -> str | None:
    text = str(value).strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt.astimezone(VN_TZ).replace(microsecond=0).isoformat()
    except ValueError:
        return None


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS raw_enquiries (
            enquiry_id TEXT PRIMARY KEY,
            account_key TEXT NOT NULL,
            cohort TEXT,
            source TEXT,
            t0_time TEXT NOT NULL,
            extraction_time TEXT NOT NULL,
            product_family TEXT NOT NULL,
            project_ref_code TEXT,
            spec_completeness TEXT,
            is_urgent_replacement TEXT,
            contract_due_date TEXT,
            workflow_state TEXT,
            industry_at_t0 TEXT,
            enquiry_channel_at_t0 TEXT,
            region_at_t0 TEXT,
            account_age_days_at_t0 INTEGER,
            prior_purchase_count_at_t0 INTEGER,
            estimated_value_band_at_t0 TEXT,
            feature_event_time TEXT,
            feature_available_at TEXT
        )
    """)
    existing_enq_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(raw_enquiries)").fetchall()
    }
    if "project_ref_code" not in existing_enq_cols:
        conn.execute("ALTER TABLE raw_enquiries ADD COLUMN project_ref_code TEXT")
    for column in ("quarantined_at", "current_urgency", "current_due_date"):
        if column not in existing_enq_cols:
            conn.execute(f"ALTER TABLE raw_enquiries ADD COLUMN {column} TEXT")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS source_import_watermarks (
            source_key TEXT PRIMARY KEY,
            extraction_time TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS raw_outcomes (
            enquiry_id TEXT PRIMARY KEY,
            event_type TEXT,
            event_time TEXT,
            recorded_at TEXT,
            qualification_evidence TEXT,
            business_need_confirmed TEXT,
            product_fit_confirmed TEXT,
            agreed_next_step_confirmed TEXT,
            observer_coverage TEXT,
            observation_window_days INTEGER,
            maturity_state TEXT,
            label TEXT,
            correction_status TEXT,
            cohort TEXT
        )
    """)
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='raw_outcome_events'").fetchone() is None:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS raw_outcome_events AS
            SELECT CAST('' AS TEXT) AS event_key, raw_outcomes.* FROM raw_outcomes WHERE 0
        """)
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_raw_outcome_event ON raw_outcome_events(event_key)")
        conn.execute("CREATE INDEX IF NOT EXISTS ix_raw_outcome_event_enquiry ON raw_outcome_events(enquiry_id)")
        _store_outcome_history(conn, conn.execute("SELECT * FROM raw_outcomes").fetchall())
    conn.execute("""
        CREATE TABLE IF NOT EXISTS outcome_rubric_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            event_time TEXT NOT NULL,
            claimed_label TEXT NOT NULL,
            evaluated_label TEXT NOT NULL,
            claimed_maturity_state TEXT,
            evaluated_maturity_state TEXT NOT NULL,
            workflow_state TEXT,
            observer_coverage TEXT,
            elapsed_days REAL,
            reason TEXT NOT NULL,
            audited_at TEXT NOT NULL,
            UNIQUE(enquiry_id, event_time, claimed_label, evaluated_label, evaluated_maturity_state, reason)
        )
    """)
    conn.commit()


def validate_and_load() -> None:
    if not ENQUIRIES_PATH.exists() or not OUTCOMES_PATH.exists():
        raise FileNotFoundError("Không tìm thấy file CSV trong data/raw/.")

    enq_df = pd.read_csv(ENQUIRIES_PATH, dtype=str).fillna("")
    out_df = pd.read_csv(OUTCOMES_PATH, dtype=str).fillna("")

    manifest_path = ENQUIRIES_PATH.with_name("source_manifest.json")
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
        if not isinstance(manifest, dict):
            raise ValueError("source_manifest.json phải là một đối tượng JSON.")
        for dataset, row_count in (("enquiries", len(enq_df)), ("outcomes", len(out_df))):
            entry = manifest.get(dataset)
            if not isinstance(entry, dict) or entry.get("mode") not in ("complete", "incremental"):
                raise ValueError(f"Manifest {dataset}.mode phải là complete hoặc incremental.")
            count = entry.get("row_count")
            if type(count) is not int or count != row_count:
                raise ValueError(f"Manifest {dataset}.row_count không khớp số dòng CSV ({row_count}).")
            if not parse_vn_iso(entry.get("extraction_time", "")):
                raise ValueError(f"Manifest {dataset}.extraction_time không hợp lệ.")
        # A complete batch still requires an explicit workflow withdrawal for removal.

    missing_enq = [c for c in REQUIRED_ENQ_COLS if c not in enq_df.columns]
    missing_out = [c for c in REQUIRED_OUT_COLS if c not in out_df.columns]
    if missing_enq or missing_out:
        raise ValueError(f"Thiếu cột bắt buộc! Enquiries={missing_enq}, Outcomes={missing_out}")

    valid_enq_rows = []
    quarantine_rows = []
    bad_ids = set()
    invalid_versions = []

    for _, row in enq_df.iterrows():
        r = row.to_dict()
        reasons = []

        enq_id = str(r.get("enquiry_id", "")).strip()
        acct_key = str(r.get("account_key", "")).strip()
        t0_iso = parse_vn_iso(r.get("t0_time", ""))
        ext_iso = parse_vn_iso(r.get("extraction_time", ""))
        family = str(r.get("product_family", "")).strip()
        due_date_raw = str(r.get("contract_due_date", "")).strip()
        age_val, age_ok = _safe_int(r.get("account_age_days_at_t0", ""))
        prior_val, prior_ok = _safe_int(r.get("prior_purchase_count_at_t0", ""))

        if not enq_id:
            reasons.append("Thieu enquiry_id")
        if not acct_key:
            reasons.append("Thieu account_key")
        if t0_iso is None:
            reasons.append("Thieu hoac sai dinh dang t0_time")
        if ext_iso is None:
            reasons.append("Thieu hoac sai dinh dang extraction_time")
        if family not in VALID_PRODUCT_FAMILIES:
            reasons.append(f"Sai product_family ({family})")
        if not _is_valid_due_date(due_date_raw):
            reasons.append(f"Sai dinh dang contract_due_date ({due_date_raw})")
        if not age_ok:
            reasons.append("Sai kieu so account_age_days_at_t0")
        if not prior_ok:
            reasons.append("Sai kieu so prior_purchase_count_at_t0")

        if reasons:
            r["quarantine_reason"] = "; ".join(reasons)
            quarantine_rows.append(r)
            if enq_id:
                bad_ids.add(enq_id)
                if ext_iso:
                    invalid_versions.append((ext_iso, enq_id, ext_iso, ext_iso))
            continue

        # Chỉ nạp các cột an toàn, tự động bỏ qua 3 cột *_DO_NOT_USE để chống rò rỉ
        valid_enq_rows.append((
            enq_id,
            acct_key,
            str(r.get("cohort", "")).strip(),
            str(r.get("source", "")).strip(),
            t0_iso,
            ext_iso,
            family,
            str(r.get("project_ref_code", "")).strip(),
            str(r.get("spec_completeness", "")).strip(),
            str(r.get("is_urgent_replacement", "")).strip(),
            due_date_raw,
            "restricted_contact" if str(r.get("contact_restricted", "")).strip().lower() in {"true", "yes", "1"}
            else str(r.get("workflow_state", "")).strip() or None,
            str(r.get("industry_at_t0", "")).strip(),
            str(r.get("enquiry_channel_at_t0", "")).strip(),
            str(r.get("region_at_t0", "")).strip(),
            age_val,
            prior_val,
            str(r.get("estimated_value_band_at_t0", "")).strip(),
            parse_vn_iso(r.get("feature_event_time", "")) or "",
            parse_vn_iso(r.get("feature_available_at", "")) or "",
            str(r["is_urgent_replacement"]).strip() if "is_urgent_replacement" in r else None,
            due_date_raw if "contract_due_date" in r else None,
        ))

    # Kiểm tra & lọc các dòng outcome hợp lệ
    valid_out_rows = []
    outcome_row_hints: dict[tuple[str, str, str], tuple[str | None, bool]] = {}
    quarantine_outcome_rows = []
    for _, row in out_df.iterrows():
        r = row.to_dict()
        reasons = []

        enq_id = str(r.get("enquiry_id", "")).strip()
        event_type = str(r.get("event_type", "")).strip()
        event_time_raw = str(r.get("event_time", "")).strip()
        event_time_iso = parse_vn_iso(event_time_raw)
        recorded_at_raw = str(r.get("recorded_at", "")).strip()
        recorded_at_iso = parse_vn_iso(recorded_at_raw)
        label = str(r.get("label", "")).strip()
        maturity_state = str(r.get("maturity_state", "")).strip()
        cohort = str(r.get("cohort", "")).strip()
        obs_days_raw = str(r.get("observation_window_days", "")).strip()
        obs_days_val, obs_days_ok = _safe_int(obs_days_raw)

        if not enq_id:
            reasons.append("Thieu enquiry_id")
        if not event_type:
            reasons.append("Thieu event_type")
        if not event_time_raw or event_time_iso is None:
            reasons.append("Thieu hoac sai dinh dang event_time")
        if recorded_at_raw and recorded_at_iso is None:
            reasons.append("Sai dinh dang recorded_at")
        if not label:
            reasons.append("Thieu label")
        elif label not in VALID_OUTCOME_LABELS:
            reasons.append(f"Sai danh muc label ({label})")
        if not cohort:
            reasons.append("Thieu cohort")
        if maturity_state and maturity_state not in VALID_MATURITY_STATES:
            reasons.append(f"Sai maturity_state ({maturity_state})")
        if not obs_days_ok:
            reasons.append(f"Sai kieu so observation_window_days ({obs_days_raw})")
        elif obs_days_val is not None and obs_days_val < 0:
            reasons.append(f"observation_window_days am ({obs_days_val})")

        if not reasons and enq_id in bad_ids:
            reasons.append("Enquiry tuong ung bi loi schema (quarantined)")

        if reasons:
            r["quarantine_reason"] = "; ".join(reasons)
            quarantine_outcome_rows.append(r)
            continue

        crm_stage_raw = str(r.get("crm_stage", "")).strip() or None
        ev_chk_raw = str(r.get("evidence_checklist_passed", "")).strip()
        explicit_ev_ok = _parse_bool_flag(ev_chk_raw) if ev_chk_raw else True
        outcome_row_hints[(enq_id, event_time_iso, recorded_at_iso or "")] = (crm_stage_raw, explicit_ev_ok)

        valid_out_rows.append((
            enq_id,
            event_type,
            event_time_iso,
            recorded_at_iso or "",
            str(r.get("qualification_evidence", "")).strip(),
            str(r.get("business_need_confirmed", "")).strip(),
            str(r.get("product_fit_confirmed", "")).strip(),
            str(r.get("agreed_next_step_confirmed", "")).strip(),
            str(r.get("observer_coverage", "")).strip(),
            obs_days_val,
            maturity_state,
            label,
            str(r.get("correction_status", "")).strip(),
            cohort,
        ))

    # Lưu vào SQLite dùng UPSERT theo enquiry_id
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(DB_PATH)) as conn:
        with conn:
            init_db(conn)
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='deletion_withdrawal_logs'").fetchone():
                tombstones = conn.execute("SELECT enquiry_id, account_key FROM deletion_withdrawal_logs").fetchall()
                erased_ids = {str(enquiry).strip().casefold() for enquiry, _ in tombstones if enquiry}
                erased_accounts = {str(account).strip().casefold() for enquiry, account in tombstones if not enquiry and account}
                erased_ids.update(row[0].casefold() for row in valid_enq_rows if row[1].casefold() in erased_accounts)
                valid_enq_rows = [row for row in valid_enq_rows if row[0].casefold() not in erased_ids]
                valid_out_rows = [row for row in valid_out_rows if row[0].casefold() not in erased_ids]
            conn.executemany(
                """
                INSERT INTO raw_enquiries (
                    enquiry_id, account_key, cohort, source, t0_time, extraction_time,
                    product_family, project_ref_code, spec_completeness, is_urgent_replacement,
                    contract_due_date, workflow_state, industry_at_t0,
                    enquiry_channel_at_t0, region_at_t0, account_age_days_at_t0,
                    prior_purchase_count_at_t0, estimated_value_band_at_t0,
                    feature_event_time, feature_available_at, current_urgency, current_due_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(enquiry_id) DO UPDATE SET
                    extraction_time = excluded.extraction_time,
                    workflow_state = COALESCE(excluded.workflow_state, raw_enquiries.workflow_state),
                    current_urgency = COALESCE(excluded.current_urgency, raw_enquiries.current_urgency),
                    current_due_date = COALESCE(excluded.current_due_date, raw_enquiries.current_due_date),
                    quarantined_at = NULL
                WHERE (excluded.extraction_time > raw_enquiries.extraction_time OR (
                    excluded.extraction_time = raw_enquiries.extraction_time
                    AND excluded.workflow_state = 'restricted_contact'
                ))
                  AND (raw_enquiries.quarantined_at IS NULL OR excluded.extraction_time > raw_enquiries.quarantined_at)
                """,
                sorted(valid_enq_rows, key=lambda row: row[5]),
            )
            valid_out_rows, rubric_audit_rows = _enforce_outcome_rubric(conn, valid_out_rows, outcome_row_hints)
            if rubric_audit_rows:
                conn.executemany(
                    """
                    INSERT OR IGNORE INTO outcome_rubric_audit_logs (
                        enquiry_id, event_time, claimed_label, evaluated_label,
                        claimed_maturity_state, evaluated_maturity_state,
                        workflow_state, observer_coverage, elapsed_days, reason, audited_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rubric_audit_rows,
                )
            _store_outcome_history(conn, valid_out_rows)
            conn.executemany(
                """
                INSERT INTO raw_outcomes (
                    enquiry_id, event_type, event_time, recorded_at,
                    qualification_evidence, business_need_confirmed,
                    product_fit_confirmed, agreed_next_step_confirmed,
                    observer_coverage, observation_window_days, maturity_state,
                    label, correction_status, cohort
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(enquiry_id) DO UPDATE SET
                    event_type = excluded.event_type,
                    event_time = excluded.event_time,
                    recorded_at = excluded.recorded_at,
                    qualification_evidence = excluded.qualification_evidence,
                    business_need_confirmed = excluded.business_need_confirmed,
                    product_fit_confirmed = excluded.product_fit_confirmed,
                    agreed_next_step_confirmed = excluded.agreed_next_step_confirmed,
                    observer_coverage = excluded.observer_coverage,
                    observation_window_days = excluded.observation_window_days,
                    maturity_state = excluded.maturity_state,
                    label = excluded.label,
                    correction_status = excluded.correction_status,
                    cohort = excluded.cohort
                WHERE COALESCE(NULLIF(excluded.recorded_at, ''), excluded.event_time, '')
                   >= COALESCE(NULLIF(raw_outcomes.recorded_at, ''), raw_outcomes.event_time, '')
                """,
                valid_out_rows,
            )

            # A rejected current version pauses serving without deleting its frozen snapshot.
            conn.executemany("""
                UPDATE raw_enquiries SET quarantined_at = ?
                WHERE enquiry_id = ? AND extraction_time <= ?
                  AND (quarantined_at IS NULL OR quarantined_at < ?)
            """, invalid_versions)
            has_clean = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='clean_enquiries'"
            ).fetchone()
            if has_clean:
                conn.execute("""
                    DELETE FROM clean_enquiries WHERE enquiry_id IN (
                        SELECT enquiry_id FROM raw_enquiries WHERE quarantined_at IS NOT NULL
                    )
                """)

            conn.execute("""
                INSERT INTO source_import_watermarks (source_key, extraction_time)
                SELECT LOWER(TRIM(source)), MAX(extraction_time) FROM raw_enquiries
                WHERE TRIM(COALESCE(source, '')) <> '' AND quarantined_at IS NULL
                GROUP BY LOWER(TRIM(source))
                ON CONFLICT(source_key) DO UPDATE SET extraction_time = excluded.extraction_time
                WHERE excluded.extraction_time > source_import_watermarks.extraction_time
            """)

            conn.commit()

            db_enq_count = conn.execute("SELECT COUNT(*) FROM raw_enquiries").fetchone()[0]
            db_out_count = conn.execute("SELECT COUNT(*) FROM raw_outcomes").fetchone()[0]

    # Chỉ ghi file quarantine sau khi commit SQLite thành công
    QUARANTINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    if quarantine_rows:
        pd.DataFrame(quarantine_rows).to_csv(QUARANTINE_PATH, index=False, encoding="utf-8")
    else:
        pd.DataFrame(columns=list(enq_df.columns) + ["quarantine_reason"]).to_csv(
            QUARANTINE_PATH, index=False, encoding="utf-8"
        )

    QUARANTINE_OUTCOMES_PATH.parent.mkdir(parents=True, exist_ok=True)
    if quarantine_outcome_rows:
        pd.DataFrame(quarantine_outcome_rows).to_csv(QUARANTINE_OUTCOMES_PATH, index=False, encoding="utf-8")
    else:
        pd.DataFrame(columns=list(out_df.columns) + ["quarantine_reason"]).to_csv(
            QUARANTINE_OUTCOMES_PATH, index=False, encoding="utf-8"
        )

    print("=" * 60)
    print("US-06 | KET QUA KIEM TRA & NAP DU LIEU CSV")
    print("=" * 60)
    print(f"Tong so dong doc (enquiries_snapshot.csv) : {len(enq_df)}")
    print(f"So dong hop le da kiem tra                 : {len(valid_enq_rows)}")
    print(f"So dong loi dua vao Quarantine             : {len(quarantine_rows)}")
    print("-" * 60)
    print(f"Tong so dong trong DB (raw_enquiries)      : {db_enq_count}")
    print(f"Tong so dong trong DB (raw_outcomes)       : {db_out_count}")
    print(f"So dong loi Outcome dua vao Quarantine     : {len(quarantine_outcome_rows)}")
    print(f"File loi Enquiries da ghi tai              : {QUARANTINE_PATH}")
    print(f"File loi Outcomes da ghi tai               : {QUARANTINE_OUTCOMES_PATH}")
    print("=" * 60)


if __name__ == "__main__":
    validate_and_load()


