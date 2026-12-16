"""Unit tests cho PLPT-16: Deterministic Rules Baseline Queue Engine (4 tiêu chí us_02)."""

from datetime import datetime, timedelta, timezone

from src.rules.rules_engine import (
    RULES_LABEL,
    WEIGHTS,
    build_queue,
    calculate_rules_score,
    is_tier0_urgent,
    rank_queue,
)

VN_TZ = timezone(timedelta(hours=7))
NOW = datetime(2026, 11, 14, 12, 0, 0, tzinfo=VN_TZ)


def make_enquiry(**overrides):
    enquiry = {
        "enquiry_id": "SN-0001",
        "account_key": "ACCT-0001",
        "product_family": "Motor_DongCo",
        "spec_completeness": "Full",
        "is_urgent_replacement": "Normal",
        "workflow_state": "New",
        "t0_time": (NOW - timedelta(days=8)).isoformat(),
        "contract_due_date": "2026-11-15",
    }
    enquiry.update(overrides)
    return enquiry


def test_weights_total_100():
    assert set(WEIGHTS.keys()) == {"product_fit", "spec_completeness", "enquiry_age", "sla_urgency"}
    assert sum(WEIGHTS.values()) == 100


def test_rules_score_maximum_100():
    result = calculate_rules_score(make_enquiry(), now=NOW)
    assert result["rules_score"] == 100
    assert result["score_unit"] == "points"
    assert result["rules_label"] == RULES_LABEL


def test_product_fit_weight():
    result = calculate_rules_score(make_enquiry(), now=NOW)
    assert result["rules_score"] >= WEIGHTS["product_fit"]


def test_spec_completeness_weight():
    result = calculate_rules_score(make_enquiry(), now=NOW)
    factors = {
        item["factor"]: item["points"]
        for item in result["top_contributors"]
    }
    assert factors["spec_completeness"] == WEIGHTS["spec_completeness"]


def test_spec_completeness_fallback_yes_no():
    yes_res = calculate_rules_score(
        make_enquiry(spec_completeness="Yes", t0_time=NOW.isoformat(), contract_due_date="2026-12-30"),
        now=NOW,
    )
    no_res = calculate_rules_score(
        make_enquiry(spec_completeness="No", t0_time=NOW.isoformat(), contract_due_date="2026-12-30"),
        now=NOW,
    )
    assert yes_res["rules_score"] - no_res["rules_score"] == 20


def test_enquiry_age_and_sla_urgency_buckets():
    # product_fit (30) + spec Partial (15) + age >=3d (15) + sla <=3d (20) = 80
    enq = make_enquiry(
        spec_completeness="Partial",
        t0_time=(NOW - timedelta(days=4)).isoformat(),
        contract_due_date=(NOW.date() + timedelta(days=3)).isoformat(),
    )
    result = calculate_rules_score(enq, now=NOW)
    assert result["rules_score"] == 80


def test_tier0_urgent_replacement():
    urgent = make_enquiry(
        enquiry_id="SN-URG",
        is_urgent_replacement="Urgent",
        spec_completeness="Minimal",
        contract_due_date="2026-12-30",
    )
    normal = make_enquiry(
        enquiry_id="SN-NORM",
        is_urgent_replacement="Normal",
        contract_due_date="2026-12-30",
    )
    queue = build_queue([normal, urgent], now=NOW)
    assert queue[0]["enquiry_id"] == "SN-URG"
    assert queue[0]["priority_tier"] == "TIER_0"
    assert queue[0]["tier0_bypass"] is True


def test_tier0_urgent_sla_within_7_days():
    enquiry = make_enquiry(
        is_urgent_replacement="Normal",
        t0_time="2026-11-10T08:00:00+07:00",
        contract_due_date="2026-11-15",
    )
    result = calculate_rules_score(enquiry, now=NOW)
    assert result["tier0_bypass"] is True
    assert result["priority_tier"] == "TIER_0"


