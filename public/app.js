/* PayProof front end: no framework, no build step, one page. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const state = {
  country: "KR",
  role: "worker",
  tone: "polite",
  transcript: [],
  extraction: null,
  result: null,
  letter: null,
  audit: null,
  imageData: null,
  busy: false,
};

const FIELD_LABELS = {
  hourly: ["Hourly rate", "시급"],
  base_hours: ["Hours paid", "소정근로시간"],
  weekly_hours: ["Weekly hours", "주 근로시간"],
  overtime_hours: ["Overtime hours", "연장근로"],
  night_hours: ["Night hours", "야간근로"],
  holiday_hours: ["Holiday hours", "휴일근로"],
};

const STATUS_TEXT = {
  verified: ["matches the line", "ok"],
  user_edited: ["you changed it", "warn"],
  number_mismatch: ["left out", "bad"],
  quote_not_found: ["left out", "bad"],
  number_not_in_quote: ["left out", "bad"],
  line_out_of_range: ["left out", "bad"],
  no_quote: ["left out", "bad"],
  missing_value: ["not on the slip", "gray"],
};

const ROLE_TEXT = {
  worker: {
    inputTitle: "Start with your payslip",
    inputSub: "Pick a sample, paste the text or add a photo. Nothing is calculated until you check what we found.",
    readTitle: "Review what we found",
    readSub: "Every value shows the line it came from. If a quote does not sit on that line, we leave the value out instead of guessing. Change anything that looks wrong, then continue.",
    confirm: "Looks right. Check my pay →",
    resultTitle: "What your payslip should say",
    letterTitle: "Send a fix note",
    letterSub: "A short message to your manager with the numbers above. Send it by text or email.",
    paidLabel: "Paid",
    gapLabel: "Shortfall",
  },
  employer: {
    inputTitle: "Start with the payroll you are about to pay",
    inputSub: "Pick a sample, paste the payslip text or add a photo. Check the numbers before money leaves the account.",
    readTitle: "Review the payslip before you pay",
    readSub: "Every value shows the line it came from. Fix anything that looks wrong, then check the run against the 2026 rules.",
    confirm: "Looks right. Check this payroll →",
    resultTitle: "What this payroll needs",
    letterTitle: "Send a correction notice",
    letterSub: "A short message to your employee listing what to fix and the amount to add.",
    paidLabel: "Paid on this run",
    gapLabel: "To add",
  },
};

const money = (v, cur) => {
  if (v === null || v === undefined) return "—";
  return cur === "USD"
    ? "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : Math.round(v).toLocaleString("ko-KR") + "원";
};

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/* Backend text sometimes carries a middle dot. UI copy keeps plain commas. */
function clean(s) {
  return escapeHtml(plain(s));
}

function plain(s) {
  return String(s ?? "").replace(/\s*[\u00b7\u22c5]\s*/g, ", ");
}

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
  el.innerHTML = kind === "busy" ? `<span class="spin"></span>${escapeHtml(msg)}` : escapeHtml(msg);
}

function setStep(n) {
  $$("#steps li").forEach((li) => {
    const step = Number(li.dataset.step);
    li.classList.toggle("active", step === n);
    li.classList.toggle("done", step < n);
  });
}

function scrollTo(el) {
  if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* -------------------------------------------------------------- role ---- */
function setRole(role) {
  state.role = role;
  $$(".role-card").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.role === role)));
  const t = ROLE_TEXT[role];
  $("#input-title").textContent = t.inputTitle;
  $("#input-sub").textContent = t.inputSub;
  $("#read-title").textContent = t.readTitle;
  $("#read-sub").textContent = t.readSub;
  $("#confirm-btn").textContent = t.confirm;
  $("#result-title").textContent = t.resultTitle;
  $("#letter-title").textContent = t.letterTitle;
  $("#letter-sub").textContent = t.letterSub;
  $("#stat-paid-label").textContent = t.paidLabel;
  $("#stat-gap-label").textContent = t.gapLabel;
  if (state.result) { renderResult(); refreshLetter(); }
}

