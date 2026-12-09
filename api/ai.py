"""Model access for reading a payslip.

Primary: Gemini `gemini-3.5-flash-lite`. Fallback: OpenAI `gpt-4.1-mini`.
Both are asked for the same JSON contract. Vision (image upload) works on both,
so a photo demo survives one provider being rate-limited.

The model returns evidence (line + quote) with every value. That evidence is
re-checked by `verify.py` before a single number is calculated.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
OPENAI_KEY = os.environ.get("OPENAI_API_KEY", "")

SCHEMA_HINT = """
Return ONLY this JSON object (no markdown):
{
  "country": "KR" | "US",
  "period": {"year": 2026, "month": 8},
  "employer": {"name": "...", "line": 2},
  "fields": {
    "hourly":          {"value": 10320, "line": 11, "quote": "시급: 10,320원"},
    "base_hours":      {"value": 87,    "line": 6,  "quote": "소정근로시간: 주 20시간 (월 87시간)"},
    "weekly_hours":    {"value": 20,    "line": 6,  "quote": "..."},
    "overtime_hours":  {"value": 0,     "line": 7,  "quote": "연장근로: 0시간"},
    "night_hours":     {"value": 0,     "line": 8,  "quote": "야간근로: 0시간"},
    "holiday_hours":   {"value": 0,     "line": 9,  "quote": "휴일근로: 0시간"}
  },
  "pay":        [{"label": "기본급", "amount": 897840, "line": 12, "quote": "기본급: 897,840원"}],
  "deductions": [{"label": "4대보험", "amount": 82000, "line": 17, "quote": "4대보험: 82,000원"}],
  "net_pay":    {"value": 983202, "line": 20, "quote": "실수령액: 983,202원"},
  "unreadable": [{"line": 30, "reason": "금액이 잘려 판독 불가"}],
  "confidence_note": "야간 시간 표기가 없어 기본 시간에 포함된 것으로 보임"
}
Rules:
- Copy `quote` verbatim from the numbered line; never paraphrase, never invent a line.
- `line` must be the number printed at the start of that transcript line.
- Use null for a value that is not on the payslip. Do not estimate.
- Do not repeat a printed total (공제합계, gross pay, net pay) inside `pay` or `deductions`.
- `base_hours` = hours covered by regular pay this period. `weekly_hours` = contracted hours per week.
- If the payslip is not Korean, set country to "US" and use the same field names
  (base_hours = straight-time hours, overtime_hours = hours over 40).
