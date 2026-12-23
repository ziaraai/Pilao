import { expect, it, vi } from "vitest";

import { announceWritten, onWritten } from "./written";

it("tells each page open that something was written, until it is left", () => {
  vi.stubGlobal("window", new EventTarget());
  const reload = vi.fn();
  const leave = onWritten(reload);
  announceWritten();
  leave();
  announceWritten();
  expect(reload).toHaveBeenCalledTimes(1);
  vi.unstubAllGlobals();
});
