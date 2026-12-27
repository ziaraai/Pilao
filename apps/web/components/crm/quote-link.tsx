"use client";

import { useState } from "react";

import { Button, buttonClass } from "@/components/ui";
import { smsHref, whatsappHref } from "@/lib/crm-execution";
import { clientMessage } from "@/lib/quote-page";

/** The link of a quote goes from the person's own phone: SMS, WhatsApp, or pasted elsewhere. */
export function QuoteLinkButtons({
  number,
  url,
}: {
  number: string;
  url: string;
}) {
  const [copied, setCopied] = useState(false);
  const message = clientMessage(number, url);
  return (
    <div className="flex flex-wrap gap-2">
      <a href={smsHref(null, message)} className={buttonClass("secondary")}>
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
