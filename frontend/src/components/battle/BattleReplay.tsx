import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "../../design-system/components/Button";
import { buildReplay } from "../../lib/replay";
import { Battlefield, captions } from "./Battlefield";

const TEAM = ["border-[#38bdf8] bg-[#0c2a45]", "border-[#fb7185] bg-[#3a1220]"];
const id = (text: string) => text.toLowerCase().replace(/[^a-z0-9]/g, "");

interface Props {
  log: string[];
  /** Your side first. */
  trainers: string[];
  /** Picture by Pokémon id or name. */
  art: Record<string, string | null>;
  /** A live battle opens at the latest action and plays each new turn. */
  live?: boolean;
  onCaughtUp?: (caughtUp: boolean) => void;
}

export function BattleReplay({ log, trainers, art, live = false, onCaughtUp }: Props) {
  const { steps, order } = useMemo(() => buildReplay(log, trainers), [log, trainers.join("|")]); // eslint-disable-line
  const [at, setAt] = useState(() => (live ? Math.max(0, steps.length - 1) : 0));
  const [isLive] = useState(live);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const seen = useRef(steps.length);
  const list = useRef<HTMLOListElement>(null);
  const last = steps.length - 1;

  useEffect(() => {
    if (isLive && steps.length > seen.current) {
      setAt(seen.current);
      setPlaying(true);
    }
    seen.current = steps.length;
  }, [isLive, steps.length]);
  useEffect(() => {
    if (!playing) return;
    if (at >= last) return setPlaying(false);
    const timer = setTimeout(() => setAt((i) => i + 1), (1600 * Math.max(1, captions(steps[at]).length * 0.55) + 200) / speed);
    return () => clearTimeout(timer);
  }, [playing, at, last, speed, steps]);
  useEffect(() => onCaughtUp?.(!playing && at >= last && seen.current === steps.length), [playing, at, last, steps.length, onCaughtUp]);
  useEffect(() => {
    // Scroll only the log, never the page.
    const box = list.current;
    const row = box?.querySelector<HTMLElement>("[aria-current]");
    if (box && row) box.scrollTop = row.offsetTop - box.clientHeight / 2;
  }, [at]);

  const step = steps[Math.min(at, last)];
  if (!step) return <p className="text-sm">Nothing has happened yet.</p>;
  const picture = (name: string) =>
    Object.entries(art).find(([key]) => id(key) === id(name))?.[1] ??
    Object.entries(art).find(([key]) => id(key).startsWith(id(name).split("mega")[0]))?.[1];
  const field = step.field.map((f) => f.replace(/ (\d)$/, (_, side) => ` (${trainers[Number(side)]})`));

  return (
    <div className="grid items-start gap-3 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="min-w-0 space-y-3">
      <div className="stage panel space-y-3 p-2 sm:p-3">
        <p className="text-center text-sm font-bold text-[var(--accent-gold)]">
          {step.turn ? `Turn ${step.turn}` : "Leads"}{field.length > 0 && `, ${field.join(", ")}`}
        </p>
        <Battlefield step={step} before={steps[at - 1]} duration={1600 / speed} picture={picture} />
        <div className="flex flex-wrap items-center justify-center gap-2">
          <Button onClick={() => { if (!playing && at >= last) setAt(0); setPlaying(!playing); }}>{playing ? "Pause" : at >= last ? "Replay" : "Play"}</Button>
          <Button variant="secondary" disabled={at >= last} onClick={() => { setPlaying(false); setAt(at + 1); }}>Next action</Button>
          <Button variant="secondary" disabled={at >= last} onClick={() => { setPlaying(false); setAt(last); }}>Skip to result</Button>
          <label className="text-xs">
            Speed{" "}
            <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="rounded-lg border border-[var(--border-strong)] bg-[var(--bg-inset)] p-2">
              {[0.5, 1, 2, 4].map((n) => <option key={n} value={n}>{n}×</option>)}
            </select>
          </label>
        </div>
      </div>
      {order[step.turn] && (
        <section aria-label="Turn order" className="panel p-3">
          <h3 className="text-sm font-bold">Turn {step.turn} order</h3>
          <ol className="mt-2 flex gap-2 overflow-x-auto pb-1">
            {order[step.turn].map((o, i) => (
              <li key={i} className={`w-36 shrink-0 rounded-lg border p-2 text-xs ${TEAM[o.side]}`}>
                <strong className="block truncate">{o.moved ? `${i + 1}. ` : ""}{o.name}</strong>
                <span className="block">{o.speed === undefined ? "Speed not recorded" : `Speed ${o.speed}`}</span>
                {o.note && <span className="block text-[var(--accent-gold-hover)]">{o.note}</span>}
              </li>
            ))}
          </ol>
        </section>
      )}
      </div>
      <section aria-label="Battle log" className="panel p-3">
        <h3 className="text-sm font-bold">Turn-by-turn log</h3>
        <ol ref={list} className="relative mt-2 max-h-64 lg:max-h-[70vh] overflow-y-auto text-xs">
          {steps.slice(0, isLive ? at + 1 : undefined).map((s, i) => (
            <li key={i}>
              {s.turn !== steps[i - 1]?.turn && <p className="pt-2 font-bold">{s.turn ? `Turn ${s.turn}` : "Leads"}</p>}
              <button type="button" aria-current={i === at ? "step" : undefined} onClick={() => { setPlaying(false); setAt(i); }} className={`w-full cursor-pointer rounded px-2 py-1 text-left ${i === at ? "bg-[var(--bg-elevated)]" : "text-[var(--text-secondary)]"}`}>
                {s.text}
              </button>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
