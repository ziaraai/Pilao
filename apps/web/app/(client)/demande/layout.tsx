import type { Metadata } from "next";

import { Logo } from "@/components/logo";

/** Where a client asks for quotes (ADR-095). The rules of the group stay: not indexed while the
 * page is on trial, and its address (the key of a request) never sent to another site. */
export const metadata: Metadata = {
  title: "Demander des devis",
  description:
    "Décrivez votre besoin : les entreprises qui conviennent vous envoient leur devis.",
};

export default function RequestLayout({ children }: LayoutProps<"/demande">) {
  return (
    <>
      <header className="mb-6">
        <Logo className="h-auto w-24" />
      </header>
      {children}
      <footer className="mt-10 text-center text-xs text-slate-500">
        <a href="/confidentialite" className="underline">
          Confidentialité
        </a>{" "}
        ·{" "}
        <a href="/mentions-legales" className="underline">
          Mentions légales
        </a>
      </footer>
    </>
  );
}
