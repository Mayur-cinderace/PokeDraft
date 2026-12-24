import { AuctionStage } from "./AuctionStage";
import { AI_STRATEGY_LABELS } from "../../types/room";
import { useEffect, useState } from "react";
import { Clock3, Crown, LockKeyhole, Maximize2, Minimize2, Sparkles } from "lucide-react";
import { fetchCurrentDataset, fetchPokemonDetail } from "../../api/pokemonClient";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill, type StatusKind } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import { POKEMON_TYPES } from "../../design-system/types";
import type { UseAuctionResult } from "../../hooks/useAuction";
import type { AuctionParticipant, AuctionSnapshot } from "../../types/auction";
import type { PokemonDetail } from "../../types/pokemon";
import type { RoomSnapshot } from "../../types/room";

const INPUT_CLASS =
  "min-w-0 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]";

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

function auctionStatusPillKind(status: AuctionSnapshot["status"]): StatusKind {
  switch (status) {
    case "running":
    case "completed":
      return "connected";
    case "awaiting_players":
      return "reconnecting";
    case "incomplete":
      return "error";
    case "ready":
    case "awaiting_ai":
    default:
      return "loading";
  }
}

function AuctionStatusMessage({ snapshot }: { snapshot: AuctionSnapshot }) {
  if (snapshot.status === "running" && snapshot.execution_phase !== "ai") {
    return null;
  }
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
    const timer = window.setInterval(() => setNow(Date.now()), 500);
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
  const isCritical = seconds <= 5 && snapshot.status === "running";
  const isUrgent = seconds <= 10 && !isCritical && snapshot.status === "running";
  const scale = Math.min(1, Math.max(0, remainingMs / 60_000));

  return (
    <div className="space-y-1.5" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2">
        <Clock3
          className={`h-4 w-4 ${
            isCritical ? "text-rose-400" : isUrgent ? "text-amber-300" : "text-[#f5c518]"
          }`}
          aria-hidden="true"
        />
        <span
          className={`tabular-nums text-lg font-bold ${
            isCritical ? "text-rose-300" : isUrgent ? "text-amber-300" : "text-[var(--text-primary)]"
          }`}
          aria-label="Time remaining"
        >
          {label}
        </span>
        {lot.deadline_at && (
          <span className="text-xs text-[var(--text-muted)]">
            Deadline {new Date(lot.deadline_at).toLocaleTimeString()}
          </span>
        )}
        {snapshot.status === "awaiting_players" && (
          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-semibold text-amber-200">
            Paused
          </span>
        )}
        {remainingMs === 0 && (
          <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-semibold text-amber-200">
            Waiting for the server
          </span>
        )}
      </div>
      <div className="h-1 w-full overflow-hidden rounded-full bg-[#1a223d]" aria-hidden="true">
        <div
          className={`h-full origin-left ${
            isCritical ? "bg-rose-500" : isUrgent ? "bg-amber-400" : "bg-[#f5c518]"
          }`}
          style={{ transform: `scaleX(${scale})` }}
        />
      </div>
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
    <div className="space-y-2.5 rounded-xl border border-[var(--border-subtle)] bg-[#0e1324] p-3.5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate text-sm font-bold">{participant.display_name}</h3>
          <div className="mt-1 flex flex-wrap items-center gap-1">
            <StatusPill kind={participant.kind} />
            {participant.kind === "ai" && participant.ai_strategy && (
              <span className="text-[10px] font-semibold text-violet-300">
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
          </div>
        </div>
        <div className="text-right text-xs">
          <p>
            <span className="text-[var(--text-muted)]">Available </span>
            <span className="tabular-nums font-bold text-emerald-300">
              {formatCredits(participant.available_credits)}
            </span>
          </p>
          <p className="mt-0.5 text-[var(--text-secondary)]">
            Spent <span className="tabular-nums">{formatCredits(participant.spent_credits)}</span>
          </p>
        </div>
      </div>

      <div>
        <div className="flex justify-between text-[11px]">
          <span className="text-[var(--text-secondary)]">Roster</span>
          <span className="tabular-nums font-semibold">{participant.roster_count}/10</span>
        </div>
        <div
          className="mt-1 h-1.5 overflow-hidden rounded-full bg-[#1a223d]"
          role="progressbar"
          aria-label={`${participant.display_name} roster progress`}
          aria-valuemin={0}
          aria-valuemax={10}
          aria-valuenow={participant.roster_count}
        >
          <div
            className="h-full rounded-full bg-[#f5c518]"
            style={{ width: `${progress}%` }}
          />
        </div>
      </div>

      {participant.roster.length > 0 ? (
        <ul className="space-y-1 border-t border-[var(--border-subtle)] pt-2 text-xs">
          {participant.roster.map((entry) => (
            <li
              key={entry.lot_id}
              className="flex items-center justify-between gap-2 text-[var(--text-secondary)]"
            >
              <span className="truncate font-medium text-[var(--text-primary)]">
                {entry.display_name}
              </span>
              <span className="shrink-0 tabular-nums font-semibold text-[#ffd84d]">
                {formatCredits(entry.amount)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="border-t border-[var(--border-subtle)] pt-2 text-[11px] text-[var(--text-muted)]">
          No Pokémon drafted yet.
        </p>
      )}
    </div>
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
  const [wasLive, setWasLive] = useState(false);
  useEffect(() => {
    if (live) setWasLive(true);
  }, [live]);
  const fullScreen = (live || wasLive) && !minimized;

  useEffect(() => {
    setCustomBid("");
    setBidValidationError(null);
    setFullPassLot((prev) => (prev === lot?.lot_id ? prev : null));
  }, [lot?.lot_id]);

  useEffect(() => {
    if (auction.error && fullPassLot === lot?.lot_id) {
      setFullPassLot(null);
    }
  }, [auction.error, fullPassLot, lot?.lot_id]);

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
        <p className="text-[11px] font-bold tracking-[0.16em] text-[#ffd84d] uppercase">
          Auction
        </p>
        <h2 className="mt-0.5 text-lg font-bold">No auction has been created</h2>
        <p className="mt-1 text-xs text-[var(--text-secondary)]">
          The room roster is locked. The host can create an auction using the pinned
          valuation ruleset.
        </p>
        {auction.error && (
          <div className="mt-3">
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
          </div>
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
  const isFullPassed = fullPassLot !== null && fullPassLot === lot?.lot_id && !auction.error;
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
    !isFullPassed &&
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

  const primaryType = pokemonDetail?.types[0];
  const lotAccent = primaryType ? POKEMON_TYPES[primaryType]?.borderVar : undefined;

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
          ? "fixed inset-0 z-50 space-y-4 overflow-y-auto bg-[var(--bg-canvas)] p-4 sm:p-6"
          : "space-y-4"
      }
    >
      <Card className="py-3.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-bold">Pokémon auction</h2>
              <span className="rounded bg-[#0e1324] px-2 py-0.5 font-mono text-xs font-bold text-[#ffd84d]">
                {snapshot.room_code}
              </span>
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              {snapshot.valuation.ruleset} · dataset v{snapshot.valuation.dataset_version_id} ·
              valuation v{snapshot.valuation.valuation_version_id} · {snapshot.valuation.formula_version}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <StatusPill
              kind={auctionStatusPillKind(snapshot.status)}
              label={snapshot.status.replaceAll("_", " ")}
            />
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
            {(live || wasLive) && (
              <Button
                variant="secondary"
                onClick={() => setMinimized((value) => !value)}
                className="px-3 py-1 text-xs"
              >
                {fullScreen ? (
                  <>
                    <Minimize2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Exit full screen
                  </>
                ) : (
                  <>
                    <Maximize2 className="h-3.5 w-3.5" aria-hidden="true" />
                    Open full screen
                  </>
                )}
              </Button>
            )}
          </div>
        </div>
      </Card>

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

      <AuctionStatusMessage snapshot={snapshot} />

      {lot ? (
        <Card className="p-4 sm:p-5">
          <div className="grid gap-5 lg:grid-cols-[minmax(240px,0.85fr)_minmax(0,1.15fr)]">
            <div
              className="flex flex-col justify-between rounded-xl border border-[var(--border-subtle)] bg-[#0e1324] p-4"
              style={lotAccent ? { borderTopColor: lotAccent, borderTopWidth: "3px" } : undefined}
            >
              <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)] uppercase">
                <span className="font-bold tracking-wider">Attempt {lot.attempt_no}</span>
                <span className="font-mono">{lot.pokemon_id}</span>
              </div>

              <div className="my-3 flex h-52 items-center justify-center">
                {pokemonDetail?.official_artwork_url && !imageUnavailable ? (
                  <img
                    src={pokemonDetail.official_artwork_url}
                    alt={lot.display_name}
                    decoding="async"
                    className="h-full w-full object-contain"
                    onError={() => setImageUnavailable(true)}
                  />
                ) : (
                  <div className="text-center text-[var(--text-muted)]">
                    <Sparkles className="mx-auto mb-1.5 h-7 w-7 text-[#f5c518]" />
                    <p className="text-sm font-semibold">{lot.display_name}</p>
                    <p className="mt-1 text-xs">
                      {pokemonDetailUnavailable || imageUnavailable
                        ? "Pinned Pokémon artwork is unavailable."
                        : "Loading Pokémon artwork..."}
                    </p>
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-2xl font-bold text-[var(--text-primary)]">{lot.display_name}</h3>
                <div className="mt-2 flex flex-wrap gap-1.5">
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
            </div>

            <div className="flex flex-col justify-between gap-4">
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg border border-[var(--border-subtle)] bg-[#0e1324] p-3">
                  <p className="text-[11px] text-[var(--text-muted)]">Opening bid</p>
                  <p className="mt-0.5 tabular-nums text-xl font-bold">
                    {formatCredits(lot.opening_bid)}
                  </p>
                </div>
                <div className="rounded-lg border border-[#f5c518]/40 bg-[#1e1b10] p-3">
                  <p className="text-[11px] text-[#ffd84d]/80">Current high bid</p>
                  <p className="mt-0.5 tabular-nums text-xl font-bold text-[#ffd84d]">
                    {lot.current_high_bid === null
                      ? "No bids"
                      : formatCredits(lot.current_high_bid)}
                  </p>
                </div>
              </div>

              <div className="space-y-2 rounded-lg border border-[var(--border-subtle)] bg-[#0e1324] p-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <p className="flex items-center gap-1.5 text-[var(--text-secondary)]">
                    {lot.leader_player_id && (
                      <Crown className="h-3.5 w-3.5 text-[#f5c518]" aria-hidden="true" />
                    )}
                    Leader:{" "}
                    <span className="font-bold text-[var(--text-primary)]">
                      {participantLabel(snapshot.participants, lot.leader_player_id)}
                    </span>
                  </p>
                  <span className="text-[var(--text-muted)]">
                    {lot.accepted_bid_count} accepted bids · min next{" "}
                    <strong className="tabular-nums text-[var(--text-secondary)]">
                      {formatCredits(lot.minimum_next_bid)}
                    </strong>
                  </span>
                </div>
                <AuctionCountdown snapshot={snapshot} />
              </div>

              {snapshot.status === "running" && (
                <div className="space-y-3 border-t border-[var(--border-subtle)] pt-3">
                  <div>
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h3 className="text-sm font-bold">Place a bid</h3>
                      <p className="text-xs text-[var(--text-secondary)]">
                        Your available budget:{" "}
                        {formatCredits(currentParticipant?.available_credits ?? 0)} · Maximum bid:{" "}
                        {formatCredits(currentParticipant?.max_bid ?? 0)}
                      </p>
                    </div>
                    {!canParticipate && (
                      <p className="mt-1.5 rounded-md border border-amber-500/30 bg-[#22190c] px-2.5 py-1 text-xs text-amber-200">
                        Only connected, eligible human participants can bid.
                      </p>
                    )}
                    {(currentParticipant?.roster_count ?? 0) >= 10 && (
                      <p className="mt-1.5 rounded-md border border-amber-500/30 bg-[#22190c] px-2.5 py-1 text-xs text-amber-200">
                        Your roster is full. You cannot bid or PASS.
                      </p>
                    )}
                    {isLeader && (
                      <p className="mt-1.5 rounded-md border border-amber-500/30 bg-[#22190c] px-2.5 py-1 text-xs text-amber-200">
                        You are the current leader and cannot bid against yourself.
                      </p>
                    )}
                    {isPassed && (
                      <p className="mt-1.5 rounded-md border border-amber-500/30 bg-[#22190c] px-2.5 py-1 text-xs text-amber-200">
                        You have passed this lot. Another participant must bid before you can re-enter.
                      </p>
                    )}

                    <div className="mt-2.5 flex flex-wrap gap-2">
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
                      className="mt-2.5 flex flex-wrap gap-2"
                      onSubmit={(event) => {
                        event.preventDefault();
                        submitBid(customAmount);
                      }}
                    >
                      <label className="min-w-[160px] flex-1">
                        <span className="sr-only">Custom bid amount</span>
                        <input
                          className={`${INPUT_CLASS} w-full tabular-nums`}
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
                    {(bidValidationError ?? customBidError) && (
                      <p role="alert" className="mt-1.5 text-xs font-medium text-rose-300">
                        {bidValidationError ?? customBidError}
                      </p>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-subtle)] pt-3">
                    <p className="max-w-sm text-[11px] text-[var(--text-muted)]">
                      PASS does not reset the lot timer. Pass completely sits you out until the next Pokémon.
                    </p>
                    <div className="flex flex-wrap gap-2">
                      <Button
                        variant="danger"
                        disabled={!canPass || auction.busy}
                        loading={auction.busy}
                        onClick={() => void auction.pass(lot.lot_id)}
                      >
                        {isPassed ? "Passed this lot" : "PASS"}
                      </Button>
                      <Button
                        variant="secondary"
                        disabled={
                          snapshot.status !== "running" ||
                          !canParticipate ||
                          isLeader ||
                          isFullPassed ||
                          auction.busy
                        }
                        onClick={() => {
                          setFullPassLot(lot.lot_id);
                          void auction.pass(lot.lot_id, true);
                        }}
                      >
                        Pass completely
                      </Button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </Card>
      ) : (
        <Card>
          <div className="flex items-center gap-3">
            {snapshot.status === "ready" ? (
              <LockKeyhole className="h-5 w-5 text-amber-300" aria-hidden="true" />
            ) : (
              <Clock3 className="h-5 w-5 text-[#f5c518]" aria-hidden="true" />
            )}
            <div>
              <h3 className="font-bold">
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

      {(live || wasLive) && (
        <AuctionStage
          snapshot={snapshot}
          passedPlayerIds={auction.passedPlayerIds}
          currentPlayerId={currentPlayerId}
        />
      )}

      <Card>
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 className="font-bold">Participants and rosters</h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Credits and rosters are authoritative server snapshots.
            </p>
          </div>
          <p className="tabular-nums text-xs text-[var(--text-muted)]">
            {snapshot.pool_summary.available_count} available ·{" "}
            {snapshot.pool_summary.sold_count} drafted ·{" "}
            {snapshot.pool_summary.exhausted_count} exhausted
          </p>
        </div>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {snapshot.participants.map((participant) => (
            <ParticipantCard key={participant.player_id} participant={participant} />
          ))}
        </div>
      </Card>
    </div>
  );
}
