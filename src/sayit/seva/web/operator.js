const $ = (id) => document.getElementById(id);
const SILENCE_MS = 8000;
let state = null;
let socket = null;
let info = { demo: false };
let playedSpeech = 0;
let player = null;
let silenceTimer = null;
let upload = null; // AbortController of the clip being processed

// Text is always set with textContent: transcripts are untrusted input.
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const svgIcon = (name) => {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
};

function showError(message) {
  $("error").textContent = message || "";
  $("error").hidden = !message;
}

async function api(path, payload) {
  const options = { method: "POST" };
  if (payload !== undefined) {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(payload);
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    showError(data.detail || `Request failed (${response.status})`);
    throw new Error(data.detail);
  }
  showError("");
  return data;
}

// ---------- speech output ----------
function stopAudio() {
  clearTimeout(silenceTimer);
  if (player) { player.pause(); player = null; }
}

function startSilenceTimer(turn) {
  clearTimeout(silenceTimer);
  silenceTimer = setTimeout(() => {
    if (state && state.turn === turn && state.listening && !recorder.held) {
      api("/api/silence", { turn }).catch(() => {});
    }
  }, SILENCE_MS);
}

async function speak(speech, turn) {
  stopAudio();
  for (let index = 0; index < speech.items.length; index++) {
    if (speech.id !== playedSpeech) return;
    const audio = new Audio(`/api/speech/${speech.id}/${index}.wav`);
    player = audio;
    const finished = await new Promise((resolve) => {
      audio.onended = () => resolve(true);
      audio.onerror = () => resolve(false);
      audio.onpause = () => resolve(false);
      audio.play().catch(() => resolve(false));
    });
    if (!finished && player !== audio) return;
  }
  if (speech.id === playedSpeech) startSilenceTimer(turn);
}

// ---------- push to talk ----------
function sendLevel(value, recording) {
  $("level").firstElementChild.style.transform = `scaleX(${Math.min(1, value)})`;
  if (socket && socket.readyState === 1) {
    socket.send(JSON.stringify({ type: "level", value, recording }));
  }
}
const recorder = new Recorder(sendLevel, () => micState("Recording", true));

function micState(text, recording = false) {
  $("ptt").textContent = text;
  $("ptt").classList.toggle("rec", recording);
  $("mic").classList.toggle("rec", recording);
  $("micLabel").textContent = recording ? "Recording: release to send"
    : text === "Processing" ? "Processing" : "Hold to record";
  if (text === "Opening mic") $("micLabel").textContent = "Opening mic: wait";
}

async function press() {
  if (recorder.held || upload || !state || !state.listening) return;
  stopAudio();
  micState("Opening mic", true);
  try {
    await recorder.start();
  } catch (error) {
    recorder.cancel();
    micState("Mic off");
    showError(`Microphone not available: ${error.message}. Use "Type value instead".`);
  }
}

async function release() {
  if (!recorder.held) return;
  const turn = state.turn;
  const blob = recorder.stop();
  if (!blob) { micState("Mic off"); return; }
  micState("Processing");
  upload = new AbortController();
  try {
    const response = await fetch(`/api/audio?turn=${turn}`, {
      method: "POST",
      headers: { "Content-Type": "audio/wav" },
      body: blob,
      signal: upload.signal,
    });
    if (!response.ok) showError((await response.json()).detail);
  } catch (error) {
    if (error.name !== "AbortError") showError(`Could not process: ${error.message}`);
  } finally {
    upload = null;
    micState("Mic off");
  }
}

function cancel() {
  const busy = recorder.held || upload;
  stopAudio();
  recorder.cancel();
  if (upload) upload.abort();
  if (busy) api("/api/cancel").catch(() => {});
  micState("Mic off");
}

