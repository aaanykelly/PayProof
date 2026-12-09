# PayProof — the payslip auditor that recalculates what you are owed

**Paste a payslip. The AI reads it. Code re-checks it against the law and tells you the shortfall — with the exact lines and the exact clauses.**

- Live demo: https://payproof-rose.vercel.app
- Source: https://github.com/aaanykelly/PayProof
- Built for **H1 AI OpenBuild** (Devpost) — solo, student submission
- Demo video: https://payproof-rose.vercel.app/payproof-demo.mp4 (86 s, English narration + Korean/English subtitles; full-quality file at `docs/payproof-demo.mp4`)

A Korean part-timer gets a payslip as a KakaoTalk photo. They know the 2026 minimum wage is
10,320 KRW an hour, but they cannot tell whether their own weekly holiday allowance was paid,
whether 12 overtime hours were multiplied by 1.5, or whether the night shift premium is missing.
Wage calculators assume you already know your hours and your pay items — the people who cannot
read the payslip are exactly the people who cannot use the calculator.

PayProof closes that gap: it reads the document, **verifies every value it read against the line it
came from**, and then a deterministic rule engine re-calculates the pay and names the shortfall.

> Diagnostic, not a legal ruling. The app says so on every result screen.

---

## Why this is not a prompt wrapper

Most "AI reads a document" tools stop at a summary with citations. PayProof's design puts the
model's output through a server-side verifier, then forbids the model from producing any number
that reaches the result:

| Stage | Who does it | What is guaranteed |
| --- | --- | --- |
| Transcribe (photo) / structure (text) | Gemini `gemini-3.5-flash-lite` (fallback `gpt-4.1-mini`) | every value carries `line`, `quote`, `value` |
| **Verify** | Python | the quote must exist on that numbered line **and** contain that number, or the value is demoted and never calculated |
| **Confirm** | the user | an editable table; the human is the last defence for label mistakes |
| **Re-calculate** | Python rule engine | minimum wage, weekly holiday allowance, overtime/night/holiday premiums, probation floor, deduction arithmetic |
| Report | Python | per-component shortfall + formula + line + statute, hash-chained audit log |
| Letter | template first, AI optional | an AI rewrite is rejected if it introduces a digit that is not in the computed result |

The model literally cannot change a number in the output: `/api/audit` recomputes from the verified
table and ignores any amount the client sends that fails verification.

### Red-team mode (one click)

Judges can press **"Inject 4 faults"** to add fabrications to a verified table the way a
hallucinating model would — four rows, four different rejection reasons:

1. a pay row pointing at line 99, which does not exist → `line_out_of_range`
2. a row whose quote is not on the line it cites → `quote_not_found`
3. a row that quotes the real base-pay line but invents 200,000 → `number_mismatch`
4. a row with no line and no quote at all → `no_quote`

Every fault is an **addition**, never a mutation of a verified value, so the test measures one
thing: does the verifier keep fabricated rows out of the calculation? On the synthetic underpaid
payslip it catches **4 / 4**, the verified table is unchanged, and the shortfall is still
**265,162 KRW**. Each catch is written to the audit log with its reason.

A component whose *only* row fails verification is not treated as zero — the engine marks it
"unjudged" and asks you to check the line, because a missing amount must never become a shortfall.

### Hash-chained audit log

Every run returns `{actor, action, detail, hash}` entries where `hash = SHA-256(previous hash + entry)`.
Editing a step in the middle breaks `valid: false` (there is a unit test for exactly that). The model
call, the verification, the user's confirmation, the recalculation and the letter draft are all logged.

---

## What it checks

### Korea (2026)

| Check | Rule | Source |
| --- | --- | --- |
| Minimum wage | 10,320 KRW/h, 2,156,880 KRW/month (209 h) | Minimum Wage Act art. 5(1); MOEL Notice 2025-47 |
| Weekly holiday allowance | ≥15 contracted hours a week → 1 paid day: `(weekly/40×8) × weeks` | Labor Standards Act art. 55, 18(3); Decree art. 30 |
| Overtime / night | +50% each (night = 22:00–06:00) | Labor Standards Act art. 56(1) |
| Holiday work | +50% up to 8 h, +100% beyond | Labor Standards Act art. 56(2) |
| Fewer than 5 employees | no statutory premium | Labor Standards Act art. 11 |
| Probation | first 3 months of a 1-year+ contract: floor is 90% (9,288 KRW) | Minimum Wage Act art. 5(2) |
| Simple-labor jobs | no probation discount | same article |
| Deductions | gross − deductions must equal stated net (rates not audited) | the payslip itself |

Two anti-double-counting rules are explicit in the engine: the minimum-wage line is shown as a
*rate gap* and its money is already inside the component shortfalls; night hours are assumed to sit
inside base pay so only the 0.5× premium is compared.

### United States (FLSA, federal only)

| Check | Rule | Source |
| --- | --- | --- |
| Minimum wage | $7.25/h federal floor | FLSA §6(a)(1) |
| Overtime | 1.5× for hours over 40 in a workweek | FLSA §7(a)(1) |
| Weekly holiday / night premium | no federal requirement (reported as n/a) | — |

State and local floors are **not** evaluated, and the UI says so. US mode exists so a non-Korean
judge can try the same product logic in one click.

---

## Measured results (reproducible)

`evals/run_evals.py` runs 12 synthetic payslips (8 Korean, 4 US, including boundaries: 14.9 h vs 15 h,
<5 employees, probation 90%, 10 holiday hours, half-time overtime) through the **live model**.

