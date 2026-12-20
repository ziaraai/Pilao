import type { Metadata } from "next";

/** The agent's page: no menu, no link to the application, a phone's width. Never indexed, and
 * the address (which holds the agent's key) is never sent to another site. */
export const metadata: Metadata = {
  title: "Mes passages — Pilao",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function AgentLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="min-h-screen bg-slate-50">
      <main className="mx-auto w-full max-w-md px-4 py-5">{children}</main>
    </div>
  );
}
