import { AuctionStage } from "./AuctionStage";
import { TeamExport } from "./TeamExport";
import { MusicControl } from "../../design-system/components/MusicControl";
import { setMusic } from "../../lib/music";
import { AI_STRATEGY_LABELS } from "../../types/room";
import { useEffect, useState, type CSSProperties } from "react";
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

function formatCredits(value: number | null | undefined): string {
  return `${(value ?? 0).toLocaleString()} credits`;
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
  const seconds = Math.min(60, Math.ceil(remainingMs / 1000));
  const label = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const isCritical = seconds <= 5 && snapshot.status === "running";
  const isUrgent = seconds <= 10 && !isCritical && snapshot.status === "running";
  const scale = Math.min(1, Math.max(0, remainingMs / 60_000));

  const color = isCritical ? "#ff5c6c" : isUrgent ? "#ffa23d" : "var(--accent-gold)";
  const note =
    snapshot.status === "awaiting_players"
      ? "Paused"
      : remainingMs === 0
        ? "Waiting for the server"
        : null;

  return (
    <div className="flex flex-col items-center gap-1" aria-live="polite">
      <div className="relative h-24 w-24">
        <svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" aria-hidden="true">
          <circle cx="50" cy="50" r="44" fill="none" stroke="var(--bg-elevated)" strokeWidth="9" />
          <circle
            cx="50"
            cy="50"
            r="44"
            fill="none"
            stroke={color}
            strokeWidth="9"
            strokeLinecap="round"
            pathLength="100"
            strokeDasharray={`${scale * 100} 100`}
          />
        </svg>
        <span
          className="tabular-nums absolute inset-0 flex items-center justify-center text-2xl font-extrabold"
          style={{ color: isCritical || isUrgent ? color : undefined }}
          aria-label="Time remaining"
        >
          {label}
        </span>
      </div>
      {note && <span className="text-xs font-semibold text-amber-200">{note}</span>}
    </div>
  );
}