- Numbers only from the document. Never compute a summary yourself.
"""


class AIError(RuntimeError):
    pass


def _http_json(url: str, body: dict, headers: dict, timeout: int = 90) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        if e.code == 429:
            raise AIError(f"rate_limited: {raw[:160]}") from e
        raise AIError(f"HTTP {e.code}: {raw[:240]}") from e
    except Exception as e:  # noqa: BLE001
        raise AIError(f"call failed: {type(e).__name__}") from e


def _gemini(text: str, image: tuple[str, str] | None, temperature: float, max_tokens: int) -> str:
    if not GEMINI_KEY:
        raise AIError("GEMINI_API_KEY missing")
    parts: list[dict] = [{"text": text}]
    if image:
        parts.append({"inlineData": {"mimeType": image[0], "data": image[1]}})
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": temperature, "responseMimeType": "application/json",
                             "maxOutputTokens": max_tokens},
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_KEY}"
    data = _http_json(url, body, {})
    try:
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError) as e:
        raise AIError("Gemini returned no content") from e


def _openai(text: str, image: tuple[str, str] | None, temperature: float, max_tokens: int) -> str:
    if not OPENAI_KEY:
        raise AIError("OPENAI_API_KEY missing")
    content: list[dict] = [{"type": "text", "text": text}]
    if image:
        content.append({"type": "image_url", "image_url": {"url": f"data:{image[0]};base64,{image[1]}"}})
    body = {
        "model": OPENAI_MODEL,
        "messages": [{"role": "user", "content": content}],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    data = _http_json("https://api.openai.com/v1/chat/completions", body,
                      {"Authorization": f"Bearer {OPENAI_KEY}"})
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise AIError("OpenAI returned no content") from e


def complete(text: str, image: tuple[str, str] | None = None, temperature: float = 0.0,
             max_tokens: int = 2048) -> tuple[str, dict]:
    """Try Gemini, then OpenAI. Returns (text, meta) and never invents one."""
    errors = []
    for name, fn in (("gemini", _gemini), ("openai", _openai)):
        for attempt in range(2):
            try:
                out = fn(text, image, temperature, max_tokens)
                meta = {"provider": name, "model": GEMINI_MODEL if name == "gemini" else OPENAI_MODEL}
                if attempt:
                    meta["retried"] = attempt
                return out, meta
            except AIError as e:
                errors.append(f"{name}: {e}")
                if "rate_limited" in str(e) and attempt == 0:
                    time.sleep(2.5)
                    continue
                break
    raise AIError("; ".join(errors))


def _json_of(text: str) -> dict:
    t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end < 0:
        raise AIError("model did not return JSON")
    return json.loads(t[start:end + 1])


def extract_text(lines: list[str], country: str = "auto", hint: str = "") -> tuple[dict, dict]:
    numbered = "\n".join(f"{i}. {t}" for i, t in enumerate(lines, 1))
    prompt = (
        "You are a payslip reader. The payslip below is already transcribed with line numbers.\n"
        "Structure it into the JSON schema. Do not calculate anything, do not fix anything.\n"
        f"Expected country: {country}.\n{hint}\n"
        f"--BEGIN PAYSLIP--\n{numbered}\n--END PAYSLIP--\n{SCHEMA_HINT}"
    )
    text, meta = complete(prompt, None, 0.0, 2048)
    return _json_of(text), meta


def extract_image(image_b64: str, mime: str = "image/png", country: str = "auto",
                  hint: str = "") -> tuple[list[str], dict, dict]:
    prompt = (
        "You are a payslip reader. Transcribe this payslip image into numbered lines, then structure it.\n"
        "Add a top-level \"transcript\" array of strings, one string per visible line, in reading order.\n"
        "The line numbers in `fields`, `pay`, `deductions` and `net_pay` must match that array (1-based).\n"
        "If a number is blurry or cut off, put it in `unreadable` instead of guessing.\n"
        f"Expected country: {country}.\n{hint}\n"
        "Return JSON only:\n{\"transcript\": [\"line 1 text\", \"line 2 text\"], ...schema below...}\n"
        f"{SCHEMA_HINT}"
    )
    text, meta = complete(prompt, (mime, image_b64), 0.0, 3072)
    data = _json_of(text)
    transcript = data.pop("transcript", None)
    if not isinstance(transcript, list) or not transcript:
        raise AIError("model did not return a transcript")
    cleaned = [re.sub(r"^\s*\d{1,3}[.)]?\s+", "", str(t)) for t in transcript]
    return cleaned, data, meta


def polish_letter(draft: str, allowed_numbers: set[str], facts: str) -> dict:
    """Rewrite the correction request without inventing any number.

    Any digit sequence not in `allowed_numbers` makes the rewrite fail, and the
    deterministic draft is kept instead.
    """
    prompt = (
        "Rewrite this payslip correction request so it reads politely and briefly in Korean.\n"
        "Do not change, add or remove any number. Do not add legal claims beyond the facts given.\n"
        "Keep it under 12 lines. Return JSON {\"text\": \"...\"}.\n"
        f"FACTS:\n{facts}\n\nDRAFT:\n{draft}"
    )
    text, _ = complete(prompt, None, 0.3, 900)
    try:
        text = _json_of(text).get("text", text)
    except Exception:  # noqa: BLE001
        pass
    found = {f.replace(",", "") for f in re.findall(r"\d[\d,]*", text)}
    bad = sorted(n for n in found if n not in allowed_numbers)
    return {"text": text.strip(), "ok": not bad, "bad_numbers": bad}
