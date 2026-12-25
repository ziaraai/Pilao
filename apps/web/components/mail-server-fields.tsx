"use client";

import { Field, Input, Select } from "@/components/ui";
import { SECURITIES, withSecurity, type MailServer } from "@/lib/mail-server";
import type { MailSecurity } from "@/lib/types";

/** The name, the security and the port of a mail server (ADR-091). */
export function MailServerFields({
  id,
  server,
  onChange,
}: {
  id: string;
  server: MailServer;
  onChange: (server: MailServer) => void;
}) {
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="min-w-0 basis-60 grow">
        <Field label="Serveur d'envoi (SMTP)" htmlFor={`${id}-host`}>
          <Input
            id={`${id}-host`}
            value={server.host}
            autoCapitalize="none"
            spellCheck={false}
            placeholder="ssl0.ovh.net"
            onChange={(e) => onChange({ ...server, host: e.target.value })}
          />
        </Field>
      </div>
      <div className="basis-52">
        <Field label="Sécurité" htmlFor={`${id}-security`}>
          <Select
            id={`${id}-security`}
            value={server.security}
            onChange={(e) =>
              onChange(withSecurity(server, e.target.value as MailSecurity))
            }
          >
            {SECURITIES.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      <div className="basis-24">
        <Field label="Port" htmlFor={`${id}-port`}>
          <Input
            id={`${id}-port`}
            inputMode="numeric"
            value={server.port}
            onChange={(e) => onChange({ ...server, port: e.target.value })}
          />
        </Field>
      </div>
    </div>
  );
}
