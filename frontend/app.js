const statusEl = document.getElementById("status");
const micHintEl = document.getElementById("micHint");
const recordBtn = document.getElementById("recordBtn");
const sendBtn = document.getElementById("sendBtn");
const languageSelectEl = document.getElementById("languageSelect");
const handsFreeToggleEl = document.getElementById("handsFreeToggle");
const transcriptEl = document.getElementById("transcript");
const replyTextEl = document.getElementById("replyText");
const audioPlayerEl = document.getElementById("audioPlayer");

/** @type {MediaStream | null} */
let micStream = null;
/** @type {MediaRecorder | null} */
let mediaRecorder = null;
const chunks = [];
/** @type {string} */
let recordedMimeType = "audio/webm";

// Hands-free (VAD) state
let handsFreeEnabled = false;
/** @type {AudioContext | null} */
let audioCtx = null;
/** @type {AnalyserNode | null} */
let analyser = null;
/** @type {MediaStreamAudioSourceNode | null} */
let micSourceNode = null;
let vadTimer = null;
let speaking = false;
let lastVoiceMs = 0;
let busy = false; // sending or playing

// VAD tuning (simple RMS-based)
const VAD_POLL_MS = 60;
const VOICE_THRESHOLD = 0.035; // raise if it triggers too easily; lower if it misses speech
const START_VOICE_MS = 180; // voice must persist this long to start recording
const END_SILENCE_MS = 900; // silence this long ends recording
const MIN_UTTERANCE_MS = 500; // ignore ultra-short blips
let speechStartMs = 0;

function setStatus(msg) {
  statusEl.textContent = msg;
}

function pickRecordingMimeType() {
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
    "audio/mp4;codecs=mp4a.40.2",
  ];
  for (const t of candidates) {
    if (MediaRecorder.isTypeSupported(t)) return t;
  }
  return "";
}

function stopMicTracks() {
  if (micStream) {
    micStream.getTracks().forEach((t) => t.stop());
    micStream = null;
  }
}

function cleanupAudioGraph() {
  try {
    if (micSourceNode) {
      micSourceNode.disconnect();
      micSourceNode = null;
    }
    if (analyser) {
      analyser.disconnect();
      analyser = null;
    }
    if (audioCtx) {
      audioCtx.close();
      audioCtx = null;
    }
  } catch (_e) {
    // Best-effort cleanup
  }
}

function updateRecordButtonUi() {
  const rec = mediaRecorder && mediaRecorder.state === "recording";
  recordBtn.classList.toggle("recording", rec);
  recordBtn.textContent = rec ? "Stop recording" : "Record";
}

/**
 * Stop MediaRecorder and wait until all chunks are available.
 * @returns {Promise<void>}
 */
function stopRecorderAndFlush() {
  return new Promise((resolve) => {
    if (!mediaRecorder || mediaRecorder.state === "inactive") {
      stopMicTracks();
      updateRecordButtonUi();
      resolve();
      return;
    }

    mediaRecorder.addEventListener(
      "stop",
      () => {
        stopMicTracks();
        mediaRecorder = null;
        updateRecordButtonUi();
        resolve();
      },
      { once: true }
    );
    mediaRecorder.stop();
  });
}

async function ensureMicStream() {
  if (micStream) return micStream;
  micStream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  });
  return micStream;
}

function startRecorder() {
  chunks.length = 0;
  const mime = pickRecordingMimeType();
  const options = mime ? { mimeType: mime } : undefined;
  mediaRecorder = new MediaRecorder(micStream, options);
  recordedMimeType = mediaRecorder.mimeType || mime || "audio/webm";

  mediaRecorder.ondataavailable = (e) => {
    if (e.data && e.data.size > 0) chunks.push(e.data);
  };

  mediaRecorder.start();
  updateRecordButtonUi();
}

async function sendCurrentRecording() {
  if (chunks.length === 0) return;
  const blob = new Blob(chunks, { type: recordedMimeType });
  chunks.length = 0;
  if (!blob.size) return;

  const ext = recordedMimeType.includes("mp4") ? "m4a" : "webm";
  const filename = `recording.${ext}`;

  busy = true;
  sendBtn.disabled = true;
  recordBtn.disabled = true;
  setStatus("Working on your reply…");

  transcriptEl.value = "";
  replyTextEl.value = "";

  try {
    const formData = new FormData();
    formData.append("audio", blob, filename);
    if (languageSelectEl && languageSelectEl.value) {
      formData.append("language", languageSelectEl.value);
    }

    const res = await fetch("/voice-chat", {
      method: "POST",
      body: formData,
    });

    if (!res.ok) {
      const text = await res.text();
      throw new Error(text || `Request failed (${res.status})`);
    }

    const data = await res.json();

    transcriptEl.value = data.transcript ?? "";
    replyTextEl.value = data.reply_text ?? "";

    if (data.audio_url) {
      // Prevent feedback loops: pause VAD while we play.
      if (handsFreeEnabled) setStatus("Replying… (listening paused)");
      audioPlayerEl.src = data.audio_url;
      try {
        await audioPlayerEl.play();
      } catch (playErr) {
        console.warn(playErr);
        setStatus("Done. If you do not hear audio, press play on the player below.");
        return;
      }
    }

    setStatus(handsFreeEnabled ? "Listening…" : "Done. Here is what we heard and the reply.");
  } finally {
    busy = false;
    sendBtn.disabled = false;
    recordBtn.disabled = false;
  }
}

