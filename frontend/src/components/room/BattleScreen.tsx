import { useCallback, useEffect, useMemo, useState, type CSSProperties } from "react";
import {
  forfeitBattle,
  getBattle,
  sendChoice,
  type Decision,
  type LiveBattle,
  type Reserve,
} from "../../api/battleClient";
import { Button } from "../../design-system/components/Button";
import { BattleReplay } from "../battle/BattleReplay";
import { trainerName } from "../battle/BattleHistoryItem";

const STATUS_LABEL: Record<string, string> = {
  brn: "Burned",
  par: "Paralysed",
  slp: "Asleep",
  frz: "Frozen",
  psn: "Poisoned",
  tox: "Badly poisoned",
  fnt: "Fainted",
};
const STATS: Record<string, string> = { atk: "Atk", def: "Def", spa: "SpA", spd: "SpD", spe: "Spe", accuracy: "Acc", evasion: "Eva" };
const typeStyle = (type: string) => {
  const key = type.toLowerCase();
  return {
    background: `var(--type-${key}-bg)`,
    borderColor: `var(--type-${key}-border)`,
    color: `var(--type-${key}-text)`,
  } as CSSProperties;
};
const chosen = (on: boolean) =>
  on ? "border-[var(--accent-gold)] bg-[#241f0c]" : "border-[var(--border-subtle)] bg-[var(--bg-inset)]";
const option = "cursor-pointer rounded-xl border px-3 py-2 text-left text-sm disabled:cursor-not-allowed disabled:opacity-40";

function ReserveButton({ mon, selected, disabled, onClick, note }: { mon: Reserve; selected: boolean; disabled?: boolean; onClick: () => void; note?: string }) {
  return (
    <button type="button" className={`${option} ${chosen(selected)}`} aria-pressed={selected} disabled={disabled} onClick={onClick}>
      <span className="block font-bold">{mon.name}</span>
      <span className="block text-xs text-[var(--text-secondary)]">
        {note ?? `${mon.hp}/${mon.maxhp} HP ${STATUS_LABEL[mon.status] ?? ""}`}
      </span>
    </button>
  );
}

interface Pick {
  move?: number;
  target?: string;
  switch?: number;
}

