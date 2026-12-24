import { useEffect, useState } from "react";
import type { AuctionSnapshot } from "../../types/auction";

interface Bid {
  lotId: string;
  playerId: string;
  amount: number;
}

/** Who is bidding, how much, and who has dropped out of the current lot. */
export function AuctionStage({
  snapshot,
  passedPlayerIds,
  currentPlayerId,
}: {
  snapshot: AuctionSnapshot;
  passedPlayerIds: ReadonlySet<string>;
  currentPlayerId: string;
}) {
  const lot = snapshot.current_lot;
  // Bids seen since this screen opened, newest first.
  const [bids, setBids] = useState<Bid[]>([]);

  useEffect(() => {
    if (!lot?.leader_player_id || lot.current_high_bid === null) return;
    const bid = {
      lotId: lot.lot_id,
      playerId: lot.leader_player_id,
      amount: lot.current_high_bid,
    };
    setBids((previous) =>
      previous.some((b) => b.lotId === bid.lotId && b.amount === bid.amount)
        ? previous
        : [bid, ...previous].slice(0, 30),
    );
  }, [lot?.lot_id, lot?.leader_player_id, lot?.current_high_bid]);

  const nameOf = (id: string) => {
    if (id === currentPlayerId) return "You";
    return snapshot.participants.find((p) => p.player_id === id)?.display_name ?? "Unknown";
  };
  const lotBids = bids.filter((b) => b.lotId === lot?.lot_id);
  const lastSale = snapshot.participants
    .flatMap((p) => p.roster.map((entry) => ({ ...entry, owner: p.player_id })))
    .sort((a, b) => b.awarded_at.localeCompare(a.awarded_at))[0];

  return (
    <section aria-label="Live bidding" className="space-y-4">
      {lastSale && (
        <p role="status" className="rounded-lg bg-emerald-500/10 px-4 py-2 text-sm text-emerald-200">
          Last sale: {lastSale.display_name} went to {nameOf(lastSale.owner)} for{" "}
          {lastSale.amount.toLocaleString()}.
        </p>
      )}
      {lot && (
        <>
          <div aria-live="polite" className="text-center">
            <p className="text-6xl font-black tabular-nums text-amber-300 sm:text-8xl">
              {(lot.current_high_bid ?? lot.opening_bid).toLocaleString()}
            </p>
            <p className="mt-1 text-lg font-semibold">
              {lot.leader_player_id
                ? `Highest bid on ${lot.display_name}: ${nameOf(lot.leader_player_id)}`
                : `Opening price for ${lot.display_name}. No bids yet.`}
            </p>
          </div>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            {snapshot.participants.map((p) => {
              const leading = p.player_id === lot.leader_player_id;
              const status = leading
                ? "Highest bid"
                : p.roster_count >= 10
                  ? "Roster full"
                  : passedPlayerIds.has(p.player_id)
                    ? "Passed"
                    : p.max_bid < lot.minimum_next_bid
                      ? "Out of budget"
                      : "Still in";
              const last = lotBids.find((b) => b.playerId === p.player_id);
              return (
                <li
                  key={p.player_id}
                  className={`rounded-xl border-2 p-3 text-center ${
                    leading
                      ? "border-amber-300 bg-amber-300/10"
                      : "border-[var(--border-subtle)] bg-[var(--bg-elevated)]"
                  } ${status === "Still in" || leading ? "" : "opacity-50"}`}
                >
                  <p className="truncate font-bold">{nameOf(p.player_id)}</p>
                  <p className="text-sm">{status}</p>
                  <p className="text-xs tabular-nums text-[var(--text-muted)]">
                    {last ? `Bid ${last.amount}, ` : ""}
                    {p.available_credits} left
                  </p>
                </li>
              );
            })}
          </ul>
          {lotBids.length > 0 && (
            <ol aria-label="Recent bids" className="flex gap-2 overflow-x-auto text-sm">
              {lotBids.map((b) => (
                <li key={b.amount} className="shrink-0 rounded-full bg-[var(--bg-elevated)] px-3 py-1">
                  {nameOf(b.playerId)} bid {b.amount}
                </li>
              ))}
            </ol>
          )}
        </>
      )}
    </section>
  );
}
