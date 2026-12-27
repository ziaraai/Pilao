import { Choice } from "@/components/requests/panel";
import { MOST_PRIORITIES, PRIORITIES, togglePriority } from "@/lib/requests";
import type { RequestPriority } from "@/lib/types";

/** « Qu'est-ce qui compte le plus pour vous ? »: touched in order, three at most. */
export function PriorityPicker({
  value,
  onChange,
  disabled = false,
}: {
  value: RequestPriority[];
  onChange: (value: RequestPriority[]) => void;
  disabled?: boolean;
}) {
  return (
    <ul className="flex flex-wrap gap-2">
      {PRIORITIES.map(({ key, label }) => {
        const rank = value.indexOf(key) + 1;
        return (
          <li key={key}>
            <Choice
              on={rank > 0}
              disabled={
                disabled || (rank === 0 && value.length >= MOST_PRIORITIES)
              }
              onClick={() => onChange(togglePriority(value, key))}
            >
              {rank > 0 && (
                <span className="flex size-6 items-center justify-center rounded-full bg-brand-green text-xs font-bold text-brand-navy">
                  {rank}
                </span>
              )}
              {label}
            </Choice>
          </li>
        );
      })}
    </ul>
  );
}
