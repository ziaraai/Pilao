/**
 * The conversation in real time (ADR-073): ElevenLabs listens and speaks, Pilao answers it from
 * the server. Here, what happens in the page between the first word and the last: whose turn it
 * is, when an answer has come, when nobody is there any more. No provider, no screen.
 */
import type { Turn } from "@/lib/assistant";
import { goodbye } from "@/lib/voice";

/** What the server gives to open one conversation, once. */
export type LiveTicket = {
  id: string;
  conversation_id: string;
  transport: "room" | "webrtc" | "websocket"; // a room: LiveKit (ADR-094)
  ticket: string;
  address: string; // of LiveKit
};

/** What the page asks the server for, once a first way has failed. */
export type Way = "elevenlabs" | "websocket";

/** Opened, then over before a word was understood: the page never does that by itself, so the
 * sound did not work (a network, the account of the operator). */
export function neverWorked(why: LiveEnd, heard: boolean): boolean {
  return (
    why === "unavailable" || (!heard && (why === "lost" || why === "hung up"))
  );
}

/** What to try after a conversation in real time: ElevenLabs when LiveKit fails, even in the
 * middle of a sentence; the plain line when a network lets nothing else through; then « none »,
 * the voice that takes turns. Null: it is over, and nothing is wrong. */
export function wayAfter(
  way: LiveTicket["transport"],
  why: LiveEnd,
  heard: boolean,
): Way | "none" | null {
  if (way === "room" && why === "lost") return "elevenlabs";
  if (!neverWorked(why, heard)) return null;
  return way === "room"
    ? "elevenlabs"
    : way === "webrtc"
      ? "websocket"
      : "none";
}

/** The conversation as Pilao wrote it down: this is what the window shows. */
export type LiveState = {
  turn: number; // how many times something was asked
  entries: Turn[];
  answer: { id: string; open: string | null; changed: boolean } | null; // to the last question
  pending: boolean; // something started is not over
  problem: string | null; // why there is none
};

/** The sound, once connected. */
export type Line = {
  level: () => number; // of the microphone, 0 to 1
  volume: (level: number) => void; // of Pilao's voice
  end: () => void;
};

/** What the voice provider tells during a conversation. */
export type Told = {
  heard: (text: string) => void; // the person has finished a sentence
  speaks: (yes: boolean) => void; // Pilao's voice
  voice: (yes: boolean) => void; // somebody is speaking to the microphone, or not
  over: (lost: boolean, why?: string) => void; // hung up, or the connection is lost
};

export type LivePhase = "on" | "thinking" | "reading";
export type LiveEnd =
  | "left" // by the person, or the page is gone
  | "goodbye"
  | "hung up"
  | "nobody"
  | "long"
  | "lost"
  | "unavailable"; // never opened: the other voice can take over

export type LiveView = {
  phase: (phase: LivePhase) => void;
  level: (level: number) => void;
  heard: (text: string) => void;
  answered: (state: LiveState) => void;
};

const EVERY = 80; // ms between two levels of the wave
const ASK_EVERY = 700; // ms between two looks at what Pilao wrote down
const FOLLOW = 4000; // ms: after a word, on either side, something may have been asked
const NOTHING_ASKED = 10_000; // ms: what was heard was no question (a cough, a noise)
const NO_ANSWER = 60_000; // ms: asked, and dropped on the way
const BREATH = 500; // ms: a silence between two sentences of Pilao is not the end of its turn
const CONNECTING = 8_000; // ms: there may be a second way in to try
const PATIENCE = 20_000; // ms without a word: nobody is there, and every minute is paid
// a little before the provider hangs up by itself (15 minutes)
const LONGEST = 14.8 * 60_000;

const wait = (ms: number) => new Promise((done) => setTimeout(done, ms));

/** What can be done to a conversation that goes on. */
export type LiveTalk = {
  over: Promise<LiveEnd>;
  trouble: () => string; // why it did not open or was cut: for the operator, never on the page
  hush: () => void; // Pilao stops talking; the person speaks when they like
  mute: (muted: boolean) => void;
};

/**
 * One conversation, from the ticket to the end. `connect` opens the sound; `read` gives what
 * Pilao wrote down. What the provider hears only tells when to look: the answers, their cards
 * and the screen to open come from Pilao alone.
 */
