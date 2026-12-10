"""Synthetic payslips used by the one-click demos and the evaluation set.

Every document is fabricated. Names, employers and amounts are invented for
this project; they are not real people's payslips.
"""

from __future__ import annotations

WEEKS = 4.345


def _kr_lines(*, employer: str, staff: int, year: int, month: int, hourly: int,
              weekly: int, base_hours: int, ot: int, night: int, holiday: int,
              base_pay: int, ot_pay: int, night_pay: int, holiday_allowance: int,
              deductions: list[tuple[str, int]], net: int, name: str = "김하늘") -> list[str]:
    lines = [
        f"{year}년 {month}월 급여명세서",
        f"사업장: {employer} (상시근로자 {staff}명)",
        f"성명: {name}",
        f"근무기간: {year}-{month:02d}-01 ~ {year}-{month:02d}-{28 if month == 2 else 30}",
        "[근로시간]",
        f"소정근로시간: 주 {weekly}시간 (월 {base_hours}시간)",
        f"연장근로: {ot}시간",
        f"야간근로: {night}시간",
        f"휴일근로: {holiday}시간",
        "[임금]",
        f"시급: {hourly:,}원",
        f"기본급: {base_pay:,}원",
        f"연장근로수당: {ot_pay:,}원",
        f"야간근로수당: {night_pay:,}원",
        f"주휴수당: {holiday_allowance:,}원",
        "[공제]",
    ]
    for label, amount in deductions:
        lines.append(f"{label}: {amount:,}원")
    total_ded = sum(a for _, a in deductions)
    lines += [f"공제합계: {total_ded:,}원", f"실수령액: {net:,}원"]
    return lines


def _us_lines(*, employer: str, city: str, name: str, rate: str, regular_h: int,
              ot_h: int, regular_pay: str, ot_pay: str, taxes: list[tuple[str, str]],
              net: str, period: str = "2026-11-02 to 2026-11-08") -> list[str]:
    gross_h = regular_h + ot_h
    lines = [
        f"PAYSLIP — {employer}",
        f"Employer: {employer} ({city})",
        f"Employee: {name}",
        f"Pay period: {period} (weekly)",
        "[HOURS]",
        f"Hourly rate: ${rate}",
        f"Regular hours: {regular_h}",
        f"Overtime hours: {ot_h}",
        f"Total hours: {gross_h}",
        "[EARNINGS]",
        f"Regular pay: ${regular_pay}",
        f"Overtime pay: ${ot_pay}",
        f"Gross pay: ${float(regular_pay.replace(',', '')) + float(ot_pay.replace(',', '')):,.2f}",
        "[DEDUCTIONS]",
    ]
    total = 0.0
    for label, amount in taxes:
        lines.append(f"{label}: ${amount}")
        total += float(amount.replace(",", ""))
    lines += [f"Total deductions: ${total:,.2f}", f"Net pay: ${net}"]
    return lines


# ---- KR-1: correct payslip -------------------------------------------------
KR_CLEAN = _kr_lines(
    employer="한강카페", staff=7, year=2026, month=8, hourly=10320, weekly=20,
    base_hours=87, ot=0, night=0, holiday=0,
    base_pay=897840, ot_pay=0, night_pay=0, holiday_allowance=179362,
    deductions=[("4대보험", 82000), ("소득세", 12000)], net=983202,
)

# ---- KR-2: weekly holiday missing, rate under the floor, premiums short ----
KR_UNDERPAID = _kr_lines(
    employer="달빛편의점", staff=6, year=2026, month=8, hourly=10000, weekly=25,
    base_hours=108, ot=12, night=4, holiday=0,
    base_pay=1080000, ot_pay=180000, night_pay=20000, holiday_allowance=0,
    deductions=[("4대보험", 117000), ("소득세", 20000)], net=1143000,
)

# ---- KR-3: under 15 hours, no holiday allowance owed, small workplace ------
KR_PARTTIME = _kr_lines(
    employer="골목서점", staff=3, year=2026, month=9, hourly=12000, weekly=12,
    base_hours=52, ot=0, night=0, holiday=0,
    base_pay=624000, ot_pay=0, night_pay=0, holiday_allowance=0,
    deductions=[("4대보험", 41000)], net=583000,
)

# ---- US-1: half-time only for overtime hours ------------------------------
US_UNDERPAID = _us_lines(
    employer="Bluebird Diner", city="Austin, TX", name="Jordan Miles",
    rate="12.00", regular_h=40, ot_h=10, regular_pay="480.00", ot_pay="60.00",
    taxes=[("Federal income tax", "52.00"), ("Social Security", "20.00")], net="468.00",
)

