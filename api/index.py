"""PayProof API — FastAPI app served as a single Vercel Python function."""

from __future__ import annotations

import os
import re
import sys
import time
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import ai  # noqa: E402
import rules  # noqa: E402
import fixtures as samples  # noqa: E402
import checks  # noqa: E402
import verify  # noqa: E402

app = FastAPI(title="PayProof", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

MAX_IMAGE_BYTES = 4_000_000


class ExtractIn(BaseModel):
    mode: str = "text"
    text: str | None = None
    image_base64: str | None = None
    mime: str = "image/png"
    country: str = "auto"
    sample_id: str | None = None


class AuditIn(BaseModel):
    transcript: list[str]
    extraction: dict
    options: dict = {}
    user_confirmed: bool = False


class RedTeamIn(BaseModel):
    transcript: list[str]
    extraction: dict
    options: dict = {}


class LetterIn(AuditIn):
    tone: str = "polite"
    polish: bool = False
    role: str = "worker"   # worker: note to the employer, employer: notice to the employee


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "payproof", "version": "1.0.0",
            "model": f"{ai.GEMINI_MODEL} (fallback {ai.OPENAI_MODEL})",
            "ai_configured": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY")),
            "repo": "https://github.com/aaanykelly/PayProof",
            "min_wage_kr": rules.KR_MIN_WAGE_2026, "min_wage_us": rules.US_FEDERAL_MIN_WAGE}


@app.get("/api/samples")
def list_samples() -> dict:
    return {"samples": [{k: s[k] for k in ("id", "title", "title_en", "country", "blurb", "blurb_en", "short_en", "expected")}
                        for s in samples.SAMPLES]}


@app.get("/api/sample")
def get_sample_q(id: str = "") -> dict:
    return get_sample(id)


@app.get("/api/sample/{sample_id}")
def get_sample(sample_id: str) -> dict:
    s = samples.BY_ID.get(sample_id)
    if not s:
        raise HTTPException(404, "unknown sample")
    return {"id": s["id"], "transcript": s["transcript"], "country": s["country"],
            "title": s["title"], "title_en": s["title_en"]}


@app.post("/api/extract")
def extract(body: ExtractIn) -> Any:
    t0 = time.time()
    country = (body.country or "auto").upper()
    hint = ""
    lines: list[str] = []
    try:
        if body.mode == "image":
            if not body.image_base64:
                raise HTTPException(400, "image_base64 required")
            if len(body.image_base64) * 3 / 4 > MAX_IMAGE_BYTES:
                raise HTTPException(413, "image too large (max ~4MB)")
            b64 = body.image_base64.split(",", 1)[-1]
            lines, raw, meta = ai.extract_image(b64, body.mime or "image/png", country, hint)
            source = "image"
        else:
            text = body.text or ""
            if body.sample_id and not text:
                s = samples.BY_ID.get(body.sample_id)
                if not s:
                    raise HTTPException(404, "unknown sample")
                text = "\n".join(s["transcript"])
                country = s["country"]
            if not text.strip():
                raise HTTPException(400, "text required")
            lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
            while lines and not lines[-1].strip():
                lines.pop()
            if len(lines) > 200:
                raise HTTPException(413, "document too long (max 200 lines)")
            raw, meta = ai.extract_text(lines, country or "auto", hint)
            source = "text"
    except ai.AIError as e:
        raise HTTPException(502, f"AI 읽기 실패: {e}") from e

    if not raw.get("country"):
        raw["country"] = country if country in ("KR", "US") else "KR"
    verified = verify.verify_extraction(lines, raw)
    log = verify.audit_log([
        {"actor": "ai", "action": f"read_{source}",
         "detail": f"{len(lines)} lines, {len(verified.get('fields') or {})} fields structured by {meta['provider']}/{meta['model']}"},
        {"actor": "verifier", "action": "quote_check",
         "detail": f"{verified['verification']['verified']}/{verified['verification']['checked']} values matched the transcript"},
    ])
    return {"transcript": lines, "extraction": verified, "source": source,
            "audit": log, "meta": {**meta, "elapsed_ms": int((time.time() - t0) * 1000)}}


