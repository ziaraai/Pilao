import { afterEach, describe, expect, it, vi } from "vitest";

import {
  audible,
  clock,
  ending,
  goodbye,
  hears,
  levels,
  microphoneProblem,
  NOT_YET,
  setVoiceMuted,
  toWav,
  voiceMuted,
} from "./voice";

const tone = (seconds: number, loud: number) =>
  Float32Array.from(
    { length: Math.round(seconds * 16_000) },
    (_, i) => loud * Math.sin(i / 8),
  );

const joined = (...parts: Float32Array[]) => {
  const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
};

describe("the sound of a question", () => {
  it("is a WAV of 16 kHz, one channel, 16 bits", () => {
    const wav = new DataView(toWav(Float32Array.from([0, 1, -1, 2, -2])));
    const word = (at: number) =>
      String.fromCharCode(...[0, 1, 2, 3].map((i) => wav.getUint8(at + i)));
    expect([word(0), word(8), word(12), word(36)]).toEqual([
      "RIFF",
      "WAVE",
      "fmt ",
      "data",
    ]);
    expect(wav.byteLength).toBe(44 + 10);
    expect(wav.getUint32(4, true)).toBe(wav.byteLength - 8);
    expect(wav.getUint16(22, true)).toBe(1);
    expect(wav.getUint32(24, true)).toBe(16_000);
    expect(wav.getUint32(28, true)).toBe(32_000);
    expect(wav.getUint16(34, true)).toBe(16);
    expect(wav.getUint32(40, true)).toBe(10);
    const samples = [0, 1, 2, 3, 4].map((i) => wav.getInt16(44 + i * 2, true));
    expect(samples).toEqual([0, 32767, -32768, 32767, -32768]); // too loud: cut
  });

  it("holds words, or only silence", () => {
    expect(audible(tone(1, 0.2))).toBe(true);
    expect(audible(joined(tone(3, 0), tone(0.4, 0.05), tone(3, 0)))).toBe(true);
    expect(audible(tone(3, 0))).toBe(false);
    expect(audible(tone(3, 0.002))).toBe(false); // the hiss of a room
    expect(audible(joined(tone(0.05, 0.9), tone(2, 0)))).toBe(false); // a finger on the case
    expect(audible(new Float32Array(0))).toBe(false);
  });
});

/** What the microphone gives, ten times a second: [seconds, level] one after the other. */
function listened(...sounds: [number, number][]) {
  const room = Math.min(...sounds.map(([, level]) => level), 0.02);
  let ear = NOT_YET;
  let at = 0;
  for (const [seconds, level] of sounds)
    for (let i = 0; i < Math.round(seconds * 10); i++) {
      // a voice goes up and down: one moment in five is a breath between two words
      const breath = level > 0.03 && i % 5 === 4;
      ear = hears(ear, breath ? room : level, 0.1);
      at += 0.1;
      const end = ending(ear);
      if (end) return { end, at: Math.round(at * 10) / 10 };
    }
  return { end: null, at: Math.round(at * 10) / 10 };
}

describe("the end of a turn, without any button", () => {
  it("is the silence that follows the words", () => {
    const { end, at } = listened([1, 0.002], [2, 0.1], [5, 0.002]);
    expect(end).toBe("said");
    expect(at).toBeGreaterThan(4);
    expect(at).toBeLessThan(4.6);
  });

  it("is not a pause to think", () => {
    expect(
      listened([0.5, 0.002], [1, 0.1], [0.9, 0.002], [1, 0.1]).end,
    ).toBeNull();
  });

  it("is found for a low voice, and beside a fan", () => {
    expect(listened([0.5, 0.001], [1.5, 0.02], [2, 0.001]).end).toBe("said");
    expect(listened([1, 0.015], [2, 0.12], [2, 0.015]).end).toBe("said");
  });

  it("is found when the words come at once", () => {
    expect(listened([2, 0.1], [2, 0.002]).end).toBe("said");
  });

  it("does not cut a low voice that never breathes", () => {
    const { end } = listened([0.3, 0.002], [3.8, 0.029], [0.4, 0.002]);
    expect(end).toBeNull();
  });

  it("comes after eight seconds when nobody speaks", () => {
    expect(listened([20, 0.002])).toEqual({ end: "nobody", at: 8 });
    // a door, then nothing
    expect(listened([1, 0.002], [0.1, 0.5], [20, 0.002])).toEqual({
      end: "nobody",
      at: 8,
    });
  });

  it("does not come from a long speech", () => {
    expect(listened([0.5, 0.002], [40, 0.1]).end).toBeNull();
  });
});

describe("the last words of a conversation", () => {
  it("end it, alone in the sentence", () => {
    for (const said of [
      "Stop.",
      "Au revoir !",
      "Merci, c'est tout.",
      "C’est bon, merci",
      "Arrête",
    ])
      expect(goodbye(said), said).toBe(true);
    for (const said of [
      "Arrête le contrat de Tilleuls",
      "Non merci",
      "Merci de préparer un devis",
      "",
    ])
      expect(goodbye(said), said).toBe(false);
  });
});

describe("what is shown while listening", () => {
  it("counts the seconds", () => {
    expect([0, 7.9, 59, 60, 61.2].map(clock)).toEqual([
      "0:00",
      "0:07",
      "0:59",
      "1:00",
      "1:01",
    ]);
  });

  it("draws the last levels, the newest on the right", () => {
    expect(levels([], 0.5, 3)).toEqual([0, 0, 0.5]);
    expect(levels([0.1, 0.2, 0.3], 0.4, 3)).toEqual([0.2, 0.3, 0.4]);
  });

  it("says what to do about a microphone that does not answer", () => {
    const named = (name: string) =>
      microphoneProblem(new DOMException("", name));
    expect(named("NotAllowedError")).toMatch(/bloqué.*Autorisez-le/);
    expect(named("NotFoundError")).toBe("Aucun micro trouvé sur cet appareil.");
    expect(named("NotReadableError")).toMatch(/autre application/);
    expect(microphoneProblem(new Error("?"))).toMatch(/autre application/);
  });
});

describe("the voice turned off", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("is remembered on this device", () => {
    const kept = new Map<string, string>();
    vi.stubGlobal("window", {
      localStorage: {
        getItem: (k: string) => kept.get(k) ?? null,
        setItem: (k: string, v: string) => kept.set(k, v),
        removeItem: (k: string) => kept.delete(k),
      },
    });
    expect(voiceMuted()).toBe(false);
    setVoiceMuted(true);
    expect(voiceMuted()).toBe(true);
    setVoiceMuted(false);
    expect(voiceMuted()).toBe(false);
  });

  it("does without storage", () => {
    vi.stubGlobal("window", {
      get localStorage(): Storage {
        throw new DOMException("denied");
      },
    });
    setVoiceMuted(true);
    expect(voiceMuted()).toBe(false);
  });
});
