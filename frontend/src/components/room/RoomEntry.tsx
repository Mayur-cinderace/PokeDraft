import { useState, type FormEvent } from "react";
import { ArrowRight, Plus } from "lucide-react";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { isValidRoomCode } from "../../types/room";

interface RoomEntryProps {
  busy: boolean;
  onCreate: (displayName: string) => void;
  onJoin: (roomCode: string, displayName: string) => void;
}

const INPUT_CLASS =
  "w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]";

export function RoomEntry({ busy, onCreate, onJoin }: RoomEntryProps) {
  const [createName, setCreateName] = useState("");
  const [joinName, setJoinName] = useState("");
  const [roomCode, setRoomCode] = useState("");

  const roomCodeInvalid = roomCode.length > 0 && !isValidRoomCode(roomCode);

  const submitCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onCreate(createName.trim());
  };

  const submitJoin = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onJoin(roomCode.trim().toUpperCase(), joinName.trim());
  };

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <div className="mb-4 flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg border border-amber-400/30 bg-amber-500/10 text-[#ffd84d]">
            <Plus className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-bold">Create a room</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Start a lobby and invite your players.
            </p>
          </div>
        </div>
        <form className="space-y-3.5" onSubmit={submitCreate}>
          <label className="block space-y-1 text-sm">
            <span className="text-xs font-medium text-[var(--text-secondary)]">
              Display name (optional)
            </span>
            <input
              className={INPUT_CLASS}
              maxLength={20}
              value={createName}
              onChange={(event) => setCreateName(event.target.value)}
              placeholder="Your name"
              aria-label="Create-room display name"
            />
          </label>
          <Button type="submit" loading={busy} className="w-full">
            Create room
          </Button>
        </form>
      </Card>

      <Card>
        <div className="mb-4 flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg border border-violet-400/30 bg-violet-500/10 text-violet-300">
            <ArrowRight className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h2 className="font-bold">Join a room</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Enter the six-character code shared by the host.
            </p>
          </div>
        </div>
        <form className="space-y-3.5" onSubmit={submitJoin}>
          <label className="block space-y-1 text-sm">
            <span className="text-xs font-medium text-[var(--text-secondary)]">Room code</span>
            <input
              className={`${INPUT_CLASS} font-mono text-base font-bold uppercase tracking-[0.22em] ${
                roomCodeInvalid ? "border-rose-500/70" : ""
              }`}
              maxLength={6}
              value={roomCode}
              onChange={(event) => setRoomCode(event.target.value.toUpperCase())}
              placeholder="ABC234"
              autoComplete="off"
              aria-label="Room code"
              aria-invalid={roomCodeInvalid}
            />
            {roomCodeInvalid && (
              <span role="alert" className="block text-xs text-rose-300">
                Use 6 characters: A–Z and 2–9 (no 0, 1, I, or O).
              </span>
            )}
          </label>
          <label className="block space-y-1 text-sm">
            <span className="text-xs font-medium text-[var(--text-secondary)]">
              Display name (optional)
            </span>
            <input
              className={INPUT_CLASS}
              maxLength={20}
              value={joinName}
              onChange={(event) => setJoinName(event.target.value)}
              placeholder="Your name"
              aria-label="Join-room display name"
            />
          </label>
          <Button
            type="submit"
            variant="secondary"
            loading={busy}
            disabled={!isValidRoomCode(roomCode)}
            className="w-full"
          >
            Join room
          </Button>
        </form>
      </Card>
    </div>
  );
}
