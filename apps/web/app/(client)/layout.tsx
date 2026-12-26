import type { Metadata } from "next";

/** The quote a client opens from its link (ADR-093): no menu, no link to the application. Never
 * indexed, and the address (which holds the key of the page) is never sent to another site. */
export const metadata: Metadata = {
  title: "Votre devis",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function ClientLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="min-h-screen bg-slate-100">
      <main className="mx-auto w-full max-w-2xl px-4 py-5">{children}</main>
    </div>
  );
}
