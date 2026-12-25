/**
 * The mail servers typed in « Réglages » (ADR-091), the company's and Pilao's: the security and
 * its usual port go together, and what is wrong is said before anything is sent.
 */

import type { MailSecurity } from "./types";

export const SECURITIES: { key: MailSecurity; label: string; port: number }[] =
  [
    { key: "ssl", label: "SSL (port 465)", port: 465 },
    { key: "starttls", label: "STARTTLS (port 587)", port: 587 },
  ];

export type MailServer = { host: string; port: string; security: MailSecurity };

/** Another security takes its usual port, unless the port was chosen by hand. */
export function withSecurity(
  server: MailServer,
  security: MailSecurity,
): MailServer {
  const usual = SECURITIES.some((s) => String(s.port) === server.port.trim());
  const port = SECURITIES.find((s) => s.key === security)!.port;
  return {
    ...server,
    security,
    port: usual || !server.port.trim() ? String(port) : server.port,
  };
}

const HOST = /^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$/i;

/** The first thing to correct, or null. */
export function serverProblem(server: MailServer): string | null {
  const host = server.host.trim();
  if (!host)
    return "Écrivez le nom du serveur d'envoi, par exemple ssl0.ovh.net.";
  if (!HOST.test(host) || !host.includes("."))
    return "Le nom du serveur s'écrit sans espace ni adresse web, par exemple ssl0.ovh.net.";
  const port = Number(server.port);
  if (!Number.isInteger(port) || port < 1 || port > 65_535)
    return "Le port est un nombre : 465 avec SSL, 587 avec STARTTLS.";
  return null;
}

const ADDRESS = /^[^\s@<>"]+@[^\s@<>"]+\.[^\s@<>"]+$/;

export function isAddress(text: string): boolean {
  return ADDRESS.test(text.trim());
}