/* ----------------------------------------------------------- samples ---- */
async function loadSamples() {
  const wrap = $("#sample-list");
  try {
    const { samples } = await api("/api/samples");
    wrap.innerHTML = "";
    samples.forEach((s) => {
      const btn = document.createElement("button");
      btn.className = "sample";
      btn.innerHTML = `
        <span class="sample-top">
          <span class="flag">${s.country === "US" ? "US FLSA" : "KR 2026"}</span>
          <span class="stamp ${s.expected === "shortfall" ? "short" : "ok"}">${s.expected === "shortfall" ? "Short" : "OK"}</span>
        </span>
        <strong>${clean(s.title_en)}</strong>
        <span class="desc">${clean(s.blurb_en)}</span>
        <span class="sample-foot"><span>Synthetic payslip</span><span class="go">Read →</span></span>`;
      btn.onclick = () => runSample(s.id);
      wrap.appendChild(btn);
    });
  } catch (e) {
    wrap.innerHTML = `<div class="status error">${escapeHtml(e.message)}</div>`;
  }
}

async function runSample(id) {
  if (state.busy) return;
  const meta = await api(`/api/sample?id=${id}`);
  setCountry(meta.country);
  await extract({ mode: "text", text: meta.transcript.join("\n") });
}

async function extract(body) {
  if (state.busy) return;
  if (!body.text && body.mode === "text") { setStatus("Paste the payslip text first, please.", "error"); return; }
  state.busy = true;
  setStatus(`Reading the payslip with the model (${body.mode === "image" ? "vision" : "text"})…`, "busy");
  try {
    const data = await api("/api/extract", { ...body, country: state.country });
    state.transcript = data.transcript;
    state.extraction = data.extraction;
    state.result = null;
    state.letter = null;
    renderRead(data);
    setStep(2);
    setStatus(`Read ${data.transcript.length} lines. Check the table below, then continue.`, "");
    scrollTo($("#read-card"));
  } catch (e) {
    setStatus(`We could not read that payslip: ${e.message}`, "error");
  } finally {
    state.busy = false;
  }
}

/* ---------------------------------------------------------- step 2 ------ */
function renderRead(data) {
  $("#read-card").hidden = false;
  const v = data.extraction.verification || { verified: 0, checked: 0 };
  const badge = $("#verify-badge");
  badge.className = "badge " + (v.demoted ? "warn" : "ok");
  badge.textContent = `${v.verified} of ${v.checked} values match their line` + (v.demoted ? ` / ${v.demoted} left out` : "");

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
  $("#transcript-meta").textContent = `${state.transcript.length} lines`;
  renderTables(data.extraction);
  $("#result-card").hidden = true;
  $("#redteam-out").innerHTML = "";
  $("#redteam-btn").disabled = false;
}

