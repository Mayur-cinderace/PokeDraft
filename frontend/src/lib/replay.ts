// Turns the engine's log into one step per action, in the order it was resolved.
import { describe } from "./battleLog";

export interface Mon { name: string; hp: number; status: string; side: number }
export interface Step {
  turn: number;
  text: string;
  actor?: string;
  targets: string[];
  slots: Record<string, Mon>;
  field: string[];
  move?: string;
  aim: string[];
  results: string[];
}
export interface Order { slot: string; name: string; side: number; speed?: number; note: string; moved: boolean }
export interface Replay { steps: Step[]; order: Record<number, Order[]> }

const STATUS: Record<string, string> = { brn: "burned", par: "paralysed", slp: "asleep", frz: "frozen", psn: "poisoned", tox: "badly poisoned" };
const slotOf = (ref = "") => ref.slice(0, 3);
const nameOf = (ref = "") => ref.replace(/^p\d[a-d]?: /, "");
const sideOf = (ref = "") => (ref.startsWith("p2") ? 1 : 0);
const percent = (hp: string) => {
  const [now, max] = hp.split(" ")[0].split("/").map((n) => parseInt(n, 10));
  return max ? Math.max(now ? 1 : 0, Math.round((100 * now) / max)) : 0;
};

export function buildReplay(log: string[], trainers: string[]): Replay {
  const steps: Step[] = [];
  const order: Record<number, Order[]> = {};
  const slots: Record<string, Mon> = {};
  const field = new Set<string>();
  const speeds: Record<string, number> = {};
  let turn = 0;
  let priority = 0;
  let open: { head: string; results: string[]; actor?: string; targets: string[]; move?: string; aim?: string[] } | null = null;

  const owner = (ref: string) => `${trainers[sideOf(ref)]}’s ${nameOf(ref)}`;
  const flush = () => {
    if (!open) return;
    const { head, results, actor, targets, move, aim = [] } = open;
    const text = results.length ? `${head}${head.endsWith(":") ? "" : ":"} ${results.join(", ")}` : head;
    steps.push({ move, aim, results, turn, text, actor, targets: [...new Set(targets)], slots: structuredClone(slots), field: [...field] });
    open = null;
  };
  const start = (head: string, actor?: string, targets: string[] = []) => {
    flush();
    open = { head, results: [], actor, targets };
  };
  // Results belong to the current action; the target is named when it isn't obvious.
  const result = (ref: string, text: string) => {
    open ??= { head: "Field effects:", results: [], targets: [] };
    const slot = slotOf(ref);
    const named = open.targets.length === 1 && open.targets[0] === slot;
    if (slot !== open.actor && !open.targets.includes(slot)) open.targets.push(slot);
    open.results.push(named ? text : `${owner(ref)} ${text}`);
  };
  const acted = (ref: string, note: string) => {
    const list = (order[turn] ??= []);
    const notes = [note];
    if (field.has("Trick Room")) notes.push("Trick Room: slower goes first");
    if (field.has(`Tailwind ${sideOf(ref)}`)) notes.push("Tailwind doubles Speed");
    list.push({ slot: slotOf(ref), name: nameOf(ref), side: sideOf(ref), speed: speeds[slotOf(ref)], note: notes.filter(Boolean).join("; "), moved: true });
  };

  for (const line of log) {
    const [, kind, a = "", b = "", c = "", ...rest] = line.split("|");
    const tags = [c, ...rest].join("|");
    const slot = slotOf(a);
    const from = tags.match(/\[from\] (?:item: |ability: |move: )?([^|]+)/)?.[1];
    switch (kind) {
      case "turn":
        flush();
        turn = Number(a);
        break;
      case "-speed":
        speeds[slot] = Number(b);
        if (c !== "[start]") priority = Number(c);
        break;
      case "move": {
        const spread = tags.match(/\[spread\] ([^|]*)/)?.[1];
        const targets = spread !== undefined ? spread.split(",").filter(Boolean).map(slotOf) : c && !c.startsWith("[") ? [slotOf(c)] : [];
        const foes = targets.filter((t) => t !== slot && slots[t]).map((t) => `${trainers[slots[t].side]}’s ${slots[t].name}`);
        start(`${owner(a)} used ${b}${foes.length ? ` on ${foes.join(" and ")}` : ""}`, slot, targets.filter((t) => t !== slot));
        Object.assign(open!, { move: b, aim: targets.filter((t) => t !== slot) });
        acted(a, priority ? `Priority ${priority > 0 ? "+" : ""}${priority}` : "");
        priority = 0;
        break;
      }
      case "switch":
      case "drag": {
        const [hp, status = ""] = c.split(" ");
        start(`${trainers[sideOf(a)]} sent out ${nameOf(a)}`, slot);
        if (turn && kind === "switch") acted(a, "Switching happens before moves");
        slots[slot] = { name: nameOf(a), hp: percent(hp), status, side: sideOf(a) };
        break;
      }
      case "cant":
        start(`${owner(a)} couldn’t move (${STATUS[b] ?? b.replace(/^.*: /, "")})`, slot);
        acted(a, "");
        break;
      case "-damage":
      case "-heal": {
        if (!slots[slot]) break;
        if (from && /^(brn|psn|tox|Sandstorm|Leftovers|Grassy Terrain|Leech Seed)$/.test(from) && open?.move) flush();
        const now = percent(b);
        const change = Math.abs(slots[slot].hp - now);
        slots[slot].hp = now;
        result(a, `${change}% ${kind === "-heal" ? "healed" : "damage"}${from ? ` from ${STATUS[from] ?? from}` : ""}`);
        break;
      }
      case "-miss":
        result(b || a, "missed");
        break;
      case "-crit":
        result(a, "critical hit");
        break;
      case "-supereffective":
        result(a, "super effective");
        break;
      case "-resisted":
        result(a, "not very effective");
        break;
      case "-immune":
        result(a, "no effect");
        break;
      case "-status":
        if (slots[slot]) slots[slot].status = b;
        result(a, STATUS[b] ?? b);
        break;
      case "-curestatus":
        if (slots[slot]) slots[slot].status = "";
        result(a, "status cured");
        break;
      case "faint":
        if (slots[slot]) Object.assign(slots[slot], { hp: 0, status: "fnt" });
        result(a, "fainted");
        break;
      case "":
      case "upkeep":
        flush();
        break;
      case "-weather":
        for (const f of field) if (f.startsWith("weather:")) field.delete(f);
        if (a !== "none") field.add(`weather:${a}`);
        if (c !== "[upkeep]") {
          open ??= { head: "Field effects:", results: [], targets: [] };
          open.results.push(describe(line)!.replace(/\.$/, ""));
        }
        break;
      case "detailschange":
      case "-formechange":
        if (kind === "detailschange") start(`${owner(a)} Mega Evolved`, slot);
        if (slots[slot]) slots[slot].name = b.split(",")[0];
        break;
      default: {
        if (kind === "-fieldstart") field.add(a.replace("move: ", ""));
        if (kind === "-fieldend") field.delete(a.replace("move: ", ""));
        if (kind === "-sidestart") field.add(`${b.replace("move: ", "")} ${sideOf(a)}`);
        if (kind === "-sideend") field.delete(`${b.replace("move: ", "")} ${sideOf(a)}`);
        if (kind === "-sideend" || kind === "-fieldend") flush();
        const text = describe(line);
        if (!text || kind === "-singleturn" || kind === "-singlemove") break;
        const worded = text.replace(/^The opposing /, `${trainers[1]}’s `);
        if (kind === "win" || kind === "tie" || kind === "forfeit") start(text);
        else {
          open ??= { head: "Field effects:", results: [], targets: [] };
          open.results.push(worded.replace(/\.$/, ""));
        }
      }
    }
  }
  flush();
  // Pokémon that were out but never acted still show their Speed.
  for (const [n, list] of Object.entries(order)) {
    const last = [...steps].reverse().find((s) => s.turn === Number(n) - 1);
    for (const [slot, mon] of Object.entries(last?.slots ?? {})) {
      if (mon.hp && !list.some((o) => o.slot === slot || (o.name === mon.name && o.side === mon.side))) {
        list.push({ slot, name: mon.name, side: mon.side, note: "Didn’t move", moved: false });
      }
    }
  }
  return { steps, order };
}
