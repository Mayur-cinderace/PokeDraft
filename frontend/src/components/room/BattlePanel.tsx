import { BattleHistoryItem } from "../battle/BattleHistoryItem";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getBattleRoom,
  runTestBattle,
  startBattle,
  type BattleRoomData,
  type BattleTeam,
} from "../../api/battleClient";
import { Button } from "../../design-system/components/Button";
import { BattleScreen } from "./BattleScreen";
import { TeamEditor } from "./TeamEditor";

export function BattlePanel({ roomCode, token }: { roomCode: string; token: string }) {
  const [data, setData] = useState<BattleRoomData | null>(null);
  const [picks, setPicks] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);

  const load = useCallback(
    () => getBattleRoom(roomCode, token).then(setData),
    [roomCode, token],
  );

  // Poll until the auction has finished and the teams are available.
  useEffect(() => {
    if (data) return;
    const attempt = () => void load().then(() => setMessage(""), (e: Error) => setMessage(e.message));
    attempt();
    const timer = window.setInterval(attempt, 8000);
    return () => window.clearInterval(timer);
  }, [data, load]);

  // A battle left running reopens by itself after a refresh.
  const reopened = useRef(false);
  useEffect(() => {
    if (!data?.matches || reopened.current) return;
    reopened.current = true;
    const live = data.matches.find((m) => m.mine && m.status === "live");
    if (live) setOpenId(live.id);
  }, [data]);

  const run = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setMessage("");
    try {
      await action();
      await load();
      setMessage(done);
    } catch (error) {
      setMessage((error as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!data?.teams) {
    return (
      <section aria-label="Doubles battles" className="panel p-4">
        <h2 className="text-lg font-bold">Doubles battles</h2>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          {message || "Battle teams open when the auction finishes."}
        </p>
      </section>
    );
  }

  const me = data.teams.find((t) => t.is_you);
  const mine = picks ?? me?.selected ?? [];
  const toggle = (id: string) =>
    setPicks(mine.includes(id) ? mine.filter((x) => x !== id) : [...mine, id].slice(0, 6));

  const live = data.matches.find((m) => m.mine && m.status === "live");

  const names = (team: BattleTeam) =>
    team.selected
      .map((id) => team.drafted.find((d) => d.pokemon_id === id)?.display_name ?? id)
      .join(", ");

  return (
    <section aria-label="Doubles battles" className="panel p-4">
      <h2 className="text-lg font-bold">Doubles battles</h2>
      {live && (
        <div className="mt-2 flex flex-wrap items-center gap-3 rounded-xl border border-[var(--accent-gold)] bg-[#241f0c] p-3">
          <p className="mr-auto text-sm">You have a battle in progress, on turn {live.turns}.</p>
          <Button onClick={() => setOpenId(live.id)}>Resume battle</Button>
        </div>
      )}
      {openId && (
        <BattleScreen
          roomCode={roomCode}
          token={token}
          battleId={openId}
          onClose={() => {
            setOpenId(null);
            void load().catch((e: Error) => setMessage(e.message));
          }}
        />
      )}
      {me && (
        <>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Choose six of your Pokémon, one per species ({mine.length}/6).
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            {me.drafted.map((d) => (
              <Button
                key={d.pokemon_id}
                variant={mine.includes(d.pokemon_id) ? "primary" : "secondary"}
                aria-pressed={mine.includes(d.pokemon_id)}
                onClick={() => toggle(d.pokemon_id)}
              >
                {d.display_name} · {d.amount}
              </Button>
            ))}
          </div>
          {mine.length === 6 && (
            <TeamEditor
              roomCode={roomCode}
              token={token}
              ids={mine}
              names={Object.fromEntries(me.drafted.map((d) => [d.pokemon_id, d.display_name]))}
              savedSets={me.sets}
              onSaved={load}
            />
          )}
        </>
      )}
      {message && (
        <p role="status" className="mt-2 text-sm text-[var(--accent-gold)]">
          {message}
        </p>
      )}

      <h3 className="mt-5 font-bold">Opponents</h3>
      {me && !me.saved && <p className="text-xs text-[var(--text-secondary)]">Save your team to play an AI drafter.</p>}
      <ul className="mt-2 divide-y divide-[var(--border-subtle)]">
        {data.teams
          .filter((t) => !t.is_you)
          .map((t) => (
            <li key={t.player_id} className="flex flex-wrap items-center gap-3 py-2">
              <div className="mr-auto">
                <p className="text-sm font-bold">{t.display_name}</p>
                <p className="text-xs text-[var(--text-secondary)]">{names(t)}</p>
              </div>
              {t.is_ai && (
                <Button
                  disabled={busy || !me?.saved || Boolean(live)}
                  title={me?.saved ? undefined : "Save your team first"}
                  onClick={() =>
                    void run(async () => setOpenId((await startBattle(roomCode, token, t.player_id)).id), "")
                  }
                >
                  Play
                </Button>
              )}
              <Button
                variant="secondary"
                disabled={busy || !me}
                onClick={() =>
                  void run(() => runTestBattle(roomCode, token, t.player_id), "Battle finished.")
                }
              >
                Simulate battle
              </Button>
            </li>
          ))}
      </ul>

      {data.matches.length > 0 && <h3 className="mt-5 font-bold">Battle history</h3>}
      {data.matches.map((m) => (
        <BattleHistoryItem key={m.id} log={m.log} names={m.sides.map((s) => s.name)} art={m.art} summary={<>
            {m.sides.map((s) => s.name).join(" vs ")}.{" "}
            {m.status === "live" ? "In progress" : `Winner: ${m.winner ?? "none"}`}, {m.turns} turns
          </>} />
      ))}
    </section>
  );
}
