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
  { icon: typeof Loader2; borderClass: string; iconClass: string; spin?: boolean }
> = {
  loading: {
    icon: Loader2,
    borderClass: "border-sky-500/40 bg-sky-950/30",
    iconClass: "text-sky-300",
    spin: true,
  },
  empty: {
    icon: Inbox,
    borderClass: "border-[var(--border-subtle)] bg-[var(--bg-elevated)]",
    iconClass: "text-[var(--text-muted)]",
  },
  error: {
    icon: AlertTriangle,
    borderClass: "border-rose-500/50 bg-rose-950/30",
    iconClass: "text-rose-300",
  },
  disconnected: {
    icon: WifiOff,
    borderClass: "border-amber-500/50 bg-amber-950/30",
    iconClass: "text-amber-300",
  },
};

export function StateBanner({ state, title, description, action }: StateBannerProps) {
  const cfg = STATE_CONFIG[state];
  const Icon = cfg.icon;

  return (
    <div
      role={state === "error" || state === "disconnected" ? "alert" : "status"}
      className={`flex flex-wrap items-center justify-between gap-4 rounded-xl border p-4 ${cfg.borderClass}`}
    >
      <div className="flex items-start gap-3">
        <Icon
          className={`mt-0.5 h-5 w-5 shrink-0 ${cfg.iconClass} ${cfg.spin ? "animate-spin" : ""}`}
          aria-hidden="true"
        />
        <div>
          <p className="text-sm font-semibold text-[var(--text-primary)]">{title}</p>
          {description && (
            <p className="mt-0.5 text-xs text-[var(--text-secondary)]">{description}</p>
          )}
        </div>
      </div>
      {action && <div>{action}</div>}
    </div>
  );
}
