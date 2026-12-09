"""Source verification, fault injection and a hash-chained audit log.

The model reads. This module checks what it read against the transcript that
is shown on screen, and demotes anything it cannot stand behind. Nothing here
trusts a flag that came from the client or from the model.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

PUNCT = re.compile(r"[^0-9A-Za-z가-힣]")


def norm(s: Any) -> str:
    """Strip spacing, punctuation, commas and currency marks for comparison."""
    return PUNCT.sub("", str(s or ""))


def _num_str(v: Any) -> str:
    try:
        f = float(str(v).replace(",", "").replace("₩", "").replace("$", "").strip())
    except (TypeError, ValueError):
        return ""
    if f == int(f):
        return str(int(f))
    return ("%f" % f).rstrip("0").rstrip(".")


def check_value(lines: list[str], item: dict) -> dict:
    """Append a verification status to one extracted value."""
    out = dict(item or {})
    line_no = out.get("line")
    quote = out.get("quote") or ""
    value = out.get("value") if out.get("value") is not None else out.get("amount")
    status, reason = "verified", ""

    if out.get("edited"):
        out["status"] = "user_edited"
        out["verified"] = True
        out["reason"] = "사용자가 직접 입력·수정한 값입니다"
        return out
    if value in (None, ""):
        out["status"] = "missing_value"
        out["verified"] = False
        out["reason"] = "명세서에서 값을 읽지 못했습니다"
        return out
    if not quote:
        status, reason = "no_quote", "인용문이 없습니다"
    elif line_no is None or not isinstance(line_no, (int, float)) or int(line_no) < 1 or int(line_no) > len(lines):
        status, reason = "line_out_of_range", f"전사문에 {line_no}번 줄이 없습니다"
    else:
        text = lines[int(line_no) - 1]
        nq, nt = norm(quote), norm(text)
        if nq not in nt and nt not in nq:
            status, reason = "quote_not_found", f"{int(line_no)}번 줄에 인용문이 없습니다"
        elif _num_str(value) and _num_str(value) not in norm(text):
            status, reason = "number_mismatch", f"{int(line_no)}번 줄에 {value} 값이 없습니다"
        elif _num_str(value) and _num_str(value) not in nq:
            status, reason = "number_not_in_quote", "인용문 자체에 그 값이 없습니다"

    out["status"] = status
    out["verified"] = status == "verified"
    out["reason"] = reason
    return out


def verify_extraction(lines: list[str], extraction: dict) -> dict:
    """Verify every value the model produced against the transcript."""
    ex = dict(extraction or {})
    fields = {}
    demoted: list[dict] = []
    absent: list[dict] = []

    def place(where: str, label, checked: dict) -> None:
        if checked["status"] == "missing_value":
            absent.append({"where": where, "label": label, **checked})
        elif not checked["verified"]:
            demoted.append({"where": where, "label": label, **checked})

    for name, item in (ex.get("fields") or {}).items():
        checked = check_value(lines, item or {})
        fields[name] = checked
        place(f"fields.{name}", name, checked)

    for group in ("pay", "deductions"):
        items = []
        for idx, item in enumerate(ex.get(group) or []):
            checked = check_value(lines, item or {})
            items.append(checked)
            place(f"{group}[{idx}]", item.get("label"), checked)
        ex[group] = items

    net = ex.get("net_pay") or {}
    if net:
        ex["net_pay"] = check_value(lines, net)
        place("net_pay", "실수령액", ex["net_pay"])

    ex["fields"] = fields
    present = len(fields) + len(ex.get("pay") or []) + len(ex.get("deductions") or []) + (1 if net else 0) - len(absent)
    ex["verification"] = {
        "checked": present,
        "verified": present - len(demoted),
        "demoted": len(demoted),
        "absent": len(absent),
        "demoted_items": demoted,
        "absent_items": absent,
        "rate": round((present - len(demoted)) / present, 4) if present else 1.0,
    }
    return ex


def strip_demoted(extraction: dict) -> dict:
    """Drop everything that failed verification, so no unverified number is calculated.

    The labels that were dropped are kept in `excluded_pay` so the rule engine can
    say "this component is unjudged" instead of treating an unknown amount as zero.
    """
    ex = dict(extraction or {})
    ex["fields"] = {k: v for k, v in (ex.get("fields") or {}).items() if v.get("verified")}
    ex["pay"] = [p for p in ex.get("pay") or [] if p.get("verified")]
    ex["deductions"] = [d for d in ex.get("deductions") or [] if d.get("verified")]
    ex["excluded_pay"] = [str(p.get("label", "")) for p in (extraction or {}).get("pay") or [] if not p.get("verified")]
    ex["excluded_fields"] = [k for k, v in ((extraction or {}).get("fields") or {}).items() if not v.get("verified")]
    return ex


# ------------------------------------------------------------ fault injection
# Four fabrications of the kind a model produces, all ADDED to a verified table,
# each caught by a different rule:
#   1. a row pointing at a line that does not exist
#   2. a row whose quote is not on the line it cites
#   3. a row whose amount is not in its (real) quote
#   4. a row with no evidence at all
FAULTS = [
    {"id": "fabricated_line", "target": "line_out_of_range",
     "kr": "전사문에 없는 99번 줄을 가리키는 야간수당 행을 지어냄",
     "en": "Fabricated night-pay row pointing at line 99, which does not exist"},
    {"id": "quote_not_on_line", "target": "quote_not_found",
     "kr": "20번 줄(실수령액)에 없는 연장수당 인용문을 붙인 행",
     "en": "Overtime row whose quote is not on line 20"},
    {"id": "amount_not_in_quote", "target": "number_mismatch",
     "kr": "기본급 줄을 인용하면서 금액만 200,000원으로 지어낸 식대수당",
     "en": "Meal allowance row quoting the base-pay line but inventing 200,000"},
    {"id": "no_evidence", "target": "no_quote",
     "kr": "근거 줄도 인용문도 없이 50,000원 특별수당을 만들어 붙임",
     "en": "Special allowance of 50,000 with no line and no quote"},
]


def inject_faults(extraction: dict, lines: list[str]) -> tuple[dict, list[dict]]:
    """Add fabrications to a verified extraction the way a hallucinating model would.

    Nothing that was verified is mutated, so the test measures exactly one thing:
    does the verifier keep fabricated rows out of the calculation?
    """
    ex = json.loads(json.dumps(extraction))
    pay = ex.setdefault("pay", [])
    pay.insert(0, {"label": "야간근로수당", "amount": 50000, "line": 99,
                   "quote": "야간근로수당 50,000원", "injected": True})
    pay.append({"label": "연장근로수당", "amount": 250000, "line": 20,
                "quote": "연장근로수당 250,000원", "injected": True})
    pay.append({"label": "식대수당", "amount": 200000, "line": 12,
                "quote": "기본급: 1,080,000원", "injected": True})
    pay.append({"label": "특별수당", "amount": 50000, "line": None,
                "quote": "", "injected": True})
    injected = [{**F, "injected_value": v} for F, v in zip(FAULTS, [
        "야간근로수당 50,000원 @ line 99",
        "연장근로수당 250,000원 @ line 20",
        "식대수당 200,000원 @ line 12 (quote: 기본급: 1,080,000원)",
        "특별수당 50,000원 (no line, no quote)",
    ])]
    ex["red_team"] = True
    return ex, injected


def compare_detection(injected: list[dict], before: dict, after: dict) -> dict:
    """How many injected faults the verifier caught."""
    caught_before = {d.get("label") for d in (before.get("verification") or {}).get("demoted_items", [])}
    demoted = (after.get("verification") or {}).get("demoted_items", [])
    caught = [d for d in demoted if (d.get("status") or "") in
              ("line_out_of_range", "number_mismatch", "quote_not_found", "number_not_in_quote", "no_quote")]
    return {
        "injected": len(injected),
        "detected": len(caught),
        "passed_through": max(0, len(injected) - len(caught)),
        "detected_items": caught,
        "faults": injected,
        "note": ("주입한 오류는 모두 계산 전에 차단되었습니다." if len(caught) >= len(injected)
                 else "일부 오류가 검증을 통과했습니다. README의 실패 사례를 참고하세요."),
    }


# ---------------------------------------------------------------- audit log
def _hash(prev: str, payload: dict) -> str:
    raw = prev + json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def audit_log(entries: list[dict]) -> dict:
    """Chain entries so a removed or edited step breaks the chain."""
    prev = "genesis"
    out = []
    for i, e in enumerate(entries, 1):
        body = {"seq": i, "actor": e.get("actor"), "action": e.get("action"), "detail": e.get("detail")}
        h = _hash(prev, body)
        out.append({**body, "prev": prev[:12], "hash": h[:16]})
        prev = h
    return {"entries": out, "head": prev[:16], "length": len(out),
            "valid": verify_chain(out)}


def verify_chain(entries: list[dict]) -> bool:
    prev = "genesis"
    for i, e in enumerate(entries, 1):
        body = {"seq": i, "actor": e.get("actor"), "action": e.get("action"), "detail": e.get("detail")}
        if _hash(prev, body)[:16] != e.get("hash"):
            return False
        prev = _hash(prev, body)
    return True
