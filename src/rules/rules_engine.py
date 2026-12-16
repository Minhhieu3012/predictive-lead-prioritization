"""PLPT-16: Deterministic Rules Baseline Queue Engine."""

from datetime import date, datetime, timedelta, timezone
from typing import Any

RULES_LABEL = "RULES_BASELINE"
RULE_VERSION = "rules-baseline-v1.0.0"
VN_TZ = timezone(timedelta(hours=7))

# Tổng trọng số: 100 điểm (theo docs/discovery/us_02_tieu_chi_rubric_va_trang_thai.md)
WEIGHTS = {
    "product_fit": 30,
    "spec_completeness": 25,
    "enquiry_age": 20,
    "sla_urgency": 25,
}

PRODUCT_SCORES = {
    "Motor_DongCo": 30,
    "Drive_BienTan": 30,
    "Transmission_HopSo": 30,
    "Industrial Pump": 30,
    "Packaging Line": 30,
    "Spare Parts": 30,
}

SPEC_SCORES = {
    "Full": 25,
    "Partial": 15,
    "Minimal": 5,
}

PRODUCT_DISPLAY_NAMES = {
    "Motor_DongCo": "Động cơ điện (Motor_DongCo)",
    "Drive_BienTan": "Biến tần (Drive_BienTan)",
    "Transmission_HopSo": "Hộp số công nghiệp (Transmission_HopSo)",
    "Industrial Pump": "Bơm công nghiệp (Industrial Pump)",
    "Packaging Line": "Dây chuyền đóng gói (Packaging Line)",
    "Spare Parts": "Phụ tùng thay thế (Spare Parts)",
}

SPEC_REASONS = {
    "Full": "Thông số kỹ thuật đầy đủ (+25đ)",
    "Partial": "Thông số kỹ thuật một phần (+15đ)",
    "Minimal": "Thông số kỹ thuật sơ bộ (+5đ)",
}


def _first_value(enquiry: dict[str, Any], *fields: str) -> Any:
    for field in fields:
        value = enquiry.get(field)
        if value is not None and str(value).strip() != "":
            return value
    return None


def _parse_datetime(value: Any) -> datetime | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt
    except (ValueError, TypeError):
        return None


def _parse_date(value: Any) -> date | None:
    if value is None or str(value).strip() == "":
        return None
    parsed_dt = _parse_datetime(value)
    if parsed_dt is not None:
        return parsed_dt.date()
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (ValueError, TypeError):
        return None


def _score_spec_completeness(raw_val: Any) -> tuple[int, str]:
    if raw_val is None:
        return 5, SPEC_REASONS["Minimal"]
    s = str(raw_val).strip()
    if s in SPEC_SCORES:
        return SPEC_SCORES[s], SPEC_REASONS[s]
    low = s.lower()
    if low in {"yes", "true", "1", "complete", "completed", "full", "100", "100%", "complete specifications"}:
        return 25, SPEC_REASONS["Full"]
    if low in {"partial", "medium", "50%"}:
        return 15, SPEC_REASONS["Partial"]
    return 5, SPEC_REASONS["Minimal"]


def _score_enquiry_age(enquiry: dict[str, Any], now_dt: datetime) -> tuple[int, str]:
    t0_dt = _parse_datetime(_first_value(enquiry, "t0_time", "feature_event_time"))
    if t0_dt is None:
        return 5, "Hồ sơ mới tiếp nhận (< 1 ngày) (+5đ)"
    age_days = (now_dt - t0_dt).total_seconds() / 86400.0
    if age_days >= 7.0:
        return 20, f"Hồ sơ chờ xử lý {int(age_days)} ngày (≥ 7 ngày) (+20đ)"
    if age_days >= 3.0:
        return 15, f"Hồ sơ chờ xử lý {int(age_days)} ngày (≥ 3 ngày) (+15đ)"
    if age_days >= 1.0:
        return 10, f"Hồ sơ chờ xử lý {int(age_days)} ngày (≥ 1 ngày) (+10đ)"
    return 5, "Hồ sơ mới tiếp nhận (< 1 ngày) (+5đ)"


def _score_sla_urgency(enquiry: dict[str, Any], now_dt: datetime) -> tuple[int, str]:
    due_date = _parse_date(
        _first_value(enquiry, "contract_due_date", "sla_due_date", "commitment_due_date")
    )
    if due_date is None:
        return 5, "Chưa có hạn hợp đồng / > 7 ngày (+5đ)"
    days_left = (due_date - now_dt.date()).days
    if days_left < 0:
        return 25, f"Hạn hợp đồng đã quá hạn {abs(days_left)} ngày (+25đ)"
    if days_left <= 1:
        return 25, f"Hạn hợp đồng rất gấp (còn {days_left} ngày) (+25đ)"
    if days_left <= 3:
        return 20, f"Hạn hợp đồng gấp (còn {days_left} ngày) (+20đ)"
    if days_left <= 7:
        return 12, f"Hạn hợp đồng sắp tới (còn {days_left} ngày) (+12đ)"
    return 5, f"Hạn hợp đồng còn {days_left} ngày (> 7 ngày) (+5đ)"


