import { useEffect, useState } from "react";
import { Crown, Gavel } from "lucide-react";
import type { AuctionSnapshot } from "../../types/auction";

interface Bid {
  lotId: string;
  playerId: string;
  amount: number;
}

/** Compact live bidding strip: last sale, active bidder statuses, and recent bids. */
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
  const [bids, setBids] = useState<Bid[]>([]);

  useEffect(() => {
    if (!lot?.leader_player_id || lot.current_high_bid === null) return;
    const bid = {
      lotId: lot.lot_id,
      playerId: lot.leader_player_id,
      amount: lot.current_high_bid,
    };
    setBids((previous) =>
      previous.some(
        (b) =>
          b.lotId === bid.lotId &&
          b.amount === bid.amount &&
          b.playerId === bid.playerId,
      )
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
    <section aria-label="Live bidding" className="space-y-3">
      {lastSale && (
        <p
          role="status"
          className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-[#09261d] px-3.5 py-2 text-xs text-emerald-200 sm:text-sm"
        >
          <Gavel className="h-4 w-4 shrink-0 text-emerald-300" aria-hidden="true" />
          <span>
            Last sale: <strong className="text-white">{lastSale.display_name}</strong> went to{" "}
            <strong className="text-white">{nameOf(lastSale.owner)}</strong> for{" "}
            <strong className="tabular-nums text-emerald-300">
              {lastSale.amount.toLocaleString()}
            </strong>
            .
          </span>
        </p>
      )}
      {lot && (
        <div className="panel p-3.5">
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-[var(--text-secondary)]" aria-live="polite">
              {lot.leader_player_id
                ? `Highest bid on ${lot.display_name}: ${nameOf(lot.leader_player_id)}`
                : `Opening price for ${lot.display_name}. No bids yet.`}
            </p>
            <span className="tabular-nums text-sm font-bold text-[var(--accent-gold-hover)]">
              {(lot.current_high_bid ?? lot.opening_bid).toLocaleString()} cr
            </span>
          </div>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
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
              const inactive = status !== "Still in" && !leading;
              return (
                <li
                  key={p.player_id}
                  className={`rounded-lg border px-2.5 py-2 text-center ${
                    leading
                      ? "border-[var(--accent-gold)] bg-[#241f0c]"
                      : "border-[var(--border-subtle)] bg-[var(--bg-inset)]"
                  } ${inactive ? "opacity-45" : ""}`}
                >
                  <p className="flex items-center justify-center gap-1 truncate text-xs font-bold">
                    {leading && (
                      <Crown className="h-3 w-3 shrink-0 text-[var(--accent-gold)]" aria-hidden="true" />
                    )}
                    <span className="truncate">{nameOf(p.player_id)}</span>
                  </p>
                  <p
                    className={`mt-0.5 text-[11px] font-semibold ${
                      leading
                        ? "text-[var(--accent-gold-hover)]"
                        : status === "Still in"
                          ? "text-emerald-300"
                          : "text-[var(--text-muted)]"
                    }`}
                  >
                    {status}
                  </p>
                  <p className="text-[10px] tabular-nums text-[var(--text-muted)]">
                    {last ? `Bid ${last.amount}, ` : ""}
                    {p.available_credits} left
                  </p>
                </li>
              );
            })}
          </ul>
          {lotBids.length > 0 && (
            <ol aria-label="Recent bids" className="mt-2.5 flex gap-1.5 overflow-x-auto text-xs">
              {lotBids.map((b) => (
                <li
                  key={`${b.lotId}-${b.amount}-${b.playerId}`}
                  className="shrink-0 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-inset)] px-2.5 py-0.5 text-[var(--text-secondary)]"
                >
                  <strong className="text-[var(--text-primary)]">{nameOf(b.playerId)}</strong> bid{" "}
                  <span className="tabular-nums font-semibold text-[var(--accent-gold-hover)]">{b.amount}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}
