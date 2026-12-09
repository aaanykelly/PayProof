"""Build the 12-document evaluation set.

Each document is generated with known values, so the hand-labelled truth is
exactly what was printed. `run_evals.py` then measures how much of it the
model recovers and whether the end-to-end verdict still matches.
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "api"))

import rules  # noqa: E402
import fixtures as samples  # noqa: E402
import verify  # noqa: E402


def kr_doc(*, employer, staff, month, hourly, weekly, base_hours, ot, night, holiday,
           base_pay, ot_pay, night_pay, weekly_allow, taxes, net, name="이서준"):
    lines = samples._kr_lines(
        employer=employer, staff=staff, year=2026, month=month, hourly=hourly, weekly=weekly,
        base_hours=base_hours, ot=ot, night=night, holiday=holiday, base_pay=base_pay,
        ot_pay=ot_pay, night_pay=night_pay, holiday_allowance=weekly_allow,
        deductions=taxes, net=net, name=name)
    fields = {
        "hourly": {"value": hourly, "line": 11, "quote": f"시급: {hourly:,}원"},
        "base_hours": {"value": base_hours, "line": 6, "quote": lines[5]},
        "weekly_hours": {"value": weekly, "line": 6, "quote": lines[5]},
        "overtime_hours": {"value": ot, "line": 7, "quote": lines[6]},
        "night_hours": {"value": night, "line": 8, "quote": lines[7]},
        "holiday_hours": {"value": holiday, "line": 9, "quote": lines[8]},
    }
    pay = [
        {"label": "기본급", "amount": base_pay, "line": 12, "quote": lines[11]},
        {"label": "연장근로수당", "amount": ot_pay, "line": 13, "quote": lines[12]},
        {"label": "야간근로수당", "amount": night_pay, "line": 14, "quote": lines[13]},
        {"label": "주휴수당", "amount": weekly_allow, "line": 15, "quote": lines[14]},
    ]
    ded = [{"label": lab, "amount": amt, "line": 17 + i, "quote": lines[16 + i]}
           for i, (lab, amt) in enumerate(taxes)]
    net_line = 17 + len(taxes) + 1
    return {
        "country": "KR",
        "transcript": lines,
        "truth": {
            "country": "KR", "period": {"year": 2026, "month": month},
            "employer": {"name": employer, "line": 2},
            "fields": fields, "pay": pay, "deductions": ded,
            "net_pay": {"value": net, "line": net_line, "quote": f"실수령액: {net:,}원"},
        },
    }


def us_doc(*, employer, city, name, rate, regular_h, ot_h, regular_pay, ot_pay, taxes, net):
    lines = samples._us_lines(employer=employer, city=city, name=name, rate=rate,
                              regular_h=regular_h, ot_h=ot_h, regular_pay=regular_pay,
                              ot_pay=ot_pay, taxes=taxes, net=net)
    fields = {
        "hourly": {"value": float(rate), "line": 6, "quote": lines[5]},
        "base_hours": {"value": regular_h, "line": 7, "quote": lines[6]},
        "overtime_hours": {"value": ot_h, "line": 8, "quote": lines[7]},
    }
    pay = [
        {"label": "Regular pay", "amount": float(regular_pay.replace(",", "")), "line": 11, "quote": lines[10]},
        {"label": "Overtime pay", "amount": float(ot_pay.replace(",", "")), "line": 12, "quote": lines[11]},
    ]
    ded = [{"label": lab, "amount": float(amt.replace(",", "")), "line": 15 + i, "quote": lines[14 + i]}
           for i, (lab, amt) in enumerate(taxes)]
    return {
        "country": "US",
        "transcript": lines,
        "truth": {
            "country": "US", "period": {"label": "2026-11-02 to 2026-11-08"},
            "employer": {"name": employer, "line": 2},
            "fields": fields, "pay": pay, "deductions": ded,
            "net_pay": {"value": float(net.replace(",", "")), "line": 16 + len(taxes), "quote": f"Net pay: ${net}"},
        },
    }


CASES = []


def add(cid, label, doc, note, options=None):
    truth = doc["truth"]
    options = options or {}
    verified = verify.verify_extraction(doc["transcript"], truth)
    result = rules.audit(verify.strip_demoted(verified), options)
    CASES.append({
        "id": cid, "label": label, "note": note, "country": doc["country"],
        "transcript": doc["transcript"], "truth": truth,
        "expected_total": result["total_shortfall"], "currency": result["currency"],
        "options": options,
        "truth_demoted": verified["verification"]["demoted"],
    })


add("kr_clean", "20 h/week at the 2026 floor, holiday allowance paid",
    kr_doc(employer="한강카페", staff=7, month=8, hourly=10320, weekly=20, base_hours=87,
           ot=0, night=0, holiday=0, base_pay=897840, ot_pay=0, night_pay=0, weekly_allow=179362,
           taxes=[("4대보험", 82000), ("소득세", 12000)], net=983202), "no shortfall expected")

add("kr_underpaid", "10,000 KRW/h, zero weekly holiday pay, short premiums",
    kr_doc(employer="달빛편의점", staff=6, month=8, hourly=10000, weekly=25, base_hours=108,
           ot=12, night=4, holiday=0, base_pay=1080000, ot_pay=180000, night_pay=20000,
           weekly_allow=0, taxes=[("4대보험", 117000), ("소득세", 20000)], net=1143000),
    "under the floor, holiday allowance missing")

add("kr_parttime", "12 contracted hours: no holiday allowance accrues",
    kr_doc(employer="골목서점", staff=3, month=9, hourly=12000, weekly=12, base_hours=52,
           ot=0, night=0, holiday=0, base_pay=624000, ot_pay=0, night_pay=0, weekly_allow=0,
           taxes=[("4대보험", 41000)], net=583000), "boundary below 15 h")

add("kr_premiums_ok", "Night and overtime premiums paid correctly",
    kr_doc(employer="별밤식당", staff=9, month=7, hourly=11000, weekly=30, base_hours=130,
           ot=8, night=6, holiday=0, base_pay=1430000, ot_pay=132000, night_pay=33000,
           weekly_allow=286770, taxes=[("4대보험", 150000)], net=1749770), "premiums at 1.5x / 0.5x")

add("kr_ot_missing", "Overtime worked, no overtime premium paid",
    kr_doc(employer="한울물류", staff=12, month=10, hourly=10500, weekly=20, base_hours=87,
           ot=10, night=0, holiday=0, base_pay=913500, ot_pay=0, night_pay=0,
           weekly_allow=182490, taxes=[("4대보험", 95000)], net=1000990),
    "10 overtime hours with no premium")

add("kr_small_business", "Fewer than 5 staff: no statutory premium",
    kr_doc(employer="동네빵집", staff=3, month=6, hourly=10400, weekly=20, base_hours=87,
           ot=10, night=0, holiday=0, base_pay=904800, ot_pay=104000, night_pay=0,
           weekly_allow=180752, taxes=[("4대보험", 90000)], net=1099552),
    "art. 11 exclusion", {"five_or_more_employees": False})

add("kr_probation", "Probation at 90% of the floor",
    kr_doc(employer="새봄스튜디오", staff=6, month=11, hourly=9288, weekly=20, base_hours=87,
           ot=0, night=0, holiday=0, base_pay=808056, ot_pay=0, night_pay=0,
           weekly_allow=161425, taxes=[("4대보험", 80000)], net=889481),
    "probation floor applies to the hourly check", {"probation_applied": True})

add("kr_holiday_8plus", "10 holiday hours: 8 at 50%, 2 at 100%",
    kr_doc(employer="주말마트", staff=8, month=5, hourly=10320, weekly=20, base_hours=87,
           ot=0, night=0, holiday=10, base_pay=897840, ot_pay=0, night_pay=0,
           weekly_allow=179362, taxes=[("4대보험", 100000)], net=977202),
    "holiday premium tiers")

add("us_underpaid", "10 hours over 40 paid at half-time",
    us_doc(employer="Bluebird Diner", city="Austin, TX", name="Jordan Miles", rate="12.00",
           regular_h=40, ot_h=10, regular_pay="480.00", ot_pay="60.00",
           taxes=[("Federal income tax", "52.00"), ("Social Security", "20.00")], net="468.00"),
    "FLSA 1.5x shortfall")

add("us_clean", "Straight 40-hour week above the federal floor",
    us_doc(employer="Lakeside Market", city="Nashville, TN", name="Alex Rivera", rate="15.00",
           regular_h=40, ot_h=0, regular_pay="600.00", ot_pay="0.00",
           taxes=[("Federal income tax", "46.00"), ("Social Security", "20.00")], net="534.00"),
    "no shortfall expected")

add("us_ot_ok", "45 hours, overtime paid at 1.5x",
    us_doc(employer="Cedar Coffee", city="Boise, ID", name="Sam Carter", rate="18.00",
           regular_h=40, ot_h=5, regular_pay="720.00", ot_pay="135.00",
           taxes=[("Federal income tax", "70.00"), ("Social Security", "32.00")], net="753.00"),
    "correct overtime")

add("us_ot_missing", "50 hours at 8.00 with no overtime premium",
    us_doc(employer="Riverside Storage", city="Tulsa, OK", name="Dana Lee", rate="8.00",
           regular_h=40, ot_h=10, regular_pay="320.00", ot_pay="0.00",
           taxes=[("Federal income tax", "18.00")], net="302.00"),
    "full overtime shortfall")


def main() -> None:
    out = os.path.join(HERE, "cases.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"cases": CASES}, fh, ensure_ascii=False, indent=1)
    print(f"wrote {len(CASES)} cases to {out}")
    for c in CASES:
        print(f"  {c['id']:16} {c['country']} expected {c['expected_total']:>10} {c['currency']}  truth_demoted={c['truth_demoted']}")


if __name__ == "__main__":
    main()