function renderTables(ex) {
  const tb = $("#field-table tbody");
  tb.innerHTML = `<tr><th>What</th><th>Value</th><th>Where</th><th>Source</th></tr>`;
  Object.entries(ex.fields || {}).forEach(([key, item]) => {
    const [en, ko] = FIELD_LABELS[key] || [key, key];
    const tr = document.createElement("tr");
    const st = STATUS_TEXT[item.status] || [item.status, "gray"];
    if (!item.verified) tr.className = "demoted";
    tr.innerHTML = `
      <td>${en}<div class="ko small">${ko}</div>
        <div class="quote">${clean(item.quote || "no quote on the slip")}</div></td>
      <td><input type="number" step="any" data-kind="field" data-key="${key}" value="${item.value ?? ""}" /></td>
      <td>${item.line ? `<button class="chip" data-line="${item.line}">Line ${item.line}</button>` : "—"}</td>
      <td><span class="badge ${st[1]}">${st[0]}</span></td>`;
    tb.appendChild(tr);
  });

  const pb = $("#pay-table tbody");
  pb.innerHTML = `<tr><th>Item</th><th>Amount</th><th>Where</th><th>Source</th></tr>`;
  [["pay", "Added", "지급"], ["deductions", "Deducted", "공제"]].forEach(([group, tag, ko]) => {
    (ex[group] || []).forEach((item, idx) => {
      const tr = document.createElement("tr");
      const st = STATUS_TEXT[item.status] || [item.status, "gray"];
      if (!item.verified) tr.className = "demoted";
      tr.innerHTML = `
        <td><span class="ko small">${tag}</span> ${clean(item.label || "")}
          <div class="quote">${clean(item.quote || "no quote on the slip")}</div></td>
        <td><input type="number" step="any" data-kind="${group}" data-idx="${idx}" value="${item.amount ?? ""}" /></td>
        <td>${item.line ? `<button class="chip" data-line="${item.line}">Line ${item.line}</button>` : "—"}</td>
        <td><span class="badge ${st[1]}">${st[0]}</span></td>`;
      pb.appendChild(tr);
    });
  });
  if (ex.net_pay) {
    const cur = ex.country === "US" ? "USD" : "KRW";
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>Take-home pay <span class="ko small">실수령액</span>
        <div class="quote">${clean(ex.net_pay.quote || "")}</div></td>
      <td class="num">${money(ex.net_pay.value, cur)}</td>
      <td>${ex.net_pay.line ? `<button class="chip" data-line="${ex.net_pay.line}">Line ${ex.net_pay.line}</button>` : "—"}</td>
      <td><span class="badge ${ex.net_pay.verified ? "ok" : "bad"}">${ex.net_pay.verified ? "matches the line" : "left out"}</span></td>`;
    pb.appendChild(tr);
  }
  $$("[data-line]").forEach((c) => c.onclick = () => flashLine(c.dataset.line));
}

function flashLine(n) {
  const el = $("#L" + n);
  if (!el) return;
  el.scrollIntoView({ block: "center", behavior: "smooth" });
  el.classList.add("flash");
  setTimeout(() => el.classList.remove("flash"), 1700);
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

/* ------------------------------------------------------------- audit ---- */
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
      setStatus(`${data.message_en || data.message} (${data.missing.join(", ")})`, "error");
      state.extraction = data.extraction;
      renderTables(data.extraction);
      return;
    }
    state.extraction = data.extraction;
    state.result = data.result;
    state.letter = data.letter;
    state.audit = data.audit;
    renderRead({ transcript: state.transcript, extraction: data.extraction, source: "text" });
    renderResult();
    setStep(3);
    setStatus("Done. Every amount below comes from the rule engine, not from the model.", "");
    scrollTo($("#result-card"));
    refreshLetter();
  } catch (e) {
    setStatus(e.message, "error");
  } finally {
    state.busy = false;
  }
}

/* ------------------------------------------------------------ result ---- */
function shortfallCount(r) {
  return r.findings.filter((f) => f.shortfall > 0 && f.id !== "min_wage" && f.id !== "deductions").length;
}

function whySentence(f, role, cur) {
  const paid = money(f.paid, cur);
  const exp = money(f.expected, cur);
  const who = role === "worker" ? "You were paid" : "This payslip pays";
  switch (f.id) {
    case "min_wage":
      return `The hourly rate is <b>${paid}</b>. The legal floor is <b>${exp}</b>. That gap adds up to <b>${money(f.shortfall, cur)}</b> across these hours, and it is already inside the lines below, so it is not counted twice.`;
    case "base_pay":
      return `${who} <b>${paid}</b> for regular hours. At the legal rate those hours come to <b>${exp}</b>.`;
    case "weekly_holiday":
      return `${who} <b>${paid}</b> as weekly holiday allowance. For these hours the law adds <b>${exp}</b>.`;
    case "overtime":
      return `${who} <b>${paid}</b> for overtime. The premium comes to <b>${exp}</b>.`;
    case "night":
      return `${who} <b>${paid}</b> as the night premium. The premium comes to <b>${exp}</b>.`;
    case "holiday":
      return `${who} <b>${paid}</b> as the holiday premium. The premium comes to <b>${exp}</b>.`;
    case "deductions":
      return `Pay minus deductions does not match the take-home figure on the slip. The difference is <b>${money(Math.abs((f.expected || 0) - (f.paid || 0)), cur)}</b>.`;
    default:
      return `The slip shows <b>${paid}</b>; the rule engine expects <b>${exp}</b>.`;
  }
}

function renderResult() {
  const r = state.result;
  const cur = r.currency;
  const role = state.role;
  const t = ROLE_TEXT[role];
  const short = r.total_shortfall > 0;
  const nShort = shortfallCount(r);
  const country = r.country === "US" ? "US federal FLSA rules" : "Korea 2026 rules";

  $("#result-card").hidden = false;
  $("#result-hero").dataset.state = short ? "short" : "ok";

  $("#result-eyebrow").textContent = short
    ? (role === "worker"
      ? `${nShort} ${nShort === 1 ? "item is" : "items are"} below the legal minimum`
      : `${nShort} ${nShort === 1 ? "item needs" : "items need"} fixing before payday`)
    : "All verified items meet the legal minimum";

  $("#result-headline").innerHTML = short
    ? (role === "worker"
      ? `You are owed <span class="amount">${money(r.total_shortfall, cur)}</span>`
      : `Fix <span class="amount">${money(r.total_shortfall, cur)}</span> before payday`)
    : (role === "worker" ? "Nothing missing" : "Payroll checks out");

  $("#result-summary").textContent = short
    ? (role === "worker"
      ? "That is the total across the items we could verify. Open any line to see where the number came from."
      : "Add this in the next payroll run so the payslip matches the legal minimum for these hours.")
    : "For the hours and rates we could verify, this payslip meets the rules.";

  $("#stat-paid").textContent = money(r.paid_total, cur);
  $("#stat-due").textContent = money(r.expected_total, cur);
  $("#stat-gap").textContent = money(r.total_shortfall, cur);
  $("#stat-gap").className = "t-v num" + (short ? " neg" : "");
  $("#result-sub").textContent = `${r.findings.length} checks against ${country}.`;

  const wrap = $("#findings");
  wrap.innerHTML = "";
  const shown = r.findings.filter((f) => f.shortfall > 0 || (f.id === "min_wage" && f.status === "shortfall"));
  shown.forEach((f) => {
    const div = document.createElement("div");
    div.className = "finding " + (f.shortfall > 0 ? "short" : "ok");
    const clause = f.clause
      ? `<a href="${f.clause.url}" target="_blank" rel="noopener">${clean(f.clause.ref_en)}</a>`
      : "";
    const badge = f.id === "min_wage"
      ? `<span class="badge warn">rate below the floor</span>`
      : `<span class="badge warn">${money(f.shortfall, cur)} short</span>`;
    div.innerHTML = `
      <div class="finding-head">
        <strong>${clean(f.title_en)} <span class="ko">${clean(f.title)}</span></strong>
        ${badge}
      </div>
      <p class="why">${whySentence(f, role, cur)}</p>
      <div class="meta">
        ${(f.evidence_lines || []).map((n) => `<button class="chip" data-line="${n}">Line ${n}</button>`).join("")}
        ${clause ? `<span>Rule: ${clause}</span>` : ""}
      </div>
      <details>
        <summary>Show the calculation</summary>
        <div class="formula">${clean(f.formula)}</div>
        ${f.note ? `<div class="note">${clean(f.note)}</div>` : ""}
      </details>`;
    wrap.appendChild(div);
  });
  if (!shown.length) {
    wrap.innerHTML = `<div class="finding ok"><div class="finding-head"><strong>No shortfall on the items we could verify</strong>
      <span class="badge ok">all clear</span></div>
      <p class="why">Rates, hours and premiums line up with the rule engine for this payslip.</p></div>`;
  }
  $$("#findings [data-line]").forEach((c) => c.onclick = () => flashLine(c.dataset.line));

  const quiet = r.findings.filter((f) => !shown.includes(f));
  $("#quiet").innerHTML = quiet.map((f) => `
    <div class="quiet-item"><span>${clean(f.title_en)} <span class="ko">${clean(f.title)}</span></span>
      <b>${f.status === "not_applicable" ? "not applicable here"
        : f.status === "unverified" ? "left out, check the slip"
        : f.status === "warn" ? "check this one"
        : `${money(f.expected, cur)} checked`}</b></div>`).join("");
  $("#quiet-wrap").hidden = !quiet.length;
  $("#quiet-summary").textContent = `Checked and fine (${quiet.filter((f) => f.status === "ok").length})`;

  renderLog(state.audit);
  renderLetter();
}

/* ------------------------------------------------------------ letter ---- */
function renderLetter() {
  const short = state.result && state.result.total_shortfall > 0;
  $("#letter-card").hidden = !state.result || !short;
  if (!short) return;
  $$(".letter-actions").forEach((el) => (el.style.display = "flex"));
  $("#letter-polish").textContent = "";
  if (!state.letter) return;
  $("#letter-title").textContent = ROLE_TEXT[state.role].letterTitle;
  $("#letter-subject").innerHTML = `Subject: <b>${clean(state.letter.subject)}</b>`;
  $("#letter-body").textContent = plain(state.letter.body);
}

async function refreshLetter() {
  if (!state.extraction || !state.result) return;
  try {
    const data = await api("/api/letter", {
      transcript: state.transcript, extraction: state.extraction, options: options(),
      tone: state.tone, role: state.role, user_confirmed: true,
    });
    if (data.status === "ok") { state.letter = data.letter; renderLetter(); }
  } catch (e) {
    $("#letter-polish").textContent = e.message;
  }
}

function setTone(tone) {
  state.tone = tone;
  $$(".tone-switch button").forEach((b) => b.classList.toggle("active", b.dataset.tone === tone));
  refreshLetter();
}

async function polishLetter() {
  if (state.busy || !state.result) return;
  state.busy = true;
  $("#letter-polish").textContent = "Rewriting the note. Any new number cancels the rewrite and keeps the draft.";
  try {
    const data = await api("/api/letter", {
      transcript: state.transcript, extraction: state.extraction, options: options(),
      tone: state.tone, role: state.role, polish: true, user_confirmed: true,
    });
    if (data.polish) {
      $("#letter-polish").textContent = data.polish.ok
        ? "Rewritten. Every number still comes from the calculation."
        : `The rewrite introduced a number that is not in the result (${(data.polish.bad_numbers || []).join(", ") || "?"}), so the draft stayed.`;
      if (data.polish.ok) { state.letter = data.letter; $("#letter-body").textContent = plain(data.letter.body); }
    }
  } catch (e) {
    $("#letter-polish").textContent = e.message;
  } finally { state.busy = false; }
}

function renderLog(log) {
  const tb = $("#log-body");
  tb.innerHTML = "";
  ((log && log.entries) || []).forEach((e) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${e.seq}</td><td>${clean(e.actor)}</td><td>${clean(e.action)}</td><td>${clean(e.detail)}</td><td>${e.hash}</td>`;
    tb.appendChild(tr);
  });
}

