import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  liveTalk,
  neverWorked,
  wayAfter,
  type LiveState,
  type Line,
  type Told,
} from "./live";

const NOTHING: LiveState = {
  turn: 0,
  entries: [],
  answer: null,
  pending: false,
  problem: null,
};
const answer = (turn: number, open: string | null = null): LiveState => ({
  turn,
  entries: [
    { kind: "user", text: `question ${turn}`, cards: [] },
    { id: `a${turn}`, kind: "assistant", text: `réponse ${turn}`, cards: [] },
  ],
  answer: { id: `a${turn}`, open, changed: false },
  pending: false,
  problem: null,
});

function conversation(muted = false) {
  const seen: string[] = [];
  const volumes: number[] = [];
  const leave = new AbortController();
  const about = {
    state: NOTHING as LiveState | null,
    told: null as unknown as Told,
    open: null as unknown as (line: Line | null) => void,
    ends: 0,
    reads: 0,
  };
  const line: Line = {
    level: () => 0.5,
    volume: (v) => volumes.push(v),
    end: () => (about.ends += 1),
  };
  const talk = liveTalk(
    (told) =>
      new Promise((done, failed) => {
        about.told = told;
        about.open = (l) => (l ? done(l) : failed(new Error("no")));
      }),
    async () => {
      about.reads += 1;
      if (!about.state) throw new Error("cut");
      return about.state;
    },
    {
      phase: (p) => seen.push(p),
      level: () => undefined,
      heard: (t) => seen.push(`« ${t} »`),
      answered: (s) => seen.push(s.answer?.id ?? `! ${s.problem}`),
    },
    leave.signal,
    muted,
  );
  let end: string | null = null;
  void talk.over.then((why) => (end = why));
  const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms);
  return {
    ...talk,
    about,
    line,
    seen,
    volumes,
    leave,
    pass,
    end: () => end,
    async start() {
      about.open(line);
      await pass(0);
    },
  };
}

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

