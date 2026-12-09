/* PayProof front-end: no framework, no build step, one page. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const state = {
  country: "KR",
  transcript: [],
  extraction: null,
  result: null,
  letter: null,
  audit: null,
  tone: "polite",
  imageData: null,
  imageMime: "image/png",
  busy: false,
};

const FIELD_LABELS = {
  hourly: ["시급", "Hourly rate"],
  base_hours: ["소정근로시간(월/주)", "Hours paid"],
  weekly_hours: ["주 소정근로", "Weekly hours"],
  overtime_hours: ["연장근로", "Overtime hours"],
  night_hours: ["야간근로", "Night hours"],
  holiday_hours: ["휴일근로", "Holiday hours"],
};

const STATUS_TEXT = {
  verified: ["검증됨", "ok"],
  user_edited: ["직접 수정", "warn"],
  number_mismatch: ["근거 불일치", "bad"],
  quote_not_found: ["근거 불일치", "bad"],
  number_not_in_quote: ["근거 불일치", "bad"],
  line_out_of_range: ["없는 줄", "bad"],
  no_quote: ["근거 없음", "bad"],
  missing_value: ["읽지 못함", "gray"],
};

const money = (v, cur) => {
  if (v === null || v === undefined) return "—";
  return cur === "USD"
    ? "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : Math.round(v).toLocaleString("ko-KR") + "원";
};

async function api(path, body) {
  const res = await fetch(path, body ? {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  } : undefined);
  const data = await res.json().catch(() => ({ detail: res.statusText }));
  if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
  return data;
}

function setStatus(msg, kind = "") {
  const el = $("#status");
  if (!msg) { el.hidden = true; return; }
  el.hidden = false;
  el.className = "status " + kind;
  el.innerHTML = kind === "busy" ? `<span class="spin"></span>${msg}` : msg;
}

/* ---------------------------------------------------------------- samples */
async function loadSamples() {
  const wrap = $("#sample-list");
  try {
    const { samples } = await api("/api/samples");
    wrap.innerHTML = "";
    samples.forEach((s) => {
      const btn = document.createElement("button");
      btn.className = "sample";
      btn.innerHTML = `
        <span class="flag">${s.country === "US" ? "UNITED STATES · FLSA" : "KOREA · 2026"}</span>
        <strong>${s.title_en}</strong>
        <span class="desc">${s.blurb_en}</span><br>
        <span class="tag ${s.expected === "shortfall" ? "short" : "ok"}">${s.expected === "shortfall" ? "shortfall expected" : "no shortfall"}</span>`;
      btn.onclick = () => runSample(s.id);
      wrap.appendChild(btn);
    });
  } catch (e) {
    wrap.innerHTML = `<div class="status error">${e.message}</div>`;
  }
}

async function runSample(id) {
  if (state.busy) return;
  const meta = await api(`/api/sample?id=${id}`);
  state.country = meta.country;
  setCountry(meta.country);
  await extract({ mode: "text", text: meta.transcript.join("\n"), country: meta.country });
}

async function extract(body) {
  if (state.busy) return;
  state.busy = true;
  setStatus(`Reading the payslip with the model… (${body.mode === "image" ? "vision" : "text"})`, "busy");
  try {
    const data = await api("/api/extract", { ...body, country: state.country });
    state.transcript = data.transcript;
    state.extraction = data.extraction;
    renderRead(data);
    setStatus(`Read ${data.transcript.length} lines · ${data.meta.provider}/${data.meta.model} · ${data.meta.elapsed_ms} ms. Check the table, then confirm.`, "");
    $("#read-card").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    setStatus(`AI 읽기 실패: ${e.message}`, "error");
  } finally {
    state.busy = false;
  }
}

/* ------------------------------------------------------------- rendering */
function renderRead(data) {
  $("#read-card").hidden = false;
  const v = data.extraction.verification;
  const badge = $("#verify-badge");
  badge.className = "badge " + (v.demoted ? "bad" : "ok");
  badge.textContent = `${v.verified}/${v.checked} verified` + (v.demoted ? ` · ${v.demoted} demoted` : "") +
    (v.absent ? ` · ${v.absent} absent` : "");

  const badLines = new Set((v.demoted_items || []).map((d) => d.line).filter(Boolean));
  const goodLines = new Set();
  const collect = (obj) => { if (obj && obj.line && obj.verified) goodLines.add(obj.line); };
  Object.values(data.extraction.fields || {}).forEach(collect);
  (data.extraction.pay || []).forEach(collect);
  (data.extraction.deductions || []).forEach(collect);

  const ol = $("#transcript");
  ol.innerHTML = "";
  state.transcript.forEach((line, i) => {
    const n = i + 1;
    const li = document.createElement("li");
    li.id = "L" + n;
    if (badLines.has(n)) li.className = "bad";
    else if (goodLines.has(n)) li.className = "hit";
    li.innerHTML = `<span class="n">${n}</span><span></span>`;
    li.lastChild.textContent = line;
    ol.appendChild(li);
  });
  $("#transcript-meta").textContent = `${state.transcript.length} lines · ${data.source === "image" ? "from photo" : "from text"}`;
  renderTables(data.extraction);
  $("#result-card").hidden = true;
  $("#redteam-out").innerHTML = "";
  $("#redteam-btn").disabled = false;
}