/* ----------------------------------------------------------- red team --- */
async function runRedTeam() {
  if (!state.extraction || state.busy) return;
  state.busy = true;
  $("#redteam-btn").disabled = true;
  $("#redteam-out").innerHTML = `<div class="status busy"><span class="spin"></span>Injecting four fake values and running the verifier again…</div>`;
  try {
    const data = await api("/api/redteam", {
      transcript: state.transcript, extraction: state.extraction, options: options(),
    });
    const rep = data.report;
    $("#redteam-out").innerHTML = `
      <div class="rt-grid">
        <div>
          <h3>Faults injected <span class="ko">주입한 오류</span></h3>
          ${rep.faults.map((f) => `<div class="rt-item">${clean(f.en)}<br><code>${clean(f.injected_value)}</code></div>`).join("")}
        </div>
        <div>
          <h3>Caught before calculation <span class="ko">계산 전 차단</span></h3>
          <div class="rt-score">${rep.detected}/${rep.injected} caught</div>
          <p class="muted small">${clean(rep.note)}</p>
          ${(data.dropped || []).map((d) => `<div class="rt-item caught">${clean(d.where)} / ${clean(d.status)}<br><code>${clean(d.reason || "")}</code></div>`).join("")}
        </div>
      </div>
      <div class="finding ok" style="margin-top:.8rem">
        <div class="finding-head"><strong>Recalculation after dropping the fakes</strong>
        <span class="badge ${data.result.total_shortfall > 0 ? "warn" : "ok"}">${money(data.result.total_shortfall, data.result.currency)}</span></div>
        <p class="why">The same verified values still produce the real shortfall. The fake ones were dropped, the rest stayed.</p>
      </div>`;
    renderLog(data.audit);
  } catch (e) {
    $("#redteam-out").innerHTML = `<div class="status error">${escapeHtml(e.message)}</div>`;
  } finally {
    state.busy = false;
    $("#redteam-btn").disabled = false;
  }
}

