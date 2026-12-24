import { AuctionStage } from "./AuctionStage";
import { AI_STRATEGY_LABELS } from "../../types/room";
import { useEffect, useState } from "react";
import { Clock3, Crown, LockKeyhole, Sparkles } from "lucide-react";
import { fetchCurrentDataset, fetchPokemonDetail } from "../../api/pokemonClient";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import type { UseAuctionResult } from "../../hooks/useAuction";
import type { AuctionParticipant, AuctionSnapshot } from "../../types/auction";
import type { PokemonDetail } from "../../types/pokemon";
import type { RoomSnapshot } from "../../types/room";

const INPUT_CLASS =
  "min-w-0 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]";

function formatCredits(value: number): string {
  return `${value.toLocaleString()} credits`;
}

function participantLabel(
  participants: AuctionParticipant[],
  playerId: string | null,
): string {
  const found = participants.find((participant) => participant.player_id === playerId);
  if (!found) {
    return "No leader";
  }
  return found.kind === "ai" ? `${found.display_name} (AI)` : found.display_name;
}

function AuctionStatusMessage({ snapshot }: { snapshot: AuctionSnapshot }) {
  const messages: Record<AuctionSnapshot["status"], string> = {
    ready: "Waiting for the host to start the auction.",
    running: "Auction in progress. Follow the current lot and submit bids before its deadline.",
    awaiting_players: "Auction suspended while disconnected participants reconnect.",
    awaiting_ai: "Human rosters are complete. AI drafting is about to start.",
    completed: "Auction completed. Final rosters are shown below.",
    incomplete: "Auction is incomplete. Final participant rosters are shown below.",
  };
  return (
    <StateBanner
      state={snapshot.status === "awaiting_players" ? "disconnected" : "empty"}
      title={snapshot.status.replaceAll("_", " ")}
      description={
        snapshot.status === "running" && snapshot.execution_phase === "ai"
          ? "Human rosters are complete. AI participants are finishing their drafts."
          : messages[snapshot.status]
      }
    />
  );
}

function AuctionCountdown({ snapshot }: { snapshot: AuctionSnapshot }) {
  const [now, setNow] = useState(Date.now());
  const [serverOffset, setServerOffset] = useState(
    () => new Date(snapshot.server_time).getTime() - Date.now(),
  );
  const lot = snapshot.current_lot;

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    setServerOffset(new Date(snapshot.server_time).getTime() - Date.now());
  }, [snapshot.server_time]);

  if (!lot) {
    return <span className="text-sm text-[var(--text-muted)]">No active deadline</span>;
  }

  const remainingMs =
    lot.paused_remaining_ms !== null
      ? lot.paused_remaining_ms
      : lot.deadline_at
        ? Math.max(0, new Date(lot.deadline_at).getTime() - (now + serverOffset))
        : null;
  if (remainingMs === null) {
    return <span className="text-sm text-[var(--text-muted)]">Deadline unavailable</span>;
  }
  const seconds = Math.ceil(remainingMs / 1000);
  const label = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

  return (
    <div className="flex items-center gap-2" aria-live="polite">
      <Clock3 className="h-4 w-4 text-sky-300" aria-hidden="true" />
      <span className="tabular-nums text-lg font-bold" aria-label="Time remaining">
        {label}
      </span>
      {lot.deadline_at && (
        <span className="text-xs text-[var(--text-muted)]">
          Deadline {new Date(lot.deadline_at).toLocaleTimeString()}
        </span>
      )}
      {snapshot.status === "awaiting_players" && (
        <span className="text-xs text-amber-200">Paused</span>
      )}
      {remainingMs === 0 && (
        <span className="text-xs text-amber-200">Waiting for the server</span>
      )}
    </div>
  );
}

