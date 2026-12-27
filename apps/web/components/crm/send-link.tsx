"use client";

import { useState } from "react";

import { Button, buttonClass } from "@/components/ui";
import { smsHref, whatsappHref } from "@/lib/crm-execution";

/** A personal link (a quote's, an agent's) goes from the person's own phone: SMS, WhatsApp, or
 * pasted elsewhere. */
export function SendLink({
  url,
  message,
  phone = null,
}: {
  url: string;
  message: string;
  phone?: string | null;
}) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-wrap gap-2">
      <a href={smsHref(phone, message)} className={buttonClass("secondary")}>
        Envoyer par SMS
      </a>
      <a
        href={whatsappHref(message)}
        target="_blank"
        rel="noreferrer"
        className={buttonClass("secondary")}
      >
        Envoyer par WhatsApp
      </a>
      <Button
        variant="secondary"
        onClick={() =>
          navigator.clipboard
            .writeText(url)
            .then(() => setCopied(true))
            .catch(() => setCopied(false))
        }
      >
        {copied ? "Copié" : "Copier le lien"}
      </Button>
    </div>
  );
}
