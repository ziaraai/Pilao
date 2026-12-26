import { describe, expect, it } from "vitest";

import {
  balanceLeft,
  dollars,
  isLow,
  eur,
  mailboxSummary,
  matches,
  originLabel,
  robotSummary,
  lastLive,
  liveSummary,
  livekitSummary,
  voiceDetail,
  voiceSummary,
} from "./settings";

describe("what is left on the accounts", () => {
  const plan = {
    unit: "credits" as const,
    has_key: true,
    left: 84000,
    total: 100000,
    renews_at: null,
    problem: null,
    notes: [],
  };
  const paid = { ...plan, unit: "usd" as const, left: 3.68, total: 5 };

  it("writes them in the account's own unit", () => {
    expect(balanceLeft(plan).replace(/\s/g, " ")).toBe(
      "84 000 crédits sur 100 000",
    );
    expect(balanceLeft(paid)).toBe("3,68 $ sur 5,00 $");
  });

  it("warns when little is left, never when it is not known", () => {
    expect(isLow(plan)).toBe(false);
    expect(isLow({ ...plan, left: 9999 })).toBe(true);
    expect(isLow(paid)).toBe(true);
    expect(isLow({ ...paid, left: 12 })).toBe(false);
    expect(isLow({ ...plan, left: null })).toBe(false);
  });
});

describe("settings", () => {
  it("writes prices in euros per million tokens, and dollars", () => {
    expect(eur(0.086)).toBe("0,086 €");
    expect(eur(0.43)).toBe("0,43 €");
    expect(eur(12)).toBe("12 €");
    expect(eur(null)).toBe("—");
    expect(dollars(3.68)).toBe("3,68 $");
    expect(dollars(5)).toBe("5,00 $");
  });
  it("finds a model by its name or identifier, without case or accents", () => {
    const m = {
      id: "anthropic/claude-haiku-5.5",
      name: "Anthropic: Claude Haiku 5.5",
    };
    expect(matches(m, "HAÏKU")).toBe(true);
    expect(matches(m, "anthropic/claude")).toBe(true);
    expect(matches(m, "  ")).toBe(true);
    expect(matches(m, "mistral")).toBe(false);
  });
  it("says where a value comes from", () => {
    expect(originLabel("admin")).toBe("réglé ici");
    expect(originLabel("server")).toBe("valeur du serveur");
    expect(originLabel("none")).toBe("aucune");
  });

  it("sums up the DCE robot", () => {
    const robot = {
      enabled: true,
      origin: "server" as const,
      server_value: true,
      succeeded_24h: 12,
      failed_24h: 1,
    };
    expect(robotSummary(robot)).toBe(
      "Activé — 12 réussies, 1 en échec sur 24 h",
    );
    expect(robotSummary({ ...robot, enabled: false })).toBe(
      "Coupé — mode guidé pour tous les clients",
    );
  });
  it("sums up the DCE mailbox in one line (ADR-055)", () => {
    const box = {
      enabled: true,
      origin: "admin" as const,
      address: "dce@pilao.pro",
      password_source: "admin" as const,
      received_24h: 3,
      to_sort: 1,
    };
    expect(mailboxSummary(box)).toBe(
      "Active — 3 e-mails reçus sur 24 h, 1 à classer chez les clients",
    );
    expect(mailboxSummary({ ...box, received_24h: 1, to_sort: 0 })).toBe(
      "Active — 1 e-mail reçu sur 24 h",
    );
    expect(mailboxSummary({ ...box, enabled: false })).toBe(
      "Coupée — l'adresse n'est pas montrée aux clients",
    );
    expect(
      mailboxSummary({ ...box, enabled: false, password_source: "none" }),
    ).toBe("Coupée — mot de passe de la boîte à enregistrer");
  });

  it("says that a voice is tried first, then switched on", () => {
    const none = {
      enabled: false,
      listen_model: null,
      speak_model: null,
      voice: null,
      tried_at: null,
    };
    expect(voiceSummary(none)).toBe("À essayer avant de l'activer");
    const tried = { ...none, tried_at: "2026-12-23T09:00:00Z" };
    expect(voiceSummary(tried)).toMatch(/^Essayée, coupée/);
    expect(voiceSummary({ ...tried, enabled: true })).toMatch(/^Activée/);
  });

  it("asks for the key of the real-time conversation, then a trial, then the switch", () => {
    const none = {
      enabled: false,
      key_source: "none" as const,
      key_last4: null,
      voice: null,
      voice_id: null,
      language: "fr",
      speed: 1,
      eagerness: "normal" as const,
      languages: { fr: "Français" },
      tried_at: null,
      outdated: false,
      eur_per_minute: 0.07,
      last: null,
      livekit: {
        enabled: false,
        url: null,
        key: null,
        tried_at: null,
        service: false,
        eur_per_minute: 0.03,
        last: null,
      },
    };
    expect(liveSummary(none)).toMatch(/clé ElevenLabs à enregistrer$/);
    const keyed = { ...none, key_source: "admin" as const, key_last4: "abcd" };
    expect(liveSummary(keyed)).toBe("À essayer avant de l'activer");
    const tried = { ...keyed, tried_at: "2026-12-23T09:00:00Z" };
    expect(liveSummary(tried)).toMatch(/^Essayée, coupée/);
    expect(liveSummary({ ...tried, enabled: true })).toMatch(/^Activée/);
  });

  it("says who answers the next conversation: LiveKit, or ElevenLabs", () => {
    const livekit = {
      enabled: false,
      url: null as string | null,
      key: null,
      tried_at: null as string | null,
      service: false,
      eur_per_minute: 0.0258,
      last: null,
    };
    const says = (change: Partial<typeof livekit>, enabled = true) =>
      livekitSummary({ enabled, livekit: { ...livekit, ...change } } as never);
    expect(says({})).toMatch(/ElevenLabs s'occupe de tout$/);
    const url = "wss://pilao.livekit.cloud";
    expect(says({ url })).toBe("À essayer avant de le choisir");
    const tried = { url, tried_at: "2026-12-26T09:00:00Z" };
    expect(says(tried)).toMatch(/ElevenLabs répond$/);
    const chosen = { ...tried, enabled: true };
    expect(says({ ...chosen, service: true })).toMatch(/passent par LiveKit$/);
    expect(says(chosen)).toMatch(/service de voix est arrêté/);
    expect(says({ ...chosen, service: true }, false)).toMatch(/coupée/);
  });

  it("tells two voices apart, and says why the last conversation did not open", () => {
    const claire = { gender: "female", age: "middle_aged", accent: "parisian" };
    expect(voiceDetail(claire)).toBe("femme, adulte, accent parisian");
    expect(voiceDetail({ gender: "", age: "", accent: "" })).toBe("");
    const at = "2026-12-23T09:00:00Z";
    expect(lastLive({ at, ok: true, problem: null })).toMatch(/ouverte le /);
    const cut = lastLive({ at, ok: false, problem: "webrtc : no route" });
    expect(cut).toMatch(
      /l'autre voix a répondu. Raison : webrtc : no route\.$/,
    );
  });
});