def test_closed_enquiry_not_tier0_and_excluded_from_queue():
    closed_urgent = make_enquiry(
        enquiry_id="SN-CLOSED",
        workflow_state="Closed",
        is_urgent_replacement="Urgent",
    )
    open_normal = make_enquiry(
        enquiry_id="SN-OPEN",
        workflow_state="New",
        is_urgent_replacement="Normal",
    )
    flag, _ = is_tier0_urgent(closed_urgent, now=NOW)
    assert flag is False

    queue = rank_queue([closed_urgent, open_normal], now=NOW)
    assert len(queue) == 1
    assert queue[0]["enquiry_id"] == "SN-OPEN"
    assert queue[0]["queue_rank"] == 1


def test_withdrawn_enquiry_not_tier0_and_excluded_from_queue():
    withdrawn_urgent = make_enquiry(
        enquiry_id="SN-WITHDRAWN",
        workflow_state="Withdrawn",
        is_urgent_replacement="Urgent",
        contract_due_date=NOW.date().isoformat(),
    )
    open_normal = make_enquiry(
        enquiry_id="SN-OPEN",
        workflow_state="New",
        is_urgent_replacement="Normal",
        contract_due_date="2026-12-30",
    )
    flag, reasons = is_tier0_urgent(withdrawn_urgent, now=NOW)
    assert flag is False
    assert reasons == []

    queue = rank_queue([withdrawn_urgent, open_normal], now=NOW)
    assert [item["enquiry_id"] for item in queue] == ["SN-OPEN"]


def test_fifo_when_scores_are_equal():
    older = make_enquiry(
        enquiry_id="SN-OLDER",
        t0_time="2026-11-05T08:00:00+07:00",
    )
    newer = make_enquiry(
        enquiry_id="SN-NEWER",
        t0_time="2026-11-05T10:00:00+07:00",
    )
    queue = build_queue([newer, older], now=NOW)
    assert queue[0]["enquiry_id"] == "SN-OLDER"
    assert queue[1]["enquiry_id"] == "SN-NEWER"


def test_maximum_three_contributors_and_reasons():
    result = calculate_rules_score(make_enquiry(), now=NOW)
    assert len(result["top_contributors"]) <= 3
    assert 1 <= len(result["reasons"]) <= 3


def test_score_is_not_probability():
    result = calculate_rules_score(make_enquiry(), now=NOW)
    assert result["score_unit"] == "points"
    assert "probability" not in result
    assert "percentage" not in result


def test_queue_rank_is_sequential():
    enquiries = [make_enquiry(enquiry_id=f"SN-000{i}") for i in range(1, 4)]
    queue = build_queue(enquiries, now=NOW)
    assert [item["queue_rank"] for item in queue] == [1, 2, 3]


def test_tier0_urgent_sla_exact_7_days():
    enquiry = make_enquiry(
        is_urgent_replacement="Normal",
        t0_time=(NOW - timedelta(days=15)).isoformat(),
        contract_due_date=(NOW.date() + timedelta(days=7)).isoformat(),
    )
    flag, _ = is_tier0_urgent(enquiry, now=NOW)
    assert flag is True
    result = calculate_rules_score(enquiry, now=NOW)
    assert result["tier0_bypass"] is True
    assert result["priority_tier"] == "TIER_0"


def test_tier0_urgent_sla_overdue_negative_days():
    enquiry = make_enquiry(
        is_urgent_replacement="Normal",
        t0_time=(NOW - timedelta(days=15)).isoformat(),
        contract_due_date=(NOW.date() - timedelta(days=2)).isoformat(),
    )
    flag, _ = is_tier0_urgent(enquiry, now=NOW)
    assert flag is True
    result = calculate_rules_score(enquiry, now=NOW)
    assert result["tier0_bypass"] is True
    assert result["priority_tier"] == "TIER_0"