| Metric | Result |
| --- | --- |
| Extraction accuracy (7 value fields × 12 documents) | **84 / 84** |
| Evidence match rate (quotes found on the referenced line) | **100%** (129 checks) |
| Shortfall verdict agreement (end-to-end total vs ground truth) | **12 / 12** |
| Built-in rule/verifier checks (button in the UI) | **44 / 44** |
| Pytest suite (`tests/`) | **53 passed** |
| Red-team detection | **4 / 4** |

Ground truth is the value printed in the generated document, not a second model's opinion.
The documents are synthetic; no real employee data is used anywhere.

### Failure cases we actually hit

1. **Label mapping (the dangerous one).** One evaluation run attached the weekly-holiday amount to a
   different pay label while every quote still matched its line. The verifier passed it — the total
   moved by exactly 179,362 KRW (the allowance). Quote verification cannot catch a wrong *label*;
   that is why the confirmation table exists and why the README says so.
2. **The model returns a printed total as a detail row.** Early runs listed `공제합계` (deduction
   total) as a deduction, which double-counted 94,000 KRW. Fixed by excluding aggregate labels and by
   telling the model not to repeat totals; the eval case `kr_clean` now catches the regression.
3. **Blurry or skewed photos.** A misread digit is caught only by the user's eyes at step 2, because
   quotes are checked against the transcript, not the pixels.
4. **Night hours ambiguity.** Whether night hours are inside base pay cannot be read from the
   document; the engine states its assumption instead of guessing silently.

---

## Screens

| | |
| --- | --- |
| ![Hero](docs/screenshots/01-hero.png) | ![Verification](docs/screenshots/02-verify.png) |
| ![Result](docs/screenshots/03-result.png) | ![Red team](docs/screenshots/04-redteam.png) |

---

## Architecture

```
public/            vanilla HTML/CSS/JS single page (no build step)
api/index.py       FastAPI app (ASGI, Vercel Python runtime)
api/ai.py          Gemini primary, OpenAI fallback, JSON contract, image+text
api/verify.py      quote/number verification, fault injection, hash-chained audit log
api/rules.py       KR + US rule engine, formulas, clauses, letter templates
api/fixtures.py    synthetic payslips + hand-labelled truth
api/checks.py      44 in-app assertions (exposed at /api/selftest)
evals/             12-document evaluation set + runner + results.json
tests/             53 pytest tests (rules, verifier, API)
tools/             sample-image renderer (Pillow)
```

Flow: `POST /api/extract` → verified values · `POST /api/audit` → recalculated shortfall + letter ·
`POST /api/redteam` → fault injection & detection · `GET /api/selftest` → live test results.

Run locally:

```bash
cd work/payproof
pip install -r requirements.txt
export GEMINI_API_KEY=... OPENAI_API_KEY=...      # either one is enough
uvicorn api.index:app --reload --port 8000        # http://localhost:8000
python -m pytest tests -q
python evals/run_evals.py                         # 12 live documents
```

Deploy: a single Vercel project (`vercel.json`, Python functions in `api/`, static files in `public/`).

---

## Built with

Next.js was not used: this is FastAPI + a dependency-free front end, which the brief allowed
("FastAPI/React/Flask or another clean Vercel-deployable structure"). Choices were made for
auditability — one small Python surface, no client-side calculation, no database.

- **Models**: Google Gemini `gemini-3.5-flash-lite` (primary), OpenAI `gpt-4.1-mini` (fallback, same JSON contract, vision included)
- **Stack**: Python 3.12, FastAPI, Pydantic, vanilla JS/CSS, Vercel (icn1)
- **Data**: 17 synthetic payslips generated in-repo (5 demo samples + 12 evaluation documents). No dataset, no real payslips.
- **Open source**: FastAPI, Pydantic, Uvicorn (local), Pillow (sample image). No other components.
- **AI assistance in development**: the product calls Gemini at runtime; the code, tests and this README were written with Claude Code as a pair, and reviewed by me. All legal constants were checked against law.go.kr and minimumwage.go.kr.

## Prior work (stated up front)

[K-Notice](https://devpost.com/software/k-notice) (OpenAI Build Week, 2026-07) turns Korean notices
into checklists with verbatim source quotes and drops unsupported claims. PayProof keeps that
evidence discipline but does what a notice tool does not: **it re-computes wages with statutory
rules and names the shortfall amount**. Wage calculators do the opposite trade — numbers without
reading the document. PayProof does both, and shows which line each number came from.

## What was built during this hackathon

Everything in this repository was created for H1 AI OpenBuild (2026-12-09/10). No pre-existing
product code was reused. The PayProof name, rule engine, verifier, UI and evaluation harness
are new. The author's prior contest work (unrelated documents) is not part of this submission.

## Limitations

- Quote verification proves the transcription, not the photograph.
- A wrong *label* with a valid quote survives verification (see failure case 1).
- Weekly holiday allowance assumes 15+ contracted hours and full attendance.
- Deduction rates (4대보험), severance, comprehensive-wage agreements and severance are out of scope.
- US mode is federal FLSA only.
- The letter is a template with optional AI polish; it is not legal advice.
- Free-tier API quotas: the model falls back to OpenAI when Gemini returns 429.

## Team

**Nayeon An** — solo. DGIST undergraduate. Idea, rule research, implementation, tests, design, video.

## License

MIT — see `LICENSE`.