function renderTables(ex) {
  const tb = $("#field-table tbody");
  tb.innerHTML = "";
  const head = document.createElement("tr");
  head.innerHTML = `<th>Field</th><th>Value</th><th>Line</th><th>Evidence</th><th></th>`;
  tb.appendChild(head);
  Object.entries(ex.fields || {}).forEach(([key, item]) => {
    const [ko, en] = FIELD_LABELS[key] || [key, key];
    const tr = document.createElement("tr");
    const st = STATUS_TEXT[item.status] || [item.status, "gray"];
    if (!item.verified) tr.className = "demoted";
    tr.innerHTML = `
      <td>${en}<div class="ko">${ko}</div></td>
      <td><input type="number" step="any" data-kind="field" data-key="${key}" value="${item.value ?? ""}" /></td>
      <td>${item.line ?? "—"}</td>
      <td class="quote">${escapeHtml(item.quote || "—")}</td>
      <td><span class="badge ${st[1]}">${st[0]}</span></td>`;
    tb.appendChild(tr);
  });

  const pb = $("#pay-table tbody");
  pb.innerHTML = `<tr><th>Item</th><th>Amount</th><th>Line</th><th>Evidence</th><th></th></tr>`;
  [["pay", "지급"], ["deductions", "공제"]].forEach(([group, label]) => {
    (ex[group] || []).forEach((item, idx) => {
      const tr = document.createElement("tr");
      const st = STATUS_TEXT[item.status] || [item.status, "gray"];
      if (!item.verified) tr.className = "demoted";
      tr.innerHTML = `
        <td><span class="ko">${label}</span> ${escapeHtml(item.label || "")}</td>
        <td><input type="number" step="any" data-kind="${group}" data-idx="${idx}" value="${item.amount ?? ""}" /></td>
        <td>${item.line ?? "—"}</td>
        <td class="quote">${escapeHtml(item.quote || "—")}</td>
        <td><span class="badge ${st[1]}">${st[0]}</span></td>`;
      pb.appendChild(tr);
    });
  });
  if (ex.net_pay) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td class="ko">실수령액 (net)</td><td colspan="2">${money(ex.net_pay.value, ex.country === "US" ? "USD" : "KRW")}</td>
      <td class="quote">${escapeHtml(ex.net_pay.quote || "")}</td>
      <td><span class="badge ${ex.net_pay.verified ? "ok" : "bad"}">${ex.net_pay.verified ? "검증됨" : "제외"}</span></td>`;
    pb.appendChild(tr);
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function collectExtraction() {
  const ex = JSON.parse(JSON.stringify(state.extraction));
  $$("#field-table input").forEach((inp) => {
    const key = inp.dataset.key;
    const item = ex.fields[key] || (ex.fields[key] = {});
    const v = inp.value === "" ? null : Number(inp.value);
    if (v !== null && v !== item.value) { item.value = v; item.edited = true; }
    else if (v !== null) item.value = v;
  });
  $$("#pay-table input").forEach((inp) => {
    const group = inp.dataset.kind;
    const idx = Number(inp.dataset.idx);
    const item = ex[group] && ex[group][idx];
    if (!item) return;
    const v = inp.value === "" ? null : Number(inp.value);
    if (v !== null && v !== item.amount) { item.amount = v; item.edited = true; }
  });
  return ex;
}

function options() {
  if (state.country === "US") return {};
  return {
    five_or_more_employees: $("#opt-five").checked,
    probation_applied: $("#opt-probation").checked,
    simple_labor: $("#opt-simple").checked,
  };
}

/* ---------------------------------------------------------------- audit */
async function confirmTable() {
  if (state.busy) return;
  const extraction = collectExtraction();
  state.busy = true;
  setStatus("Re-checking every quote, then recalculating with the rule engine…", "busy");
  try {
    const data = await api("/api/audit", {
      transcript: state.transcript, extraction, options: options(), user_confirmed: true,
    });
    if (data.status === "insufficient") {
      setStatus(`${data.message} (${data.missing.join(", ")})`, "error");
      state.extraction = data.extraction;
      renderTables(data.extraction);
      return;
    }
    state.extraction = data.extraction;
    state.result = data.result;
    state.letter = data.letter;
    state.audit = data.audit;
    renderRead({ transcript: state.transcript, extraction: data.extraction, source: "text", verification: data.extraction.verification });
    renderResult();
    setStatus("Calculated. Every amount below comes from the rule engine, not from the model.", "");
    $("#result-card").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (e) {
    setStatus(e.message, "error");
  } finally {
    state.busy = false;
  }
}

function renderResult() {
  const r = state.result;
  const cur = r.currency;
  $("#result-card").hidden = false;
  const short = r.total_shortfall > 0;
  $("#verdict").innerHTML = `
    <div class="amount ${short ? "" : "zero"}">${money(r.total_shortfall, cur)}</div>
    <div class="label">${short ? r.verdict.label_en : r.verdict.label_en}</div>`;
  $("#result-sub").textContent =
    `${r.findings.length} checks · paid ${money(r.paid_total, cur)} · statutory ${money(r.expected_total, cur)} · ${r.country === "US" ? "FLSA federal" : "Korea 2026"}`;

  const wrap = $("#findings");
  wrap.innerHTML = "";
  r.findings.forEach((f) => {
    const cls = f.shortfall > 0 ? "short" : f.status === "not_applicable" ? "na" : "ok";
    const div = document.createElement("div");
    div.className = "finding " + cls;
    const clause = f.clause ? `<a href="${f.clause.url}" target="_blank" rel="noopener">${escapeHtml(f.clause.ref_en)}</a>` : "";
    const info = f.id === "min_wage" && f.shortfall > 0;
    const badge = info ? `<span class="badge warn">rate gap</span>` :
      `<span class="badge ${f.shortfall > 0 ? "warn" : f.status === "not_applicable" ? "gray" : "ok"}">
         ${f.shortfall > 0 ? money(f.shortfall, cur) + " short" : f.status === "not_applicable" ? "n/a" : f.status === "warn" ? "check" : "ok"}
       </span>`;
    div.innerHTML = `
      <div class="finding-head">
        <strong>${escapeHtml(f.title_en)} <span class="ko">${escapeHtml(f.title)}</span></strong>
        ${badge}
      </div>
      <div class="nums">
        <span>expected <b>${money(f.expected, cur)}</b></span>
        <span>paid <b>${money(f.paid, cur)}</b></span>
        ${f.shortfall > 0 ? `<span>${info ? "rate gap (already counted below)" : "shortfall"} <b>${money(f.shortfall, cur)}</b></span>` : ""}
      </div>
      <div class="formula">${escapeHtml(f.formula)}</div>
      <div class="meta">
        ${(f.evidence_lines || []).map((n) => `<span class="chip" data-line="${n}">line ${n}</span>`).join("")}
        ${clause}
      </div>
      ${f.note ? `<div class="note">${escapeHtml(f.note)}</div>` : ""}`;
    div.querySelectorAll(".chip").forEach((c) => {
      c.onclick = () => {
        const el = $("#L" + c.dataset.line);
        if (el) { el.scrollIntoView({ block: "center" }); el.style.outline = "1px solid #34d399"; setTimeout(() => (el.style.outline = ""), 1600); }
      };
    });
    wrap.appendChild(div);
  });
  $("#letter-body").textContent = state.letter.body;
  renderLog(state.audit);
}

function renderLog(log) {
  const tb = $("#log-body");
  tb.innerHTML = "";
  (log.entries || []).forEach((e) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${e.seq}</td><td>${e.actor}</td><td>${e.action}</td><td>${escapeHtml(e.detail)}</td><td>${e.hash}</td>`;
    tb.appendChild(tr);
  });
}

