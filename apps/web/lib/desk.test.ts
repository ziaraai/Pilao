import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  askChange,
  deskNow,
  dropAbout,
  leaveDesk,
  onAskChange,
  onDesk,
  pageSaid,
  putDesk,
  showPassage,
  type Desk,
  elsewhere,
} from "@/lib/desk";

const memoir = {
  bid: "b1",
  step: "memoire" as const,
  chapter: { id: "c1", title: "Moyens" },
};

describe("what the page beside says to the assistant", () => {
  beforeEach(() => leaveDesk());

  it("is empty until a step says so, and again once it is left", () => {
    expect(deskNow()).toBeNull();
    putDesk(memoir);
    expect(deskNow()).toMatchObject({ ...memoir, about: null });
    leaveDesk();
    expect(deskNow()).toBeNull();
  });

  it("tells who listens, and only when something changed", () => {
    putDesk(memoir);
    const heard = vi.fn();
    const stop = onDesk(heard);
    putDesk({ ...memoir, chapter: { id: "c1", title: "Moyens" } });
    expect(heard).not.toHaveBeenCalled(); // the same desk: nothing is drawn again
    showPassage("Nous revenons sous 1 heure.");
    expect(heard).toHaveBeenCalledTimes(1);
    stop();
    dropAbout();
    expect(heard).toHaveBeenCalledTimes(1);
  });

  it("forgets the passage when another chapter opens", () => {
    putDesk(memoir);
    showPassage("Une phrase.");
    expect(deskNow()?.about).toBe("Une phrase.");
    putDesk(memoir); // drawn again: it is still there
    expect(deskNow()?.about).toBe("Une phrase.");
    putDesk({ ...memoir, chapter: { id: "c2", title: "Méthode" } });
    expect(deskNow()?.about).toBeNull();
  });

  it("« Changer » shows the passage and gives the hand to the field", () => {
    putDesk(memoir);
    const asked = vi.fn();
    const stop = onAskChange(asked);
    askChange("Une phrase.");
    expect(deskNow()?.about).toBe("Une phrase.");
    expect(asked).toHaveBeenCalledTimes(1);
    stop();
  });

  it("the page said to the server holds the open chapter", () => {
    expect(pageSaid("/dossiers/b1", null)).toBe("/dossiers/b1");
    putDesk(memoir);
    expect(pageSaid("/dossiers/b1", deskNow())).toBe(
      "/dossiers/b1?onglet=memoire&chapitre=c1",
    );
    putDesk({ ...memoir, chapter: null });
    expect(pageSaid("/dossiers/b1", deskNow())).toBe(
      "/dossiers/b1?onglet=memoire",
    );
    // left for another page before the step was closed
    expect(pageSaid("/crm/devis", deskNow())).toBe("/crm/devis");
  });
});

describe("a link of the conversation", () => {
  const on: Desk = {
    bid: "b1",
    step: "memoire",
    chapter: { id: "c1", title: "Moyens" },
    about: null,
  };
  it("is worth showing only when it leads away from what is open", () => {
    expect(elsewhere("/dossiers/b1", on)).toBe(false);
    expect(elsewhere("/dossiers/b1?onglet=memoire&chapitre=c1", on)).toBe(
      false,
    );
    expect(elsewhere("/dossiers/b1?onglet=memoire&chapitre=c2", on)).toBe(true);
    expect(elsewhere("/dossiers/b1?onglet=prix", on)).toBe(true);
    expect(elsewhere("/dossiers/b2", on)).toBe(true);
    expect(elsewhere("/crm/devis/d1", on)).toBe(true);
    expect(elsewhere("/dossiers/b1", null)).toBe(true);
  });
});