export function liveTalk(
  connect: (told: Told) => Promise<Line>,
  read: () => Promise<LiveState>,
  view: LiveView,
  signal: AbortSignal,
  muted: boolean,
): LiveTalk {
  let line: Line | null = null;
  let ended = false;
  let trouble = "";
  let finish: (why: LiveEnd) => void = () => undefined;
  const over = new Promise<LiveEnd>((done) => (finish = done));
  let timer: ReturnType<typeof setInterval> | undefined;

  let speaking = false;
  let silent: number | null = null; // since when Pilao's voice stopped
  let hushed = false;
  let waiting = false; // for the answer to something that was heard
  let known = 0; // questions whose answer is on the screen
  let last = 0; // when something was last heard or said
  let following = false;
  let quiet = 0;
  let someone = false;
  let hears = false; // the provider does tell when somebody speaks

  function end(why: LiveEnd) {
    if (ended) return;
    ended = true;
    clearInterval(timer);
    signal.removeEventListener("abort", leave);
    line?.end();
    finish(why);
  }
  const leave = () => end("left");

  let shown: LivePhase | null = null;
  function show() {
    const phase = speaking && !hushed ? "reading" : waiting ? "thinking" : "on";
    if (ended || !line || phase === shown) return;
    shown = phase;
    view.phase(phase);
  }

  const loud = () => line?.volume(muted || hushed ? 0 : 1);
  function stopped() {
    speaking = hushed = false;
    silent = null;
    loud();
  }

  /** Looks at what Pilao wrote down until the last question has its answer. */
  async function follow() {
    last = performance.now();
    if (following) return;
    following = true;
    while (!ended && (waiting || performance.now() - last < FOLLOW)) {
      await wait(ASK_EVERY);
      const state = ended ? null : await read().catch(() => null);
      if (ended) break;
      const asked = (state?.turn ?? known) > known;
      if (state && asked && (state.answer || state.problem !== null)) {
        known = state.turn;
        waiting = false;
        view.answered(state);
      } else if (
        performance.now() - last >
        (asked || !state ? NO_ANSWER : NOTHING_ASKED)
      ) {
        known = state?.turn ?? known;
        waiting = false;
      } else waiting ||= asked;
      show();
    }
    following = false;
  }

  const told: Told = {
    heard(text) {
      if (ended || !/[\p{L}\p{N}]/u.test(text)) return;
      if (goodbye(text)) return end("goodbye");
      view.heard(text);
      waiting = true;
      stopped();
      show();
      void follow();
    },
    speaks(yes) {
      silent = yes ? null : performance.now();
      if (!yes) return;
      speaking = true;
      loud(); // its player may have just been made
      show();
      void follow();
    },
    voice(yes) {
      hears = true;
      someone = yes;
      if (yes) quiet = 0;
    },
    over(lost, why) {
      trouble = why ?? "";
      end(lost ? "lost" : "hung up");
    },
  };

  async function run() {
    if (signal.aborted) return end("left");
    signal.addEventListener("abort", leave);
    const opening = connect(told);
    // too late, or no longer wanted: the microphone is given back
    opening.then(
      (late) => ended && late.end(),
      () => undefined,
    );
    const opened = await Promise.race([
      opening.catch((err: unknown) => {
        trouble = err instanceof Error ? err.message : String(err);
        return null;
      }),
      wait(CONNECTING).then(() => {
        trouble ||= `rien après ${CONNECTING / 1000} secondes`;
        return null;
      }),
    ]);
    if (ended) return;
    if (!opened) return end("unavailable");
    line = opened;
    loud();
    const began = performance.now();
    let before = began;
    show();
    timer = setInterval(() => {
      const at = performance.now();
      if (silent !== null && at - silent > BREATH) {
        stopped();
        show();
      }
      const idle = !someone && !speaking && !waiting;
      quiet = idle ? quiet + at - before : 0;
      before = at;
      view.level(opened.level());
      if (hears && quiet > PATIENCE) end("nobody");
      else if (at - began > LONGEST) end("long");
    }, EVERY);
  }
  void run();

  return {
    over,
    trouble: () => trouble,
    hush() {
      hushed = speaking;
      loud();
      show();
    },
    mute(next) {
      muted = next;
      loud();
    },
  };
}
