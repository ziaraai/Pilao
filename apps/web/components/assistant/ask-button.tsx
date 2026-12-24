"use client";

import { Icon } from "@/components/icon";
import { useMe } from "@/lib/auth";
import { hasModule } from "@/lib/modules";
import { askAssistant } from "@/lib/written";

/** « Demander à l'assistant »: the conversation opens beside the page with this question. */
export function AskButton({
  question,
  label = "Demander à l'assistant",
}: {
  question: string;
  label?: string;
}) {
  const { me } = useMe();
  if (!hasModule(me.modules, "assistant")) return null;
  return (
    <button
      type="button"
      onClick={() => askAssistant(question)}
      className="inline-flex min-h-8 items-center gap-1 rounded-md text-xs font-semibold text-brand-navy hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-navy"
    >
      <Icon name="assistant" className="h-4 w-4" />
      {label}
    </button>
  );
}
