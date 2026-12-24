import { AlertTriangle, Inbox, Loader2, WifiOff } from "lucide-react";
import type { ReactNode } from "react";

export type BannerState = "loading" | "empty" | "error" | "disconnected";

export interface StateBannerProps {
  state: BannerState;
  title: string;
  description?: string;
  action?: ReactNode;
}

const STATE_CONFIG: Record<
  BannerState,
  { icon: typeof Loader2; borderClass: string; iconBgClass: string; iconClass: string; spin?: boolean }
> = {
  loading: {
    icon: Loader2,
    borderClass: "border-sky-500/35 bg-[#111931]",
    iconBgClass: "bg-sky-500/15",
    iconClass: "text-sky-300",
    spin: true,
  },
  empty: {
    icon: Inbox,
    borderClass: "border-[var(--border-subtle)] bg-[var(--bg-surface)]",
    iconBgClass: "bg-[var(--bg-elevated)]",
    iconClass: "text-[var(--text-muted)]",
  },
  error: {
    icon: AlertTriangle,
    borderClass: "border-rose-500/45 bg-[#23101b]",
    iconBgClass: "bg-rose-500/15",
    iconClass: "text-rose-300",
  },
  disconnected: {
    icon: WifiOff,
    borderClass: "border-amber-500/45 bg-[#22190c]",
    iconBgClass: "bg-amber-500/15",
    iconClass: "text-amber-300",
  },
};

export function StateBanner({ state, title, description, action }: StateBannerProps) {
  const cfg = STATE_CONFIG[state];
  const Icon = cfg.icon;

  return (
    <div
      role={state === "error" || state === "disconnected" ? "alert" : "status"}
      className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 ${cfg.borderClass}`}
    >
      <div className="flex items-center gap-3">
        <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${cfg.iconBgClass}`}>
          <Icon
            className={`h-4 w-4 ${cfg.iconClass} ${cfg.spin ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
        </span>
        <div>
          <p className="text-sm font-semibold text-[var(--text-primary)]">{title}</p>
          {description && (
            <p className="text-xs text-[var(--text-secondary)]">{description}</p>
          )}
        </div>
      </div>
      {action && <div>{action}</div>}
    </div>
  );
}
