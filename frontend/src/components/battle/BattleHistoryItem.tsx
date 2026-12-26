import { useState, type ReactNode } from "react";
import { BattleReplay } from "./BattleReplay";

export const trainerName = (name: string) => name.replace(/ \(\d\)$/, "");

export function BattleHistoryItem({ summary, log, names, art }: { summary: ReactNode; log: string[]; names: string[]; art?: Record<string, string | null> }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)} className="mt-2 rounded-xl border border-[var(--border-subtle)] p-3">
      <summary className="cursor-pointer text-sm">{summary}</summary>
      {open && <div className="mt-2"><BattleReplay log={log} trainers={names.map(trainerName)} art={art ?? {}} /></div>}
    </details>
  );
}