const isTyping = (node) => node.closest?.("input, select, textarea, button:not(#mic), a, summary");
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") return cancel();
  if (event.code !== "Space" || isTyping(event.target)) return;
  event.preventDefault();
  if (!event.repeat) press();
});
document.addEventListener("keyup", (event) => {
  if (event.code === "Space" && recorder.held) { event.preventDefault(); release(); }
});
$("mic").addEventListener("pointerdown", press);
$("mic").addEventListener("pointerup", release);
$("mic").addEventListener("pointerleave", release);
$("mic").addEventListener("pointercancel", release);
$("mic").addEventListener("contextmenu", (event) => event.preventDefault());
window.addEventListener("blur", () => { if (recorder.held) cancel(); });

// ---------- rendering ----------
const CHIP = { "typed by operator": "typed", confirmed: "confirmed", heard: "heard" };
const CHIP_TEXT = { pending: "Pending", heard: "Awaiting yes", confirmed: "Confirmed",
  "typed by operator": "Typed by you", "not available": "Not available" };
function chip(status, text) {
  const node = el("span", { className: `chip ${CHIP[status] || ""}` });
  if (status === "confirmed") node.append(svgIcon("check"));
  node.append(text || CHIP_TEXT[status] || status);
  return node;
}

const HINTS = { name: "Name as she says it", birth_year: "Birth year or age", daily: "Rupees per day",
  days: "Days per week", months: "Months per year", land: "e.g. 2 acre 10 gunta, or no", phone: "10 digits" };
const settled = (field) => field.status === "confirmed" || field.status === "typed by operator";

// A value is typed in its own row. A state push rebuilds the table, so the
// draft and the focus are carried over.
let editing = null; // { id, draft }

function stopEditing() {
  editing = null;
  renderFields();
}

function editor(field) {
  const input = el("input", {
    id: "editInput", value: editing.draft, placeholder: HINTS[field.id] || "", autocomplete: "off",
  });
  input.setAttribute("aria-label", `${field.label}: type the value`);
  input.oninput = () => { editing.draft = input.value; };
  const form = el("form", { className: "edit" }, input,
    el("button", { className: "primary small", textContent: "Save" }),
    el("button", { type: "button", className: "small", textContent: "Cancel", onclick: stopEditing }));
  form.onsubmit = (event) => {
    event.preventDefault();
    api("/api/type", { field: field.id, value: editing.draft }).then(stopEditing).catch(() => {});
  };
  form.onkeydown = (event) => {
    if (event.key !== "Escape") return;
    event.stopPropagation(); // Esc here closes the editor, not the recording
    stopEditing();
  };
  return form;
}

function renderFields() {
  const idle = state.phase === "idle";
  if (idle) editing = null;
  const hadFocus = document.activeElement?.id === "editInput";
  $("fields").replaceChildren(...state.fields.map((field) => {
    const open = editing?.id === field.id;
    const value = el("td", { className: `value ${field.value || open ? "" : "none"}` },
      open ? editor(field) : field.value || "Not given");
    if (field.note) value.append(el("div", { className: "note", textContent: field.note }));
    const button = el("button", {
      type: "button", className: "small",
      onclick: () => {
        editing = { id: field.id, draft: "" };
        renderFields();
        $("editInput").focus();
      },
    }, svgIcon("pen"), "Type value");
    button.setAttribute("aria-label", `Type value for ${field.label}`);
    button.disabled = idle || (field.id !== "phone" && !!state.reference) || !!state.shared_to;
    return el("tr", { className: state.current === field.id ? "current" : "" },
      el("td", { className: "name", textContent: field.label }), value,
      el("td", {}, chip(field.status)),
      el("td", { className: "action" }, open ? "" : button));
  }));
  if (hadFocus) $("editInput")?.focus();
}

const ATTRIBUTE = { name: "Name", dob: "Date of birth", gender: "Gender" };
const label = (attribute) => ATTRIBUTE[attribute] || attribute;

function finding(check) {
  const side = (source, text) =>
    el("div", {}, el("dt", { textContent: source }), el("dd", { textContent: text }));
  return el("article", { className: `finding ${check.result}` },
    el("h3", {}, svgIcon("alert"), check.result === "mismatch"
      ? `${label(check.attribute)} does not match`
      : `${label(check.attribute)}: possible match, please check`),
    el("dl", { className: "sides" }, side(check.a_source, check.a), side(check.b_source, check.b)));
}