/* ---------------------------------------------------------------- letter */
async function toggleTone() {
  state.tone = state.tone === "polite" ? "firm" : "polite";
  $("#tone-btn").textContent = `Tone: ${state.tone}`;
  const data = await api("/api/letter", {
    transcript: state.transcript, extraction: state.extraction, options: options(), tone: state.tone,
  });
  if (data.status === "ok") { state.letter = data.letter; $("#letter-body").textContent = data.letter.body; }
}

async function polishLetter() {
  if (state.busy) return;
  state.busy = true;
  $("#letter-polish").textContent = "AI가 문장을 다듬는 중… 숫자가 하나라도 바뀌면 초안을 유지합니다.";
  try {
    const data = await api("/api/letter", {
      transcript: state.transcript, extraction: state.extraction, options: options(), tone: state.tone, polish: true,
    });
    if (data.polish) {
      $("#letter-polish").textContent = data.polish.ok
        ? "AI 다듬기 적용 — 숫자 검사를 통과했습니다."
        : `AI 문장이 허용되지 않은 숫자(${(data.polish.bad_numbers || []).join(", ") || "?"})를 만들어 초안을 유지했습니다.`;
      if (data.polish.ok) $("#letter-body").textContent = data.letter.body;
    }
  } catch (e) {
    $("#letter-polish").textContent = e.message;
  } finally { state.busy = false; }
}