def test_accented_vietnamese_reasons_and_no_unaccented_strings():
    unaccented_banned = (
        "Han hop dong",
        "Nhom san pham",
        "Thong so ky thuat",
        "Tuoi ho so",
        "Thay the khan cap",
        "Yeu cau bao gia",
    )
    scenarios = [
        make_enquiry(
            product_family="Drive_BienTan",
            spec_completeness="Full",
            t0_time=(NOW - timedelta(days=8)).isoformat(),
            contract_due_date=(NOW.date() + timedelta(days=10)).isoformat(),
        ),
        make_enquiry(
            product_family="Transmission_HopSo",
            spec_completeness="Partial",
            t0_time=(NOW - timedelta(days=4)).isoformat(),
            contract_due_date=(NOW.date() + timedelta(days=3)).isoformat(),
        ),
        make_enquiry(
            product_family="Other_Unknown",
            spec_completeness="Minimal",
            is_urgent_replacement="Urgent",
            t0_time=(NOW - timedelta(hours=6)).isoformat(),
            contract_due_date=None,
        ),
        make_enquiry(
            product_family="Motor_DongCo",
            spec_completeness="Full",
            t0_time=(NOW - timedelta(days=2)).isoformat(),
            contract_due_date=(NOW.date() - timedelta(days=3)).isoformat(),
        ),
        make_enquiry(
            product_family="Industrial Pump",
            spec_completeness="Full",
            t0_time=(NOW - timedelta(days=2)).isoformat(),
            contract_due_date=(NOW.date() + timedelta(days=7)).isoformat(),
        ),
    ]

    for enq in scenarios:
        res = calculate_rules_score(enq, now=NOW)
        _, tier0_reasons = is_tier0_urgent(enq, now=NOW)
        all_texts = list(res["reasons"]) + [c["reason"] for c in res["top_contributors"]] + list(tier0_reasons)
        for text in all_texts:
            for banned in unaccented_banned:
                assert banned not in text, f"Found unaccented '{banned}' in '{text}'"

    # Verify specific display labels & raw permitted_value preserved
    drive_res = calculate_rules_score(scenarios[0], now=NOW)
    prod_tc = [c for c in drive_res["top_contributors"] if c["factor"] == "product_fit"][0]
    assert prod_tc["permitted_value"] == "Drive_BienTan"
    assert prod_tc["reason"] == "Nhóm sản phẩm chủ lực: Biến tần (Drive_BienTan) (+30đ)"
    assert "Thông số kỹ thuật đầy đủ (+25đ)" in drive_res["reasons"]
    assert "Hồ sơ chờ xử lý 8 ngày (≥ 7 ngày) (+20đ)" in drive_res["reasons"]

    urg_flag, urg_reasons = is_tier0_urgent(scenarios[2], now=NOW)
    assert urg_flag is True
    assert urg_reasons == ["Thay thế khẩn cấp (Urgent Replacement)"]


def test_tier0_overdue_eliminates_duplicate_contract_due_date():
    from src.services.queue_service import _build_contributing_factors

    enquiry = make_enquiry(
        product_family="Motor_DongCo",
        spec_completeness="Full",
        is_urgent_replacement="Normal",
        t0_time=(NOW - timedelta(days=8)).isoformat(),
        contract_due_date=(NOW.date() - timedelta(days=2)).isoformat(),
    )
    result = calculate_rules_score(enquiry, now=NOW)

    assert len(result["reasons"]) == 3
    assert result["reasons"][0] == "[TIER 0] Hạn hợp đồng đã quá hạn 2 ngày (+25đ)"
    # Only one reason should reference Hạn hợp đồng
    assert sum(1 for r in result["reasons"] if "Hạn hợp đồng" in r) == 1
    # Third slot freed for spec_completeness
    assert "Thông số kỹ thuật đầy đủ (+25đ)" in result["reasons"]

    factors = _build_contributing_factors(result, enquiry)
    assert 1 <= len(factors) <= 3
    features = [f["feature"] for f in factors]
    assert features.count("contract_due_date") == 1
    assert len(features) == len(set(features))
    assert "spec_completeness" in features