# ---- US-2: correct weekly pay --------------------------------------------
US_CLEAN = _us_lines(
    employer="Lakeside Market", city="Nashville, TN", name="Alex Rivera",
    rate="15.00", regular_h=40, ot_h=0, regular_pay="600.00", ot_pay="0.00",
    taxes=[("Federal income tax", "46.00"), ("Social Security", "20.00")], net="534.00",
)

SAMPLES = [
    {
        "id": "kr_clean",
        "title": "정상 명세서 (한국)",
        "title_en": "Correct payslip (KR)",
        "country": "KR",
        "blurb": "최저임금·주휴수당·가산이 모두 맞는 20시간 근로 명세서",
        "blurb_en": "20 h/week at the 2026 floor with the weekly holiday allowance paid",
        "short_en": "10,320 KRW/h, holiday pay paid",
        "transcript": KR_CLEAN,
        "expected": "no_shortfall",
    },
    {
        "id": "kr_underpaid",
        "title": "주휴·가산 누락 (한국)",
        "title_en": "Missing holiday & premium pay (KR)",
        "country": "KR",
        "blurb": "시급 10,000원, 주휴수당 0원, 연장·야간 가산 부족",
        "blurb_en": "10,000 KRW/h, zero weekly holiday pay, short overtime and night premiums",
        "short_en": "10,000 KRW/h, no holiday pay",
        "transcript": KR_UNDERPAID,
        "expected": "shortfall",
    },
    {
        "id": "kr_parttime",
        "title": "주 12시간 (한국)",
        "title_en": "Under 15 h/week (KR)",
        "country": "KR",
        "blurb": "주 15시간 미만이라 주휴수당이 발생하지 않는 경우",
        "blurb_en": "Under 15 contracted hours: no weekly holiday allowance is owed",
        "short_en": "12 h/week, no holiday pay due",
        "transcript": KR_PARTTIME,
        "expected": "no_shortfall",
    },
    {
        "id": "us_underpaid",
        "title": "Overtime half-time only (US)",
        "title_en": "Overtime half-time only (US)",
        "country": "US",
        "blurb": "FLSA 기준 주 40시간 초과 10시간에 0.5배만 지급",
        "blurb_en": "10 hours over 40 paid at half-time instead of 1.5×",
        "short_en": "10 overtime hours at half-time",
        "transcript": US_UNDERPAID,
        "expected": "shortfall",
    },
    {
        "id": "us_clean",
        "title": "Correct weekly pay (US)",
        "title_en": "Correct weekly pay (US)",
        "country": "US",
        "blurb": "연방 최저임금 이상, 연장 없음",
        "blurb_en": "Above the federal floor, no overtime",
        "short_en": "$15/h, 40 hours, no overtime",
        "transcript": US_CLEAN,
        "expected": "no_shortfall",
    },
]

BY_ID = {s["id"]: s for s in SAMPLES}


def _f(value, line, quote):
    return {"value": value, "line": line, "quote": quote}