/* --------------------------------------------------------------- redteam */
async function runRedTeam() {
  if (!state.extraction) return;
  if (state.busy) return;
  state.busy = true;
  $("#redteam-btn").disabled = true;
  $("#redteam-out").innerHTML = `<div class="status busy"><span class="spin"></span>세 가지 거짓 값을 주입하고 검증기를 다시 돌리는 중…</div>`;
  try {
    const data = await api("/api/redteam", {
      transcript: state.transcript, extraction: state.extraction, options: options(),
    });
    const rep = data.report;
    const out = $("#redteam-out");
    out.innerHTML = `
      <div class="rt-grid">
        <div>
          <h3>Injected by the red team <span class="ko">주입한 오류</span></h3>
          ${rep.faults.map((f) => `<div class="rt-item">${escapeHtml(f.en)}<br><code>${escapeHtml(f.injected_value)}</code></div>`).join("")}
        </div>
        <div>
          <h3>Caught before calculation <span class="ko">계산 전 차단</span></h3>
          <div class="rt-score">${rep.detected}/${rep.injected} caught</div>
          <p class="muted small">${escapeHtml(rep.note)}</p>
          ${(data.dropped || []).map((d) => `<div class="rt-item caught">${escapeHtml(d.where)} · ${escapeHtml(d.status)}<br><code>${escapeHtml(d.reason || "")}</code></div>`).join("")}
        </div>
      </div>
      <div class="finding ok" style="margin-top:.8rem">
        <div class="finding-head"><strong>Recalculation after dropping the fabrications</strong>
        <span class="badge ${data.result.total_shortfall > 0 ? "warn" : "ok"}">${money(data.result.total_shortfall, data.result.currency)}</span></div>
        <div class="note">The same verified values still produce the real shortfall: fabricated ones were dropped, the rest stayed.</div>
      </div>`;
    renderLog(data.audit);
  } catch (e) {
    $("#redteam-out").innerHTML = `<div class="status error">${e.message}</div>`;
  } finally {
    state.busy = false;
    $("#redteam-btn").disabled = false;
  }
}

/* ----------------------------------------------------------------- tests */
async function runTests() {
  if (state.busy) return;
  state.busy = true;
  $("#test-out").innerHTML = `<div class="status busy"><span class="spin"></span>Running the built-in suite…</div>`;
  try {
    const data = await api("/api/selftest");
    const failed = data.checks.filter((c) => !c.ok);
    $("#stat-tests").textContent = `${data.passed}/${data.total}`;
    const ev = data.evals && data.evals.summary;
    const evals = ev ? `
      <table class="eval-table">
        <thead><tr><th>Evaluation set (12 synthetic documents)</th><th class="n">result</th></tr></thead>
        <tbody>
          <tr><td>Extraction accuracy (84 value fields)</td><td class="n">${ev.fields_correct}/${ev.fields_total} = ${(ev.extraction_accuracy * 100).toFixed(1)}%</td></tr>
          <tr><td>Evidence match rate (${ev.evidence_checked} quotes checked)</td><td class="n">${(ev.evidence_match_rate * 100).toFixed(1)}%</td></tr>
          <tr><td>Shortfall verdict agreement</td><td class="n">${ev.shortfall_documents}/${ev.documents} = ${(ev.shortfall_agreement * 100).toFixed(0)}%</td></tr>
          <tr><td>Model</td><td class="n">${escapeHtml(data.evals.model || "")}</td></tr>
          <tr><td>Run at</td><td class="n">${escapeHtml(data.evals.run_at || "")}</td></tr>
        </tbody>
      </table>` : "";
    $("#test-out").innerHTML = `
      <div class="test-grid">
        ${data.groups.map((g) => `<div class="test-pill"><b>${g.passed}/${g.total}</b> ${g.group}</div>`).join("")}
        <div class="test-pill"><b>${data.ok ? "all green" : "FAILING"}</b> ${data.passed}/${data.total} checks</div>
      </div>
      ${evals}
      <details class="log"><summary>${data.total} checks, ${failed.length} failing</summary>
        <div class="test-list">${data.checks.map((c) => `<div class="${c.ok ? "" : "fail"}">${c.ok ? "✓" : "✗"} [${c.group}] ${escapeHtml(c.name)}${c.detail ? " — " + escapeHtml(c.detail) : ""}</div>`).join("")}</div>
      </details>`;
  } catch (e) {
    $("#test-out").innerHTML = `<div class="status error">${e.message}</div>`;
  } finally { state.busy = false; }
}