function renderChecks() {
  const shown = state.checks.filter((c) => c.result !== "not_available");
  if (!state.documents) {
    $("checks").replaceChildren(el("p", { className: "empty", textContent: "No documents entered yet." }));
  } else {
    // mismatches first: they are what needs the operator
    const open = shown.filter((c) => c.result !== "match")
      .sort((a, b) => (b.result === "mismatch") - (a.result === "mismatch"));
    const matched = shown.filter((c) => c.result === "match").map((c) =>
      el("li", {}, chip("confirmed", `${label(c.attribute)}: ${c.a_source} and ${c.b_source}`)));
    $("checks").replaceChildren(...open.map(finding),
      matched.length ? el("ul", { className: "matches" }, ...matched)
        : el("p", { className: "hint", textContent: "No matching pairs." }));
  }
  $("decide").hidden = state.phase !== "decide";
}

function renderIncome() {
  const income = state.income;
  if (!income) {
    $("income").replaceChildren(
      el("p", { className: "empty", textContent: "Needs daily earnings, days and months." }));
    return;
  }
  const screening = income.screening;
  const lines = [
    el("div", { className: "formula" }, ...income.formula.map((t) => el("div", { textContent: t }))),
    el("p", { textContent: screening.message }),
  ];
  if (screening.label) {
    lines.push(el("p", { className: "hint",
      textContent: `Source: ${screening.source} · effective ${screening.effective_date}` }));
    lines.push(el("b", { textContent: screening.label }));
  }
  $("income").replaceChildren(...lines);
}

// ---------- what is happening, and what needs the operator ----------
const TOUCH = navigator.userAgent.includes("SevaApp") ||
  window.matchMedia("(pointer: coarse)").matches;
document.documentElement.classList.toggle("touch", TOUCH);
const HOLD = TOUCH ? "Hold the mic button" : "Hold Space";

function describe() {
  const field = state.fields.find((f) => f.id === state.current)?.label.toLowerCase();
  const mismatches = state.checks.filter((c) => c.result === "mismatch").length;
  const answerHer = `${HOLD} for her yes or no.`;
  const byPhase = {
    idle: ["Ready to start", "Press Start session when the citizen is ready."],
    ask: [field ? `Asking: ${field}` : "Asking a question", `${HOLD} while she answers.`],
    confirm: [field ? `Confirming: ${field}` : "Confirming", answerHer],
    documents: ["Enter both documents", "Type what is printed, then Save documents."],
    decide: [mismatches ? "Documents do not match" : "Check the documents",
      "Proceed or pause the application, under Checks.", "stop"],
    income_confirm: ["Confirming the yearly income", answerHer],
    readback: ["Reading the answers back", answerHer],
    operator_help: ["Your help is needed", "Type the value in the fields table, or ask by voice again.", "attention"],
    paused: ["Application paused", "Resume when the documents are sorted out.", "attention"],
    consent: ["Asking consent for a receipt", answerHer],
    lang_offer: ["Offering Hindi", answerHer],
    done: ["Session finished", "Clear the session before the next citizen."],
  };
  return byPhase[state.phase] || [state.phase.replace("_", " "), ""];
}

function renderStrip() {
  const [now, next, tone] = describe();
  $("now").textContent = now;
  $("next").textContent = next;
  $("strip").className = `strip ${tone || ""}`;
}