function getRms(analyserNode) {
  const buf = new Float32Array(analyserNode.fftSize);
  analyserNode.getFloatTimeDomainData(buf);
  let sum = 0;
  for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
  return Math.sqrt(sum / buf.length);
}

function startVadLoop() {
  if (!handsFreeEnabled) return;
  if (vadTimer) return;
  if (!analyser) return;

  speaking = false;
  lastVoiceMs = 0;
  speechStartMs = 0;

  setStatus("Listening…");

  vadTimer = window.setInterval(async () => {
    if (!handsFreeEnabled) return;
    if (busy) return;
    if (!analyser) return;

    // If the assistant is playing audio, don't listen.
    if (!audioPlayerEl.paused && !audioPlayerEl.ended) return;

    const now = performance.now();
    const rms = getRms(analyser);
    const voiced = rms >= VOICE_THRESHOLD;

    if (voiced) lastVoiceMs = now;

    // Start recording after continuous voice for START_VOICE_MS
    if (!speaking) {
      if (voiced) {
        if (!speechStartMs) speechStartMs = now;
        if (now - speechStartMs >= START_VOICE_MS) {
          speaking = true;
          startRecorder();
          setStatus("Heard you… recording.");
        }
      } else {
        speechStartMs = 0;
      }
      return;
    }

    // We are recording; stop after END_SILENCE_MS of silence.
    if (now - lastVoiceMs >= END_SILENCE_MS) {
      const recordedForMs = now - (speechStartMs || now);
      speaking = false;
      speechStartMs = 0;

      if (mediaRecorder && mediaRecorder.state === "recording") {
        await stopRecorderAndFlush();
      }

      if (recordedForMs >= MIN_UTTERANCE_MS) {
        await sendCurrentRecording();
      } else {
        setStatus("Listening…");
      }
    }
  }, VAD_POLL_MS);
}

async function stopHandsFree() {
  handsFreeEnabled = false;
  if (vadTimer) {
    clearInterval(vadTimer);
    vadTimer = null;
  }
  speaking = false;
  speechStartMs = 0;
  lastVoiceMs = 0;

  try {
    await stopRecorderAndFlush();
  } catch (_e) {
    // ignore
  }

  stopMicTracks();
  cleanupAudioGraph();

  recordBtn.disabled = false;
  sendBtn.disabled = false;
  setStatus("Hands‑free off. Tap Record, speak, then Send.");
}

async function startHandsFree() {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    setStatus("Your browser does not support microphone recording.");
    return;
  }

  handsFreeEnabled = true;
  recordBtn.disabled = true;
  sendBtn.disabled = true;

  await ensureMicStream();

  // Build an audio graph for simple RMS VAD.
  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  micSourceNode = audioCtx.createMediaStreamSource(micStream);
  analyser = audioCtx.createAnalyser();
  analyser.fftSize = 2048;
  micSourceNode.connect(analyser);

  startVadLoop();
}

recordBtn.addEventListener("click", async () => {
  try {
    if (handsFreeEnabled) {
      setStatus("Hands‑free is ON. Turn it off to use Record/Send.");
      return;
    }
    if (mediaRecorder && mediaRecorder.state === "recording") {
      await stopRecorderAndFlush();
      setStatus("Recording stopped. Tap Send to get a reply, or Record again.");
      return;
    }

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus("Your browser does not support microphone recording.");
      return;
    }

    await ensureMicStream();
    startRecorder();
    updateRecordButtonUi();
    setStatus("Recording… tap Send when you are finished speaking.");
  } catch (err) {
    console.error(err);
    stopMicTracks();
    cleanupAudioGraph();
    mediaRecorder = null;
    updateRecordButtonUi();
    setStatus(
      "Could not use the microphone. Check permissions, or use this page on http://localhost (HTTPS may be required except on localhost)."
    );
  }
});

sendBtn.addEventListener("click", async () => {
  if (handsFreeEnabled) {
    setStatus("Hands‑free is ON. It will send automatically when you stop speaking.");
    return;
  }
  await stopRecorderAndFlush();

  if (chunks.length === 0) {
    setStatus("Nothing recorded yet. Tap Record, speak, then Send.");
    return;
  }

  try {
    await sendCurrentRecording();
  } catch (err) {
    console.error(err);
    setStatus("Sorry—something went wrong. Please try again.");
  }
});

if (!window.isSecureContext && window.location.hostname !== "localhost" && window.location.hostname !== "127.0.0.1") {
  micHintEl.textContent =
    "Microphone access usually requires HTTPS. For testing, open this app at http://127.0.0.1:8000";
}

if (handsFreeToggleEl) {
  handsFreeToggleEl.addEventListener("change", async () => {
    if (handsFreeToggleEl.checked) {
      try {
        await startHandsFree();
      } catch (e) {
        console.error(e);
        handsFreeToggleEl.checked = false;
        await stopHandsFree();
        setStatus("Could not start hands‑free mode. Check microphone permissions.");
      }
    } else {
      await stopHandsFree();
    }
  });
}
