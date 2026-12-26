import { useEffect, useState, type CSSProperties } from "react";
import MOVES from "../../lib/moves.json";
import type { Mon, Step } from "../../lib/replay";
import "./battlefield.css";

// Centre of each slot, in % of the field: yours in front, the opponent's behind.
const SPOT: Record<string, [number, number]> = { p1a: [22, 73], p1b: [62, 77], p2a: [39, 27], p2b: [78, 31] };
const STATUS: Record<string, string> = { brn: "BRN", par: "PAR", slp: "SLP", frz: "FRZ", psn: "PSN", tox: "TOX" };
const WEATHER: Record<string, string> = { RainDance: "rain", PrimordialSea: "rain", SunnyDay: "sun", DesolateLand: "sun", Sandstorm: "sand", Snowscape: "snow" };
const id = (text: string) => text.toLowerCase().replace(/[^a-z0-9]/g, "");

/** The lines shown under the field, in order. */
export function captions(step: Step) {
  const actor = step.actor ? step.slots[step.actor]?.name : undefined;
  const head = step.move && actor ? `${actor} used ${step.move}!` : step.text.split(": ")[0];
  const lines = step.results.map((r) =>
    r.endsWith("super effective") && !r.endsWith("not very effective") ? "It’s super effective!" : r.endsWith("not very effective") ? "It’s not very effective." : r.endsWith("critical hit") ? "A critical hit!" : r,
  );
  return [head, ...new Set(lines)];
}

interface Props {
  step: Step;
  before?: Step;
  /** Milliseconds for one action's animation. */
  duration: number;
  picture: (name: string) => string | null | undefined;
}

export function Battlefield({ step, before, duration, picture }: Props) {
  const [still] = useState(() => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false);
  const [landed, setLanded] = useState<Step | null>(null);
  const [line, setLine] = useState(0);
  const text = captions(step);
  useEffect(() => {
    setLine(0);
    const hit = setTimeout(() => setLanded(step), still ? 0 : duration * 0.45);
    const talk = setInterval(() => setLine((n) => n + 1), duration * 0.55);
    return () => { clearTimeout(hit); clearInterval(talk); };
  }, [step, duration, still]);

  const impact = landed === step;
  const [type, category] = (step.move && (MOVES as unknown as Record<string, string[]>)[id(step.move)]) || ["normal", "x"];
  const aim = step.aim.length ? step.aim : category === "x" ? [] : step.targets;
  const failed = step.results.some((r) => r.endsWith("failed"));
  const from = step.actor ? SPOT[step.actor] : undefined;
  const has = (slot: string, word: RegExp) => {
    const name = step.slots[slot]?.name;
    return step.results.some((r) => name && r.includes(name) && word.test(r));
  };
  const weather = step.field.map((f) => WEATHER[f.replace("weather:", "")]).find(Boolean);
  const terrain = step.field.find((f) => f.endsWith("Terrain"))?.split(" ")[0].toLowerCase();

  return (
    <div>
      <div
        className={`bf ${weather ? `bf-${weather}` : ""} ${terrain ? `bf-${terrain}` : ""}`}
        style={{ "--d": `${duration}ms`, "--fx": `var(--type-${type}-border)` } as CSSProperties}
      >
        {step.field.includes("Trick Room") && <div className="bf-trick" />}
        {Object.entries(SPOT).map(([slot, [x, y]]) => {
          const now = step.slots[slot];
          const old = before?.slots[slot];
          const mon: Mon | undefined = impact || !old || old.name !== now?.name ? now : old;
          if (!mon) return null;
          const delta = old && now && old.name === now.name ? now.hp - old.hp : 0;
          const acting = step.actor === slot;
          const lunge = acting && category === "p" && !failed && aim.length > 0;
          const hurt = impact && delta < 0;
          const entered = before !== undefined && old?.name !== now?.name;
          const mega = acting && step.text.includes("Mega Evolved");
          const to = lunge ? aim.map((t) => SPOT[t]).reduce(([a, b], [c, d]) => [a + c / aim.length, b + d / aim.length], [0, 0]) : [x, y];
          return (
            <div
              key={`${slot}-${lunge ? step.text + step.turn : ""}`}
              className={`bf-unit ${slot.startsWith("p1") ? "bf-own" : "bf-foe"} ${lunge ? "bf-lunge" : ""}`}
              style={{ left: `${x}%`, top: `${y}%`, "--x0": `${x}%`, "--y0": `${y}%`, "--x1": `${to[0]}%`, "--y1": `${to[1]}%` } as CSSProperties}
            >
              <div className="bf-tag" style={{ visibility: mon.hp ? "visible" : "hidden" }}>
                <p><span>{mon.name}</span>{mon.status && <b>{STATUS[mon.status]}</b>}<em>{mon.hp}%</em></p>
                <div role="meter" aria-label={`${mon.name} HP`} aria-valuenow={mon.hp} aria-valuemin={0} aria-valuemax={100} className="bf-hp">
                  <div style={{ width: `${mon.hp}%`, background: mon.hp > 50 ? "#34d399" : mon.hp > 20 ? "#fcd34d" : "#fb7185" }} />
                </div>
              </div>
              <div className="bf-body">
                {entered && old && picture(old.name) && <img src={picture(old.name)!} alt="" className="bf-leave" />}
                <img
                  key={`${mon.name}${hurt}`}
                  src={picture(mon.name) ?? undefined}
                  alt={mon.name}
                  className={mon.hp === 0 ? "bf-faint" : mega ? "bf-mega" : hurt ? "bf-hurt" : entered ? "bf-enter" : ""}
                />
                {acting && step.move && category === "x" && <i key={step.text} className="bf-aura" />}
                {((acting && /Protect|Detect|Guard/.test(step.move ?? "")) || has(slot, /protected/)) && <i className="bf-shield" />}
                {has(slot, /rose/) && <i className="bf-boost">▲▲</i>}
                {has(slot, /fell(?! asleep)/) && <i className="bf-boost bf-drop">▼▼</i>}
                {impact && delta !== 0 && <i key={step.text} className={`bf-number ${delta > 0 ? "bf-heal" : ""}`}>{delta > 0 ? "+" : ""}{delta}%</i>}
                {impact && aim.includes(slot) && has(slot, /missed/) && <i className="bf-number">Miss</i>}
              </div>
            </div>
          );
        })}
        {from && !failed && category === "s" &&
          aim.map((t) => (
            <i key={`${step.turn}${step.text}${t}`} className="bf-shot" style={{ "--x0": `${from[0]}%`, "--y0": `${from[1]}%`, "--x1": `${SPOT[t][0]}%`, "--y1": `${SPOT[t][1]}%` } as CSSProperties} />
          ))}
      </div>
      <p aria-live="polite" className="bf-caption">{text[Math.min(line, text.length - 1)]}</p>
    </div>
  );
}