/** Collects the whole turn for both active Pokémon, then sends it at once. */
export function DecisionForm({ decision, busy, onSubmit }: { decision: Decision; busy: boolean; onSubmit: (choice: string) => void }) {
  const [team, setTeam] = useState<number[]>([]);
  const [picks, setPicks] = useState<Pick[]>([{}, {}]);
  const [mega, setMega] = useState<number | null>(null);
  const set = (slot: number, pick: Pick) => setPicks((all) => all.map((p, i) => (i === slot ? pick : p)));
  const taken = (slot: number) => picks[1 - slot]?.switch;

  if (decision.phase === "over") return null;

  if (decision.phase === "preview") {
    const role = (n: number) => (n < 2 ? "Lead" : "Back");
    return (
      <div className="panel space-y-3 p-3">
        <h3 className="text-lg font-bold">
          Bring {decision.pick}. The first two you tap lead.
        </h3>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {decision.roster.map((mon) => {
            const order = team.indexOf(mon.index);
            return (
              <ReserveButton
                key={mon.index}
                mon={mon}
                selected={order >= 0}
                disabled={order < 0 && team.length === decision.pick}
                note={order >= 0 ? `${role(order)}, pick ${order + 1}` : mon.types.join(" / ")}
                onClick={() => setTeam(order >= 0 ? team.filter((i) => i !== mon.index) : [...team, mon.index])}
              />
            );
          })}
        </div>
        <Button className="w-full" disabled={busy || team.length !== decision.pick} onClick={() => onSubmit(`team ${team.join(", ")}`)}>
          Start battle
        </Button>
      </div>
    );
  }

  if (decision.phase === "switch") {
    const count = picks.filter((p) => p.switch).length;
    return (
      <div className="panel space-y-3 p-3">
        <h3 className="text-lg font-bold">Choose {decision.count > 1 ? "replacements" : "a replacement"}</h3>
        {decision.slots.map((slot, i) =>
          slot.forced && slot.switches.length ? (
            <fieldset key={i}>
              <legend className="mb-1 text-sm">In place of {slot.name}</legend>
              <div className="grid grid-cols-2 gap-2">
                {slot.switches.map((mon) => (
                  <ReserveButton
                    key={mon.index}
                    mon={mon}
                    selected={picks[i].switch === mon.index}
                    disabled={taken(i) === mon.index || (!picks[i].switch && count >= decision.count)}
                    onClick={() => set(i, picks[i].switch === mon.index ? {} : { switch: mon.index })}
                  />
                ))}
              </div>
            </fieldset>
          ) : null,
        )}
        <Button
          className="w-full"
          disabled={busy || count !== decision.count}
          onClick={() => onSubmit(decision.slots.map((_, i) => (picks[i].switch ? `switch ${picks[i].switch}` : "pass")).join(", "))}
        >
          Send in
        </Button>
      </div>
    );
  }

  const commands = decision.slots.map((slot, i) => {
    if (slot.pass) return "pass";
    const pick = picks[i];
    if (pick.switch) return `switch ${pick.switch}`;
    const move = slot.moves?.find((m) => m.index === pick.move);
    if (!move || (move.targets.length > 1 && !pick.target)) return null;
    const target = move.targets.length === 1 ? move.targets[0].loc : pick.target;
    return `move ${move.index}${target && move.targets.length ? ` ${target}` : ""}${mega === i ? " mega" : ""}`;
  });

  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-2">
        {decision.slots.map((slot, i) => {
          if (slot.pass) return null;
          const pick = picks[i];
          const move = slot.moves?.find((m) => m.index === pick.move);
          return (
            <fieldset key={i} className="panel min-w-0 p-3">
              <legend className="sr-only">{slot.name}</legend>
              <h3 className="font-bold">What will {slot.name} do?</h3>
              <div className="mt-2 grid grid-cols-2 gap-2">
                {slot.moves?.map((m) => (
                  <button
                    key={m.index}
                    type="button"
                    className={`${option} ${pick.move === m.index ? "ring-2 ring-[var(--accent-gold)]" : ""}`}
                    style={typeStyle(m.type)}
                    aria-pressed={pick.move === m.index}
                    disabled={m.disabled}
                    onClick={() => set(i, { move: m.index })}
                  >
                    <span className="block font-bold text-[var(--text-primary)]">{m.name}</span>
                    <span className="block text-[11px]">
                      {m.type}
                      {m.power ? `, ${m.power} power` : ""}
                      {m.maxpp ? `, ${m.pp}/${m.maxpp} PP` : ""}
                    </span>
                  </button>
                ))}
              </div>
              {move && move.targets.length > 1 && (
                <div role="group" aria-label={`Target for ${move.name}`} className="mt-2 flex flex-wrap gap-2">
                  <span className="self-center text-xs text-[var(--text-secondary)]">Target</span>
                  {move.targets.map((t) => (
                    <button key={t.loc} type="button" className={`${option} ${chosen(pick.target === t.loc)}`} aria-pressed={pick.target === t.loc} onClick={() => set(i, { move: move.index, target: t.loc })}>
                      {t.label}
                    </button>
                  ))}
                </div>
              )}
              {move?.area && <p className="mt-2 text-xs text-[var(--text-secondary)]">Affects: {move.area}</p>}
              {slot.canMega && (
                <label className="mt-2 flex items-center gap-2 text-sm font-bold text-[var(--accent-gold)]">
                  <input type="checkbox" checked={mega === i} disabled={Boolean(pick.switch)} onChange={(e) => setMega(e.target.checked ? i : null)} />
                  Mega Evolve
                </label>
              )}
              <p className="mt-3 mb-1 text-xs text-[var(--text-secondary)]">
                {slot.trapped ? "Trapped: it can’t switch out." : slot.switches?.length ? "Or switch to" : "No one left to switch to."}
              </p>
              <div className="grid grid-cols-2 gap-2">
                {slot.switches?.map((mon) => (
                  <ReserveButton
                    key={mon.index}
                    mon={mon}
                    selected={pick.switch === mon.index}
                    disabled={taken(i) === mon.index}
                    onClick={() => {
                      set(i, { switch: mon.index });
                      if (mega === i) setMega(null);
                    }}
                  />
                ))}
              </div>
            </fieldset>
          );
        })}
      </div>
      <Button className="w-full py-3 text-base" disabled={busy || commands.includes(null)} onClick={() => onSubmit(commands.join(", "))}>
        Confirm turn
      </Button>
    </div>
  );
}

const POINTS: Record<string, string> = { hp: "HP", ...STATS };

