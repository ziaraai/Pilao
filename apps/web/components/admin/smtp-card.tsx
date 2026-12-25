"use client";

import { useState } from "react";

import { MailServerFields } from "@/components/mail-server-fields";
import { Alert, Button, Card, Field, Input } from "@/components/ui";
import { useAdminAction } from "@/lib/admin-auth";
import { api } from "@/lib/api";
import { isAddress, serverProblem, type MailServer } from "@/lib/mail-server";
import { originLabel } from "@/lib/settings";
import type { AdminSmtp, MailTest } from "@/lib/types";

type Run = (fn: () => Promise<unknown>) => Promise<boolean>;

/** « Envoi des e-mails » (ADR-091): the SMTP server of Pilao's own e-mails, and of the clients
 * without their own mailbox. A real e-mail leaves first; the password is never shown again. */
export function SmtpCard({
  smtp,
  run,
  onSaved,
}: {
  smtp: AdminSmtp;
  run: Run;
  onSaved: () => void;
}) {
  const [open, setOpen] = useState(smtp.source === "none");
  const [test, setTest] = useState<MailTest | null>(null);
  const [tried, setTried] = useState<string | null>(null);
  const probe = useAdminAction();

  return (
    <Card title="Envoi des e-mails (SMTP)" color="sky" id="smtp">
      <div className="space-y-4">
        <div className="space-y-1 text-sm text-slate-700">
          {smtp.source === "none" ? (
            <p className="font-semibold text-brand-navy">
              Aucun serveur d&apos;envoi : aucun e-mail ne part.
            </p>
          ) : (
            <>
              <p className="font-semibold text-brand-navy">
                <span className="break-words">{smtp.sender}</span>{" "}
                <span className="text-xs font-normal text-slate-500">
                  ({originLabel(smtp.source)})
                </span>
              </p>
              <p>
                Par <span className="font-mono text-xs">{smtp.host}</span>, port{" "}
                {smtp.port}
                {smtp.security === "ssl" && ", SSL"}
                {smtp.security === "starttls" && ", STARTTLS"}.
              </p>
            </>
          )}
          <p className="text-xs text-slate-600">
            Sert aux e-mails de Pilao (comptes, alertes, rappels) et aux devis
            et factures des entreprises qui n&apos;ont pas réglé leur propre
            boîte.
          </p>
        </div>
        {smtp.unreadable && (
          <Alert tone="danger">
            Le mot de passe réglé ici ne peut plus être lu : Pilao se sert du
            serveur ci-dessus. Enregistrez-le de nouveau.
          </Alert>
        )}
        {tried && (
          <Alert tone="ok">
            C&apos;est enregistré. Un e-mail d&apos;essai est parti à {tried} :
            vérifiez qu&apos;il est arrivé, et pas dans les indésirables.
          </Alert>
        )}
        <div className="flex flex-wrap items-center gap-2">
          {smtp.source !== "none" && (
            <Button
              variant="secondary"
              busy={probe.busy}
              onClick={async () => {
                setTest(null);
                const done = await probe.run(() =>
                  api<MailTest>("/admin/settings/smtp/test", {
                    method: "POST",
                  }),
                );
                if (done) setTest(done);
              }}
            >
              Envoyer un e-mail d&apos;essai
            </Button>
          )}
          {!open && (
            <Button variant="ghost" onClick={() => setOpen(true)}>
              Changer de serveur
            </Button>
          )}
          {smtp.source === "admin" && (
            <Button
              variant="ghost"
              onClick={() => {
                setTried(null);
                run(() => api("/admin/settings/smtp", { method: "DELETE" }));
              }}
            >
              Revenir au serveur d&apos;origine
            </Button>
          )}
        </div>
        {probe.error && <Alert tone="danger">{probe.error}</Alert>}
        {test && (
          <Alert tone={test.ok ? "ok" : "danger"}>
            {test.ok ? `E-mail d'essai parti à ${test.to}.` : test.error}
          </Alert>
        )}
        {open && (
          <SmtpForm
            smtp={smtp}
            onClose={() => setOpen(false)}
            onSaved={(to) => {
              setOpen(false);
              setTest(null);
              setTried(to);
              onSaved();
            }}
          />
        )}
      </div>
    </Card>
  );
}