# Hand-labelled extractions of the same documents. The evaluation set scores the
# model against these; `selftest.py` uses them as a deterministic fixture.
TRUTH = {
    "kr_clean": {
        "country": "KR", "period": {"year": 2026, "month": 8},
        "employer": {"name": "한강카페", "line": 2},
        "fields": {
            "hourly": _f(10320, 11, "시급: 10,320원"),
            "base_hours": _f(87, 6, "소정근로시간: 주 20시간 (월 87시간)"),
            "weekly_hours": _f(20, 6, "소정근로시간: 주 20시간 (월 87시간)"),
            "overtime_hours": _f(0, 7, "연장근로: 0시간"),
            "night_hours": _f(0, 8, "야간근로: 0시간"),
            "holiday_hours": _f(0, 9, "휴일근로: 0시간"),
        },
        "pay": [
            {"label": "기본급", "amount": 897840, "line": 12, "quote": "기본급: 897,840원"},
            {"label": "연장근로수당", "amount": 0, "line": 13, "quote": "연장근로수당: 0원"},
            {"label": "야간근로수당", "amount": 0, "line": 14, "quote": "야간근로수당: 0원"},
            {"label": "주휴수당", "amount": 179362, "line": 15, "quote": "주휴수당: 179,362원"},
        ],
        "deductions": [
            {"label": "4대보험", "amount": 82000, "line": 17, "quote": "4대보험: 82,000원"},
            {"label": "소득세", "amount": 12000, "line": 18, "quote": "소득세: 12,000원"},
        ],
        "net_pay": _f(983202, 20, "실수령액: 983,202원"),
    },
    "kr_underpaid": {
        "country": "KR", "period": {"year": 2026, "month": 8},
        "employer": {"name": "달빛편의점", "line": 2},
        "fields": {
            "hourly": _f(10000, 11, "시급: 10,000원"),
            "base_hours": _f(108, 6, "소정근로시간: 주 25시간 (월 108시간)"),
            "weekly_hours": _f(25, 6, "소정근로시간: 주 25시간 (월 108시간)"),
            "overtime_hours": _f(12, 7, "연장근로: 12시간"),
            "night_hours": _f(4, 8, "야간근로: 4시간"),
            "holiday_hours": _f(0, 9, "휴일근로: 0시간"),
        },
        "pay": [
            {"label": "기본급", "amount": 1080000, "line": 12, "quote": "기본급: 1,080,000원"},
            {"label": "연장근로수당", "amount": 180000, "line": 13, "quote": "연장근로수당: 180,000원"},
            {"label": "야간근로수당", "amount": 20000, "line": 14, "quote": "야간근로수당: 20,000원"},
            {"label": "주휴수당", "amount": 0, "line": 15, "quote": "주휴수당: 0원"},
        ],
        "deductions": [
            {"label": "4대보험", "amount": 117000, "line": 17, "quote": "4대보험: 117,000원"},
            {"label": "소득세", "amount": 20000, "line": 18, "quote": "소득세: 20,000원"},
        ],
        "net_pay": _f(1143000, 20, "실수령액: 1,143,000원"),
    },
    "kr_parttime": {
        "country": "KR", "period": {"year": 2026, "month": 9},
        "employer": {"name": "골목서점", "line": 2},
        "fields": {
            "hourly": _f(12000, 11, "시급: 12,000원"),
            "base_hours": _f(52, 6, "소정근로시간: 주 12시간 (월 52시간)"),
            "weekly_hours": _f(12, 6, "소정근로시간: 주 12시간 (월 52시간)"),
            "overtime_hours": _f(0, 7, "연장근로: 0시간"),
            "night_hours": _f(0, 8, "야간근로: 0시간"),
            "holiday_hours": _f(0, 9, "휴일근로: 0시간"),
        },
        "pay": [
            {"label": "기본급", "amount": 624000, "line": 12, "quote": "기본급: 624,000원"},
            {"label": "연장근로수당", "amount": 0, "line": 13, "quote": "연장근로수당: 0원"},
            {"label": "야간근로수당", "amount": 0, "line": 14, "quote": "야간근로수당: 0원"},
            {"label": "주휴수당", "amount": 0, "line": 15, "quote": "주휴수당: 0원"},
        ],
        "deductions": [
            {"label": "4대보험", "amount": 41000, "line": 17, "quote": "4대보험: 41,000원"},
        ],
        "net_pay": _f(583000, 19, "실수령액: 583,000원"),
    },
    "us_underpaid": {
        "country": "US", "period": {"label": "2026-11-02 to 2026-11-08"},
        "employer": {"name": "Bluebird Diner", "line": 2},
        "fields": {
            "hourly": _f(12.00, 6, "Hourly rate: $12.00"),
            "base_hours": _f(40, 7, "Regular hours: 40"),
            "overtime_hours": _f(10, 8, "Overtime hours: 10"),
        },
        "pay": [
            {"label": "Regular pay", "amount": 480.00, "line": 11, "quote": "Regular pay: $480.00"},
            {"label": "Overtime pay", "amount": 60.00, "line": 12, "quote": "Overtime pay: $60.00"},
        ],
        "deductions": [
            {"label": "Federal income tax", "amount": 52.00, "line": 15, "quote": "Federal income tax: $52.00"},
            {"label": "Social Security", "amount": 20.00, "line": 16, "quote": "Social Security: $20.00"},
        ],
        "net_pay": _f(468.00, 18, "Net pay: $468.00"),
    },
    "us_clean": {
        "country": "US", "period": {"label": "2026-11-02 to 2026-11-08"},
        "employer": {"name": "Lakeside Market", "line": 2},
        "fields": {
            "hourly": _f(15.00, 6, "Hourly rate: $15.00"),
            "base_hours": _f(40, 7, "Regular hours: 40"),
            "overtime_hours": _f(0, 8, "Overtime hours: 0"),
        },
        "pay": [
            {"label": "Regular pay", "amount": 600.00, "line": 11, "quote": "Regular pay: $600.00"},
            {"label": "Overtime pay", "amount": 0.00, "line": 12, "quote": "Overtime pay: $0.00"},
        ],
        "deductions": [
            {"label": "Federal income tax", "amount": 46.00, "line": 15, "quote": "Federal income tax: $46.00"},
            {"label": "Social Security", "amount": 20.00, "line": 16, "quote": "Social Security: $20.00"},
        ],
        "net_pay": _f(534.00, 18, "Net pay: $534.00"),
    },
}