def is_tier0_urgent(enquiry: dict[str, Any], now: datetime | None = None) -> tuple[bool, list[str]]:
    """
    Kiểm tra điều kiện ưu tiên khẩn cấp Tier 0:
    - Bản ghi có workflow_state == 'Closed' hoặc 'withdrawn' không được nâng lên Tier 0.
    - is_urgent_replacement == 'Urgent' (hoặc tương đương), HOẶC
    - contract_due_date còn <= 7 ngày tính từ now (bao gồm cả trường hợp quá hạn days_left < 0).
    """
    state = str(enquiry.get("workflow_state") or "").strip()
    if state.lower() in {"closed", "withdrawn"}:
        return False, []

    urgent_reasons: list[str] = []
    urg_raw = str(
        _first_value(enquiry, "is_urgent_replacement", "urgency_flag_at_t0", "urgency_flag") or ""
    ).strip().lower().replace("-", "_")

    if urg_raw in {"urgent", "true", "yes", "1", "urgent_replacement", "emergency_replacement", "critical"}:
        urgent_reasons.append("Thay thế khẩn cấp (Urgent Replacement)")

    due_date = _parse_date(
        _first_value(enquiry, "contract_due_date", "sla_due_date", "commitment_due_date")
    )
    ref_dt = now or datetime.now(VN_TZ)
    ref_date = ref_dt.date() if isinstance(ref_dt, datetime) else ref_dt
    if due_date is not None and ref_date is not None:
        days_left = (due_date - ref_date).days
        if days_left < 0:
            urgent_reasons.append(f"Hạn hợp đồng đã quá hạn {abs(days_left)} ngày")
        elif days_left <= 7:
            urgent_reasons.append(f"Hạn hợp đồng gấp (còn {days_left} ngày)")

    return (len(urgent_reasons) > 0), urgent_reasons