function SmtpForm({
  smtp,
  onSaved,
  onClose,
}: {
  smtp: AdminSmtp;
  onSaved: (to: string | null) => void;
  onClose: () => void;
}) {
  const own = smtp.source === "admin"; // the server's own values say nothing of another one
  const [server, setServer] = useState<MailServer>({
    host: own ? smtp.host : "",
    port: own ? String(smtp.port) : "465",
    security: own && smtp.security !== "none" ? smtp.security : "ssl",
  });
  const [address, setAddress] = useState(own ? smtp.sender_address : "");
  const [name, setName] = useState(own ? smtp.sender_name : "Pilao");
  const [user, setUser] = useState(own ? smtp.user : "");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [bad, setBad] = useState<string | null>(null);
  const save = useAdminAction();

  return (
    <form
      noValidate
      className="space-y-4 border-t border-slate-200 pt-4"
      onSubmit={async (e) => {
        e.preventDefault();
        const problem = !isAddress(address)
          ? "Écrivez l'adresse d'envoi en entier, par exemple noreply@pilao.pro."
          : serverProblem(server);
        setBad(problem);
        if (problem) return;
        const done = await save.run(() =>
          api<AdminSmtp>("/admin/settings/smtp", {
            method: "PUT",
            json: {
              host: server.host,
              port: Number(server.port),
              security: server.security,
              user: user.trim() || address.trim(),
              password,
              sender_name: name,
              sender_address: address.trim(),
              code,
            },
          }),
        );
        if (done) onSaved(done.tried_to);
      }}
    >
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 basis-60 grow">
          <Field label="Adresse d'envoi" htmlFor="smtp-address">
            <Input
              id="smtp-address"
              type="email"
              value={address}
              placeholder="noreply@pilao.pro"
              onChange={(e) => setAddress(e.target.value)}
            />
          </Field>
        </div>
        <div className="basis-52">
          <Field label="Nom affiché" htmlFor="smtp-name">
            <Input
              id="smtp-name"
              value={name}
              maxLength={100}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
        </div>
      </div>
      <MailServerFields id="smtp" server={server} onChange={setServer} />
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 basis-60 grow">
          <Field label="Identifiant" htmlFor="smtp-user">
            <Input
              id="smtp-user"
              value={user}
              autoCapitalize="none"
              autoComplete="off"
              spellCheck={false}
              placeholder={address || "l'adresse d'envoi"}
              onChange={(e) => setUser(e.target.value)}
            />
          </Field>
        </div>
        <div className="min-w-0 basis-60 grow">
          <Field label="Mot de passe" htmlFor="smtp-password">
            <Input
              id="smtp-password"
              type="password"
              autoComplete="new-password"
              value={password}
              placeholder={own ? "Inchangé" : ""}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
        </div>
      </div>
      <div className="w-full sm:w-56">
        <Field
          label="Code à 6 chiffres de votre application"
          htmlFor="smtp-code"
          hint="Demandé à nouveau : les liens de connexion partent par ce serveur."
        >
          <Input
            id="smtp-code"
            autoComplete="one-time-code"
            autoCapitalize="none"
            spellCheck={false}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </Field>
      </div>
      {(bad ?? save.error) && <Alert tone="danger">{bad ?? save.error}</Alert>}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="submit"
          busy={save.busy}
          disabled={(!password && !own) || !code.trim()}
        >
          Envoyer un e-mail d&apos;essai et enregistrer
        </Button>
        {smtp.source !== "none" && (
          <Button type="button" variant="ghost" onClick={onClose}>
            Fermer
          </Button>
        )}
      </div>
    </form>
  );
}