function renderSteps() {
  const answers = state.fields.filter((f) => f.id !== "phone");
  const given = answers.filter(settled).length;
  const readBack = answers.filter((f) => f.read_back).length;
  const mismatches = state.checks.filter((c) => c.result === "mismatch").length;
  const started = state.phase !== "idle";
  const checked = !!state.documents && !["decide", "documents", "paused"].includes(state.phase);
  const steps = [
    ["Questions", `${given} of ${answers.length} answered`, given === answers.length],
    ["Documents", state.documents ? "Saved" : "Not entered", !!state.documents],
    ["Checks", !state.documents ? "Waiting for documents"
      : mismatches ? `${mismatches} mismatch${mismatches > 1 ? "es" : ""}${checked ? ", you proceeded" : ""}`
      : "No mismatch", checked],
    ["Read back", `${readBack} of ${answers.length} agreed`, !!state.reference || readBack === answers.length],
    ["Submit", state.reference ? "Simulated" : "Not yet", !!state.reference],
    ["Receipt", state.consent === true ? "She agreed" : state.consent === false ? "She said no" : "Needs her yes",
      state.phase === "done"],
  ];
  let current = started ? steps.findIndex((s) => !s[2]) : -1;
  const stopped = ["decide", "paused"].includes(state.phase);
  if (stopped) current = 2;
  $("steps").replaceChildren(...steps.map(([title, detail, done], index) => {
    const status = index === current ? (stopped && mismatches ? "attention" : "current")
      : done && started ? "done" : "";
    const dot = el("span", { className: "dot" });
    if (status === "done") dot.append(svgIcon("check"));
    const item = el("li", { className: status }, dot, el("b", { textContent: title }),
      el("small", { textContent: detail }));
    if (index === current) item.setAttribute("aria-current", "step");
    return item;
  }));
}

function renderResult() {
  $("result").hidden = !state.reference;
  $("reference").textContent = state.reference || "";
  $("consent").textContent = state.consent === null ? "Waiting for her spoken consent to send a receipt."
    : state.consent ? "She said yes to a receipt." : "No receipt: she did not agree.";
  $("receipt").hidden = !state.receipt;
  if (state.receipt) {
    $("receiptText").textContent = state.receipt.text;
    $("receiptEnglish").textContent = state.receipt.english;
    $("download").hidden = !state.receipt.mp3;
    $("shared").textContent = state.shared_to ? `Share simulated to ${state.shared_to} (nothing was sent)` : "";
  }
}

function render() {
  $("phase").textContent = state.phase.replace("_", " ");
  $("transcript").textContent = state.transcript || "Nothing yet";
  $("saying").textContent = state.speech.items.map((i) => i.text).join(" ") || "Press Start when the citizen is ready.";
  $("saying").lang = state.speech.items.length ? state.lang : "en";
  $("language").value = state.lang;
  // Styled, never disabled: a button release must always arrive.
  $("mic").classList.toggle("off", !state.listening);
  $("start").hidden = state.phase !== "idle";
  $("retry").hidden = state.phase !== "operator_help";
  $("resume").hidden = state.phase !== "paused";
  $("skip").hidden = !(state.reference && !state.shared_to && state.phase !== "done");
  // Some reasons already begin with "operator help needed".
  const reason = state.help || "";
  $("help").textContent = !reason ? ""
    : reason.startsWith("operator help") ? reason[0].toUpperCase() + reason.slice(1)
    : `Operator help needed: ${reason}`;
  $("help").hidden = !state.help;
  if (state.error) showError(state.error);
  $("masked").textContent = state.documents ? state.documents.aadhaar.masked : "";
  $("docStatus").replaceChildren(...(state.documents ? state.document_status : []).map((d) =>
    chip(d.status, `${d.field}: ${d.status === "typed by operator" ? "typed" : d.status}`)));
  // what needs attention comes first
  $("checksPanel").classList.toggle("first", ["decide", "paused"].includes(state.phase));
  $("result").classList.toggle("first", !!state.reference);
  renderStrip();
  renderSteps();
  renderFields();
  renderChecks();
  renderIncome();
  renderResult();
  if ($("auditBox").open) loadAudit();
}