function OwnTeam({ battle }: { battle: LiveBattle }) {
  return (
    <section aria-label="Your team" className="panel p-3">
      <h3 className="font-bold">Your team</h3>
      <ul className="mt-2 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {battle.team?.map((set, i) => (
          <li key={set.pokemon_id} className="flex min-w-0 gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-inset)] p-2 text-xs">
            {battle.art[0][i] && <img src={battle.art[0][i]!} alt="" className="h-14 w-14 shrink-0 object-contain" />}
            <div className="min-w-0 text-[var(--text-secondary)]">
              <p className="text-sm font-bold text-[var(--text-primary)]">{battle.view.you_team[i].name}</p>
              <p>{battle.view.you_team[i].types.join(" / ")}</p>
              <p>{set.ability}, {set.item}</p>
              <p className="text-[var(--text-primary)]">{set.moves.join(", ")}</p>
              <p>
                {set.nature}; {Object.entries(set.evs).filter(([, n]) => n > 0).map(([stat, n]) => `${n} ${POINTS[stat]}`).join(", ")}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export interface BattleSource {
  load: () => Promise<LiveBattle>;
  choose: (choice: string, step: number) => Promise<LiveBattle>;
  forfeit: () => Promise<unknown>;
  /** Only random battles can draw new teams. */
  reroll?: () => Promise<LiveBattle>;
}

interface Props {
  roomCode?: string;
  token?: string;
  battleId: string;
  onClose: () => void;
  /** Replaces the room's battle API. Keep it memoised. */
  source?: BattleSource;
  title?: string;
  onAgain?: () => void;
}

export function BattleScreen({ roomCode = "", token = "", battleId, onClose, source, title = "Doubles battle", onAgain }: Props) {
  const [battle, setBattle] = useState<LiveBattle | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [caughtUp, setCaughtUp] = useState(true);

  const api = useMemo<BattleSource>(
    () =>
      source ?? {
        load: () => getBattle(roomCode, token, battleId),
        choose: (choice, step) => sendChoice(roomCode, token, battleId, choice, step),
        forfeit: () => forfeitBattle(roomCode, token, battleId),
      },
    [source, roomCode, token, battleId],
  );
  const load = useCallback(() => api.load().then(setBattle), [api]);
  useEffect(() => {
    void load().catch((e: Error) => setError(e.message));
  }, [load]);

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
      await load().catch(() => {});
    } finally {
      setBusy(false);
    }
  };

  const view = battle?.view;
  const over = battle?.status === "finished";
  const art: Record<string, string | null> = {};
  if (battle && view) {
    [view.you_team, view.foe_team].forEach((team, side) => team.forEach((mon, i) => (art[mon.name] = battle.art[side][i])));
  }

  return (
    <div role="dialog" aria-modal="true" aria-label="Battle" className="fixed inset-0 z-50 overflow-y-auto bg-[var(--bg-canvas)] bg-[radial-gradient(ellipse_80%_45%_at_50%_-5%,#3d2f86,transparent_70%)] p-3 sm:p-5">
      <div className="mx-auto max-w-6xl space-y-3">
        <header className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-2xl font-extrabold">{title}</h2>
          <div className="flex flex-wrap gap-2">
            {battle && !over && (
              <Button
                variant="danger"
                disabled={busy}
                onClick={() =>
                  confirming
                    ? void run(async () => {
                        await api.forfeit();
                        onClose();
                      })
                    : setConfirming(true)
                }
              >
                {confirming ? "Confirm forfeit" : "Forfeit"}
              </Button>
            )}
            <Button variant="secondary" onClick={onClose}>
              {over ? "Close" : "Leave for now"}
            </Button>
          </div>
        </header>
        {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
        {!battle || !view ? (
          <p className="text-sm text-[var(--text-secondary)]">
            {error ? "The battle is saved. Close and resume it once the servers are running." : "Loading the battle…"}
          </p>
        ) : (
          <div className="space-y-3">
              {view.turn === 0 ? (
                <section aria-label="Opposing team" className="stage panel p-3">
                  <h3 className="font-bold">{view.foe.name}’s team</h3>
                  <ul className="mt-2 grid grid-cols-3 gap-2 sm:grid-cols-6">
                    {view.foe_team.map((mon, i) => (
                      <li key={mon.name} className="text-center text-xs">
                        {battle.art[1][i] && <img src={battle.art[1][i]!} alt="" className="mx-auto h-20 w-full object-contain" />}
                        <span className="block font-bold">{mon.name}</span>
                        <span className="text-[var(--text-muted)]">{mon.types.join(" / ")}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : (
                <BattleReplay live={!over} log={view.log} trainers={[view.you.name, view.foe.name].map(trainerName)} art={art} onCaughtUp={setCaughtUp} />
              )}
              {view.turn > 0 && !caughtUp ? null : over ? (
                <div role="status" className="panel p-4 text-center">
                  <p className="text-2xl font-extrabold text-[var(--accent-gold)]">
                    {battle.winner === view.you.name ? "You win!" : battle.winner === view.foe.name ? "You lose" : "It’s a tie"}
                  </p>
                  {onAgain ? (
                    <Button className="mt-2" onClick={onAgain}>Play again</Button>
                  ) : (
                    <Button className="mt-2" onClick={onClose}>Back to the room</Button>
                  )}
                </div>
              ) : (
                <>
                  {view.decision.phase === "preview" && api.reroll && (
                    <>
                      <OwnTeam battle={battle} />
                      <Button variant="secondary" className="w-full" disabled={busy} onClick={() => void run(async () => setBattle(await api.reroll!()))}>
                        Reroll team
                      </Button>
                    </>
                  )}
                <DecisionForm
                  key={`${battle.step}-${battle.rerolls ?? 0}`}
                  decision={view.decision}
                  busy={busy}
                  onSubmit={(choice) => void run(async () => setBattle(await api.choose(choice, battle.step)))}
                />
                </>
              )}
          </div>
        )}
      </div>
    </div>
  );
}
