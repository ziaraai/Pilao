import { Badge } from "@/components/ui";
import { PROJECT_STATUS_LABELS } from "@/lib/crm-execution";
import type { Tone } from "@/lib/labels";
import type { ProjectStatus } from "@/lib/types";

const STATUS_TONES: Record<ProjectStatus, Tone> = {
  planned: "info",
  in_progress: "warning",
  done: "ok",
  cancelled: "neutral",
};

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  return (
    <Badge tone={STATUS_TONES[status]}>{PROJECT_STATUS_LABELS[status]}</Badge>
  );
}
