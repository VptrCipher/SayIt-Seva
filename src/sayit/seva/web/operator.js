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
  $("level").value = value;
  if (socket && socket.readyState === 1) {
    socket.send(JSON.stringify({ type: "level", value, recording }));
  }
}
const recorder = new Recorder(sendLevel);

function micState(text, recording = false) {
  $("ptt").textContent = text;
  $("ptt").classList.toggle("rec", recording);
  $("mic").classList.toggle("rec", recording);
}

async function press() {
  if (recorder.held || upload || !state || !state.listening) return;
  stopAudio();
  micState("Recording", true);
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
window.addEventListener("blur", () => { if (recorder.held) cancel(); });

// ---------- rendering ----------
const CHIP = { "typed by operator": "typed", confirmed: "confirmed", heard: "heard" };
const chip = (status) => el("span", { className: `chip ${CHIP[status] || ""}`, textContent: status });

function typeButton(field) {
  return el("button", {
    textContent: "Type value instead",
    onclick: () => {
      const value = window.prompt(`${field.label}: type the value`);
      if (value !== null) api("/api/type", { field: field.id, value }).catch(() => {});
    },
  });
}

function renderFields() {
  const editable = state.phase !== "idle";
  $("fields").replaceChildren(...state.fields.map((field) => {
    const value = el("td", {}, field.value || "-");
    if (field.note) value.append(el("div", { className: "note", textContent: field.note }));
    const button = typeButton(field);
    button.disabled = !editable || (field.id !== "phone" && !!state.reference) || !!state.shared_to;
    const label = el("td", { textContent: field.label });
    if (state.current === field.id) label.style.fontWeight = "700";
    return el("tr", {}, label, value, el("td", {}, chip(field.status)), el("td", {}, button));
  }));
}

function renderChecks() {
  const shown = state.checks.filter((c) => c.result !== "not_available");
  if (!state.documents) {
    $("checks").textContent = "No documents entered yet.";
  } else {
    const cards = shown.filter((c) => c.result !== "match").map((c) =>
      el("div", { className: `card ${c.result}` },
        el("b", { textContent: `${c.result === "mismatch" ? "Mismatch" : "Possible match, please check"}: ${c.attribute} ` }),
        el("div", { textContent: `${c.a_source}: ${c.a} | ${c.b_source}: ${c.b}` })));
    const matched = shown.filter((c) => c.result === "match").map((c) => `${c.attribute} (${c.a_source}/${c.b_source})`);
    $("checks").replaceChildren(...cards,
      el("div", { textContent: matched.length ? `Match: ${matched.join(", ")}` : "No matching pairs." }));
  }
  $("decide").hidden = state.phase !== "decide";
}

function renderIncome() {
  const income = state.income;
  if (!income) { $("income").textContent = "Needs daily earnings, days and months."; return; }
  const screening = income.screening;
  const lines = [...income.formula.map((t) => el("div", { textContent: t })), el("p", { textContent: screening.message })];
  if (screening.label) {
    lines.push(el("div", { textContent: `Source: ${screening.source} · effective ${screening.effective_date}` }));
    lines.push(el("b", { textContent: screening.label }));
  }
  $("income").replaceChildren(...lines);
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
  $("transcript").textContent = state.transcript || "-";
  $("saying").textContent = state.speech.items.map((i) => i.text).join(" ") || "Press Start when the citizen is ready.";
  $("language").value = state.lang;
  $("start").hidden = state.phase !== "idle";
  $("retry").hidden = state.phase !== "operator_help";
  $("resume").hidden = state.phase !== "paused";
  $("skip").hidden = !(state.reference && !state.shared_to && state.phase !== "done");
  $("help").textContent = state.help ? `Operator help needed: ${state.help}` : "";
  $("help").hidden = !state.help;
  if (state.error) showError(state.error);
  $("masked").textContent = state.documents ? state.documents.aadhaar.masked : "";
  $("docStatus").replaceChildren(...state.document_status.map((d) =>
    el("span", {}, `${d.field} `, chip(d.status))));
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
  socket.onclose = () => setTimeout(connect, 1000);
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
  $("net").className = `pill ${navigator.onLine ? "on" : "off"}`;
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
  const part = (title, values) => `${title}: ${Object.entries(values).map(([k, v]) => `${k} ${v === true ? "installed" : v === false ? "MISSING" : v}`).join("; ")}`;
  $("speechStatus").textContent = `${part("Recognition", info.asr)}. ${part("Voice", info.tts)}.`;
  const rules = await (await fetch("/api/rules")).json();
  for (const input of $("rules").querySelectorAll("input")) input.value = rules[input.name] ?? "";
  connect();
})();
