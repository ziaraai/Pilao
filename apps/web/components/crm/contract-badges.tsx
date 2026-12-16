import { Badge } from "@/components/ui";
import { CONTRACT_FLAG_LABELS, CONTRACT_STATUS_LABELS } from "@/lib/crm";
import type { ContractFlag, ContractStatus } from "@/lib/types";

const STATUS_TONE = {
  active: "ok",
  paused: "warning",
  stopped: "neutral",
} as const;

export function ContractStatusBadge({ status }: { status: ContractStatus }) {
  return (
    <Badge tone={STATUS_TONE[status]}>{CONTRACT_STATUS_LABELS[status]}</Badge>
  );
}

export function ContractFlagBadges({ flags }: { flags: ContractFlag[] }) {
  return (
    <>
      {flags.map((f) => (
        <Badge key={f} tone={f === "notice_soon" ? "danger" : "warning"}>
          {CONTRACT_FLAG_LABELS[f]}
        </Badge>
      ))}
    </>
  );
}