function ParticipantCard({
  participant,
  isYou,
  isLeading,
}: {
  participant: AuctionParticipant;
  isYou: boolean;
  isLeading: boolean;
}) {
  return (
    <div
      className={`rounded-2xl border p-3 ${
        isLeading
          ? "border-[var(--accent-gold)] bg-[var(--bg-elevated)]"
          : "border-[var(--border-subtle)] bg-[var(--bg-inset)]"
      }`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="truncate text-sm font-bold">
          {participant.display_name}
          {isYou && <span className="ml-1.5 text-xs font-semibold text-[var(--text-muted)]">you</span>}
        </h4>
        <span className="tabular-nums shrink-0 text-lg font-extrabold text-emerald-300">
          {participant.available_credits.toLocaleString()}
        </span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-1">
        <StatusPill kind={participant.kind} />
        {participant.kind === "ai" && participant.ai_strategy && (
          <span className="text-[11px] font-semibold text-violet-300">
            {AI_STRATEGY_LABELS[participant.ai_strategy]}
          </span>
        )}
        {participant.presence !== "connected" && participant.kind === "human" && (
          <StatusPill
            kind={participant.presence === "reconnecting" ? "reconnecting" : "unavailable"}
            label={participant.presence}
          />
        )}
        {participant.participation_status !== "eligible" && (
          <StatusPill kind="unavailable" label={participant.participation_status} />
        )}
        <span className="tabular-nums ml-auto text-xs text-[var(--text-muted)]">
          {participant.spent_credits.toLocaleString()} spent
        </span>
      </div>
      <div
        className="mt-2 flex gap-1"
        role="progressbar"
        aria-label={`${participant.display_name} roster progress`}
        aria-valuemin={0}
        aria-valuemax={10}
        aria-valuenow={participant.roster_count}
      >
        {Array.from({ length: 10 }, (_, slot) => (
          <span
            key={slot}
            className={`h-1.5 flex-1 rounded-full ${
              slot < participant.roster_count ? "bg-[var(--accent-gold)]" : "bg-[var(--border-subtle)]"
            }`}
          />
        ))}
      </div>
      {participant.roster.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-1 text-xs">
          {participant.roster.map((entry) => (
            <li
              key={entry.lot_id}
              className="rounded-lg bg-[var(--bg-surface)] px-2 py-0.5 font-medium"
              title={formatCredits(entry.amount)}
            >
              {entry.display_name}{" "}
              <span className="tabular-nums text-[var(--accent-gold)]">{entry.amount}</span>
            </li>
          ))}
        </ul>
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
  useEffect(() => {
    setMusic({ auctionLive: live });
    return () => setMusic({ auctionLive: false });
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
  const isFullPassed =
    auction.fullPassedPlayerIds?.has(currentPlayerId) === true ||
    (fullPassLot !== null && fullPassLot === lot?.lot_id && !auction.error);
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
    !isFullPassed &&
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

  const stats = pokemonDetail?.base_stats;
  const statRows = stats
    ? ([
        ["HP", stats.hp],
        ["Attack", stats.attack],
        ["Defense", stats.defense],
        ["Sp. Atk", stats.sp_attack],
        ["Sp. Def", stats.sp_defense],
        ["Speed", stats.speed],
      ] as const)
    : [];
  const notices = [
    !canParticipate && "Only connected, eligible human participants can bid.",
    (currentParticipant?.roster_count ?? 0) >= 10 && "Your roster is full. You cannot bid or PASS.",
    isLeader && "You are the current leader and cannot bid against yourself.",
    isFullPassed
      ? "You are sitting this Pokémon out. You return on the next one."
      : isPassed && "You have passed this lot. Another participant must bid before you can re-enter.",
  ].filter(Boolean) as string[];
  const hasRosters = snapshot.participants.some((p) => p.roster.length > 0);

  return (
    <div
      className={
        fullScreen
          ? "fixed inset-0 z-50 overflow-y-auto bg-[var(--bg-canvas)] bg-[radial-gradient(ellipse_80%_45%_at_50%_-5%,#3d2f86,transparent_70%)] p-3 sm:p-5"
          : ""
      }
    >
      <div className="mx-auto max-w-[1500px] space-y-4">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-2xl font-extrabold">Pokémon auction</h2>
            <span className="tabular-nums rounded-lg bg-[var(--bg-elevated)] px-2.5 py-1 text-sm font-bold tracking-widest text-[var(--accent-gold)]">
              {snapshot.room_code}
            </span>
            <StatusPill
              kind={auctionStatusPillKind(snapshot.status)}
              label={snapshot.status.replaceAll("_", " ")}
            />
            <span className="tabular-nums text-xs text-[var(--text-muted)]">
              {snapshot.pool_summary.sold_count} drafted, {snapshot.pool_summary.available_count} left
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {isConnectedHost && snapshot.status === "ready" && (
              <Button
                loading={auction.busy}
                disabled={auction.busy}
                onClick={() => void auction.startAuction()}
              >
                Start auction
              </Button>
            )}
            {fullScreen && <MusicControl />}
            {(live || wasLive) && (
              <Button variant="secondary" onClick={() => setMinimized((value) => !value)}>
                {fullScreen ? (
                  <>
                    <Minimize2 className="mr-1.5 inline h-4 w-4" aria-hidden="true" />
                    Exit full screen
                  </>
                ) : (
                  <>
                    <Maximize2 className="mr-1.5 inline h-4 w-4" aria-hidden="true" />
                    Open full screen
                  </>
                )}
              </Button>
            )}
          </div>
        </header>

        {auction.error && (
          <StateBanner
            state="error"
            title={auction.uncertain ? "Request result uncertain" : "Auction update failed"}
            description={auction.error}
            action={
              auction.uncertain ? (
                <Button
                  variant="secondary"
                  loading={auction.busy}
                  onClick={() => void auction.retryUncertainRequest()}
                >
                  Retry same request
                </Button>
              ) : (
                <Button variant="ghost" onClick={auction.clearError}>
                  Dismiss
                </Button>
              )
            }
          />
        )}

        <AuctionStatusMessage snapshot={snapshot} />

        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
          <div className="min-w-0 space-y-4">
            {lot ? (
              <section aria-label="Current lot" className="panel overflow-hidden">
                <div className="grid xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                  <div
                    className="stage flex flex-col p-4 sm:p-5"
                    style={lotAccent ? ({ "--type": lotAccent } as CSSProperties) : undefined}
                  >
                    {lot.attempt_no > 1 && (
                      <p className="text-xs font-semibold text-amber-200">
                        Back again, attempt {lot.attempt_no}
                      </p>
                    )}
                    <div className="relative flex h-56 items-center justify-center sm:h-72">
                      <div className="stage-floor absolute bottom-0 h-12 w-4/5" aria-hidden="true" />
                      {pokemonDetail?.official_artwork_url && !imageUnavailable ? (
                        <img
                          key={lot.lot_id}
                          src={pokemonDetail.official_artwork_url}
                          alt={lot.display_name}
                          decoding="async"
                          className="animate-lot-in relative h-full w-full object-contain drop-shadow-2xl"
                          onError={() => setImageUnavailable(true)}
                        />
                      ) : (
                        <div className="relative text-center text-[var(--text-muted)]">
                          <Sparkles className="mx-auto mb-2 h-10 w-10 text-[var(--accent-gold)]" />
                          <p className="text-sm font-semibold">{lot.display_name}</p>
                          <p className="mt-1 text-xs">
                            {pokemonDetailUnavailable || imageUnavailable
                              ? "Pinned Pokémon artwork is unavailable."
                              : "Loading Pokémon artwork..."}
                          </p>
                        </div>
                      )}
                    </div>
                    <h3 className="mt-2 text-center text-3xl font-extrabold sm:text-4xl">
                      {lot.display_name}
                    </h3>
                    <div className="mt-2 flex flex-wrap justify-center gap-1.5">
                      {pokemonDetail?.types.map((type) => <TypeBadge key={type} type={type} />)}
                      {pokemonDetailUnavailable && (
                        <span className="text-xs text-[var(--text-muted)]">
                          Type details unavailable for the pinned dataset.
                        </span>
                      )}
                    </div>
                    {statRows.length > 0 && (
                      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-1.5 text-xs">
                        {statRows.map(([name, value]) => (
                          <div key={name} className="flex items-center gap-2">
                            <dt className="w-14 text-[var(--text-secondary)]">{name}</dt>
                            <dd className="tabular-nums w-7 text-right font-bold">{value}</dd>
                            <dd className="h-1.5 flex-1 rounded-full bg-black/30" aria-hidden="true">
                              <span
                                className="block h-full rounded-full bg-[var(--text-primary)]/70"
                                style={{ width: `${Math.min(100, (value / 180) * 100)}%` }}
                              />
                            </dd>
                          </div>
                        ))}
                      </dl>
                    )}
                  </div>

                  <div className="flex flex-col gap-4 p-4 sm:p-5">
                    <div className="flex items-center justify-between gap-3">
                      <div className="min-w-0">
                        <p className="text-sm text-[var(--text-secondary)]">
                          {lot.current_high_bid === null ? "Opening bid" : "Current high bid"}
                        </p>
                        <p
                          key={lot.current_high_bid ?? "open"}
                          className="animate-price tabular-nums text-6xl font-extrabold leading-none text-[var(--accent-gold)]"
                          style={{ fontFamily: "var(--font-display)" }}
                        >
                          {(lot.current_high_bid ?? lot.opening_bid).toLocaleString()}
                        </p>
                        <p className="mt-2 flex items-center gap-1.5 text-sm">
                          {lot.leader_player_id && (
                            <Crown className="h-4 w-4 text-[var(--accent-gold)]" aria-hidden="true" />
                          )}
                          Leader:{" "}
                          <span className="truncate font-bold">
                            {participantLabel(snapshot.participants, lot.leader_player_id)}
                          </span>
                        </p>
                        <p className="text-xs text-[var(--text-muted)]">
                          {lot.accepted_bid_count} bids, next at least {formatCredits(lot.minimum_next_bid)}
                        </p>
                      </div>
                      <AuctionCountdown snapshot={snapshot} />
                    </div>

                    {snapshot.status === "running" && (
                      <div className="space-y-3 border-t border-[var(--border-subtle)] pt-3">
                        <p className="text-xs text-[var(--text-secondary)]">
                          Your available budget:{" "}
                          {formatCredits(currentParticipant?.available_credits)}. Maximum bid:{" "}
                          {formatCredits(currentParticipant?.max_bid)}
                        </p>
                        {notices.map((notice) => (
                          <p
                            key={notice}
                            className="rounded-xl border border-amber-400/30 bg-amber-400/10 px-3 py-2 text-xs text-amber-100"
                          >
                            {notice}
                          </p>
                        ))}

                        {lot.current_high_bid === null && (
                          <Button
                            className="w-full py-3 text-base"
                            disabled={!canBid || auction.busy}
                            loading={auction.busy}
                            onClick={() => submitBid(lot.opening_bid)}
                          >
                            Bid at opening ({lot.opening_bid})
                          </Button>
                        )}
                        <div className="grid grid-cols-3 gap-2">
                          {presets.map(({ increment, amount }) => (
                            <Button
                              key={increment}
                              variant={lot.current_high_bid === null ? "secondary" : "primary"}
                              className="flex-col py-3"
                              disabled={
                                !canBid ||
                                auction.busy ||
                                amount < lot.minimum_next_bid ||
                                amount > (currentParticipant?.max_bid ?? 0)
                              }
                              onClick={() => submitBid(amount)}
                            >
                              <span className="block text-lg font-extrabold">+{increment}</span>
                              <span className="block text-xs opacity-75">to {amount}</span>
                            </Button>
                          ))}
                        </div>

                        <form
                          className="flex flex-wrap gap-2"
                          onSubmit={(event) => {
                            event.preventDefault();
                            submitBid(customAmount);
                          }}
                        >
                          <input
                            className="field tabular-nums min-w-32 flex-1"
                            type="number"
                            min={lot.minimum_next_bid}
                            max={currentParticipant?.max_bid ?? 0}
                            step={5}
                            value={customBid}
                            onChange={(event) => {
                              setCustomBid(event.target.value);
                              setBidValidationError(null);
                            }}
                            placeholder="Your own amount"
                            aria-label="Custom bid amount"
                          />
                          <Button
                            variant="secondary"
                            type="submit"
                            disabled={!canBid || auction.busy || !customValid}
                          >
                            Submit custom bid
                          </Button>
                        </form>
                        {(bidValidationError ?? customBidError) && (
                          <p role="alert" className="text-xs font-medium text-rose-300">
                            {bidValidationError ?? customBidError}
                          </p>
                        )}

                        <div className="grid grid-cols-2 gap-2 border-t border-[var(--border-subtle)] pt-3">
                          <Button
                            variant="danger"
                            disabled={!canPass || auction.busy}
                            onClick={() => void auction.pass(lot.lot_id)}
                          >
                            {isPassed || isFullPassed ? "Passed this lot" : "PASS"}
                          </Button>
                          <Button
                            variant="secondary"
                            disabled={!canParticipate || isLeader || isFullPassed || auction.busy}
                            onClick={() => {
                              setFullPassLot(lot.lot_id);
                              void auction.pass(lot.lot_id, true);
                            }}
                          >
                            Pass completely
                          </Button>
                        </div>
                        <p className="text-xs text-[var(--text-muted)]">
                          PASS does not reset the lot timer. Pass completely sits you out until the
                          next Pokémon.
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              </section>
            ) : (
              <Card>
                <div className="flex items-center gap-3">
                  {snapshot.status === "ready" ? (
                    <LockKeyhole className="h-6 w-6 text-amber-300" aria-hidden="true" />
                  ) : (
                    <Clock3 className="h-6 w-6 text-[var(--accent-gold)]" aria-hidden="true" />
                  )}
                  <div>
                    <h3 className="text-lg font-bold">
                      {snapshot.status === "ready" ? "Waiting for the host to start" : "No active lot"}
                    </h3>
                    <p className="text-sm text-[var(--text-secondary)]">
                      {snapshot.pool_summary.available_count} available,{" "}
                      {snapshot.pool_summary.sold_count} drafted,{" "}
                      {snapshot.pool_summary.exhausted_count} unsold for good.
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
            {hasRosters && <TeamExport snapshot={snapshot} />}
          </div>

          <aside className="panel space-y-2 p-3">
            <h3 className="px-1 text-lg font-bold">Teams and budgets</h3>
            {snapshot.participants.map((participant) => (
              <ParticipantCard
                key={participant.player_id}
                participant={participant}
                isYou={participant.player_id === currentPlayerId}
                isLeading={participant.player_id === lot?.leader_player_id}
              />
            ))}
          </aside>
        </div>
      </div>
    </div>
  );
}
