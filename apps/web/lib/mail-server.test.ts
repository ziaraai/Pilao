import { describe, expect, it } from "vitest";

import { isAddress, serverProblem, withSecurity } from "./mail-server";

describe("the mail server typed", () => {
  const ovh = { host: "ssl0.ovh.net", port: "465", security: "ssl" as const };

  it("takes the usual port of its security, never a port chosen by hand", () => {
    expect(withSecurity(ovh, "starttls").port).toBe("587");
    expect(withSecurity({ ...ovh, port: "" }, "ssl").port).toBe("465");
    expect(withSecurity({ ...ovh, port: "2525" }, "starttls")).toEqual({
      host: "ssl0.ovh.net",
      port: "2525",
      security: "starttls",
    });
  });

  it("says what to correct", () => {
    expect(serverProblem(ovh)).toBeNull();
    expect(serverProblem({ ...ovh, host: " " })).toMatch(/^Écrivez/);
    expect(serverProblem({ ...ovh, host: "https://ovh.net" })).toMatch(
      /adresse web/,
    );
    expect(serverProblem({ ...ovh, host: "contact@ovh.net" })).toMatch(
      /adresse web/,
    );
    expect(serverProblem({ ...ovh, host: "localhost" })).toMatch(/adresse web/);
    expect(serverProblem({ ...ovh, port: "SSL" })).toMatch(/465/);
    expect(serverProblem({ ...ovh, port: "0" })).toMatch(/465/);
  });

  it("knows an address", () => {
    expect(isAddress(" contact@eng-pro.fr ")).toBe(true);
    for (const bad of ["eng-pro.fr", "a@b", "a b@c.fr", "<a@b.fr>"])
      expect(isAddress(bad)).toBe(false);
  });
});
