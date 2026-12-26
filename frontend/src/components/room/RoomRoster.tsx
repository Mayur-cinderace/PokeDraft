import { useEffect, useState } from "react";
import { Check, Copy, Crown, LockKeyhole, Plus, Radio, Trash2 } from "lucide-react";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StatusPill } from "../../design-system/components/StatusPill";
import type { RoomSocketStatus } from "../../hooks/useRoomSocket";
import {
  AI_STRATEGY_LABELS,
  type AiStrategyId,
  type RoomPlayer,
  type RoomSnapshot,
} from "../../types/room";

interface RoomRosterProps {
  snapshot: RoomSnapshot;
  currentPlayerId: string;
  socketStatus: RoomSocketStatus;
  busy: boolean;
  onUpdateDisplayName: (name: string) => void;
  onAddAi: (name: string, strategy: AiStrategyId) => void;
  onRemoveAi: (playerId: string) => void;
  onResize?: (size: number) => void;
  onInitialize: () => void;
  onLeave: () => void;
}

const INPUT_CLASS =
  "min-w-0 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]";

function PlayerCard({
  player,
  isCurrentPlayer,
  canManageAi,
  busy,
  onRemoveAi,
}: {
  player: RoomPlayer;
  isCurrentPlayer: boolean;
  canManageAi: boolean;
  busy: boolean;
  onRemoveAi: (playerId: string) => void;
}) {
  return (
    <li
      className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3 ${
        isCurrentPlayer
          ? "border-[var(--accent-gold)]/45 bg-[var(--bg-elevated)]"
          : "border-[var(--border-subtle)] bg-[var(--bg-inset)]"
      }`}
    >
      <div className="flex min-w-0 items-center gap-3">
        <span
          className={`tabular-nums flex h-8 w-8 shrink-0 items-center justify-center rounded-md border text-xs font-bold ${
            player.is_host
              ? "border-amber-400/50 bg-amber-500/15 text-amber-300"
              : "border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-secondary)]"
          }`}
        >
          {player.slot}
        </span>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="truncate text-sm font-bold">{player.display_name}</span>
            {player.is_host && (
              <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-300">
                <Crown className="h-3 w-3" aria-hidden="true" />
                Host
              </span>
            )}
            {isCurrentPlayer && (
              <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-bold text-slate-200 uppercase">
                You
              </span>
            )}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <StatusPill kind={player.kind} />
            {player.kind === "ai" && player.ai_strategy && (
              <span className="text-[11px] font-semibold text-violet-300">
                {AI_STRATEGY_LABELS[player.ai_strategy]}
              </span>
            )}
            <StatusPill
              kind={
                player.kind === "ai"
                  ? "connected"
                  : player.presence === "left"
                    ? "unavailable"
                    : player.presence
              }
              label={
                player.kind === "ai"
                  ? "Ready"
                  : player.presence === "left"
                    ? "Left"
                    : undefined
              }
            />
          </div>
        </div>
      </div>
      {canManageAi && player.kind === "ai" && (
        <Button
          variant="danger"
          disabled={busy}
          aria-label={`Remove ${player.display_name}`}
          onClick={() => onRemoveAi(player.player_id)}
          className="px-2.5 py-1 text-xs"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          Remove
        </Button>
      )}
    </li>
  );
}

export function RoomRoster({
  snapshot,
  currentPlayerId,
  socketStatus,
  busy,
  onUpdateDisplayName,
  onAddAi,
  onRemoveAi,
  onResize,
  onInitialize,
  onLeave,
}: RoomRosterProps) {
  const currentPlayer = snapshot.players.find(
    (player) => player.player_id === currentPlayerId,
  );
  const isHost = currentPlayer?.is_host === true;
  const isLobby = snapshot.status === "lobby";
  const [displayName, setDisplayName] = useState(currentPlayer?.display_name ?? "");
  const [aiName, setAiName] = useState("");
  const [aiStrategy, setAiStrategy] = useState<AiStrategyId>("balanced");
  const [confirmInitialize, setConfirmInitialize] = useState(false);
  const [copiedCode, setCopiedCode] = useState(false);

  useEffect(() => {
    setDisplayName(currentPlayer?.display_name ?? "");
  }, [currentPlayer?.display_name]);

  const connectedHumans = snapshot.players.filter(
    (player) => player.kind === "human" && player.presence === "connected",
  ).length;
  const totalSeats = snapshot.human_count + snapshot.ai_count;

  const [copiedLink, setCopiedLink] = useState(false);
  const copyInviteLink = () => {
    const link = `${window.location.origin}${window.location.pathname}?room=${snapshot.code}`;
    void navigator.clipboard?.writeText(link).then(() => {
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 1800);
    });
  };

  const copyRoomCode = () => {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(snapshot.code).then(() => {
        setCopiedCode(true);
        window.setTimeout(() => setCopiedCode(false), 1800);
      });
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <div>
              <p className="text-[10px] font-bold tracking-[0.16em] text-[var(--text-muted)] uppercase">
                Room code
              </p>
              <div className="mt-0.5 flex items-center gap-2.5">
                <p
                  aria-label="Room code"
                  className="font-mono text-2xl font-bold tracking-[0.2em] text-[var(--accent-gold-hover)] sm:text-3xl"
                >
                  {snapshot.code}
                </p>
                <Button
                  variant="secondary"
                  onClick={copyRoomCode}
                  aria-label="Copy room code"
                  className="px-2.5 py-1 text-xs"
                >
                  {copiedCode ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-300" aria-hidden="true" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                      Copy
                    </>
                  )}
                </Button>
                {isLobby && (
                  <Button variant="secondary" onClick={copyInviteLink} className="px-2.5 py-1 text-xs">
                    {copiedLink ? "Link copied" : "Copy invite link"}
                  </Button>
                )}
              </div>
            </div>

            <div className="hidden h-10 w-px bg-[var(--border-subtle)] sm:block" aria-hidden="true" />

            <div className="flex flex-wrap gap-5 text-xs">
              <div>
                <span className="block text-[var(--text-muted)]">Players</span>
                <span className="tabular-nums text-base font-bold">{totalSeats}/8</span>
              </div>
              <div>
                <span className="block text-[var(--text-muted)]">Humans</span>
                <span className="tabular-nums text-base font-bold text-cyan-300">
                  {snapshot.human_count}
                </span>
              </div>
              <div>
                <span className="block text-[var(--text-muted)]">AI players</span>
                <span className="tabular-nums text-base font-bold text-violet-300">
                  {snapshot.ai_count}
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <StatusPill
              kind={snapshot.status === "closed" ? "error" : "connected"}
              label={snapshot.status === "initialized" ? "Roster locked" : snapshot.status}
            />
            <StatusPill
              kind={
                socketStatus === "connected"
                  ? "connected"
                  : socketStatus === "reconnecting"
                    ? "reconnecting"
                    : socketStatus === "error" || socketStatus === "closed"
                      ? "unavailable"
                      : "loading"
              }
              label={`Live: ${socketStatus}`}
            />
          </div>
        </div>
      </Card>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-bold">Lobby roster</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Revision {snapshot.room_revision} · players are ordered by slot.
            </p>
          </div>
          {snapshot.status === "initialized" && (
            <span className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs font-semibold text-emerald-300">
              <LockKeyhole className="h-3.5 w-3.5" aria-hidden="true" />
              Roster locked
            </span>
          )}
        </div>

        <ul className="mt-3 grid gap-2 md:grid-cols-2" aria-label="Room player roster">
          {[...snapshot.players]
            .sort((left, right) => left.slot - right.slot)
            .map((player) => (
              <PlayerCard
                key={player.player_id}
                player={player}
                isCurrentPlayer={player.player_id === currentPlayerId}
                canManageAi={isHost && isLobby}
                busy={busy}
                onRemoveAi={onRemoveAi}
              />
            ))}
        </ul>

        {snapshot.players.length === 0 && (
          <p className="mt-3 text-sm text-[var(--text-muted)]">No players are in this room.</p>
        )}
      </Card>

      {isLobby && (currentPlayer || isHost) && (
        <div className={`grid gap-4 ${isHost ? "lg:grid-cols-[1fr_1.4fr]" : ""}`}>
          {currentPlayer && (
            <Card>
              <h2 className="font-bold">Your lobby settings</h2>
              <form
                className="mt-3 flex flex-wrap items-end gap-2.5"
                onSubmit={(event) => {
                  event.preventDefault();
                  onUpdateDisplayName(displayName.trim());
                }}
              >
                <label className="min-w-[160px] flex-1 space-y-1 text-sm">
                  <span className="text-xs text-[var(--text-secondary)]">Display name</span>
                  <input
                    className={`${INPUT_CLASS} w-full`}
                    value={displayName}
                    maxLength={20}
                    onChange={(event) => setDisplayName(event.target.value)}
                    aria-label="Your display name"
                  />
                </label>
                <Button type="submit" variant="secondary" disabled={busy}>
                  Save name
                </Button>
              </form>
            </Card>
          )}

          {isHost && (
            <Card>
              <div className="flex items-center gap-2.5">
                <Radio className="h-4 w-4 text-violet-300" aria-hidden="true" />
                <h2 className="font-bold">Host controls</h2>
              </div>
              <form
                className="mt-3 flex flex-wrap gap-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  onAddAi(aiName.trim(), aiStrategy);
                  setAiName("");
                }}
              >
                <input
                  className={`${INPUT_CLASS} min-w-[140px] flex-1`}
                  value={aiName}
                  maxLength={20}
                  onChange={(event) => setAiName(event.target.value)}
                  placeholder="Optional AI display name"
                  aria-label="AI player display name"
                />
                <select
                  className={INPUT_CLASS}
                  value={aiStrategy}
                  onChange={(event) => setAiStrategy(event.target.value as AiStrategyId)}
                  aria-label="AI strategy"
                >
                  {Object.entries(AI_STRATEGY_LABELS).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
                <Button
                  type="submit"
                  variant="secondary"
                  disabled={busy || totalSeats >= 8}
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  Add AI
                </Button>
              </form>

              {onResize && (
                <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-[var(--text-secondary)]">Table size:</span>
                  {[2, 4, 6, 8].map((size) => (
                    <Button
                      key={size}
                      variant={size === totalSeats ? "primary" : "secondary"}
                      disabled={busy || size === totalSeats || size < snapshot.human_count}
                      className="px-3 py-1 text-xs"
                      aria-label={`Set table to ${size} players`}
                      onClick={() => onResize(size)}
                    >
                      {size}
                    </Button>
                  ))}
                </div>
              )}

              {!confirmInitialize ? (
                <Button
                  className="mt-3"
                  disabled={busy || connectedHumans < 1}
                  onClick={() => setConfirmInitialize(true)}
                >
                  <LockKeyhole className="h-4 w-4" aria-hidden="true" />
                  Initialize room
                </Button>
              ) : (
                <div className="mt-3 rounded-lg border border-amber-500/40 bg-[#22190c] p-3">
                  <p className="text-sm font-bold">Lock this player roster?</p>
                  <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                    Players and AI seats can no longer be changed after initialization.
                  </p>
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    <Button
                      disabled={busy || connectedHumans < 1}
                      onClick={() => {
                        setConfirmInitialize(false);
                        onInitialize();
                      }}
                    >
                      <Check className="h-4 w-4" aria-hidden="true" />
                      Confirm initialization
                    </Button>
                    <Button
                      variant="ghost"
                      disabled={busy}
                      onClick={() => setConfirmInitialize(false)}
                    >
                      Cancel
                    </Button>
                  </div>
                </div>
              )}
            </Card>
          )}
        </div>
      )}

      {snapshot.status === "initialized" && (
        <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/30 bg-[#09261d] px-4 py-3 text-sm">
          <LockKeyhole className="h-4 w-4 shrink-0 text-emerald-300" aria-hidden="true" />
          <span>
            <strong className="text-emerald-200">Room initialized.</strong>{" "}
            <span className="text-[var(--text-secondary)]">
              The roster is locked. Auction controls appear below.
            </span>
          </span>
        </div>
      )}

      <div className="flex justify-end">
        <Button
          variant="ghost"
          disabled={busy}
          onClick={onLeave}
          className="text-rose-300 hover:bg-rose-500/10 hover:text-rose-200"
        >
          Leave room
        </Button>
      </div>
    </div>
  );
}
