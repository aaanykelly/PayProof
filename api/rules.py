"""PayProof rule engine.

Deterministic re-calculation of a payslip against statutory floors.
The AI never produces a number that reaches the user as a calculation:
every figure below is computed here, from values that survived source
verification, and every figure carries the lines and the clause it rests on.

Countries
---------
KR : 2026 minimum wage 10,320 KRW/h (MOEL Notice 2025-47), weekly holiday
     allowance (LSA art. 55, 18(3), Enforcement Decree art. 30), overtime /
     night / holiday premiums (LSA art. 56), probation floor (MWA art. 5(2)).
US : FLSA federal floor 7.25 USD/h and 1.5x over 40 hours in a workweek.
     State and local floors are deliberately not evaluated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# --- statutory constants -------------------------------------------------
KR_MIN_WAGE_2026 = 10_320          # KRW / hour, MOEL Notice 2025-47
KR_MONTHLY_MIN_209 = 2_156_880     # 209 hours, same notice
US_FEDERAL_MIN_WAGE = 7.25         # USD / hour, FLSA sec. 6(a)(1)
WEEKS_PER_MONTH = 4.345            # average weeks in a month

CLAUSE = {
    "kr_min_wage": {
        "ref": "최저임금법 제5조 제1항 · 고용노동부 고시 제2025-47호",
        "ref_en": "Minimum Wage Act art. 5(1); MOEL Notice 2025-47",
        "url": "https://www.minimumwage.go.kr/",
    },
    "kr_probation": {
        "ref": "최저임금법 제5조 제2항",
        "ref_en": "Minimum Wage Act art. 5(2) (probation 90%)",
        "url": "https://www.law.go.kr/",
    },
    "kr_weekly_holiday": {
        "ref": "근로기준법 제55조, 제18조 제3항, 같은 법 시행령 제30조",
        "ref_en": "Labor Standards Act art. 55, 18(3); Decree art. 30",
        "url": "https://www.law.go.kr/",
    },
    "kr_overtime": {
        "ref": "근로기준법 제56조 제1항 (연장·야간 50% 이상)",
        "ref_en": "Labor Standards Act art. 56(1) (OT/night +50%)",
        "url": "https://www.law.go.kr/",
    },
    "kr_holiday": {
        "ref": "근로기준법 제56조 제2항 (휴일 8시간 이내 50%, 초과 100%)",
        "ref_en": "Labor Standards Act art. 56(2) (holiday +50%/+100%)",
        "url": "https://www.law.go.kr/",
    },
    "kr_five": {
        "ref": "근로기준법 제11조 (상시 5명 미만 가산 규정 미적용)",
        "ref_en": "Labor Standards Act art. 11 (fewer than 5 employees)",
        "url": "https://www.law.go.kr/",
    },
    "us_min_wage": {
        "ref": "Fair Labor Standards Act §6(a)(1) — $7.25/h federal",
        "ref_en": "FLSA §6(a)(1) — federal floor $7.25/h",
        "url": "https://www.dol.gov/agencies/whd/minimum-wage",
    },
    "us_overtime": {
        "ref": "Fair Labor Standards Act §7(a)(1) — 1.5× over 40 h/week",
        "ref_en": "FLSA §7(a)(1) — 1.5× hours over 40 in a workweek",
        "url": "https://www.dol.gov/agencies/whd/overtime",
    },
}


@dataclass
class Finding:
    id: str
    title: str
    title_en: str
    status: str                     # ok | shortfall | not_applicable | warn
    expected: float | None = None
    paid: float | None = None
    shortfall: float = 0.0
    formula: str = ""
    evidence_lines: list[int] = field(default_factory=list)
    clause: dict[str, str] | None = None
    note: str = ""
    note_en: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "title_en": self.title_en,
            "status": self.status, "expected": self.expected, "paid": self.paid,
            "shortfall": round(self.shortfall, 2), "formula": self.formula,
            "evidence_lines": self.evidence_lines, "clause": self.clause,
            "note": self.note, "note_en": self.note_en,
        }


def _num(v: Any) -> float:
    try:
        if v is None or v == "":
            return 0.0
        return float(str(v).replace(",", "").replace("₩", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return 0.0


AGGREGATE = ("합계", "총액", "소계", "total", "subtotal", "gross", "계:")


def _sum_items(items: list[dict]) -> float:
    """Sum detail lines, skipping totals the payslip already prints."""
    total = 0.0
    for item in items or []:
        label = str(item.get("label", "")).lower()
        if any(a in label for a in AGGREGATE):
            continue
        total += _num(item.get("amount"))
    return round(total, 2)


def _find_pay(pay: list[dict], *keys: str, exclude: tuple[str, ...] = ()) -> tuple[float, int | None]:
    """Sum pay items whose label matches any key and none of the exclusions."""
    total, line = 0.0, None
    for item in pay or []:
        label = str(item.get("label", "")).lower()
        if any(k in label for k in keys) and not any(x in label for x in exclude):
            total += _num(item.get("amount"))
            line = item.get("line") if item.get("line") is not None else line
    return total, line


def _field(ex: dict, name: str) -> tuple[float, int | None, bool]:
    """Value, line, verified flag for a flat field of the extraction."""
    f = (ex.get("fields") or {}).get(name) or {}
    return _num(f.get("value")), f.get("line"), bool(f.get("verified", True))


def _fmt_money(v: float, country: str) -> str:
    if country == "US":
        return f"${v:,.2f}"
    return f"{round(v):,}원"


def audit(extraction: dict, options: dict | None = None) -> dict:
    """Re-calculate the payslip. Returns findings, totals and a verdict."""
    options = options or {}
    country = (extraction.get("country") or options.get("country") or "KR").upper()
    if country == "US":
        return _audit_us(extraction, options)
    return _audit_kr(extraction, options)


# ------------------------------------------------------------------ KR ----
def _audit_kr(ex: dict, options: dict) -> dict:
    findings: list[Finding] = []
    pay = ex.get("pay") or []
    deductions = ex.get("deductions") or []

    hourly, hourly_line, hourly_ok = _field(ex, "hourly")
    base_h, base_line, _ = _field(ex, "base_hours")
    ot_h, ot_line, _ = _field(ex, "overtime_hours")
    night_h, night_line, _ = _field(ex, "night_hours")
    hol_h, hol_line, _ = _field(ex, "holiday_hours")
    weekly_h, weekly_line, _ = _field(ex, "weekly_hours")

    five_plus = bool(options.get("five_or_more_employees", True))
    probation = bool(options.get("probation_applied", False))
    simple_labor = bool(options.get("simple_labor", False))
    weeks = float(options.get("weeks_per_month") or WEEKS_PER_MONTH)

    # statutory floor, lowered to 90% only where the law allows it
    floor_rate = KR_MIN_WAGE_2026
    probation_note = ""
    if probation:
        if simple_labor:
            probation_note = "단순노무 직종은 수습 감액이 적용되지 않아 100% 기준으로 계산했습니다."
        else:
            floor_rate = round(KR_MIN_WAGE_2026 * 0.9)   # 9,288
            probation_note = "수습 3개월·1년 이상 계약으로 보아 최저임금의 90%를 하한으로 적용했습니다."
    legal_rate = max(hourly, floor_rate)
    rate_gap = legal_rate - hourly

    # 1. minimum wage / hourly floor
    findings.append(Finding(
        id="min_wage",
        title="최저임금 시급",
        title_en="Minimum hourly wage",
        status="ok" if rate_gap <= 0 else "shortfall",
        expected=floor_rate,
        paid=hourly,
        shortfall=0.0 if rate_gap <= 0 else round(rate_gap * (base_h + ot_h + night_h + hol_h), 2),
        formula=(f"법정 하한 {floor_rate:,.0f}원 − 명세서 시급 {hourly:,.0f}원 = "
                 f"{rate_gap:,.0f}원 × 총근로 {base_h + ot_h + night_h + hol_h:g}시간"
                 if rate_gap > 0 else
                 f"명세서 시급 {hourly:,.0f}원 ≥ 법정 하한 {floor_rate:,.0f}원"),
        evidence_lines=[x for x in (hourly_line,) if x],
        clause=CLAUSE["kr_probation"] if probation else CLAUSE["kr_min_wage"],
        note=("이 부족분은 아래 기본급·가산수당 계산에 이미 반영되어 있어 합계에서 따로 더하지 않습니다. "
              + probation_note).strip(),
        note_en="Already reflected in the components below, so it is not added twice to the total.",
    ))

    # 2. base pay
    paid_base, paid_base_line = _find_pay(pay, "기본", "base", exclude=("주휴", "weekly"))
    exp_base = round(base_h * legal_rate)
    findings.append(Finding(
        id="base_pay",
        title="기본급",
        title_en="Base pay",
        status="ok" if paid_base + 0.5 >= exp_base else "shortfall",
        expected=exp_base,
        paid=paid_base,
        shortfall=max(0.0, round(exp_base - paid_base, 2)),
        formula=f"{base_h:g}시간 × {legal_rate:,.0f}원 = {exp_base:,.0f}원",
        evidence_lines=[x for x in (base_line, paid_base_line) if x],
        clause=CLAUSE["kr_min_wage"],
        note="시급과 소정근로시간을 법정 하한 시급으로 다시 곱한 값입니다.",
        note_en="Contracted hours multiplied by the legal hourly floor.",
    ))

    # 3. weekly holiday allowance
    holiday_hours = (min(weekly_h, 40) / 40 * 8) * weeks if weekly_h >= 15 else 0.0
    exp_holiday = round(holiday_hours * legal_rate)
    paid_holiday, paid_holiday_line = _find_pay(pay, "주휴")
    if weekly_h < 15:
        findings.append(Finding(
            id="weekly_holiday",
            title="주휴수당",
            title_en="Weekly holiday allowance",
            status="not_applicable",
            expected=0, paid=paid_holiday,
            formula=f"주 소정근로 {weekly_h:g}시간 < 15시간 → 주휴 규정 미적용",
            evidence_lines=[x for x in (weekly_line, paid_holiday_line) if x],
            clause=CLAUSE["kr_weekly_holiday"],
            note="주 15시간 미만은 주휴수당이 발생하지 않습니다.",
            note_en="Under 15 contracted hours a week, no weekly holiday allowance accrues.",
        ))
    else:
        findings.append(Finding(
            id="weekly_holiday",
            title="주휴수당",
            title_en="Weekly holiday allowance",
            status="ok" if paid_holiday + 0.5 >= exp_holiday else "shortfall",
            expected=exp_holiday,
            paid=paid_holiday,
            shortfall=max(0.0, round(exp_holiday - paid_holiday, 2)),
            formula=(f"주 {weekly_h:g}시간 ÷ 40 × 8 = {min(weekly_h,40)/40*8:.2f}시간/주 × "
                     f"{weeks:g}주 = {holiday_hours:.3f}시간 × {legal_rate:,.0f}원"),
            evidence_lines=[x for x in (weekly_line, paid_holiday_line) if x],
            clause=CLAUSE["kr_weekly_holiday"],
            note="주 15시간 이상·개근을 전제로 한 진단입니다. 결근 여부는 명세서에 없습니다.",
            note_en="Assumes 15+ contracted hours and full attendance; attendance is not on the payslip.",
        ))

    # 4. overtime
    paid_ot, paid_ot_line = _find_pay(pay, "연장", "overtime")
    ot_rate_mult = 1.5 if five_plus else 1.0
    exp_ot = round(ot_h * legal_rate * ot_rate_mult)
    findings.append(Finding(
        id="overtime",
        title="연장근로수당",
        title_en="Overtime",
        status=("not_applicable" if not five_plus else ("ok" if paid_ot + 0.5 >= exp_ot else "shortfall")),
        expected=exp_ot, paid=paid_ot,
        shortfall=0.0 if not five_plus else max(0.0, round(exp_ot - paid_ot, 2)),
        formula=(f"{ot_h:g}시간 × {legal_rate:,.0f}원 × {ot_rate_mult}배"
                 if five_plus else f"상시 5명 미만 → 가산 없음 ({ot_h:g}시간 × {legal_rate:,.0f}원)"),
        evidence_lines=[x for x in (ot_line, paid_ot_line) if x],
        clause=CLAUSE["kr_five"] if not five_plus else CLAUSE["kr_overtime"],
        note="" if five_plus else "상시 5명 미만 사업장은 제56조 가산 규정이 적용되지 않습니다.",
        note_en="" if five_plus else "Employers with fewer than 5 staff owe no §56 premium.",
    ))

    # 5. night premium
    paid_night, paid_night_line = _find_pay(pay, "야간", "night")
    exp_night = round(night_h * legal_rate * 0.5) if five_plus else 0.0
    findings.append(Finding(
        id="night",
        title="야간근로 가산",
        title_en="Night premium",
        status=("not_applicable" if (not five_plus or night_h == 0) else
                ("ok" if paid_night + 0.5 >= exp_night else "shortfall")),
        expected=exp_night, paid=paid_night,
        shortfall=0.0 if not five_plus else max(0.0, round(exp_night - paid_night, 2)),
        formula=(f"{night_h:g}시간 × {legal_rate:,.0f}원 × 0.5 (22시~06시 가산분만)"
                 if five_plus and night_h else "야간근로 없음" if five_plus else "상시 5명 미만 → 가산 없음"),
        evidence_lines=[x for x in (night_line, paid_night_line) if x],
        clause=CLAUSE["kr_five"] if not five_plus else CLAUSE["kr_overtime"],
        note="야간 시간이 기본급에 이미 포함된 것으로 보고 가산분 0.5배만 계산했습니다.",
        note_en="Assumes night hours are inside base pay; only the 0.5× premium is compared.",
    ))

    # 6. holiday premium
    paid_hol, paid_hol_line = _find_pay(pay, "휴일", "holiday")
    if five_plus:
        exp_hol_extra = round((min(hol_h, 8) * 0.5 + max(0.0, hol_h - 8) * 1.0) * legal_rate)
    else:
        exp_hol_extra = 0.0
    findings.append(Finding(
        id="holiday",
        title="휴일근로 가산",
        title_en="Holiday premium",
        status=("not_applicable" if (not five_plus or hol_h == 0) else
                ("ok" if paid_hol + 0.5 >= exp_hol_extra else "shortfall")),
        expected=exp_hol_extra, paid=paid_hol,
        shortfall=0.0 if not five_plus else max(0.0, round(exp_hol_extra - paid_hol, 2)),
        formula=(f"8시간 이내 {min(hol_h,8):g}시간 × 0.5 + 초과 {max(0.0, hol_h-8):g}시간 × 1.0 "
                 f"= {legal_rate:,.0f}원 기준" if five_plus and hol_h else
                 "휴일근로 없음" if five_plus else "상시 5명 미만 → 가산 없음"),
        evidence_lines=[x for x in (hol_line, paid_hol_line) if x],
        clause=CLAUSE["kr_five"] if not five_plus else CLAUSE["kr_holiday"],
        note="8시간 초과분에는 100% 가산이 붙습니다. 휴일근로 본임금은 기본급에 포함된 것으로 봅니다.",
        note_en="Hours beyond 8 on a holiday carry +100%. Base pay is assumed to cover the hours.",
    ))

    # 7. deduction arithmetic
    ded_total = _sum_items(deductions)
    stated_net = _num((ex.get("net_pay") or {}).get("value"))
    paid_total = round(paid_base + paid_ot + paid_night + paid_hol + paid_holiday, 2)
    if stated_net:
        mismatch = round(paid_total - ded_total - stated_net, 2)
        findings.append(Finding(
            id="deductions",
            title="지급−공제=실수령액",
            title_en="Gross − deductions = net",
            status="ok" if abs(mismatch) < 1 else "warn",
            expected=round(paid_total - ded_total, 2), paid=stated_net,
            shortfall=0.0,
            formula=f"{paid_total:,.0f}원 − {ded_total:,.0f}원 = {paid_total-ded_total:,.0f}원 (명세서 {stated_net:,.0f}원)",
            evidence_lines=[x for x in ((ex.get("net_pay") or {}).get("line"), paid_base_line) if x],
            clause=None,
            note="" if abs(mismatch) < 1 else f"명세서 안에서 {abs(mismatch):,.0f}원이 맞지 않습니다. 4대보험 요율 검증은 범위 밖입니다.",
            note_en="" if abs(mismatch) < 1 else f"Internal mismatch of {abs(mismatch):,.0f} KRW; contribution rates are out of scope.",
        ))
    else:
        findings.append(Finding(
            id="deductions",
            title="지급−공제=실수령액",
            title_en="Gross − deductions = net",
            status="warn", expected=None, paid=None, shortfall=0.0,
            formula="실수령액이 명세서에서 확인되지 않아 대조하지 못했습니다.",
            evidence_lines=[], clause=None,
            note="실수령액 줄을 읽지 못했습니다.", note_en="Net pay line was not read.",
        ))

    # ---- a component whose payslip row failed verification is not judged at all
    excluded = [str(x).lower() for x in ex.get("excluded_pay") or []]
    block_keys = {
        "base_pay": ("기본", "base", "regular"),
        "weekly_holiday": ("주휴", "weekly holiday"),
        "overtime": ("연장", "overtime"),
        "night": ("야간", "night"),
        "holiday": ("휴일", "holiday"),
    }
    kept_labels = [str(p.get("label", "")).lower() for p in ex.get("pay") or []]
    blocked = []
    for f in findings:
        keys = block_keys.get(f.id)
        if not keys:
            continue
        was_excluded = any(k in label for label in excluded for k in keys)
        still_present = any(k in label for label in kept_labels for k in keys)
        if keys and was_excluded and not still_present:
            f.status = "unverified"
            f.shortfall = 0.0
            f.paid = None
            f.formula = f.formula + " · 검증 실패로 판단 보류"
            f.note = "근거 검증에 실패해 계산에서 빠진 행입니다. 명세서에서 금액을 직접 확인해 주세요."
            f.note_en = "This row failed source verification; the component is unjudged until you check it."
            blocked.append(f.id)

    # ---- totals
    shortfall_findings = [f for f in findings if f.id not in ("min_wage", "deductions") and f.shortfall > 0]
    total_shortfall = round(sum(f.shortfall for f in shortfall_findings), 2)
    expected_total = round(exp_base + exp_holiday + exp_ot + exp_night + exp_hol_extra, 2)
    paid_total_all = round(paid_base + paid_holiday + paid_ot + paid_night + paid_hol, 2)

    return {
        "country": "KR",
        "currency": "KRW",
        "findings": [f.as_dict() for f in findings],
        "total_shortfall": total_shortfall,
        "paid_total": paid_total_all,
        "expected_total": expected_total,
        "deduction_total": ded_total,
        "blocked": blocked,
        "hourly_verified": hourly_ok,
        "params": {
            "min_wage": KR_MIN_WAGE_2026,
            "floor_rate": floor_rate,
            "weeks_per_month": weeks,
            "five_or_more_employees": five_plus,
            "probation_applied": probation,
        },
        "verdict": _verdict(total_shortfall, len(shortfall_findings), "KR"),
    }


# ------------------------------------------------------------------ US ----
def _audit_us(ex: dict, options: dict) -> dict:
    findings: list[Finding] = []
    pay = ex.get("pay") or []
    weekly = float(options.get("weeks_per_month") or 1)  # single workweek for FLSA

    hourly, hourly_line, _ = _field(ex, "hourly")
    base_h, base_line, _ = _field(ex, "base_hours")
    ot_h, ot_line, _ = _field(ex, "overtime_hours")
    weekly_h, weekly_line, _ = _field(ex, "weekly_hours")

    total_hours = base_h + ot_h
    legal_rate = max(hourly, US_FEDERAL_MIN_WAGE)
    rate_gap = legal_rate - hourly

    findings.append(Finding(
        id="min_wage",
        title="연방 최저임금 시급",
        title_en="Federal minimum wage",
        status="ok" if rate_gap <= 0 else "shortfall",
        expected=US_FEDERAL_MIN_WAGE, paid=hourly,
        shortfall=0.0 if rate_gap <= 0 else round(rate_gap * total_hours, 2),
        formula=(f"${US_FEDERAL_MIN_WAGE:.2f} federal floor − ${hourly:,.2f} paid = "
                 f"${rate_gap:,.2f} × {total_hours:g} h" if rate_gap > 0 else
                 f"${hourly:,.2f}/h ≥ federal floor ${US_FEDERAL_MIN_WAGE:.2f}"),
        evidence_lines=[x for x in (hourly_line,) if x],
        clause=CLAUSE["us_min_wage"],
        note="주·카운티 최저임금이 연방보다 높을 수 있으나 이 앱은 연방 기준만 봅니다.",
        note_en="State and local floors can be higher; only the federal floor is checked.",
    ))

    # regular + overtime split (FLSA: over 40 in a workweek)
    regular_hours = min(base_h, 40) if ot_h == 0 else min(base_h, 40)
    implied_ot = max(0.0, total_hours - 40)
    ot_hours = ot_h if ot_h else implied_ot
    if ot_h and total_hours - 40 > ot_h + 0.01:
        ot_hours = round(total_hours - 40, 2)
    regular_hours = round(total_hours - ot_hours, 2)

    paid_regular, paid_regular_line = _find_pay(pay, "regular", "기본", "base", "straight", exclude=("주휴",))
    paid_ot, paid_ot_line = _find_pay(pay, "overtime", "연장", "ot ")

    exp_regular = round(regular_hours * legal_rate, 2)
    findings.append(Finding(
        id="base_pay",
        title="기본급 (40시간 이내)",
        title_en="Straight-time pay",
        status="ok" if paid_regular + 0.01 >= exp_regular else "shortfall",
        expected=exp_regular, paid=paid_regular,
        shortfall=max(0.0, round(exp_regular - paid_regular, 2)),
        formula=f"{regular_hours:g} h × ${legal_rate:,.2f} = ${exp_regular:,.2f}",
        evidence_lines=[x for x in (base_line, paid_regular_line) if x],
        clause=CLAUSE["us_min_wage"],
        note="주 40시간까지는 통상임금 그대로입니다.",
        note_en="Straight time up to 40 hours in the workweek.",
    ))

    exp_ot = round(ot_hours * legal_rate * 1.5, 2)
    findings.append(Finding(
        id="overtime",
        title="연장수당 (주 40시간 초과)",
        title_en="Overtime (over 40 h/week)",
        status="not_applicable" if ot_hours == 0 else ("ok" if paid_ot + 0.01 >= exp_ot else "shortfall"),
        expected=exp_ot, paid=paid_ot,
        shortfall=max(0.0, round(exp_ot - paid_ot, 2)),
        formula=f"{ot_hours:g} h × ${legal_rate:,.2f} × 1.5 = ${exp_ot:,.2f}",
        evidence_lines=[x for x in (ot_line, paid_ot_line) if x],
        clause=CLAUSE["us_overtime"],
        note=("연장 시간이 명세서에 없어 주 40시간 초과분으로 계산했습니다." if not ot_h and implied_ot else
              "반올림 전 시간으로 계산했습니다."),
        note_en="FLSA counts hours over 40 in the workweek.",
    ))

    findings.append(Finding(
        id="weekly_holiday",
        title="주휴수당",
        title_en="Weekly holiday allowance",
        status="not_applicable", expected=0, paid=0, shortfall=0,
        formula="연방법에는 주휴수당 의무가 없습니다.",
        evidence_lines=[x for x in (weekly_line,) if x], clause=None,
        note="한국 기준에서만 적용되는 항목입니다.", note_en="A Korean-law concept; no federal US equivalent.",
    ))
    findings.append(Finding(
        id="night",
        title="야간 가산",
        title_en="Night premium",
        status="not_applicable", expected=0, paid=0, shortfall=0,
        formula="연방법에는 야간 가산 의무가 없습니다.",
        evidence_lines=[], clause=None,
        note="", note_en="No federal night premium.",
    ))

    excluded = [str(x).lower() for x in ex.get("excluded_pay") or []]
    kept_labels = [str(p.get("label", "")).lower() for p in ex.get("pay") or []]
    blocked = []
    for f in findings:
        keys = {"base_pay": ("regular", "기본", "base"), "overtime": ("overtime", "연장")}.get(f.id)
        if not keys:
            continue
        if any(k in label for label in excluded for k in keys) and not any(k in label for label in kept_labels for k in keys):
            f.status = "unverified"
            f.shortfall = 0.0
            f.paid = None
            f.formula += " · failed verification, unjudged"
            f.note_en = "This row failed source verification; the component is unjudged until you check it."
            blocked.append(f.id)

    ded_total = _sum_items(ex.get("deductions") or [])
    stated_net = _num((ex.get("net_pay") or {}).get("value"))
    paid_total = round(paid_regular + paid_ot, 2)
    findings.append(Finding(
        id="deductions",
        title="지급−공제=실수령액",
        title_en="Gross − deductions = net",
        status="ok" if (not stated_net or abs(paid_total - ded_total - stated_net) < 0.02) else "warn",
        expected=round(paid_total - ded_total, 2), paid=stated_net or None, shortfall=0.0,
        formula=f"${paid_total:,.2f} − ${ded_total:,.2f} = ${paid_total-ded_total:,.2f}",
        evidence_lines=[], clause=None,
        note="" if (not stated_net or abs(paid_total - ded_total - stated_net) < 0.02)
        else f"명세서 안에서 ${abs(paid_total-ded_total-stated_net):,.2f}이 맞지 않습니다.",
        note_en="",
    ))

    total_shortfall = round(sum(f.shortfall for f in findings if f.id not in ("min_wage", "deductions")), 2)
    expected_total = round(exp_regular + exp_ot, 2)
    return {
        "country": "US",
        "currency": "USD",
        "findings": [f.as_dict() for f in findings],
        "total_shortfall": total_shortfall,
        "paid_total": paid_total,
        "expected_total": expected_total,
        "deduction_total": ded_total,
        "unverified": [f for f in findings if False],
        "params": {"min_wage": US_FEDERAL_MIN_WAGE, "floor_rate": legal_rate, "weeks_per_month": weekly},
        "verdict": _verdict(total_shortfall, len([f for f in findings
                                                  if f.shortfall > 0 and f.id not in ("min_wage", "deductions")]), "US"),
    }


def _verdict(total: float, count: int, country: str) -> dict:
    cur = "USD" if country == "US" else "KRW"
    if total > 0:
        return {
            "code": "shortfall",
            "label": f"법정 기준보다 부족한 금액이 {count}개 항목에서 확인되었습니다",
            "label_en": f"Shortfall confirmed in {count} component(s)",
            "total": total, "currency": cur,
        }
    return {
        "code": "no_shortfall",
        "label": "확인 가능한 범위에서 법정 기준 미달 항목이 없습니다",
        "label_en": "No statutory shortfall found in the verified fields",
        "total": 0.0, "currency": cur,
    }


def letter(ex: dict, result: dict, tone: str = "polite", role: str = "worker") -> dict:
    """Deterministic correction note. Every number comes from `result`.

    role="worker" writes a request to the employer; role="employer" writes a
    notice to the employee. The amounts are the same in both, because both are
    read from the same calculation.
    """
    country = result.get("country", "KR")
    lines_short = [f for f in result["findings"]
                   if f.get("shortfall", 0) > 0 and f.get("id") not in ("min_wage", "deductions")]
    if country == "US":
        money = lambda v: f"${v:,.2f}"  # noqa: E731
    else:
        money = lambda v: f"{round(v):,}원"  # noqa: E731

    employer = role == "employer"
    if employer:
        if tone == "firm":
            opener = "안녕하세요. 급여명세서를 검토한 결과 아래 항목의 수정이 필요해 안내드립니다."
        else:
            opener = "안녕하세요. 보내 주신 급여명세서를 확인했습니다. 아래 항목이 법정 기준과 달라 다음 급여에 함께 반영하려고 연락드립니다."
    elif tone == "firm":
        opener = "안녕하세요. 아래 급여명세서 항목에 대해 법정 기준과의 차액 확인을 요청드립니다."
    else:
        opener = "안녕하세요. 바쁘신 중에 죄송합니다. 급여명세서를 확인하다가 몇 가지 여쭤볼 것이 있어 연락드립니다."

    body = [opener, ""]
    if country == "US":
        body.append(f"Pay period: {ex.get('period_label') or 'the attached period'}")
    else:
        per = ex.get("period") or {}
        body.append(f"급여 기간: {per.get('year','')}년 {per.get('month','')}월")
    body.append("")
    for i, f in enumerate(lines_short, 1):
        ev = ", ".join(f"{n}번 줄" for n in sorted(set(f.get("evidence_lines") or [])))
        clause = (f.get("clause") or {}).get("ref", "")
        if employer:
            body.append(f"{i}. {f['title']}: 이번 명세서에는 {money(f['paid'])}으로 적혀 있고, 법정 기준은 "
                        f"{money(f['expected'])}입니다 (부족액 {money(f['shortfall'])}"
                        f"{', 근거 줄 ' + ev if ev else ''}).")
        else:
            body.append(f"{i}. {f['title']}: 법정 기준 계산액은 {money(f['expected'])}, 명세서 기재액은 {money(f['paid'])}입니다"
                        f" (차액 {money(f['shortfall'])}{', 근거 줄 ' + ev if ev else ''}).")
        if clause:
            body.append(f"   근거: {clause}")
    total = result["total_shortfall"]
    if employer:
        body += ["", f"부족액 합계는 {money(total)}입니다. 다음 급여에서 함께 지급하겠습니다. "
                 "계산 근거가 필요하시면 알려 주세요.", "", "감사합니다."]
        subject = f"급여명세서 수정 안내 (부족액 {money(total)})"
    else:
        body += ["", f"차액 합계는 {money(total)}입니다. 확인해 주시고 다음 급여에 반영해 주시면 감사하겠습니다.",
                 "", "감사합니다."]
        subject = f"급여명세서 확인 요청드립니다 (차액 {money(total)})"
    return {"subject": subject, "body": "\n".join(body), "total": total, "role": role,
            "numbers": [round(f["shortfall"]) for f in lines_short] + [round(total)]}
