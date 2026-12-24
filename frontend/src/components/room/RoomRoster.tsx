import { useEffect, useState } from "react";
import { Check, Crown, LockKeyhole, Plus, Radio, Trash2 } from "lucide-react";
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
    <li className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
      <div className="flex min-w-0 items-center gap-3">
        <span className="tabular-nums flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[var(--border-strong)] text-sm font-bold text-[var(--text-secondary)]">
          {player.slot}
        </span>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="truncate text-sm font-semibold">{player.display_name}</span>
            {player.is_host && (
              <span className="inline-flex items-center gap-1 text-xs font-semibold text-amber-300">
                <Crown className="h-3.5 w-3.5" aria-hidden="true" />
                Host
              </span>
            )}
            {isCurrentPlayer && (
              <span className="text-xs text-[var(--text-muted)]">You</span>
            )}
          </div>
          <div className="mt-1 flex flex-wrap gap-1.5">
            <StatusPill kind={player.kind} />
            {player.kind === "ai" && player.ai_strategy && (
              <span className="text-xs font-semibold text-violet-300">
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
          className="px-3 py-1.5"
        >
          <Trash2 className="h-4 w-4" aria-hidden="true" />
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

  useEffect(() => {
    setDisplayName(currentPlayer?.display_name ?? "");
  }, [currentPlayer?.display_name]);

  const connectedHumans = snapshot.players.filter(
    (player) => player.kind === "human" && player.presence === "connected",
  ).length;

  return (
    <div className="space-y-5">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--text-muted)]">
              Room code
            </p>
            <p
              aria-label="Room code"
              className="mt-1 font-mono text-3xl font-bold tracking-[0.22em] text-sky-300"
            >
              {snapshot.code}
            </p>
            <p className="mt-2 text-sm text-[var(--text-secondary)]">
              Share this code with the people joining your lobby.
            </p>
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
        <div className="mt-5 grid grid-cols-2 gap-3 border-t border-[var(--border-subtle)] pt-4 sm:grid-cols-3">
          <div>
            <span className="block text-xs text-[var(--text-muted)]">Players</span>
            <span className="tabular-nums text-lg font-bold">
              {snapshot.human_count + snapshot.ai_count}/8
            </span>
          </div>
          <div>
            <span className="block text-xs text-[var(--text-muted)]">Humans</span>
            <span className="tabular-nums text-lg font-bold">{snapshot.human_count}</span>
          </div>
          <div>
            <span className="block text-xs text-[var(--text-muted)]">AI players</span>
            <span className="tabular-nums text-lg font-bold">{snapshot.ai_count}</span>
          </div>
        </div>
      </Card>

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-semibold">Lobby roster</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Revision {snapshot.room_revision} · players are ordered by slot.
            </p>
          </div>
          {snapshot.status === "initialized" && (
            <span className="inline-flex items-center gap-1.5 text-xs text-emerald-300">
              <LockKeyhole className="h-4 w-4" aria-hidden="true" />
              Roster locked
            </span>
          )}
        </div>

        <ul className="mt-4 space-y-2" aria-label="Room player roster">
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
          <p className="mt-4 text-sm text-[var(--text-muted)]">No players are in this room.</p>
        )}
      </Card>

      {isLobby && currentPlayer && (
        <Card>
          <h2 className="font-semibold">Your lobby settings</h2>
          <form
            className="mt-3 flex flex-wrap items-end gap-3"
            onSubmit={(event) => {
              event.preventDefault();
              onUpdateDisplayName(displayName.trim());
            }}
          >
            <label className="min-w-[220px] flex-1 space-y-1.5 text-sm">
              <span className="text-[var(--text-secondary)]">Display name</span>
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

      {isHost && isLobby && (
        <Card>
          <div className="flex items-start gap-3">
            <span className="rounded-lg bg-violet-500/15 p-2 text-violet-300">
              <Radio className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-semibold">Host controls</h2>
              <p className="text-sm text-[var(--text-secondary)]">
                Manage AI seats or lock the roster when your lobby is ready.
              </p>
            </div>
          </div>
          <form
            className="mt-4 flex flex-wrap gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              onAddAi(aiName.trim(), aiStrategy);
              setAiName("");
            }}
          >
            <input
              className={`${INPUT_CLASS} flex-1`}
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
              disabled={busy || snapshot.human_count + snapshot.ai_count >= 8}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add AI
            </Button>
          </form>

          {!confirmInitialize ? (
            <Button
              className="mt-4"
              disabled={busy || connectedHumans < 1}
              onClick={() => setConfirmInitialize(true)}
            >
              <LockKeyhole className="h-4 w-4" aria-hidden="true" />
              Initialize room
            </Button>
          ) : (
            <div className="mt-4 rounded-lg border border-amber-500/40 bg-amber-950/20 p-4">
              <p className="text-sm font-semibold">Lock this player roster?</p>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Players and AI seats can no longer be changed after initialization.
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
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

      {snapshot.status === "initialized" && (
        <Card>
          <div className="flex items-center gap-3">
            <LockKeyhole className="h-5 w-5 text-emerald-300" aria-hidden="true" />
            <div>
              <h2 className="font-semibold">Room initialized</h2>
              <p className="text-sm text-[var(--text-secondary)]">
                The roster is locked. Auction status and participant controls appear below.
              </p>
            </div>
          </div>
        </Card>
      )}

      <div className="flex justify-end">
        <Button variant="ghost" disabled={busy} onClick={onLeave}>
          Leave room
        </Button>
      </div>
    </div>
  );
}
