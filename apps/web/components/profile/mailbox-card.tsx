"use client";

import { useState } from "react";

import { MailServerFields } from "@/components/mail-server-fields";
import { Alert, Button, Card, Field, Input, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { useMe } from "@/lib/auth";
import { formatDateTimeShort } from "@/lib/format";
import { useAction, useApi } from "@/lib/hooks";
import { isAddress, serverProblem, type MailServer } from "@/lib/mail-server";
import type { CompanyMailbox, MailboxGuess, MailTest } from "@/lib/types";

/**
 * « Envoi des e-mails » (ADR-091): the company's own mailbox, so that its quotes, invoices,
 * reminders and orders leave from its address. Its address first: Pilao finds the server.
 */
export function MailboxCard() {
  const box = useApi<CompanyMailbox>("/mailbox");
  return (
    <Card title="Envoi des e-mails" color="brand" icon="settings" id="envoi">
      {box.error && <Alert tone="danger">{box.error}</Alert>}
      {!box.data && !box.error && <Loading />}
      {box.data && <Mailbox box={box.data} onChanged={box.setData} />}
    </Card>
  );
}

function Mailbox({
  box,
  onChanged,
}: {
  box: CompanyMailbox;
  onChanged: (box: CompanyMailbox) => void;
}) {
  const [open, setOpen] = useState(false);
  const [test, setTest] = useState<MailTest | null>(null);
  const probe = useAction();
  const remove = useAction();
  const again = () => api<CompanyMailbox>("/mailbox");

  return (
    <div className="space-y-4">
      <div className="space-y-1 text-sm text-slate-700">
        <p>
          Vos devis, factures, relances et bons de commande partent de :{" "}
          <span className="font-semibold break-words text-brand-navy">
            {box.sender}
          </span>
        </p>
        {!box.active && (
          <p>
            Les réponses de vos clients vous arrivent déjà. Pour que les e-mails
            partent aussi de votre propre adresse, reliez votre boîte.
          </p>
        )}
        {box.active && box.tried_at && (
          <p className="text-xs text-slate-600">
            Par <span className="font-mono">{box.host}</span>, port {box.port}.
            Dernier essai réussi le {formatDateTimeShort(box.tried_at)}.
          </p>
        )}
      </div>
      {box.last_error && (
        <Alert tone="danger">
          Le dernier envoi a échoué
          {box.last_error_at &&
            ` le ${formatDateTimeShort(box.last_error_at)}`}{" "}
          : {box.last_error} Rien ne part tant que ce n&apos;est pas corrigé.
        </Alert>
      )}
      {box.tried_to && (
        <Alert tone="ok">
          C&apos;est enregistré. Un e-mail d&apos;essai est parti à{" "}
          {box.tried_to} : vérifiez qu&apos;il est arrivé, et pas dans les
          indésirables.
        </Alert>
      )}
      {!box.can_edit && (
        <p className="text-xs text-slate-600">
          Un administrateur de votre entreprise peut changer cette adresse.
        </p>
      )}
      {box.can_edit && (
        <div className="flex flex-wrap items-center gap-2">
          {!open && (
            <Button
              variant={box.active ? "secondary" : "primary"}
              onClick={() => setOpen(true)}
            >
              {box.active ? "Modifier" : "Relier ma boîte e-mail"}
            </Button>
          )}
          {box.active && (
            <>
              <Button
                variant="ghost"
                busy={probe.busy}
                onClick={async () => {
                  setTest(null);
                  const done = await probe.run(() =>
                    api<MailTest>("/mailbox/test", { method: "POST" }),
                  );
                  if (!done) return;
                  setTest(done);
                  onChanged(await again());
                }}
              >
                Envoyer un e-mail d&apos;essai
              </Button>
              <Button
                variant="ghost"
                busy={remove.busy}
                onClick={async () => {
                  setTest(null);
                  const next = await remove.run(async () => {
                    await api("/mailbox", { method: "DELETE" });
                    return again();
                  });
                  if (next) onChanged(next);
                }}
              >
                Repasser par l&apos;adresse de Pilao
              </Button>
            </>
          )}
        </div>
      )}
      {(probe.error ?? remove.error) && (
        <Alert tone="danger">{probe.error ?? remove.error}</Alert>
      )}
      {test && (
        <Alert tone={test.ok ? "ok" : "danger"}>
          {test.ok ? `E-mail d'essai parti à ${test.to}.` : test.error}
        </Alert>
      )}
      {open && (
        <MailboxForm
          box={box}
          onClose={() => setOpen(false)}
          onSaved={(next) => {
            setOpen(false);
            setTest(null);
            onChanged(next);
          }}
        />
      )}
    </div>
  );
}

function MailboxForm({
  box,
  onSaved,
  onClose,
}: {
  box: CompanyMailbox;
  onSaved: (box: CompanyMailbox) => void;
  onClose: () => void;
}) {
  const { me } = useMe();
  const [address, setAddress] = useState(box.address);
  const [name, setName] = useState(box.sender_name || me.org.name);
  const [found, setFound] = useState<MailboxGuess | null>(null);
  const [server, setServer] = useState<MailServer | null>(
    box.active
      ? { host: box.host, port: String(box.port), security: box.security }
      : null,
  );
  const [username, setUsername] = useState(box.username);
  const [password, setPassword] = useState("");
  const [bad, setBad] = useState<string | null>(null);
  const guess = useAction();
  const save = useAction();
  // Known from its provider: the server stays folded, only the password is asked.
  const known = found?.provider != null;

  async function find() {
    if (!isAddress(address))
      return setBad(
        "Écrivez votre adresse en entier, par exemple contact@votre-entreprise.fr.",
      );
    setBad(null);
    const next = await guess.run(() =>
      api<MailboxGuess>("/mailbox/guess", {
        json: { address: address.trim() },
      }),
    );
    if (!next) return;
    setFound(next);
    setServer({
      host: next.host,
      port: String(next.port),
      security: next.security,
    });
    setUsername(next.username);
  }

  async function keep(to: MailServer) {
    const problem = !isAddress(address)
      ? "Écrivez votre adresse en entier, par exemple contact@votre-entreprise.fr."
      : !name.trim()
        ? "Écrivez le nom que vos clients verront."
        : serverProblem(to);
    setBad(problem);
    if (problem) return;
    const next = await save.run(() =>
      api<CompanyMailbox>("/mailbox", {
        method: "PUT",
        json: {
          address: address.trim(),
          sender_name: name.trim(),
          host: to.host,
          port: Number(to.port),
          security: to.security,
          username: username.trim() || address.trim(),
          password,
        },
      }),
    );
    if (next) onSaved(next);
  }

  const fields = server && (
    <div className="space-y-4">
      <MailServerFields id="mailbox" server={server} onChange={setServer} />
      <Field label="Identifiant" htmlFor="mailbox-username">
        <Input
          id="mailbox-username"
          value={username}
          autoCapitalize="none"
          autoComplete="off"
          spellCheck={false}
          placeholder={address}
          onChange={(e) => setUsername(e.target.value)}
        />
      </Field>
    </div>
  );

  return (
    <form
      noValidate
      className="space-y-4 border-t border-slate-200 pt-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (server) keep(server);
        else find();
      }}
    >
      <Field label="Votre adresse e-mail" htmlFor="mailbox-address">
        <Input
          id="mailbox-address"
          type="email"
          value={address}
          placeholder="contact@votre-entreprise.fr"
          onChange={(e) => {
            setAddress(e.target.value);
            if (found) {
              setFound(null); // another address, perhaps another server
              setServer(null);
            }
          }}
        />
      </Field>
      {server && (
        <>
          {found && (
            <p className="text-sm text-slate-700">
              {known && (
                <span className="font-semibold text-brand-navy">
                  {found.provider}.{" "}
                </span>
              )}
              {found.help}
            </p>
          )}
          {!known && fields}
          <Field label="Mot de passe" htmlFor="mailbox-password">
            <Input
              id="mailbox-password"
              type="password"
              autoComplete="new-password"
              value={password}
              placeholder={box.active ? "Inchangé" : ""}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <Field label="Nom que vos clients verront" htmlFor="mailbox-name">
            <Input
              id="mailbox-name"
              value={name}
              maxLength={100}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          {known && (
            <details className="text-sm">
              <summary className="cursor-pointer font-semibold text-brand-navy">
                Réglages du serveur
              </summary>
              <div className="mt-3">{fields}</div>
            </details>
          )}
          <p className="text-xs text-slate-600">
            Pilao vous envoie d&apos;abord un e-mail d&apos;essai, à {me.email}.
            Le mot de passe est gardé chiffré et n&apos;est plus jamais affiché.
          </p>
        </>
      )}
      {(bad ?? guess.error ?? save.error) && (
        <Alert tone="danger">{bad ?? guess.error ?? save.error}</Alert>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {server ? (
          <Button
            type="submit"
            busy={save.busy}
            disabled={!password && !box.active}
          >
            Envoyer un e-mail d&apos;essai et enregistrer
          </Button>
        ) : (
          <Button type="submit" busy={guess.busy}>
            Continuer
          </Button>
        )}
        <Button type="button" variant="ghost" onClick={onClose}>
          Fermer
        </Button>
      </div>
    </form>
  );
}
