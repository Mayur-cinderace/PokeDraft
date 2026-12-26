import { BattleHistoryItem } from "../battle/BattleHistoryItem";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { listRandomBattles, randomBattleSource, startRandomBattle, type RandomBattleSummary } from "../../api/randomBattleClient";
import { Button } from "../../design-system/components/Button";
import { BattleScreen } from "../room/BattleScreen";

const outcome = (winner: string | null) => (winner === "You (1)" ? "You won" : winner === "AI (2)" ? "You lost" : "Tie");

export function RandomBattle() {
  const [battles, setBattles] = useState<RandomBattleSummary[] | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reopened = useRef(false);

  const load = useCallback(
    () =>
      listRandomBattles().then(
        ({ battles }) => {
          setBattles(battles);
          // A battle left running reopens by itself after a refresh.
          const live = battles.find((b) => b.status === "live");
          if (live && !reopened.current) setOpenId(live.id);
          reopened.current = true;
        },
        (e: Error) => setError(e.message),
      ),
    [],
  );
  useEffect(() => void load(), [load]);

  const start = async () => {
    setBusy(true);
    setError("");
    try {
      setOpenId((await startRandomBattle()).id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      void load();
    }
  };

  const source = useMemo(() => (openId ? randomBattleSource(openId) : undefined), [openId]);
  const live = battles?.find((b) => b.status === "live");
  const past = battles?.filter((b) => b.status !== "live") ?? [];

  return (
    <section aria-label="Random battle" className="panel p-4">
      <h2 className="text-lg font-bold">Random Battle</h2>
      <p className="mt-1 max-w-prose text-sm text-[var(--text-secondary)]">
        Pokémon Champions doubles, Reg M-D. You and the AI each get a random team of six. Bring four and pick your two leads.
      </p>
      <Button className="mt-3 w-full py-3 text-base sm:w-auto sm:px-8" disabled={busy || !battles} onClick={() => (live ? setOpenId(live.id) : void start())}>
        {live ? "Resume battle" : "Start random battle"}
      </Button>
      {error && <p role="alert" className="mt-2 text-sm text-rose-300">{error}</p>}
      {openId && source && (
        <BattleScreen
          key={openId}
          title="Random battle"
          battleId={openId}
          source={source}
          onAgain={() => void start()}
          onClose={() => {
            setOpenId(null);
            void load();
          }}
        />
      )}
      {past.length > 0 && <h3 className="mt-5 font-bold">Random battle history</h3>}
      {past.map((b) => (
        <BattleHistoryItem key={b.id} log={b.log} names={b.names ?? ["You", "AI"]} art={b.art} summary={<>
            {outcome(b.winner)}, {b.turns} turns
          </>} />
      ))}
    </section>
  );
}