def _run_audit(body: AuditIn) -> dict:
    verified = verify.verify_extraction(body.transcript, body.extraction)
    clean = verify.strip_demoted(verified)
    fields = clean.get("fields") or {}
    missing = [k for k in ("hourly", "base_hours") if not fields.get(k) or fields[k].get("value") in (None, "")]
    if missing:
        return {"status": "insufficient", "missing": missing, "extraction": verified,
                "message": "시급과 근로시간이 확인되지 않아 계산하지 않았습니다. 빈 칸을 직접 채워 주세요.",
                "message_en": "Hourly rate and hours are not verified — nothing is calculated until you fill them."}
    result = rules.audit(clean, body.options or {})
    letter = rules.letter(clean, result, "polite")
    entries = [
        {"actor": "verifier", "action": "requote_check",
         "detail": f"{verified['verification']['verified']}/{verified['verification']['checked']} verified, "
                   f"{verified['verification']['demoted']} demoted before calculation"},
    ]
    if body.user_confirmed:
        entries.append({"actor": "user", "action": "confirm_table", "detail": "user confirmed the extracted table"})
    entries += [
        {"actor": "engine", "action": "recalculate",
         "detail": f"{len(result['findings'])} checks, total shortfall {result['total_shortfall']} {result['currency']}"},
        {"actor": "engine", "action": "draft_letter", "detail": f"subject: {letter['subject']}"},
    ]
    return {"status": "ok", "extraction": verified, "result": result, "letter": letter,
            "audit": verify.audit_log(entries)}


@app.post("/api/audit")
def audit(body: AuditIn) -> dict:
    return _run_audit(body)


@app.post("/api/letter")
def letter(body: LetterIn) -> dict:
    out = _run_audit(AuditIn(transcript=body.transcript, extraction=body.extraction,
                             options=body.options, user_confirmed=body.user_confirmed))
    if out.get("status") != "ok":
        return out
    letter_obj = rules.letter(verify.strip_demoted(out["extraction"]), out["result"], body.tone, body.role)
    out["letter"] = letter_obj
    if body.polish:
        allowed = {str(n) for n in letter_obj["numbers"]} | {str(round(f["expected"] or 0)) for f in out["result"]["findings"]}
        allowed |= {str(round(f["paid"] or 0)) for f in out["result"]["findings"]}
        # Line references and the period printed in the trusted draft are not new facts,
        # so a rewrite may keep them. A new amount still fails the check.
        allowed |= {str(n) for f in out["result"]["findings"] for n in (f.get("evidence_lines") or [])}
        allowed |= {n.replace(",", "") for n in re.findall(r"\d[\d,]*", letter_obj["body"])}
        try:
            polished = ai.polish_letter(letter_obj["body"], allowed,
                                        f"total shortfall {out['result']['total_shortfall']} {out['result']['currency']}")
            out["polish"] = polished
            if polished["ok"]:
                out["letter"]["body"] = polished["text"]
                out["letter"]["polished"] = True
        except ai.AIError as e:
            out["polish"] = {"ok": False, "bad_numbers": [], "error": str(e)}
    return out


@app.post("/api/redteam")
def redteam(body: RedTeamIn) -> dict:
    verified = verify.verify_extraction(body.transcript, body.extraction)
    tampered, injected = verify.inject_faults(verified, body.transcript)
    after = verify.verify_extraction(body.transcript, tampered)
    report = verify.compare_detection(injected, verified, after)
    result = rules.audit(verify.strip_demoted(after), body.options or {})
    log = verify.audit_log([
        {"actor": "redteam", "action": "inject",
         "detail": f"{len(injected)} fabricated values injected into the model output"},
        {"actor": "verifier", "action": "catch",
         "detail": f"{report['detected']}/{report['injected']} caught, {report['passed_through']} passed through"},
        {"actor": "engine", "action": "recalculate",
         "detail": f"total shortfall {result['total_shortfall']} {result['currency']} after dropping injected values"},
    ])
    return {"tampered": after, "report": report, "result": result, "audit": log,
            "dropped": [d for d in after["verification"]["demoted_items"]]}


@app.get("/api/selftest")
def selftest_run() -> JSONResponse:
    data = checks.run()
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@app.get("/api/eval")
def eval_results() -> dict:
    import json
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "evals", "results.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return {"available": False}