describe("une conversation en temps réel", () => {
  it("écoute, cherche, montre la réponse de Pilao, la dit, puis écoute encore", async () => {
    const t = conversation();
    await t.start();
    expect(t.seen).toEqual(["on"]);
    t.about.told.heard("question 1");
    await t.pass(700);
    t.about.state = { ...NOTHING, turn: 1 };
    await t.pass(2100);
    expect(t.seen).toEqual(["on", "« question 1 »", "thinking"]);
    t.about.state = answer(1);
    await t.pass(700);
    t.about.told.speaks(true);
    expect(t.seen.slice(3)).toEqual(["a1", "on", "reading"]);
    await t.pass(3000);
    t.about.told.speaks(false);
    await t.pass(200); // between two sentences
    t.about.told.speaks(true);
    await t.pass(1000);
    expect(t.seen.length).toBe(6);
    t.about.told.speaks(false);
    await t.pass(600);
    expect(t.seen.slice(6)).toEqual(["on"]);
    // nothing asked any more: Pilao's server is left alone
    await t.pass(5000);
    const reads = t.about.reads;
    await t.pass(5000);
    expect(t.about.reads).toBe(reads);
    expect(t.end()).toBeNull();
  });

  it("« Je regarde. » n'est pas la réponse", async () => {
    const t = conversation();
    await t.start();
    t.about.told.heard("question 1");
    t.about.state = { ...NOTHING, turn: 1 };
    t.about.told.speaks(true);
    await t.pass(900);
    t.about.told.speaks(false);
    await t.pass(600);
    expect(t.seen).toEqual([
      "on",
      "« question 1 »",
      "thinking",
      "reading",
      "thinking",
    ]);
  });

  it("on coupe Pilao en parlant : la nouvelle question a sa réponse", async () => {
    const t = conversation();
    await t.start();
    t.about.told.heard("question 1");
    t.about.state = answer(1);
    await t.pass(700);
    t.about.told.speaks(true);
    await t.pass(1000);
    t.about.told.heard("question 2");
    expect(t.seen.slice(-2)).toEqual(["« question 2 »", "thinking"]);
    await t.pass(700); // the server has not heard it yet: the answer before is not shown twice
    expect(t.seen.filter((x) => x === "a1").length).toBe(1);
    t.about.state = answer(2);
    await t.pass(700);
    expect(t.seen.slice(-2)).toEqual(["a2", "on"]);
  });

  it("une question complétée pendant que sa première réponse arrivait", async () => {
    const t = conversation();
    await t.start();
    t.about.told.heard("question 1");
    await t.pass(600);
    t.about.told.heard("et aussi");
    t.about.state = answer(1); // asked before the words that were added
    await t.pass(200);
    t.about.state = answer(2);
    await t.pass(1500);
    expect(t.seen).toContain("a2");
  });

  it("une réponse impossible est montrée, la conversation continue", async () => {
    const t = conversation();
    await t.start();
    t.about.told.heard("question 1");
    t.about.state = { ...NOTHING, turn: 1, problem: "Budget atteint." };
    await t.pass(700);
    expect(t.seen.slice(-2)).toEqual(["! Budget atteint.", "on"]);
    expect(t.end()).toBeNull();
  });

  it("un bruit pris pour une phrase, ou une question perdue, ne bloquent rien", async () => {
    const t = conversation();
    await t.start();
    t.about.told.heard("...");
    expect(t.seen).toEqual(["on"]);
    t.about.told.heard("euh");
    await t.pass(11_000);
    expect(t.seen.at(-1)).toBe("on");
    t.about.told.heard("question 1");
    t.about.state = { ...NOTHING, turn: 1 };
    await t.pass(50_000);
    expect(t.seen.at(-1)).toBe("thinking");
    await t.pass(12_000);
    expect(t.seen.at(-1)).toBe("on");
    t.about.state = null; // the server cannot be reached
    t.about.told.heard("question 2");
    await t.pass(62_000);
    expect(t.seen.at(-1)).toBe("on");
  });

  it("personne ne parle : fermée après 20 secondes, jamais au milieu d'une longue phrase", async () => {
    const t = conversation();
    await t.start();
    t.about.told.voice(true);
    await t.pass(40_000);
    expect(t.end()).toBeNull();
    t.about.told.voice(false);
    await t.pass(19_000);
    expect(t.end()).toBeNull();
    await t.pass(1500);
    expect(t.end()).toBe("nobody");
    expect(t.about.ends).toBe(1);
  });

  it("une télévision allumée : fermée avant 15 minutes", async () => {
    const t = conversation();
    await t.start();
    t.about.told.voice(true);
    await t.pass(14.9 * 60_000);
    expect(t.end()).toBe("long");
  });

  it("« merci, au revoir », la croix, le micro raccroché, la connexion perdue", async () => {
    const said = conversation();
    await said.start();
    said.about.told.heard("Merci, au revoir.");
    await said.pass(0);
    expect(said.end()).toBe("goodbye");
    expect(said.seen).toEqual(["on"]);

    const cross = conversation();
    await cross.start();
    cross.leave.abort();
    cross.about.told.over(false); // comes after, by itself
    await cross.pass(0);
    expect([cross.end(), cross.about.ends]).toEqual(["left", 1]);

    for (const [lost, why] of [
      [true, "lost"],
      [false, "hung up"],
    ] as const) {
      const t = conversation();
      await t.start();
      t.about.told.over(lost);
      await t.pass(0);
      expect(t.end()).toBe(why);
    }
  });

  it("jamais ouverte : l'autre voix prend la suite, et le micro est rendu s'il s'ouvre trop tard", async () => {
    const refused = conversation();
    refused.about.open(null);
    await refused.pass(0);
    expect([refused.end(), refused.trouble()]).toEqual(["unavailable", "no"]);

    const slow = conversation();
    await slow.pass(8_100);
    expect([slow.end(), slow.seen]).toEqual(["unavailable", []]);
    expect(slow.trouble()).toBe("rien après 8 secondes");
    slow.about.open(slow.line);
    await slow.pass(0);
    expect(slow.about.ends).toBe(1);

    const left = conversation();
    left.leave.abort();
    await left.pass(0);
    left.about.open(left.line);
    await left.pass(0);
    expect([left.end(), left.about.ends]).toEqual(["left", 1]);
  });

  it("coupée avant le premier mot compris : le son n'a pas marché", async () => {
    const t = conversation();
    await t.start();
    t.about.told.over(false, "quota exceeded");
    await t.pass(0);
    expect([t.end(), t.trouble()]).toEqual(["hung up", "quota exceeded"]);
    expect(neverWorked("hung up", false)).toBe(true);
    expect(neverWorked("lost", false)).toBe(true);
    expect(neverWorked("unavailable", false)).toBe(true);
    // said goodbye by Pilao, or lost in the middle: it did work
    expect(neverWorked("hung up", true)).toBe(false);
    expect(neverWorked("lost", true)).toBe(false);
    expect(neverWorked("nobody", false)).toBe(false);
  });

  it("la voix coupée, et une réponse interrompue par le bouton", async () => {
    const t = conversation(true);
    await t.start();
    expect(t.volumes).toEqual([0]);
    t.mute(false);
    t.about.told.speaks(true);
    t.hush();
    expect(t.volumes).toEqual([0, 1, 1, 0]);
    expect(t.seen.at(-1)).toBe("on");
    t.about.told.speaks(false);
    await t.pass(600);
    expect(t.volumes.at(-1)).toBe(1); // the next answer is heard
  });
});

describe("un autre chemin quand la voix ne passe pas", () => {
  it("va de LiveKit à ElevenLabs, puis à une ligne simple, puis à la voix de secours", () => {
    expect(wayAfter("room", "unavailable", false)).toBe("elevenlabs");
    expect(wayAfter("webrtc", "unavailable", false)).toBe("websocket");
    expect(wayAfter("webrtc", "lost", false)).toBe("websocket");
    expect(wayAfter("websocket", "unavailable", false)).toBe("none");
  });

  it("reprend avec ElevenLabs une conversation que LiveKit a coupée", () => {
    expect(wayAfter("room", "lost", true)).toBe("elevenlabs");
    expect(wayAfter("room", "hung up", false)).toBe("elevenlabs");
    // ElevenLabs' own, cut in the middle, is told to the person: as before
    expect(wayAfter("webrtc", "lost", true)).toBeNull();
  });

  it("ne cherche rien d'autre quand la conversation est finie", () => {
    for (const why of ["left", "goodbye", "nobody", "long"] as const)
      expect(wayAfter("room", why, false)).toBeNull();
    expect(wayAfter("room", "hung up", true)).toBeNull();
  });
});
