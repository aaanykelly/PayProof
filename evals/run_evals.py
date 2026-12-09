"""Run the 12-document evaluation set through the live model.

    GEMINI_API_KEY=... python3 evals/run_evals.py

Measures three numbers that appear in the README and in the app:
  1. extraction accuracy  – value fields recovered correctly (7 per document)
  2. evidence match rate  – returned quotes that the server found in the transcript
  3. shortfall agreement  – documents where the end-to-end total equals the truth total
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "api"))

import ai  # noqa: E402
import rules  # noqa: E402
import verify  # noqa: E402

FIELDS = ["hourly", "base_hours", "weekly_hours", "overtime_hours", "night_hours", "holiday_hours"]


def equal(a, b) -> bool:
    if a in (None, "") and b in (None, ""):
        return True
    try:
        return abs(float(a) - float(b)) < 0.011
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def main() -> int:
    cases = json.load(open(os.path.join(HERE, "cases.json"), encoding="utf-8"))["cases"]
    out_cases, failures = [], []
    field_total = field_hit = evidence_total = evidence_ok = 0
    verdict_ok = 0

    for c in cases:
        truth = c["truth"]
        t0 = time.time()
        try:
            raw, meta = ai.extract_text(c["transcript"], c["country"])
        except ai.AIError as e:
            failures.append({"id": c["id"], "stage": "ai", "error": str(e)})
            out_cases.append({"id": c["id"], "error": str(e)})
            continue
        elapsed = int((time.time() - t0) * 1000)
        time.sleep(2.0)  # free-tier quota is per minute
        verified = verify.verify_extraction(c["transcript"], raw)
        clean = verify.strip_demoted(verified)
        result = rules.audit(clean, c.get("options") or {})

        hits, misses = 0, []
        for f in FIELDS:
            tv = (truth.get("fields") or {}).get(f, {}).get("value")
            av = (verified.get("fields") or {}).get(f) or {}
            got = av.get("value") if av.get("verified") else None
            field_total += 1
            if equal(got, tv):
                field_hit += 1
                hits += 1
            else:
                misses.append({"field": f, "truth": tv, "model": got, "status": av.get("status")})
        tv_net = (truth.get("net_pay") or {}).get("value")
        av_net = (verified.get("net_pay") or {}).get("value") if (verified.get("net_pay") or {}).get("verified") else None
        field_total += 1
        if equal(av_net, tv_net):
            field_hit += 1
            hits += 1
        else:
            misses.append({"field": "net_pay", "truth": tv_net, "model": av_net})

        v = verified["verification"]
        evidence_total += v["checked"]
        evidence_ok += v["verified"]
        agree = abs(result["total_shortfall"] - c["expected_total"]) < 0.02
        verdict_ok += 1 if agree else 0
        if not agree or misses:
            failures.append({
                "id": c["id"], "agreement": agree,
                "model_total": result["total_shortfall"], "truth_total": c["expected_total"],
                "demoted": v["demoted"], "missed_fields": misses,
            })

        out_cases.append({
            "id": c["id"], "label": c["label"], "country": c["country"],
            "fields_correct": hits, "fields_total": len(FIELDS) + 1,
            "demoted": v["demoted"], "absent": v["absent"], "checked": v["checked"],
            "demoted_items": [{k: d.get(k) for k in ("where", "label", "value", "amount", "line", "quote", "status", "reason")}
                              for d in v["demoted_items"]],
            "model_total": result["total_shortfall"], "truth_total": c["expected_total"],
            "agreement": agree, "ms": elapsed, "model": meta, "missed_fields": misses,
            "findings": [{"id": f["id"], "status": f["status"], "expected": f["expected"],
                          "paid": f["paid"], "shortfall": f["shortfall"]} for f in result["findings"]],
        })
        print(f"{c['id']:16} fields {hits}/{len(FIELDS)+1}  demoted {v['demoted']}  "
              f"total {result['total_shortfall']:>10} vs {c['expected_total']:>10}  "
              f"{'OK' if agree else 'MISMATCH'}  {elapsed}ms")

    summary = {
        "documents": len(cases),
        "extraction_accuracy": round(field_hit / field_total, 4) if field_total else 0,
        "fields_correct": field_hit,
        "fields_total": field_total,
        "evidence_match_rate": round(evidence_ok / evidence_total, 4) if evidence_total else 1.0,
        "evidence_checked": evidence_total,
        "shortfall_agreement": round(verdict_ok / len(cases), 4) if cases else 0,
        "shortfall_documents": verdict_ok,
    }
    payload = {
        "run_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "model": f"{ai.GEMINI_MODEL} (fallback {ai.OPENAI_MODEL})",
        "summary": summary,
        "cases": out_cases,
        "failures": failures,
        "note": "Synthetic documents generated by evals/build_cases.py. Ground truth is the printed value, not a second model's opinion.",
    }
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
