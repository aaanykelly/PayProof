"""Built-in checks, runnable from the UI at /api/selftest.

These are the same assertions as `tests/`, exposed so a judge can press one
button and see the rule engine and the verifier defend themselves.
"""

from __future__ import annotations

import json
import os

import fixtures as samples
import rules
import verify

CHECKS: list[dict] = []


def check(group: str, name: str, fn) -> None:
    try:
        ok = bool(fn())
        detail = "" if ok else "assertion returned false"
    except Exception as e:  # noqa: BLE001
        ok, detail = False, f"{type(e).__name__}: {e}"
    CHECKS.append({"group": group, "name": name, "ok": ok, "detail": detail})


def _audit(sample_id: str, **options):
    s = samples.BY_ID[sample_id]
    ex = verify.verify_extraction(s["transcript"], samples.TRUTH[sample_id])
    return rules.audit(ex, options)


def _finding(result, fid):
    return next(f for f in result["findings"] if f["id"] == fid)


def _kr(rate, hours=100, weekly=20, ot=0, night=0, holiday=0, pay=None, **opt):
    ex = {
        "country": "KR",
        "fields": {
            "hourly": {"value": rate, "line": 1, "quote": f"{rate}", "verified": True},
            "base_hours": {"value": hours, "line": 1, "quote": f"{hours}", "verified": True},
            "weekly_hours": {"value": weekly, "line": 1, "quote": f"{weekly}", "verified": True},
            "overtime_hours": {"value": ot, "line": 1, "quote": f"{ot}", "verified": True},
            "night_hours": {"value": night, "line": 1, "quote": f"{night}", "verified": True},
            "holiday_hours": {"value": holiday, "line": 1, "quote": f"{holiday}", "verified": True},
        },
        "pay": pay if pay is not None else [{"label": "기본급", "amount": rate * hours, "verified": True, "line": 1, "quote": ""}],
        "deductions": [],
    }
    return rules.audit(ex, opt)


# ---------------------------------------------------------------- rule engine
check("최저임금", "2026년 최저임금 10,320원이면 미달 0원", lambda: _finding(_kr(10320), "min_wage")["status"] == "ok")
check("최저임금", "10,000원이면 시급 차이 320원 × 80시간 = 25,600원", lambda: round(_finding(_kr(10000, hours=80), "min_wage")["shortfall"]) == 25600)
check("최저임금", "9,000원이면 1,320원 × 100시간 = 132,000원", lambda: round(_finding(_kr(9000), "min_wage")["shortfall"]) == 132000)
check("최저임금", "월 환산 209시간 기준 2,156,880원", lambda: rules.KR_MONTHLY_MIN_209 == 2156880)

check("주휴수당", "주 15시간이면 주휴수당이 발생", lambda: _finding(_kr(10320, weekly=15), "weekly_holiday")["status"] != "not_applicable")
check("주휴수당", "주 14.9시간이면 주휴 규정 미적용", lambda: _finding(_kr(10320, weekly=14.9), "weekly_holiday")["status"] == "not_applicable")
check("주휴수당", "주 40시간 주휴는 8시간 × 4.345주", lambda: abs(round(_finding(_kr(10320, weekly=40), "weekly_holiday")["expected"] or 0) - round(8 * 4.345 * 10320)) <= 1)
check("주휴수당", "주휴수당이 0원이면 그만큼 부족", lambda: _finding(_audit("kr_underpaid"), "weekly_holiday")["shortfall"] > 0)

check("가산수당", "상시 5명 이상 연장은 1.5배", lambda: round(_finding(_kr(10320, ot=10), "overtime")["expected"]) == round(10 * 10320 * 1.5))
check("가산수당", "상시 5명 미만은 가산 없음", lambda: _finding(_kr(10320, ot=10, five_or_more_employees=False), "overtime")["status"] == "not_applicable")
check("가산수당", "야간 가산은 0.5배만", lambda: round(_finding(_kr(10320, night=4), "night")["expected"]) == round(4 * 10320 * 0.5))
check("가산수당", "휴일 8시간 이내는 0.5배", lambda: round(_finding(_kr(10320, holiday=8), "holiday")["expected"]) == round(8 * 10320 * 0.5))
check("가산수당", "휴일 10시간은 8시간 0.5 + 2시간 1.0", lambda: round(_finding(_kr(10320, holiday=10), "holiday")["expected"]) == round((8 * 0.5 + 2) * 10320))

check("수습", "수습이면 최저임금 90%가 하한", lambda: _finding(_kr(9288, probation_applied=True), "min_wage")["status"] == "ok")
check("수습", "수습이라도 9,000원은 미달", lambda: _finding(_kr(9000, probation_applied=True), "min_wage")["status"] == "shortfall")
check("수습", "단순노무는 감액 불가", lambda: _finding(_kr(9288, probation_applied=True, simple_labor=True), "min_wage")["status"] == "shortfall")

check("공제", "지급−공제=실수령이 맞으면 ok", lambda: _finding(_audit("kr_clean"), "deductions")["status"] == "ok")
check("공제", "실수령이 10,000원 어긋나면 경고", lambda: _finding(rules.audit({**samples.TRUTH["kr_clean"], "net_pay": {"value": 973202, "line": 20, "quote": "실수령액", "verified": True}}), "deductions")["status"] == "warn")

