export type StatusKind =
  | "human"
  | "ai"
  | "loading"
  | "connected"
  | "unavailable"
  | "reconnecting"
  | "error";

export interface StatusPillProps {
  kind: StatusKind;
  label?: string;
}

const STATUS_STYLES: Record<
  StatusKind,
  { defaultLabel: string; bg: string; border: string; text: string; dot?: string }
> = {
  human: {
    defaultLabel: "Human",
    bg: "var(--status-human-bg)",
    border: "var(--status-human-border)",
    text: "var(--status-human-text)",
  },
  ai: {
    defaultLabel: "AI Bot",
    bg: "var(--status-ai-bg)",
    border: "var(--status-ai-border)",
    text: "var(--status-ai-text)",
  },
  loading: {
    defaultLabel: "Checking...",
    bg: "var(--bg-elevated)",
    border: "var(--border-strong)",
    text: "var(--text-secondary)",
    dot: "#38bdf8",
  },
  connected: {
    defaultLabel: "Connected",
    bg: "var(--status-success-bg)",
    border: "var(--status-success-border)",
    text: "var(--status-success-text)",
    dot: "#10b981",
  },
  unavailable: {
    defaultLabel: "Unavailable",
    bg: "var(--status-danger-bg)",
    border: "var(--status-danger-border)",
    text: "var(--status-danger-text)",
    dot: "#f43f5e",
  },
  reconnecting: {
    defaultLabel: "Reconnecting",
    bg: "var(--status-warning-bg)",
    border: "var(--status-warning-border)",
    text: "var(--status-warning-text)",
    dot: "#f59e0b",
  },
  error: {
    defaultLabel: "Error",
    bg: "var(--status-danger-bg)",
    border: "var(--status-danger-border)",
    text: "var(--status-danger-text)",
    dot: "#f43f5e",
  },
};

export function StatusPill({ kind, label }: StatusPillProps) {
  const style = STATUS_STYLES[kind];

  return (
    <span
      style={{
        backgroundColor: style.bg,
        borderColor: style.border,
        color: style.text,
      }}
      className="inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold whitespace-nowrap"
    >
      {style.dot && (
        <span
          style={{ backgroundColor: style.dot }}
          className="h-1.5 w-1.5 rounded-full"
          aria-hidden="true"
        />
      )}
      <span>{label ?? style.defaultLabel}</span>
    </span>
  );
}