def test_tier0_urgent_replacement_and_due_date_distinct_factors():
    from src.services.queue_service import _build_contributing_factors

    enquiry = make_enquiry(
        product_family="Drive_BienTan",
        spec_completeness="Full",
        is_urgent_replacement="Urgent",
        t0_time=(NOW - timedelta(days=5)).isoformat(),
        contract_due_date=(NOW.date() + timedelta(days=2)).isoformat(),
    )
    result = calculate_rules_score(enquiry, now=NOW)
    factors = _build_contributing_factors(result, enquiry)

    assert len(factors) == 3
    features = [f["feature"] for f in factors]
    assert features == ["is_urgent_replacement", "contract_due_date", "product_family"]
    assert factors[0]["factor"] == "[TIER 0] Thay thế khẩn cấp (Urgent Replacement)"
    assert factors[1]["factor"] == "[TIER 0] Hạn hợp đồng gấp (còn 2 ngày) (+20đ)"


def test_score_breakdown_structure_sum_and_rbac_redaction():
    from src.services.queue_service import _format_workspace_item

    enquiry = make_enquiry(
        product_family="Transmission_HopSo",
        spec_completeness="Partial",
        t0_time=(NOW - timedelta(days=4)).isoformat(),
        contract_due_date=(NOW.date() + timedelta(days=3)).isoformat(),
    )
    result = calculate_rules_score(enquiry, now=NOW)
    breakdown = result["score_breakdown"]

    assert [item["key"] for item in breakdown] == [
        "product_fit",
        "spec_completeness",
        "sla_urgency",
        "enquiry_age",
    ]
    assert [item["label"] for item in breakdown] == [
        "Sản phẩm",
        "Thông số",
        "Hạn HĐ",
        "Tuổi hồ sơ",
    ]
    assert [item["max_points"] for item in breakdown] == [30, 25, 25, 20]
    assert [item["points"] for item in breakdown] == [30, 15, 20, 15]
    assert min(100, sum(item["points"] for item in breakdown)) == result["rules_score"]

    # Workspace formatting: visible when include_explanations=True, redacted to [] when False
    visible_item = _format_workspace_item(
        result,
        enquiry,
        source_age_hours=1.0,
        scoring_mode=RULES_LABEL,
        cohort_id="2026-11-14",
        overridden_enquiries=set(),
        include_explanations=True,
    )
    assert visible_item["score_breakdown"] == breakdown

    redacted_item = _format_workspace_item(
        result,
        enquiry,
        source_age_hours=1.0,
        scoring_mode=RULES_LABEL,
        cohort_id="2026-11-14",
        overridden_enquiries=set(),
        include_explanations=False,
    )
    assert redacted_item["score_breakdown"] == []
    assert redacted_item["contributing_factors"] == []
    assert redacted_item["reasons"] == []
    assert redacted_item["explanations_redacted"] is True


def test_vn_query_filter_does_not_false_match_hop_dong_con():
    from src.services.queue_service import _filter_by_vn_query

    items = [
        {
            "enquiry_id": "SN-0001",
            "account_key": "ACCT-0001",
            "product_family": "Motor_DongCo",
            "reasons": ["Nhóm sản phẩm chủ lực: Động cơ điện (Motor_DongCo) (+30đ)"],
        },
        {
            "enquiry_id": "SN-0002",
            "account_key": "ACCT-0002",
            "product_family": "Drive_BienTan",
            "reasons": [
                "Nhóm sản phẩm chủ lực: Biến tần (Drive_BienTan) (+30đ)",
                "Hạn hợp đồng còn 15 ngày (> 7 ngày) (+5đ)",
            ],
        },
    ]
    matched = _filter_by_vn_query(items, "dong co")
    assert [x["enquiry_id"] for x in matched] == ["SN-0001"]




