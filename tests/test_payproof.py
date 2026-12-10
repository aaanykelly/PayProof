"""Unit tests for the rule engine, verifier, API and demo fixtures."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "api"))

import pytest  # noqa: E402

import rules  # noqa: E402
import fixtures as samples  # noqa: E402
import checks as selftest  # noqa: E402
import verify  # noqa: E402


def audit(sample_id: str, **options):
    s = samples.BY_ID[sample_id]
    ex = verify.verify_extraction(s["transcript"], samples.TRUTH[sample_id])
    return rules.audit(ex, options)


def finding(result, fid):
    return next(f for f in result["findings"] if f["id"] == fid)


def kr(rate, hours=100, weekly=20, ot=0, night=0, holiday=0, pay=None, **opt):
    ex = {
        "country": "KR",
        "fields": {
            "hourly": {"value": rate, "line": 1, "quote": str(rate), "verified": True},
            "base_hours": {"value": hours, "line": 1, "quote": str(hours), "verified": True},
            "weekly_hours": {"value": weekly, "line": 1, "quote": str(weekly), "verified": True},
            "overtime_hours": {"value": ot, "line": 1, "quote": str(ot), "verified": True},
            "night_hours": {"value": night, "line": 1, "quote": str(night), "verified": True},
            "holiday_hours": {"value": holiday, "line": 1, "quote": str(holiday), "verified": True},
        },
        "pay": pay if pay is not None else [{"label": "기본급", "amount": rate * hours, "verified": True, "line": 1, "quote": ""}],
        "deductions": [],
    }
    return rules.audit(ex, opt)


# --- constants -------------------------------------------------------------
def test_minimum_wage_constants():
    assert rules.KR_MIN_WAGE_2026 == 10320
    assert rules.KR_MONTHLY_MIN_209 == 2156880
    assert rules.US_FEDERAL_MIN_WAGE == 7.25


# --- minimum wage ----------------------------------------------------------
def test_rate_at_floor_is_ok():
    assert finding(kr(10320), "min_wage")["status"] == "ok"


def test_rate_below_floor_counts_gap():
    assert round(finding(kr(10000, hours=80), "min_wage")["shortfall"]) == 25600


def test_rate_below_floor_large_gap():
    assert round(finding(kr(9000), "min_wage")["shortfall"]) == 132000


def test_minimum_wage_gap_not_double_counted():
    """The min-wage line is already inside the component shortfalls."""
    r = kr(10000, hours=80, weekly=14.9, pay=[{"label": "기본급", "amount": 800000, "verified": True, "line": 1, "quote": ""}])
    assert r["total_shortfall"] == 25600


# --- weekly holiday allowance ---------------------------------------------
def test_weekly_15h_gets_holiday_allowance():
    assert finding(kr(10320, weekly=15), "weekly_holiday")["status"] != "not_applicable"


def test_weekly_1499h_no_holiday_allowance():
    assert finding(kr(10320, weekly=14.9), "weekly_holiday")["status"] == "not_applicable"


def test_weekly_holiday_hours_for_40h_week():
    exp = finding(kr(10320, weekly=40), "weekly_holiday")["expected"]
    assert abs(exp - 8 * 4.345 * 10320) <= 1


def test_missing_holiday_allowance_is_shortfall():
    assert finding(audit("kr_underpaid"), "weekly_holiday")["shortfall"] > 0


# --- premiums --------------------------------------------------------------
def test_overtime_150_percent():
    assert round(finding(kr(10320, ot=10), "overtime")["expected"]) == round(10 * 10320 * 1.5)


def test_overtime_not_applied_under_five_employees():
    assert finding(kr(10320, ot=10, five_or_more_employees=False), "overtime")["status"] == "not_applicable"


def test_night_premium_half():
    assert round(finding(kr(10320, night=4), "night")["expected"]) == round(4 * 10320 * 0.5)


def test_holiday_premium_within_eight_hours():
    assert round(finding(kr(10320, holiday=8), "holiday")["expected"]) == round(8 * 10320 * 0.5)


def test_holiday_premium_beyond_eight_hours():
    assert round(finding(kr(10320, holiday=10), "holiday")["expected"]) == round((8 * 0.5 + 2) * 10320)


# --- probation -------------------------------------------------------------
def test_probation_floor_is_ninety_percent():
    assert finding(kr(9288, probation_applied=True), "min_wage")["status"] == "ok"


def test_probation_still_short_below_ninety_percent():
    assert finding(kr(9000, probation_applied=True), "min_wage")["status"] == "shortfall"


def test_simple_labor_gets_no_probation_discount():
    assert finding(kr(9288, probation_applied=True, simple_labor=True), "min_wage")["status"] == "shortfall"


# --- deductions ------------------------------------------------------------
def test_deduction_arithmetic_ok():
    assert finding(audit("kr_clean"), "deductions")["status"] == "ok"


def test_deduction_arithmetic_warns_on_mismatch():
    ex = {**samples.TRUTH["kr_clean"], "net_pay": {"value": 973202, "line": 20, "quote": "실수령액", "verified": True}}
    assert finding(rules.audit(ex), "deductions")["status"] == "warn"


# --- US --------------------------------------------------------------------
def test_us_overtime_expected():
    assert round(finding(audit("us_underpaid"), "overtime")["expected"], 2) == 180.00


def test_us_half_time_shortfall():
    assert round(audit("us_underpaid")["total_shortfall"], 2) == 120.00


def test_us_clean_has_no_shortfall():
    assert audit("us_clean")["total_shortfall"] == 0


def test_us_federal_floor():
    ex = {"country": "US", "fields": {
        "hourly": {"value": 6.0, "verified": True}, "base_hours": {"value": 40, "verified": True},
        "overtime_hours": {"value": 0, "verified": True}}, "pay": []}
    assert rules.audit(ex)["total_shortfall"] > 0


def test_us_has_no_weekly_holiday():
    assert next(f for f in audit("us_clean")["findings"] if f["id"] == "weekly_holiday")["status"] == "not_applicable"


# --- verifier --------------------------------------------------------------
LINES = samples.KR_UNDERPAID


def test_quote_on_line_verifies():
    assert verify.check_value(LINES, {"value": 10000, "line": 11, "quote": "시급: 10,000원"})["status"] == "verified"


def test_spacing_and_commas_are_normalised():
    assert verify.check_value(LINES, {"value": 10000, "line": 11, "quote": "시급10000원"})["status"] == "verified"


def test_line_out_of_range_is_demoted():
    assert verify.check_value(LINES, {"value": 1, "line": 99, "quote": "x"})["status"] == "line_out_of_range"


def test_quote_missing_from_line_is_demoted():
    assert verify.check_value(LINES, {"value": 250000, "line": 20, "quote": "연장근로수당 250,000원"})["status"] == "quote_not_found"


def test_inflated_amount_is_demoted():
    assert verify.check_value(LINES, {"value": 13500, "line": 11, "quote": "시급: 10,000원"})["status"] == "number_mismatch"


def test_empty_quote_is_demoted():
    assert verify.check_value(LINES, {"value": 10000, "line": 11, "quote": ""})["status"] == "no_quote"


def test_missing_value_is_demoted():
    assert verify.check_value(LINES, {"value": None, "line": 11, "quote": "시급: 10,000원"})["status"] == "missing_value"


def test_user_edited_value_is_accepted_but_flagged():
    out = verify.check_value(LINES, {"value": 9999, "line": 11, "quote": "", "edited": True})
    assert out["verified"] is True and out["status"] == "user_edited"


def test_truth_verifies_cleanly():
    assert verify.verify_extraction(LINES, samples.TRUTH["kr_underpaid"])["verification"]["demoted"] == 0


def test_demoted_value_excluded_from_calculation():
    bad = {**samples.TRUTH["kr_underpaid"],
           "fields": {**samples.TRUTH["kr_underpaid"]["fields"],
                      "hourly": {"value": 13500, "line": 11, "quote": "시급: 10,000원"}}}
    clean = verify.strip_demoted(verify.verify_extraction(LINES, bad))
    assert "hourly" not in clean["fields"]


# --- red team --------------------------------------------------------------
def test_fault_injection_count():
    _, injected = verify.inject_faults(samples.TRUTH["kr_underpaid"], LINES)
    assert len(injected) == 4


def test_all_injected_faults_caught():
    tampered, injected = verify.inject_faults(samples.TRUTH["kr_underpaid"], LINES)
    after = verify.verify_extraction(LINES, tampered)
    report = verify.compare_detection(injected, after, after)
    assert report["detected"] == report["injected"] == 4
    assert report["passed_through"] == 0


def test_redteam_leaves_verified_total_unchanged():
    tampered, _ = verify.inject_faults(samples.TRUTH["kr_underpaid"], LINES)
    after = verify.verify_extraction(LINES, tampered)
    assert rules.audit(verify.strip_demoted(after))["total_shortfall"] == 265162
    assert rules.audit(verify.strip_demoted(after))["blocked"] == []


def test_fault_types_are_all_rejection_reasons():
    tampered, _ = verify.inject_faults(samples.TRUTH["kr_underpaid"], LINES)
    after = verify.verify_extraction(LINES, tampered)
    reasons = {d["status"] for d in after["verification"]["demoted_items"]}
    assert reasons == {"line_out_of_range", "quote_not_found", "number_mismatch", "no_quote"}


def test_audit_still_computes_after_fault_injection():
    tampered, _ = verify.inject_faults(samples.TRUTH["kr_underpaid"], LINES)
    after = verify.verify_extraction(LINES, tampered)
    assert rules.audit(verify.strip_demoted(after))["total_shortfall"] > 0


# --- samples & letter ------------------------------------------------------
def test_clean_sample_no_shortfall():
    assert audit("kr_clean")["total_shortfall"] == 0


def test_underpaid_sample_total():
    assert round(audit("kr_underpaid")["total_shortfall"]) == 265162


def test_parttime_sample_no_shortfall():
    assert audit("kr_parttime")["total_shortfall"] == 0


def test_letter_contains_total_and_clauses():
    text = rules.letter(samples.TRUTH["kr_underpaid"], audit("kr_underpaid"))
    assert "265,162" in text["body"] and "근로기준법" in text["body"]


def test_letter_numbers_come_from_result():
    result = audit("kr_underpaid")
    text = rules.letter(samples.TRUTH["kr_underpaid"], result)
    assert text["total"] == result["total_shortfall"]


def test_employer_letter_speaks_to_the_employee():
    result = audit("kr_underpaid")
    worker = rules.letter(samples.TRUTH["kr_underpaid"], result)
    employer = rules.letter(samples.TRUTH["kr_underpaid"], result, role="employer")
    assert employer["role"] == "employer" and worker["role"] == "worker"
    assert employer["body"] != worker["body"]
    assert "수정 안내" in employer["subject"] and "265,162" in employer["body"]
    assert employer["numbers"] == worker["numbers"]


def test_employer_letter_keeps_tone_and_currency():
    result = audit("us_underpaid")
    employer = rules.letter(samples.TRUTH["us_underpaid"], result, tone="firm", role="employer")
    assert "$" in employer["body"] and "$120.00" in employer["body"]


# --- audit chain -----------------------------------------------------------
def test_audit_chain_is_valid():
    log = verify.audit_log([{"actor": "ai", "action": "read", "detail": "x"},
                            {"actor": "verifier", "action": "check", "detail": "y"}])
    assert log["valid"] and log["length"] == 2


def test_tampered_chain_is_invalid():
    log = verify.audit_log([{"actor": "ai", "action": "read", "detail": "x"},
                            {"actor": "verifier", "action": "check", "detail": "y"}])
    broken = [dict(log["entries"][0]), {**log["entries"][1], "detail": "changed"}]
    assert verify.verify_chain(broken) is False


# --- built-in suite --------------------------------------------------------
def test_builtin_suite_all_green():
    run = selftest.run()
    failed = [c for c in run["checks"] if not c["ok"]]
    assert run["ok"], failed


# --- API -------------------------------------------------------------------
def test_api_health():
    from fastapi.testclient import TestClient
    import index
    client = TestClient(index.app)
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_api_audit_flow():
    from fastapi.testclient import TestClient
    import index
    client = TestClient(index.app)
    r = client.post("/api/audit", json={
        "transcript": samples.KR_UNDERPAID,
        "extraction": samples.TRUTH["kr_underpaid"],
        "options": {}, "user_confirmed": True,
    })
    body = r.json()
    assert r.status_code == 200 and body["status"] == "ok"
    assert round(body["result"]["total_shortfall"]) == 265162
    assert "265,162" in body["letter"]["body"]
    assert body["audit"]["valid"] is True


def test_api_audit_rejects_unverified_input():
    from fastapi.testclient import TestClient
    import index
    client = TestClient(index.app)
    ex = {**samples.TRUTH["kr_underpaid"],
          "fields": {**samples.TRUTH["kr_underpaid"]["fields"],
                     "hourly": {"value": 13500, "line": 11, "quote": "시급: 10,000원"}}}
    body = client.post("/api/audit", json={"transcript": samples.KR_UNDERPAID, "extraction": ex}).json()
    assert body["status"] == "insufficient" and "hourly" in body["missing"]


def test_api_letter_role_switch():
    from fastapi.testclient import TestClient
    import index
    client = TestClient(index.app)
    payload = {"transcript": samples.KR_UNDERPAID, "extraction": samples.TRUTH["kr_underpaid"],
               "options": {}, "tone": "polite"}
    worker = client.post("/api/letter", json=payload).json()
    employer = client.post("/api/letter", json={**payload, "role": "employer"}).json()
    assert worker["letter"]["role"] == "worker"
    assert employer["letter"]["role"] == "employer"
    assert employer["letter"]["body"] != worker["letter"]["body"]


def test_api_redteam():
    from fastapi.testclient import TestClient
    import index
    client = TestClient(index.app)
    body = client.post("/api/redteam", json={
        "transcript": samples.KR_UNDERPAID, "extraction": samples.TRUTH["kr_underpaid"],
    }).json()
    assert body["report"]["detected"] == 4 and body["report"]["passed_through"] == 0


def test_api_samples():
    from fastapi.testclient import TestClient
    import index
    client = TestClient(index.app)
    assert len(client.get("/api/samples").json()["samples"]) >= 5


def test_api_selftest():
    from fastapi.testclient import TestClient
    import index
    client = TestClient(index.app)
    body = client.get("/api/selftest").json()
    assert body["ok"] is True and body["total"] >= 40