check("미국", "주 50시간·시급 12달러면 연장 180달러", lambda: round(next(f for f in _audit("us_underpaid")["findings"] if f["id"] == "overtime")["expected"], 2) == 180.00)
check("미국", "반액만 지급하면 120달러 부족", lambda: round(_audit("us_underpaid")["total_shortfall"], 2) == 120.00)
check("미국", "정상 주급은 부족 0", lambda: _audit("us_clean")["total_shortfall"] == 0)
check("미국", "연방 최저임금 7.25달러 미달을 잡음", lambda: rules.audit({"country": "US", "fields": {"hourly": {"value": 6.0, "verified": True}, "base_hours": {"value": 40, "verified": True}, "overtime_hours": {"value": 0, "verified": True}}, "pay": []})["total_shortfall"] > 0)
check("미국", "주휴수당은 미국에서 해당 없음", lambda: next(f for f in _audit("us_clean")["findings"] if f["id"] == "weekly_holiday")["status"] == "not_applicable")

# ------------------------------------------------------------------ verifier
_lines = samples.KR_UNDERPAID
check("검증", "전사문에 있는 인용은 통과", lambda: verify.check_value(_lines, {"value": 10000, "line": 11, "quote": "시급: 10,000원"})["status"] == "verified")
check("검증", "띄어쓰기·쉼표가 달라도 통과", lambda: verify.check_value(_lines, {"value": 10000, "line": 11, "quote": "시급10000원"})["status"] == "verified")
check("검증", "없는 줄 번호는 강등", lambda: verify.check_value(_lines, {"value": 1, "line": 99, "quote": "x"})["status"] == "line_out_of_range")
check("검증", "줄에 없는 인용은 강등", lambda: verify.check_value(_lines, {"value": 250000, "line": 20, "quote": "연장근로수당 250,000원"})["status"] == "quote_not_found")
check("검증", "금액만 부풀리면 강등", lambda: verify.check_value(_lines, {"value": 13500, "line": 11, "quote": "시급: 10,000원"})["status"] == "number_mismatch")
check("검증", "인용이 비면 강등", lambda: verify.check_value(_lines, {"value": 10000, "line": 11, "quote": ""})["status"] == "no_quote")
check("검증", "13개 값 전부 검증 통과", lambda: verify.verify_extraction(_lines, samples.TRUTH["kr_underpaid"])["verification"]["demoted"] == 0)
check("검증", "강등된 값은 계산 입력에서 제외", lambda: "hourly" not in verify.strip_demoted(verify.verify_extraction(_lines, {**samples.TRUTH["kr_underpaid"], "fields": {**samples.TRUTH["kr_underpaid"]["fields"], "hourly": {"value": 13500, "line": 11, "quote": "시급: 10,000원"}}}))["fields"])

# -------------------------------------------------------------- fault inject
_ex, _inj = verify.inject_faults(samples.TRUTH["kr_underpaid"], _lines)
_after = verify.verify_extraction(_lines, _ex)
_rep = verify.compare_detection(_inj, _after, _after)
check("레드팀", "주입한 오류 4건", lambda: _rep["injected"] == 4)
check("레드팀", "4건 모두 계산 전 차단", lambda: _rep["detected"] == 4 and _rep["passed_through"] == 0)
check("레드팀", "차단 후에도 차액은 그대로 계산", lambda: rules.audit(verify.strip_demoted(_after))["total_shortfall"] > 0)

# ------------------------------------------------------------------ samples
check("샘플", "정상 명세서는 부족 0원", lambda: _audit("kr_clean")["total_shortfall"] == 0)
check("샘플", "누락 명세서는 265,162원", lambda: round(_audit("kr_underpaid")["total_shortfall"]) == 265162)
check("샘플", "주 12시간 명세서는 부족 0원", lambda: _audit("kr_parttime")["total_shortfall"] == 0)
check("샘플", "한국 샘플 3건 모두 검증 통과", lambda: all(verify.verify_extraction(samples.BY_ID[k]["transcript"], samples.TRUTH[k])["verification"]["demoted"] == 0 for k in ("kr_clean", "kr_underpaid", "kr_parttime")))
check("샘플", "미국 샘플 2건 모두 검증 통과", lambda: all(verify.verify_extraction(samples.BY_ID[k]["transcript"], samples.TRUTH[k])["verification"]["demoted"] == 0 for k in ("us_underpaid", "us_clean")))

# ------------------------------------------------------------------- letter
_letter = rules.letter(samples.TRUTH["kr_underpaid"], _audit("kr_underpaid"))
check("정정문", "차액 합계가 문장에 들어감", lambda: "265,162" in _letter["body"])
check("정정문", "숫자는 계산값만 사용", lambda: set(_letter["numbers"]) == {34560, 224202, 5760, 640, 265162})
check("정정문", "근거 조항이 붙음", lambda: "근로기준법" in _letter["body"])

# -------------------------------------------------------------- audit chain
_log = verify.audit_log([{"actor": "ai", "action": "read", "detail": "12 values"},
                         {"actor": "verifier", "action": "check", "detail": "0 demoted"},
                         {"actor": "engine", "action": "audit", "detail": "total 265162"}])
check("감사로그", "3단계 체인이 유효", lambda: _log["valid"] and _log["length"] == 3)
check("감사로그", "중간 단계를 고치면 체인이 깨짐", lambda: verify.verify_chain([{**_log["entries"][0]}, {**_log["entries"][1], "detail": "tampered"}, _log["entries"][2]]) is False)


def run() -> dict:
    groups: dict[str, dict] = {}
    for c in CHECKS:
        g = groups.setdefault(c["group"], {"group": c["group"], "passed": 0, "total": 0})
        g["total"] += 1
        g["passed"] += 1 if c["ok"] else 0
    passed = sum(1 for c in CHECKS if c["ok"])
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evals", "results.json")
    try:
        with open(path, encoding="utf-8") as fh:
            evals = json.load(fh)
    except Exception:  # noqa: BLE001
        evals = {}
    return {
        "passed": passed,
        "total": len(CHECKS),
        "ok": passed == len(CHECKS),
        "groups": list(groups.values()),
        "checks": CHECKS,
        "evals": evals,
        "model": os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
    }