/* ------------------------------------------------------------------ init */
function setCountry(c) {
  state.country = c;
  $$(".seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.country === c));
  $("#kr-options").style.display = c === "US" ? "none" : "flex";
}

function imageResize(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const img = new Image();
      img.onload = () => {
        const max = 1400;
        const scale = Math.min(1, max / Math.max(img.width, img.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/jpeg", 0.88));
      };
      img.onerror = reject;
      img.src = reader.result;
    };
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

function wire() {
  $$(".seg-btn").forEach((b) => (b.onclick = () => setCountry(b.dataset.country)));
  $$(".tab").forEach((t) => (t.onclick = () => {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === t));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.dataset.panel === t.dataset.tab));
  }));
  $("#extract-text").onclick = () => {
    const text = $("#text-input").value.trim();
    if (!text) { setStatus("먼저 명세서 텍스트를 붙여 넣어 주세요.", "error"); return; }
    extract({ mode: "text", text });
  };
  $("#file").onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    state.imageData = await imageResize(file);
    state.imageMime = "image/jpeg";
    const prev = $("#preview");
    prev.src = state.imageData; prev.hidden = false;
    $("#extract-image").disabled = false;
  };
  $("#extract-image").onclick = () => {
    const data = state.imageData;
    if (!data) return;
    extract({ mode: "image", image_base64: data.split(",")[1], mime: "image/jpeg" });
  };
  $("#photo-sample-btn").onclick = async () => {
    const res = await fetch("/samples/kr_underpaid.png");
    if (!res.ok) { setStatus("샘플 이미지를 찾지 못했습니다.", "error"); return; }
    const blob = await res.blob();
    state.imageData = await imageResize(new File([blob], "sample.png", { type: "image/png" }));
    $$(".tab").forEach((x) => x.classList.toggle("active", x.dataset.tab === "photo"));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.dataset.panel === "photo"));
    $("#preview").src = state.imageData; $("#preview").hidden = false;
    $("#extract-image").disabled = false;
    setCountry("KR");
  };
  const drop = $("#drop");
  ["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => {
    const f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) { const dt = new DataTransfer(); dt.items.add(f); $("#file").files = dt.files; $("#file").dispatchEvent(new Event("change")); }
  });
  $("#confirm-btn").onclick = confirmTable;
  $("#redteam-btn").onclick = runRedTeam;
  $("#test-btn").onclick = runTests;
  $("#copy-btn").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("#letter-body").textContent);
      $("#copy-btn").textContent = "Copied ✓";
      setTimeout(() => ($("#copy-btn").textContent = "Copy"), 1600);
    } catch { /* clipboard blocked */ }
  };
  $("#tone-btn").onclick = toggleTone;
  $("#polish-btn").onclick = polishLetter;
}

async function boot() {
  wire();
  loadSamples();
  runTests();               // fills the test badge on load
  try {
    const health = await api("/api/health");
    $("#gh-link").href = health.repo || "#";
  } catch { /* ignore */ }
  try {
    const ev = await api("/api/eval");
    if (ev.summary) {
      $("#stat-fields").textContent = `${ev.summary.fields_correct}/${ev.summary.fields_total}`;
      $("#stat-evidence").textContent = `${(ev.summary.evidence_match_rate * 100).toFixed(0)}%`;
      $("#stat-verdict").textContent = `${ev.summary.shortfall_documents}/${ev.summary.documents}`;
      $("#limits-eval").textContent =
        `Measured ${ev.run_at.slice(0, 10)} on ${ev.summary.documents} synthetic documents: ` +
        `${ev.summary.fields_correct}/${ev.summary.fields_total} value fields correct, ` +
        `${(ev.summary.evidence_match_rate * 100).toFixed(1)}% of quotes matched their line, ` +
        `${ev.summary.shortfall_documents}/${ev.summary.documents} shortfall verdicts agreed.`;
    }
  } catch { /* ignore */ }
}

boot();
