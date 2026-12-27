import type { ReactNode } from "react";

/** A block of the client's page. */
export function Panel({
  title,
  hint,
  children,
}: {
  title?: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      {title && <h2 className="text-lg font-bold">{title}</h2>}
      {hint && <p className="mt-1 text-sm text-slate-600">{hint}</p>}
      <div className={title ? "mt-4" : ""}>{children}</div>
    </section>
  );
}

export const BIG = "min-h-12 w-full text-base";
export const TYPED = "min-h-12 text-base"; // 16 px: an iPhone does not zoom in on the field

/** Choices to touch, one or several of them on. */
export function Choice({
  on,
  children,
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { on: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      className={`inline-flex min-h-11 items-center gap-2 rounded-full px-4 py-2 text-left text-sm font-semibold ring-1 ring-inset focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy disabled:opacity-50 ${on ? "bg-brand-navy text-white ring-brand-navy" : "bg-white text-brand-navy ring-slate-400 hover:bg-slate-50"}`}
      {...rest}
    >
      {children}
    </button>
  );
}