async function loadAudit() {
  const { entries } = await (await fetch("/api/audit")).json();
  $("audit").replaceChildren(...entries.reverse().map((e) =>
    el("div", { textContent: Object.values(e).join("  ") })));
}

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws/operator`);
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.type !== "state") return;
    const turnChanged = !state || state.turn !== message.state.turn;
    state = message.state;
    if (turnChanged) clearTimeout(silenceTimer);
    render();
    if (state.speech.id !== playedSpeech) {
      playedSpeech = state.speech.id;
      speak(state.speech, state.turn);
    }
  };
  socket.onclose = () => {
    $("now").textContent = "Lost the connection to the app";
    $("next").textContent = "Check that SayIt Seva is still running. Reconnecting.";
    $("strip").className = "strip stop";
    state = null;
    setTimeout(connect, 1000);
  };
}

// ---------- controls ----------
$("start").onclick = (e) => { e.target.blur(); api("/api/start"); };
$("replay").onclick = (e) => { e.target.blur(); api("/api/replay"); };
$("retry").onclick = () => api("/api/retry");
$("resume").onclick = () => api("/api/resume");
$("skip").onclick = () => api("/api/skip-receipt");
$("language").onchange = (e) => { api("/api/language", { lang: e.target.value }); e.target.blur(); };
$("clear").onclick = async () => {
  if (!window.confirm("Wipe all data for this session, including its receipt?")) return;
  cancel();
  await api("/api/clear");
  $("documents").reset();
  fillDemoDocuments();
};
$("decide").querySelectorAll("button").forEach((button) => {
  button.onclick = () => api("/api/decide", { choice: button.dataset.choice });
});
$("documents").onsubmit = (event) => {
  event.preventDefault();
  const form = event.target.elements;
  api("/api/documents", {
    aadhaar: { name: form.a_name.value, dob: form.a_dob.value, gender: form.a_gender.value, last4: form.a_last4.value },
    passbook: { name: form.p_name.value, dob: form.p_dob.value, gender: form.p_gender.value },
    age_proof: form.age_proof.checked,
  }).then(() => document.activeElement.blur());
};
$("earnerForm").onsubmit = (event) => {
  event.preventDefault();
  const earner = Object.fromEntries(new FormData(event.target));
  api("/api/earners", { earners: [...(state?.earners || []), earner] }).then(() => event.target.reset());
};
$("earnerReset").onclick = () => api("/api/earners", { earners: [] });
$("rules").onsubmit = (event) => {
  event.preventDefault();
  api("/api/rules", Object.fromEntries(new FormData(event.target)));
};
$("auditBox").ontoggle = () => { if ($("auditBox").open) loadAudit(); };
$("demoAnswer").onclick = (e) => {
  e.target.blur();
  api("/api/demo/answer", { text: $("demoText").value }).then(() => { $("demoText").value = ""; });
};

// navigator.onLine only reads the adapter state; nothing is sent anywhere.
function network() {
  $("net").textContent = navigator.onLine ? "Network available (not used)" : "Offline: everything still works";
}
window.addEventListener("online", network);
window.addEventListener("offline", network);

function fillDemoDocuments() {
  const docs = info.demo_documents;
  if (!docs) return;
  const form = $("documents").elements;
  form.a_name.value = docs.aadhaar.name;
  form.a_dob.value = docs.aadhaar.dob;
  form.a_gender.value = docs.aadhaar.gender;
  form.a_last4.value = docs.aadhaar.last4;
  form.p_name.value = docs.passbook.name;
}

(async () => {
  network();
  info = await (await fetch("/api/info")).json();
  $("demo").hidden = !info.demo;
  fillDemoDocuments();
  const part = (title, values) => Object.entries(values).map(([name, value]) => {
    const text = value === true ? "installed" : value === false ? "MISSING" : String(value);
    return el("li", { className: value === false ? "missing" : "" },
      el("span", { textContent: `${title} ${name}` }), el("span", { textContent: text }));
  });
  $("speechStatus").replaceChildren(...part("Recognition", info.asr), ...part("Voice", info.tts));
  const rules = await (await fetch("/api/rules")).json();
  for (const input of $("rules").querySelectorAll("input")) input.value = rules[input.name] ?? "";
  connect();
})();
