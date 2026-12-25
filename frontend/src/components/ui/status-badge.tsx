import { Badge } from "@/components/ui/badge";

const STATUS_VARIANTS: Record<string, "success" | "warning" | "danger" | "default" | "neutral"> = {
  COMPLETED: "success",
  APPROVED: "success",
  CONNECTED: "success",
  DELIVERED: "success",
  RUNNING: "default",
  VALIDATING: "default",
  GENERATING: "default",
  QUEUED: "default",
  PENDING: "warning",
  AWAITING_APPROVAL: "warning",
  FAILED: "danger",
  REJECTED: "danger",
  ERROR: "danger",
  CANCELLED: "neutral",
};

export function StatusBadge({ status }: { status: string }) {
  const variant = STATUS_VARIANTS[status] ?? "neutral";
  return <Badge variant={variant}>{status.replace(/_/g, " ")}</Badge>;
}