/* -------------------------------------------------------------- tests --- */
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
          <tr><td>Model</td><td class="n">${clean(data.evals.model || "")}</td></tr>
          <tr><td>Run at</td><td class="n">${clean(data.evals.run_at || "")}</td></tr>
        </tbody>
      </table>` : "";
    $("#test-out").innerHTML = `
      <div class="test-grid">
        ${data.groups.map((g) => `<div class="test-pill"><b>${g.passed}/${g.total}</b> ${clean(g.group)}</div>`).join("")}
        <div class="test-pill"><b>${data.ok ? "all green" : "FAILING"}</b> ${data.passed}/${data.total} checks</div>
      </div>
      ${evals}
      <details class="log"><summary>${data.total} checks, ${failed.length} failing</summary>
        <div class="test-list">${data.checks.map((c) => `<div class="${c.ok ? "" : "fail"}">${c.ok ? "✓" : "✗"} [${clean(c.group)}] ${clean(c.name)}${c.detail ? ", " + clean(c.detail) : ""}</div>`).join("")}</div>
      </details>`;
  } catch (e) {
    $("#test-out").innerHTML = `<div class="status error">${escapeHtml(e.message)}</div>`;
  } finally { state.busy = false; }
}

/* --------------------------------------------------------------- init --- */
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
  $$(".role-card").forEach((b) => (b.onclick = () => setRole(b.dataset.role)));
  $$(".seg-btn").forEach((b) => (b.onclick = () => setCountry(b.dataset.country)));
  $$(".tab").forEach((t) => (t.onclick = () => {
    $$(".tab").forEach((x) => x.classList.toggle("active", x === t));
    $$(".panel").forEach((p) => p.classList.toggle("active", p.dataset.panel === t.dataset.tab));
  }));
  $("#extract-text").onclick = () => extract({ mode: "text", text: $("#text-input").value.trim() });
  $("#file").onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    state.imageData = await imageResize(file);
    const prev = $("#preview");
    prev.src = state.imageData; prev.hidden = false;
    $("#extract-image").disabled = false;
  };
  $("#extract-image").onclick = () => {
    if (!state.imageData) return;
    extract({ mode: "image", image_base64: state.imageData.split(",")[1], mime: "image/jpeg" });
  };
  $("#photo-sample-btn").onclick = async () => {
    const res = await fetch("/samples/kr_underpaid.png");
    if (!res.ok) { setStatus("The sample image did not load.", "error"); return; }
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
  $$(".tone-switch button").forEach((b) => (b.onclick = () => setTone(b.dataset.tone)));
  $("#copy-btn").onclick = async () => {
    const text = `${$("#letter-subject").textContent}\n\n${$("#letter-body").textContent}`.trim();
    try {
      await navigator.clipboard.writeText(text);
      const btn = $("#copy-btn");
      btn.textContent = "Copied ✓";
      setTimeout(() => (btn.textContent = "Copy"), 1600);
    } catch { /* clipboard blocked */ }
  };
  $("#polish-btn").onclick = polishLetter;
  $$('a[href="#judges"]').forEach((a) => a.addEventListener("click", () => { $("#judges-details").open = true; }));
}

async function boot() {
  wire();
  setRole(state.role);
  loadSamples();
  runTests();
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