function ParticipantCard({
  participant,
}: {
  participant: AuctionParticipant;
}) {
  const progress = Math.min(100, (participant.roster_count / 10) * 100);
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{participant.display_name}</h3>
          <p className="mt-1 flex flex-wrap gap-1.5">
            <StatusPill kind={participant.kind} />
            {participant.kind === "ai" && participant.ai_strategy && (
              <span className="text-xs font-semibold text-violet-300">
                {AI_STRATEGY_LABELS[participant.ai_strategy]}
              </span>
            )}
            <StatusPill
              kind={
                participant.presence === "connected"
                  ? "connected"
                  : participant.presence === "reconnecting"
                    ? "reconnecting"
                    : "unavailable"
              }
              label={participant.presence}
            />
            {participant.participation_status !== "eligible" && (
              <StatusPill kind="unavailable" label={participant.participation_status} />
            )}
          </p>
        </div>
        <div className="text-right text-xs">
          <p>
            <span className="text-[var(--text-muted)]">Available </span>
            <span className="tabular-nums font-semibold">
              {formatCredits(participant.available_credits)}
            </span>
          </p>
          <p className="mt-1 text-[var(--text-secondary)]">
            Spent {formatCredits(participant.spent_credits)}
          </p>
        </div>
      </div>

      <div>
        <div className="flex justify-between text-xs">
          <span>Roster</span>
          <span className="tabular-nums">{participant.roster_count}/10</span>
        </div>
        <div
          className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-800"
          role="progressbar"
          aria-label={`${participant.display_name} roster progress`}
          aria-valuemin={0}
          aria-valuemax={10}
          aria-valuenow={participant.roster_count}
        >
          <div
            className="h-full rounded-full bg-sky-400"
            style={{ width: `${progress}%` }}
          />
        </div>
      </div>

      {participant.roster.length > 0 ? (
        <ul className="space-y-1 border-t border-[var(--border-subtle)] pt-2 text-xs">
          {participant.roster.map((entry) => (
            <li
              key={entry.lot_id}
              className="flex justify-between gap-2 text-[var(--text-secondary)]"
            >
              <span className="truncate">{entry.display_name}</span>
              <span className="shrink-0 tabular-nums">{formatCredits(entry.amount)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="border-t border-[var(--border-subtle)] pt-2 text-xs text-[var(--text-muted)]">
          No Pokémon drafted yet.
        </p>
      )}
    </Card>
  );
}

export interface AuctionPanelProps {
  roomSnapshot: RoomSnapshot;
  currentPlayerId: string;
  socketConnected: boolean;
  auction: UseAuctionResult;
}

export function AuctionPanel({
  roomSnapshot,
  currentPlayerId,
  socketConnected,
  auction,
}: AuctionPanelProps) {
  const snapshot = auction.snapshot;
  const currentRoomPlayer = roomSnapshot.players.find(
    (player) => player.player_id === currentPlayerId,
  );
  const currentParticipant = snapshot?.participants.find(
    (participant) => participant.player_id === currentPlayerId,
  );
  const isConnectedHost =
    currentRoomPlayer?.is_host === true &&
    currentRoomPlayer.presence === "connected" &&
    socketConnected;
  const [customBid, setCustomBid] = useState("");
  const [bidValidationError, setBidValidationError] = useState<string | null>(null);
  const [pokemonDetail, setPokemonDetail] = useState<PokemonDetail | null>(null);
  const [pokemonDetailUnavailable, setPokemonDetailUnavailable] = useState(false);
  const [imageUnavailable, setImageUnavailable] = useState(false);
  const lot = snapshot?.current_lot ?? null;
  const [minimized, setMinimized] = useState(false);
  const [fullPassLot, setFullPassLot] = useState<string | null>(null);
  const live =
    snapshot?.status === "running" ||
    snapshot?.status === "awaiting_ai" ||
    snapshot?.status === "awaiting_players";
  // Opens when the auction goes live and stays open for the final rosters.
  const [wasLive, setWasLive] = useState(false);
  useEffect(() => {
    if (live) setWasLive(true);
  }, [live]);
  const fullScreen = (live || wasLive) && !minimized;

  useEffect(() => {
    if (!fullScreen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMinimized(true);
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [fullScreen]);

  useEffect(() => {
    setPokemonDetail(null);
    setImageUnavailable(false);
    setPokemonDetailUnavailable(false);
    if (!snapshot || !lot) {
      return;
    }

    const controller = new AbortController();
    void (async () => {
      try {
        const dataset = await fetchCurrentDataset(controller.signal);
        if (dataset.id !== snapshot.valuation.dataset_version_id) {
          setPokemonDetailUnavailable(true);
          return;
        }
        const detail = await fetchPokemonDetail(lot.pokemon_id, controller.signal);
        if (detail.id === lot.pokemon_id && detail.display_name === lot.display_name) {
          setPokemonDetail(detail);
        } else {
          setPokemonDetailUnavailable(true);
        }
      } catch {
        if (!controller.signal.aborted) {
          setPokemonDetailUnavailable(true);
        }
      }
    })();
    return () => controller.abort();
  }, [
    lot?.display_name,
    lot?.pokemon_id,
    snapshot?.valuation.dataset_version_id,
  ]);

  if (roomSnapshot.status !== "initialized") {
    return null;
  }

  if (auction.loading && !snapshot) {
    return (
      <Card>
        <StateBanner state="loading" title="Loading auction" />
      </Card>
    );
  }

  if (!snapshot) {
    return (
      <Card>
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-sky-300">
          Auction
        </p>
        <h2 className="mt-1 text-lg font-bold">No auction has been created</h2>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          The room roster is locked. The host can create an auction using the pinned
          valuation ruleset.
        </p>
        {auction.error && (
          <StateBanner
            state="error"
            title="Auction update failed"
            description={auction.error}
            action={
              <Button variant="ghost" onClick={auction.clearError}>
                Dismiss
              </Button>
            }
          />
        )}
        {isConnectedHost && (
          <Button
            className="mt-4"
            loading={auction.busy}
            disabled={auction.busy}
            onClick={() => void auction.createAuction()}
          >
            Create auction
          </Button>
        )}
      </Card>
    );
  }

  const isLeader = lot?.leader_player_id === currentPlayerId;
  const isPassed = auction.passedPlayerIds.has(currentPlayerId);
  const canParticipate =
    currentParticipant?.kind === "human" &&
    currentParticipant.presence === "connected" &&
    currentParticipant.participation_status === "eligible" &&
    socketConnected;
  const canBid =
    snapshot.status === "running" &&
    lot !== null &&
    canParticipate &&
    !isLeader &&
    !isPassed &&
    fullPassLot !== lot.lot_id &&
    lot.minimum_next_bid <= (currentParticipant?.max_bid ?? 0);
  const canPass =
    snapshot.status === "running" &&
    lot !== null &&
    canParticipate &&
    !isLeader &&
    !isPassed &&
    (currentParticipant?.roster_count ?? 10) < 10;
  const presetBase = lot
    ? (lot.current_high_bid ?? lot.opening_bid)
    : 0;
  const presets = [5, 10, 25].map((increment) => ({
    increment,
    amount: presetBase + increment,
  }));
  const customAmount = Number(customBid);
  const customValid =
    customBid.trim() !== "" &&
    Number.isInteger(customAmount) &&
    customAmount % 5 === 0 &&
    lot !== null &&
    customAmount >= lot.minimum_next_bid &&
    customAmount <= (currentParticipant?.max_bid ?? 0);
  const customBidError =
    customBid.trim() === ""
      ? null
      : !Number.isInteger(customAmount) || customAmount % 5 !== 0
        ? "Enter an integer bid that is a multiple of 5."
        : lot && customAmount < lot.minimum_next_bid
          ? `The minimum next bid is ${lot.minimum_next_bid}.`
          : customAmount > (currentParticipant?.max_bid ?? 0)
            ? "The bid exceeds your maximum bid after the roster reserve."
            : null;

  const submitBid = (amount: number) => {
    if (!lot || !canBid || auction.busy) {
      return;
    }
    if (
      !Number.isInteger(amount) ||
      amount % 5 !== 0 ||
      amount < lot.minimum_next_bid ||
      amount > (currentParticipant?.max_bid ?? 0)
    ) {
      setBidValidationError(
        `Enter a multiple of 5 from ${lot.minimum_next_bid} through ${currentParticipant?.max_bid ?? 0}.`,
      );
      return;
    }
    setBidValidationError(null);
    void auction.submitBid(lot.lot_id, amount);
  };

  return (
    <div
      className={
        fullScreen
          ? "fixed inset-0 z-50 space-y-5 overflow-y-auto bg-[var(--bg-canvas)] p-4 sm:p-8"
          : "space-y-5"
      }
    >
      {(live || wasLive) && (
        <div className="flex justify-end">
          <Button variant="ghost" onClick={() => setMinimized((value) => !value)}>
            {fullScreen ? "Exit full screen" : "Open full screen"}
          </Button>
        </div>
      )}
      {auction.error && (
        <StateBanner
          state="error"
          title={auction.uncertain ? "Request result uncertain" : "Auction update failed"}
          description={auction.error}
          action={
            <div className="flex gap-2">
              {auction.uncertain && (
                <Button
                  variant="secondary"
                  loading={auction.busy}
                  onClick={() => void auction.retryUncertainRequest()}
                >
                  Retry same request
                </Button>
              )}
              {!auction.uncertain && (
                <Button variant="ghost" onClick={auction.clearError}>
                  Dismiss
                </Button>
              )}
            </div>
          }
        />
      )}

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-sky-300">
              Auction room {snapshot.room_code}
            </p>
            <h2 className="mt-1 text-xl font-bold">Pokémon auction</h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              {snapshot.valuation.ruleset} · dataset v{snapshot.valuation.dataset_version_id} ·
              valuation v{snapshot.valuation.valuation_version_id} · {snapshot.valuation.formula_version}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill kind="connected" label={snapshot.status.replaceAll("_", " ")} />
            <StatusPill
              kind="loading"
              label={`Auction revision ${snapshot.auction_revision}`}
            />
            {isConnectedHost && snapshot.status === "ready" && (
              <Button
                loading={auction.busy}
                disabled={auction.busy}
                onClick={() => void auction.startAuction()}
              >
                Start auction
              </Button>
            )}
          </div>
        </div>
      </Card>

      <AuctionStatusMessage snapshot={snapshot} />

      {(live || wasLive) && (
        <AuctionStage
          snapshot={snapshot}
          passedPlayerIds={auction.passedPlayerIds}
          currentPlayerId={currentPlayerId}
        />
      )}

      {lot ? (
        <Card>
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(280px,0.9fr)]">
            <div className="flex min-h-56 items-center justify-center rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-4">
              {pokemonDetail?.official_artwork_url && !imageUnavailable ? (
                <img
                  src={pokemonDetail.official_artwork_url}
                  alt={lot.display_name}
                  className="h-56 w-full object-contain"
                  onError={() => setImageUnavailable(true)}
                />
              ) : (
                <div className="text-center text-[var(--text-muted)]">
                  <Sparkles className="mx-auto mb-2 h-8 w-8 text-sky-300" />
                  <p className="text-sm font-semibold">{lot.display_name}</p>
                  <p className="mt-1 text-xs">
                    {pokemonDetailUnavailable || imageUnavailable
                      ? "Pinned Pokémon artwork is unavailable."
                      : "Loading Pokémon artwork..."}
                  </p>
                </div>
              )}
            </div>

            <div className="space-y-4">
              <div>
                <p className="text-xs uppercase tracking-wide text-[var(--text-muted)]">
                  Current lot · attempt {lot.attempt_no}
                </p>
                <h3 className="mt-1 text-2xl font-bold">{lot.display_name}</h3>
                <p className="mt-1 font-mono text-xs text-[var(--text-muted)]">
                  {lot.pokemon_id}
                </p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {pokemonDetail?.types.map((type) => (
                    <TypeBadge key={type} type={type} />
                  ))}
                  {pokemonDetailUnavailable && (
                    <span className="text-xs text-[var(--text-muted)]">
                      Type details unavailable for the pinned dataset.
                    </span>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
                  <p className="text-xs text-[var(--text-muted)]">Opening bid</p>
                  <p className="mt-1 tabular-nums text-lg font-bold">
                    {formatCredits(lot.opening_bid)}
                  </p>
                </div>
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
                  <p className="text-xs text-[var(--text-muted)]">Current high bid</p>
                  <p className="mt-1 tabular-nums text-lg font-bold">
                    {lot.current_high_bid === null
                      ? "No bids"
                      : formatCredits(lot.current_high_bid)}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="flex items-center gap-1.5 text-sm text-[var(--text-secondary)]">
                  {lot.leader_player_id && (
                    <Crown className="h-4 w-4 text-amber-300" aria-hidden="true" />
                  )}
                  Leader: {participantLabel(snapshot.participants, lot.leader_player_id)}
                </p>
                <AuctionCountdown snapshot={snapshot} />
              </div>
              <p className="text-xs text-[var(--text-muted)]">
                {lot.accepted_bid_count} accepted bids · minimum next bid{" "}
                {formatCredits(lot.minimum_next_bid)}
              </p>
            </div>
          </div>

          {snapshot.status === "running" && (
            <div className="mt-5 grid gap-5 border-t border-[var(--border-subtle)] pt-5 lg:grid-cols-2">
              <div>
                <h3 className="text-sm font-semibold">Place a bid</h3>
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  Your available budget:{" "}
                  {formatCredits(currentParticipant?.available_credits ?? 0)} · Maximum bid:{" "}
                  {formatCredits(currentParticipant?.max_bid ?? 0)}
                </p>
                {!canParticipate && (
                  <p className="mt-2 text-xs text-amber-200">
                    Only connected, eligible human participants can bid.
                  </p>
                )}
                {(currentParticipant?.roster_count ?? 0) >= 10 && (
                  <p className="mt-2 text-xs text-amber-200">
                    Your roster is full. You cannot bid or PASS.
                  </p>
                )}
                {isLeader && (
                  <p className="mt-2 text-xs text-amber-200">
                    You are the current leader and cannot bid against yourself.
                  </p>
                )}
                {isPassed && (
                  <p className="mt-2 text-xs text-amber-200">
                    You have passed this lot. Another participant must bid before you can re-enter.
                  </p>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  {lot.current_high_bid === null && (
                    <Button
                      variant="secondary"
                      disabled={!canBid || auction.busy}
                      loading={auction.busy}
                      onClick={() => submitBid(lot.opening_bid)}
                    >
                      Bid at opening ({lot.opening_bid})
                    </Button>
                  )}
                  {presets.map(({ increment, amount }) => (
                    <Button
                      key={increment}
                      variant="secondary"
                      disabled={
                        !canBid ||
                        auction.busy ||
                        amount < lot.minimum_next_bid ||
                        amount > (currentParticipant?.max_bid ?? 0)
                      }
                      onClick={() => submitBid(amount)}
                    >
                      +{increment} ({amount})
                    </Button>
                  ))}
                </div>
                <form
                  className="mt-3 flex flex-wrap gap-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    submitBid(customAmount);
                  }}
                >
                  <label className="min-w-[160px] flex-1">
                    <span className="sr-only">Custom bid amount</span>
                    <input
                      className={`${INPUT_CLASS} w-full`}
                      type="number"
                      min={lot.minimum_next_bid}
                      max={currentParticipant?.max_bid ?? 0}
                      step={5}
                      value={customBid}
                      onChange={(event) => {
                        setCustomBid(event.target.value);
                        setBidValidationError(null);
                      }}
                      placeholder="Custom bid (multiple of 5)"
                      aria-label="Custom bid amount"
                    />
                  </label>
                  <Button
                    type="submit"
                    disabled={!canBid || auction.busy || !customValid}
                    loading={auction.busy}
                  >
                    Submit custom bid
                  </Button>
                </form>
                <p className="mt-2 text-xs text-[var(--text-muted)]">
                  Minimum {formatCredits(lot.minimum_next_bid)} · bids must be multiples of 5.
                </p>
                {(bidValidationError ?? customBidError) && (
                  <p role="alert" className="mt-2 text-xs text-rose-300">
                    {bidValidationError ?? customBidError}
                  </p>
                )}
              </div>

              <div>
                <h3 className="text-sm font-semibold">PASS</h3>
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  PASS does not reset the lot timer. Another valid bid reopens participation. If everyone passes, the lot closes at once.
                </p>
                <Button
                  className="mt-3"
                  variant="danger"
                  disabled={!canPass || auction.busy}
                  loading={auction.busy}
                  onClick={() => void auction.pass(lot.lot_id)}
                >
                  {isPassed ? "Passed this lot" : "PASS"}
                </Button>
                <Button
                  className="mt-3 ml-2"
                  variant="secondary"
                  disabled={
                    snapshot.status !== "running" ||
                    !canParticipate ||
                    isLeader ||
                    (fullPassLot === lot.lot_id && !auction.error) ||
                    auction.busy
                  }
                  onClick={() => {
                    setFullPassLot(lot.lot_id);
                    void auction.pass(lot.lot_id, true);
                  }}
                >
                  Pass completely
                </Button>
                <p className="mt-2 text-xs text-[var(--text-muted)]">
                  Pass completely sits you out until the next Pokémon, even if others keep bidding.
                </p>
              </div>
            </div>
          )}
        </Card>
      ) : (
        <Card>
          <div className="flex items-center gap-3">
            {snapshot.status === "ready" ? (
              <LockKeyhole className="h-5 w-5 text-amber-300" aria-hidden="true" />
            ) : (
              <Clock3 className="h-5 w-5 text-sky-300" aria-hidden="true" />
            )}
            <div>
              <h3 className="font-semibold">
                {snapshot.status === "ready"
                  ? "Waiting for the host to start"
                  : "No active lot"}
              </h3>
              <p className="text-xs text-[var(--text-secondary)]">
                {snapshot.pool_summary.available_count} available ·{" "}
                {snapshot.pool_summary.sold_count} drafted ·{" "}
                {snapshot.pool_summary.exhausted_count} exhausted · retry round{" "}
                {snapshot.pool_summary.retry_round}
              </p>
            </div>
          </div>
        </Card>
      )}

      <Card>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h3 className="font-semibold">Participants and rosters</h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Credits and rosters are authoritative server snapshots.
            </p>
          </div>
          <p className="text-xs text-[var(--text-muted)]">
            {snapshot.pool_summary.available_count} available ·{" "}
            {snapshot.pool_summary.sold_count} drafted ·{" "}
            {snapshot.pool_summary.exhausted_count} exhausted
          </p>
        </div>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {snapshot.participants.map((participant) => (
            <ParticipantCard key={participant.player_id} participant={participant} />
          ))}
        </div>
      </Card>
    </div>
  );
}
