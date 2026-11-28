// Display only. Audio and recording are handled by the operator screen on the
// same computer, so the citizen never has to touch anything.
const $ = (id) => document.getElementById(id);
const TONE = { mismatch: "warn", done: "good" };
let lastTurn = -1;
let markTimer = null;

function show(state) {
  document.documentElement.lang = state.lang;
  $("icon").setAttribute("href", `#${state.icon}`);
  $("emblem").className = `emblem ${TONE[state.icon] || ""}`;
  const question = state.question || (state.lang === "kn" ? "ನಮಸ್ಕಾರ" : "नमस्ते");
  $("question").textContent = question;
  $("question").classList.toggle("long", question.length > 60);
  $("value").textContent = state.value || "";
  if (state.turn !== lastTurn && state.mark) {
    $("markIcon").setAttribute("href", state.mark === "yes" ? "#done" : "#no");
    $("mark").className = `mark ${state.mark}`;
    $("mark").hidden = false;
    clearTimeout(markTimer);
    markTimer = setTimeout(() => { $("mark").hidden = true; }, 1100);
  }
  lastTurn = state.turn;
}

function connect() {
  const socket = new WebSocket(`ws://${location.host}/ws/citizen`);
  socket.onmessage = ({ data }) => {
    const message = JSON.parse(data);
    if (message.type === "citizen") show(message.state);
    if (message.type === "level") {
      $("meter").classList.toggle("rec", message.recording);
      const value = Math.min(1, Math.max(0, message.value));
      $("level").style.transform = `scaleX(${value})`;
    }
  };
  socket.onclose = () => setTimeout(connect, 1000);
}
connect();
