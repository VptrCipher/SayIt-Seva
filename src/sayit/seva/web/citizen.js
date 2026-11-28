// Display only. Audio and recording are handled by the operator screen on the
// same computer, so the citizen never has to touch anything.
const $ = (id) => document.getElementById(id);
let lastTurn = -1;
let markTimer = null;

function show(state) {
  document.documentElement.lang = state.lang;
  $("icon").textContent = state.icon;
  $("question").textContent = state.question || (state.lang === "kn" ? "ನಮಸ್ಕಾರ" : "नमस्ते");
  $("value").textContent = state.value || "";
  if (state.turn !== lastTurn && state.mark) {
    $("mark").textContent = state.mark === "yes" ? "✓" : "✗";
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
      $("level").classList.toggle("rec", message.recording);
      $("level").firstElementChild.style.width = `${Math.round(message.value * 100)}%`;
    }
  };
  socket.onclose = () => setTimeout(connect, 1000);
}
connect();