def calculate_rules_score(enquiry: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Tính điểm RulesScore tất định (0..100) theo 4 tiêu chí us_02 và danh sách tối đa 3 lý do chính."""
    now_dt = now or datetime.now(VN_TZ)
    if isinstance(now_dt, date) and not isinstance(now_dt, datetime):
        now_dt = datetime.combine(now_dt, datetime.min.time(), tzinfo=VN_TZ)

    product = str(
        _first_value(enquiry, "product_family", "product_category_at_t0", "product_category") or ""
    ).strip()
    prod_pts = PRODUCT_SCORES.get(product, 0)
    display_name = PRODUCT_DISPLAY_NAMES.get(product, product)
    prod_reason = (
        f"Nhóm sản phẩm chủ lực: {display_name} (+{prod_pts}đ)"
        if prod_pts > 0
        else "Nhóm sản phẩm ngoài danh mục (+0đ)"
    )

    raw_spec = _first_value(enquiry, "spec_completeness", "request_completeness_at_t0", "request_completeness")
    spec_pts, spec_reason = _score_spec_completeness(raw_spec)
    age_pts, age_reason = _score_enquiry_age(enquiry, now_dt)
    sla_pts, sla_reason = _score_sla_urgency(enquiry, now_dt)

    t0_val = _first_value(enquiry, "t0_time", "feature_event_time")
    raw_due = _first_value(enquiry, "contract_due_date", "sla_due_date", "commitment_due_date")

    contributions = {
        "product_fit": {
            "points": prod_pts,
            "reason": prod_reason,
            "feature": "product_family",
            "permitted_value": product or "N/A",
        },
        "spec_completeness": {
            "points": spec_pts,
            "reason": spec_reason,
            "feature": "spec_completeness",
            "permitted_value": str(raw_spec).strip() if raw_spec is not None and str(raw_spec).strip() != "" else "Minimal",
        },
        "enquiry_age": {
            "points": age_pts,
            "reason": age_reason,
            "feature": "t0_time",
            "permitted_value": str(t0_val).strip() if t0_val is not None and str(t0_val).strip() != "" else "N/A",
        },
        "sla_urgency": {
            "points": sla_pts,
            "reason": sla_reason,
            "feature": "contract_due_date",
            "permitted_value": str(raw_due).strip() if raw_due is not None and str(raw_due).strip() != "" else "N/A",
        },
    }

    total_score = min(100, sum(item["points"] for item in contributions.values()))
    tier0_flag, tier0_reasons = is_tier0_urgent(enquiry, now=now_dt)

    top_contributors = sorted(
        [
            {"factor": key, **value}
            for key, value in contributions.items()
            if value["points"] > 0
        ],
        key=lambda item: (-item["points"], item["factor"]),
    )[:3]

    has_tier0_sla = False
    reasons: list[str] = []
    for r in tier0_reasons:
        if len(reasons) < 3:
            if r.startswith("Hạn hợp đồng"):
                has_tier0_sla = True
                reasons.append(f"[TIER 0] {r} (+{sla_pts}đ)")
            else:
                reasons.append(f"[TIER 0] {r}")
    for item in top_contributors:
        if len(reasons) >= 3:
            break
        if has_tier0_sla and item["factor"] == "sla_urgency":
            continue
        reasons.append(item["reason"])
    if not reasons:
        reasons.append("Yêu cầu báo giá tiêu chuẩn")

    score_breakdown = [
        {"key": "product_fit", "label": "Sản phẩm", "points": prod_pts, "max_points": WEIGHTS["product_fit"]},
        {"key": "spec_completeness", "label": "Thông số", "points": spec_pts, "max_points": WEIGHTS["spec_completeness"]},
        {"key": "sla_urgency", "label": "Hạn HĐ", "points": sla_pts, "max_points": WEIGHTS["sla_urgency"]},
        {"key": "enquiry_age", "label": "Tuổi hồ sơ", "points": age_pts, "max_points": WEIGHTS["enquiry_age"]},
    ]

    return {
        "enquiry_id": _first_value(enquiry, "enquiry_id", "enquiry_key", "id"),
        "account_key": enquiry.get("account_key"),
        "workflow_state": enquiry.get("workflow_state"),
        "rules_label": RULES_LABEL,
        "rule_version": RULE_VERSION,
        "score_mode": RULES_LABEL,
        "rules_score": total_score,
        "rule_score": float(total_score),
        "score_unit": "points",
        "score_breakdown": score_breakdown,
        "priority_tier": "TIER_0" if tier0_flag else "STANDARD",
        "tier0_bypass": tier0_flag,
        "is_tier0_urgent": tier0_flag,
        "is_urgent": tier0_flag,
        "top_contributors": top_contributors,
        "reasons": reasons[:3],
        "t0_time": t0_val,
        "timestamp_source": "t0_time" if enquiry.get("t0_time") else "feature_event_time",
        "feature_event_time": enquiry.get("feature_event_time"),
        "feature_available_at": enquiry.get("feature_available_at"),
    }


def rank_queue(
    enquiries: list[dict[str, Any]],
    now: datetime | None = None,
    exclude_closed: bool = True,
) -> list[dict[str, Any]]:
    """
    Xếp hạng danh sách enquiries theo thứ tự ưu tiên:
    1. Lọc bỏ các bản ghi đã đóng/rút (workflow_state == 'Closed' hoặc 'withdrawn') khi exclude_closed=True.
    2. Ưu tiên Tier 0 (is_tier0_urgent = True) lên đầu.
    3. Điểm rules_score giảm dần.
    4. FIFO theo t0_time tăng dần (đến trước phục vụ trước).
    5. Tie-breaker tất định theo enquiry_id tăng dần.
    """
    filtered = [
        row
        for row in enquiries
        if not (
            exclude_closed
            and str(row.get("workflow_state") or "").strip().lower() in {"closed", "withdrawn"}
        )
    ]

    scored = [calculate_rules_score(row, now=now) for row in filtered]

    def _sort_key(item: dict[str, Any]) -> tuple[int, float, float, str]:
        parsed_t0 = _parse_datetime(item.get("t0_time"))
        t0_ts = parsed_t0.timestamp() if parsed_t0 is not None else float("inf")
        return (
            0 if item["tier0_bypass"] else 1,
            -float(item["rules_score"]),
            t0_ts,
            str(item.get("enquiry_id") or ""),
        )

    scored.sort(key=_sort_key)

    for idx, item in enumerate(scored, start=1):
        item["queue_rank"] = idx
        item["final_rank"] = idx

    return scored


def build_queue(
    enquiries: list[dict[str, Any]],
    now: datetime | None = None,
    exclude_closed: bool = True,
) -> list[dict[str, Any]]:
    """Hàm đồng danh tương thích với main.py và bộ unit test."""
    return rank_queue(enquiries, now=now, exclude_closed=exclude_closed)


