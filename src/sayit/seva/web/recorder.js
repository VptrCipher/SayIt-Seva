// Push-to-talk. The microphone is open only while the key or button is held.
function encodeWav(chunks, rate) {
  const length = chunks.reduce((n, c) => n + c.length, 0);
  const view = new DataView(new ArrayBuffer(44 + length * 2));
  const text = (at, s) => [...s].forEach((ch, i) => view.setUint8(at + i, ch.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + length * 2, true); text(8, "WAVE");
  text(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
  view.setUint16(22, 1, true); view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  text(36, "data"); view.setUint32(40, length * 2, true);
  let at = 44;
  for (const chunk of chunks) {
    for (const sample of chunk) {
      view.setInt16(at, Math.max(-1, Math.min(1, sample)) * 32767, true);
      at += 2;
    }
  }
  return new Blob([view], { type: "audio/wav" });
}

class Recorder {
  constructor(onLevel, onLive) {
    this.onLevel = onLevel;
    this.onLive = onLive; // the first sound has arrived: safe to speak
    this.held = false;
    this.session = null;
  }

  async start() {
    if (this.held) return;
    this.held = true;
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, autoGainControl: false, noiseSuppression: false, echoCancellation: true },
    });
    const context = new AudioContext();
    // A same-origin file: the content security policy blocks blob: scripts.
    await context.audioWorklet.addModule("/static/tap-worklet.js");
    const session = { stream, context, chunks: [] };
    const node = new AudioWorkletNode(context, "tap");
    node.port.onmessage = ({ data }) => {
      // Packets still queued after release must not be kept or shown.
      if (session.closed) return;
      if (!session.chunks.length && this.held) this.onLive();
      session.chunks.push(data);
      let sum = 0;
      for (const s of data) sum += s * s;
      this.onLevel(Math.min(1, Math.sqrt(sum / data.length) * 6), true);
    };
    context.createMediaStreamSource(stream).connect(node);
    this.session = session;
    if (!this.held) this.release(session); // key let go while the mic was opening
  }

  release(session) {
    session.closed = true;
    session.stream.getTracks().forEach((t) => t.stop());
    session.context.close();
    this.onLevel(0, false);
  }

  // Returns the clip, or null if nothing was captured.
  stop() {
    if (!this.held) return null;
    this.held = false;
    const session = this.session;
    this.session = null;
    if (!session) return null;
    this.release(session);
    const blob = session.chunks.length ? encodeWav(session.chunks, session.context.sampleRate) : null;
    session.chunks.length = 0;
    return blob;
  }

  cancel() {
    this.held = false;
    if (this.session) {
      this.session.chunks.length = 0;
      this.release(this.session);
      this.session = null;
    }
  }
}
