import { useEffect, useState } from "react";
import { Wand2 } from "lucide-react";
import {
  autofillTeam,
  getTeamOptions,
  saveBattleTeam,
  type BattleSet,
  type PokemonOptions,
  type StatName,
  type TeamOptions,
} from "../../api/battleClient";
import { Button } from "../../design-system/components/Button";

const STATS: [StatName, string][] = [
  ["hp", "HP"],
  ["atk", "Atk"],
  ["def", "Def"],
  ["spa", "SpA"],
  ["spd", "SpD"],
  ["spe", "Spe"],
];

function SetCard({
  name,
  set,
  options,
  natures,
  onChange,
}: {
  name: string;
  set: BattleSet;
  options: PokemonOptions;
  natures: TeamOptions["natures"];
  onChange: (set: BattleSet) => void;
}) {
  const used = STATS.reduce((sum, [stat]) => sum + set.evs[stat], 0);
  const picker = (label: string, value: string, values: [string, string][], change: (v: string) => void) => (
    <label className="block min-w-0 text-xs font-semibold text-[var(--text-secondary)]">
      {label}
      <select className="field mt-1 w-full" value={value} onChange={(e) => change(e.target.value)}>
        {values.map(([id, text]) => (
          <option key={id} value={id}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <fieldset className="min-w-0 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-inset)] p-3">
      <legend className="px-1 font-[family-name:var(--font-display)] text-base font-bold">{name}</legend>
      <p className="text-[11px] font-semibold text-[var(--text-muted)]">
        {options.types.join(" · ")}
        {options.required_item && ` · holds ${options.required_item}`}
      </p>
      <div className="mt-2 grid grid-cols-1 gap-2 min-[420px]:grid-cols-2">
        {[0, 1, 2, 3].map((slot) => (
          <div key={slot} className="min-w-0">
            {picker(
              `Move ${slot + 1}`,
              set.moves[slot] ?? "",
              [
                ["", "(none)"],
                ...options.moves
                  .filter((m) => m.name === set.moves[slot] || !set.moves.includes(m.name))
                  .map((m): [string, string] => [
                    m.name,
                    `${m.name} (${m.type}${m.category === "Status" ? "" : ` ${m.power || "?"}`})`,
                  ]),
              ],
              (value) => {
                const moves = [0, 1, 2, 3].map((i) => (i === slot ? value : (set.moves[i] ?? "")));
                onChange({ ...set, moves });
              },
            )}
          </div>
        ))}
        {picker("Ability", set.ability, options.abilities.map((a) => [a, a]), (ability) =>
          onChange({ ...set, ability }),
        )}
        {picker(
          "Item",
          set.item,
          [
            ...(options.required_item ? [] : [["", "(none)"] as [string, string]]),
            ...options.items.map((i): [string, string] => [i, i]),
          ],
          (item) => onChange({ ...set, item }),
        )}
        {picker(
          "Nature",
          set.nature,
          natures.map((n) => [
            n.name,
            n.plus ? `${n.name} (+${n.plus} −${n.minus})` : `${n.name} (neutral)`,
          ]),
          (nature) => onChange({ ...set, nature }),
        )}
      </div>
      <p className="mt-3 flex justify-between text-xs font-semibold text-[var(--text-secondary)]">
        <span>Stat points (max 32 each)</span>
        <span className={`tabular-nums ${used > 66 ? "text-[var(--accent-red)]" : "text-[var(--accent-gold)]"}`}>
          {used}/66
        </span>
      </p>
      <div className="mt-1 grid grid-cols-3 gap-2 sm:grid-cols-6">
        {STATS.map(([stat, label]) => (
          <label key={stat} className="min-w-0 text-center text-[11px] font-semibold text-[var(--text-muted)]">
            {label}
            <input
              type="number"
              inputMode="numeric"
              min={0}
              max={32}
              className="field mt-0.5 w-full !px-1 text-center"
              value={set.evs[stat]}
              onChange={(e) => {
                const points = Math.min(32, Math.max(0, Math.trunc(Number(e.target.value) || 0)));
                onChange({ ...set, evs: { ...set.evs, [stat]: points } });
              }}
            />
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function TeamEditor({
  roomCode,
  token,
  ids,
  names,
  savedSets,
  onSaved,
}: {
  roomCode: string;
  token: string;
  ids: string[];
  names: Record<string, string>;
  savedSets: BattleSet[] | null;
  onSaved: () => Promise<unknown>;
}) {
  const [options, setOptions] = useState<TeamOptions | null>(null);
  const [sets, setSets] = useState<Record<string, BattleSet>>(() =>
    Object.fromEntries((savedSets ?? []).map((s) => [s.pokemon_id, s])),
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState(savedSets ? "Team saved." : "Not saved yet.");
  const [attempt, setAttempt] = useState(0);
  const key = ids.join(",");

  // Load legal options for the six, and auto-fill any Pokémon that has no set yet.
  useEffect(() => {
    let current = true;
    setOptions(null);
    setError("");
    Promise.all([getTeamOptions(roomCode, token, ids), autofillTeam(roomCode, token, ids)]).then(
      ([loaded, filled]) => {
        if (!current) return;
        setSets((previous) =>
          Object.fromEntries(filled.sets.map((s) => [s.pokemon_id, previous[s.pokemon_id] ?? s])),
        );
        setOptions(loaded);
      },
      (e: Error) => current && setError(e.message),
    );
    return () => {
      current = false;
    };
  }, [roomCode, token, key, attempt]);

  const act = async (action: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const autofill = () =>
    act(async () => {
      const filled = await autofillTeam(roomCode, token, ids);
      setSets(Object.fromEntries(filled.sets.map((s) => [s.pokemon_id, s])));
      setStatus("Auto-filled. Save to keep these sets.");
    });

  const save = () =>
    act(async () => {
      await saveBattleTeam(
        roomCode,
        token,
        ids.map((id) => ({ ...sets[id], moves: sets[id].moves.filter(Boolean) })),
      );
      await onSaved();
      setStatus("Team saved.");
    });

  const errors = error && (
    <ul role="alert" className="mt-3 rounded-lg border border-[var(--status-danger-border)] bg-[var(--status-danger-bg)] px-3.5 py-2 text-sm text-[var(--status-danger-text)]">
      {error.split("\n").map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );

  if (!options) {
    return (
      <div className="mt-4">
        {errors || <p className="text-sm text-[var(--text-secondary)]">Loading legal options…</p>}
        {error && (
          <Button variant="secondary" className="mt-2" onClick={() => setAttempt((n) => n + 1)}>
            Try again
          </Button>
        )}
      </div>
    );
  }

  return (
    <div className="mt-4">
      <div className="grid gap-3 lg:grid-cols-2">
        {options.pokemon.map((o) =>
          sets[o.pokemon_id] ? (
            <SetCard
              key={o.pokemon_id}
              name={names[o.pokemon_id] ?? o.species}
              set={sets[o.pokemon_id]}
              options={o}
              natures={options.natures}
              onChange={(set) => {
                setSets((previous) => ({ ...previous, [o.pokemon_id]: set }));
                setStatus("Unsaved changes. Battles use your last saved team.");
              }}
            />
          ) : null,
        )}
      </div>
      {errors}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button loading={busy} onClick={() => void save()}>
          Save team
        </Button>
        <Button variant="secondary" disabled={busy} onClick={() => void autofill()}>
          <span className="inline-flex items-center gap-1.5">
            <Wand2 className="h-4 w-4" aria-hidden="true" />
            Auto-fill
          </span>
        </Button>
        <p role="status" className="text-sm text-[var(--accent-gold)]">
          {status}
        </p>
      </div>
    </div>
  );
}
