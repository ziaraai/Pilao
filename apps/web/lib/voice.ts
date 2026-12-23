/**
 * The voice of the assistant (ADR-071): the sound of a question brought to what the server
 * reads, and what is said when the microphone does not answer. The sound leaves the device only
 * when the person sends it; it is kept nowhere.
 */

export const RATE = 16_000; // samples per second, one channel: enough for a voice
export const LONGEST = 60; // seconds: the question is then sent as it is
export const BARS = 28; // of the wave

/** A WAV file of 16-bit samples, from sound between -1 and 1. */
export function toWav(samples: Float32Array): ArrayBuffer {
  const out = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const word = (at: number, text: string) =>
    [...text].forEach((c, i) => out.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF");
  out.setUint32(4, 36 + samples.length * 2, true);
  word(8, "WAVEfmt ");
  out.setUint32(16, 16, true);
  out.setUint16(20, 1, true); // plain samples
  out.setUint16(22, 1, true); // one channel
  out.setUint32(24, RATE, true);
  out.setUint32(28, RATE * 2, true);
  out.setUint16(32, 2, true);
  out.setUint16(34, 16, true);
  word(36, "data");
  out.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, i) => {
    const s = Math.max(-1, Math.min(1, sample));
    out.setInt16(44 + i * 2, s < 0 ? s * 32768 : s * 32767, true);
  });
  return out.buffer as ArrayBuffer;
}

const WINDOW = RATE / 20; // 50 ms
const LOUD = 0.008; // well above the hiss of a room, well below a low voice
const ENOUGH = 4; // windows: two tenths of a second

/** Something was said: a transcription of silence invents sentences. */
export function audible(samples: Float32Array): boolean {
  let loud = 0;
  for (let at = 0; at + WINDOW <= samples.length; at += WINDOW) {
    let sum = 0;
    for (let i = at; i < at + WINDOW; i++) sum += samples[i] ** 2;
    if (Math.sqrt(sum / WINDOW) >= LOUD && ++loud >= ENOUGH) return true;
  }
  return false;
}

/** What the microphone recorded (in the browser's own format), as the WAV of a question; null
 * when nothing was said. */
export async function question(recorded: Blob): Promise<Blob | null> {
  // decoding in a context of 16 kHz brings the sound to that rate, whatever the microphone's
  const context = new OfflineAudioContext(1, 1, RATE);
  const sound = await context.decodeAudioData(await recorded.arrayBuffer());
  const one = new Float32Array(Math.min(sound.length, LONGEST * RATE));
  for (let c = 0; c < sound.numberOfChannels; c++) {
    const channel = sound.getChannelData(c);
    for (let i = 0; i < one.length; i++)
      one[i] += channel[i] / sound.numberOfChannels;
  }
  return audible(one) ? new Blob([toWav(one)], { type: "audio/wav" }) : null;
}

/** This browser can record (a secure page, a recent browser). */
export function canRecord(): boolean {
  return (
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof MediaRecorder !== "undefined" &&
    typeof OfflineAudioContext !== "undefined"
  );
}

export function microphoneProblem(err: unknown): string {
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "Le micro est bloqué. Autorisez-le pour ce site dans votre navigateur, puis réessayez.";
  if (name === "NotFoundError") return "Aucun micro trouvé sur cet appareil.";
  return "Le micro ne répond pas : une autre application l'utilise peut-être.";
}

// ---------- while listening --------------------------------------------------------------------

export function clock(seconds: number): string {
  const s = Math.floor(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** The levels of the wave with a new one, between 0 and 1. */
export function levels(before: number[], next: number, count = BARS): number[] {
  const all = [...before, next].slice(-count);
  return [...Array<number>(count - all.length).fill(0), ...all];
}

// ---------- the voice turned off ---------------------------------------------------------------

const KEY = "pilao_assistant_voice";

export function voiceMuted(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "off";
  } catch {
    return false;
  }
}

export function setVoiceMuted(muted: boolean): void {
  try {
    if (muted) window.localStorage.setItem(KEY, "off");
    else window.localStorage.removeItem(KEY);
  } catch {
    // no storage: until the page is left
  }
}
