/**
 * The voice of the assistant (ADR-071, ADR-072): the end of what a person says, the sound of a
 * question brought to what the server reads, and what is shown when the microphone does not
 * answer. The sound leaves the device once something was said; it is kept nowhere. In real time
 * (ADR-073, lib/live.ts) it leaves as it is said, until the conversation is over.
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

/** This browser can hold a conversation in real time (ADR-073). */
export function canTalk(): boolean {
  return (
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof RTCPeerConnection !== "undefined"
  );
}

export function microphoneProblem(err: unknown): string {
  const name = err instanceof DOMException ? err.name : "";
  if (name === "NotAllowedError" || name === "SecurityError")
    return "Le micro est bloqué. Autorisez-le pour ce site dans votre navigateur, puis réessayez.";
  if (name === "NotFoundError") return "Aucun micro trouvé sur cet appareil.";
  return "Le micro ne répond pas : une autre application l'utilise peut-être.";
}

// ---------- the end of a turn ------------------------------------------------------------------

const PAUSE = 1.2; // seconds of silence after the words: it is the assistant's turn
const PATIENCE = 8; // seconds without a word: nobody is there
const SPOKEN = 0.25; // seconds: less is a door, a cough
const ROOM = 40; // the last levels kept: the quietest is the sound of the room
const NOISIEST = 0.02; // a room louder than that is somebody talking since the first moment

/** What was heard since the microphone opened for this turn. */
export type Ear = {
  room: number[];
  spoken: number; // seconds of voice
  quiet: number; // seconds since the last word
  past: number;
};
export const NOT_YET: Ear = { room: [], spoken: 0, quiet: 0, past: 0 };

/** The ear after a new level (0 to 1) that lasted `seconds`. */
export function hears(ear: Ear, level: number, seconds: number): Ear {
  const room = [...ear.room, level].slice(-ROOM);
  const floor = Math.min(NOISIEST, ...room);
  // the end of a word is lower than its start
  const voice =
    Math.max(LOUD, floor * 3) * (ear.spoken && !ear.quiet ? 0.7 : 1);
  const loud = level >= voice;
  return {
    room,
    spoken: ear.spoken + (loud ? seconds : 0),
    quiet: loud ? 0 : ear.quiet + seconds,
    past: ear.past + seconds,
  };
}

/** The person has finished, or nobody spoke; null while it goes on. */
export function ending(ear: Ear): "said" | "nobody" | null {
  const close = 1e-6;
  if (ear.spoken >= SPOKEN - close)
    return ear.quiet >= PAUSE - close ? "said" : null;
  return ear.past >= PATIENCE - close ? "nobody" : null;
}

const LAST_WORDS = new Set([
  "stop",
  "arrete",
  "arrete toi",
  "termine",
  "merci",
  "merci au revoir",
  "au revoir",
  "c est tout",
  "merci c est tout",
  "non c est tout",
  "non merci c est tout",
  "c est tout merci",
  "c est bon merci",
]);

/** The conversation is over: nothing to ask the assistant. */
export function goodbye(text: string): boolean {
  const words = text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z]+/g, " ")
    .trim();
  return LAST_WORDS.has(words);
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
