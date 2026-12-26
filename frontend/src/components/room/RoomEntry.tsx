import { useState, type FormEvent } from "react";
import { Button } from "../../design-system/components/Button";
import { isValidRoomCode } from "../../types/room";

interface RoomEntryProps {
  busy: boolean;
  onCreate: (displayName: string) => void;
  onJoin: (roomCode: string, displayName: string) => void;
}

const NAME_INPUT = "field w-full !min-h-12 placeholder:text-[var(--text-muted)]";
const LABEL = "block space-y-1.5 text-sm font-semibold text-[var(--text-secondary)]";

export function RoomEntry({ busy, onCreate, onJoin }: RoomEntryProps) {
  const [createName, setCreateName] = useState("");
  const [joinName, setJoinName] = useState("");
  const [roomCode, setRoomCode] = useState(() =>
    (new URLSearchParams(window.location.search).get("room") ?? "").toUpperCase().slice(0, 6),
  );

  const roomCodeInvalid = roomCode.length > 0 && !isValidRoomCode(roomCode);
  // Only flag a code once it is fully typed, or as soon as it holds a banned character.
  const showCodeError = roomCodeInvalid && (roomCode.length === 6 || /[^A-HJ-NP-Z2-9]/.test(roomCode));

  const submitCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onCreate(createName.trim());
  };

  const submitJoin = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onJoin(roomCode.trim().toUpperCase(), joinName.trim());
  };

  return (
    <div className="panel grid overflow-hidden lg:grid-cols-[1.15fr_1fr]">
      <section className="stage flex flex-col items-center justify-between gap-8 px-5 py-8 text-center sm:px-10 sm:py-10">
        <div>
          <div
            aria-hidden="true"
            className="mx-auto mb-5 h-24 w-24 rounded-full border-4 border-[var(--ink)] bg-[radial-gradient(circle,white_0_11px,var(--ink)_12px_18px,transparent_19px),linear-gradient(var(--accent-red)_0_45%,var(--ink)_45%_55%,#f8fafc_55%)] shadow-[0_0_60px_rgba(255,203,61,0.45)]"
          />
          <h2 className="text-3xl font-extrabold sm:text-4xl">Host an auction</h2>
          <p className="mx-auto mt-2 max-w-sm text-sm text-[var(--text-secondary)]">
            Open a room, share the code, then bid against friends or AI rivals for your team.
          </p>
        </div>
        <form className="w-full max-w-sm space-y-3 text-left" onSubmit={submitCreate}>
          <label className={LABEL}>
            <span>Your name (optional)</span>
            <input
              className={NAME_INPUT}
              maxLength={20}
              value={createName}
              onChange={(event) => setCreateName(event.target.value)}
              placeholder="e.g. Misty"
              aria-label="Create-room display name"
            />
          </label>
          <Button type="submit" loading={busy} className="min-h-12 w-full !text-base">
            Create room
          </Button>
        </form>
      </section>

      <section className="flex flex-col justify-center border-t border-[var(--border-subtle)] px-5 py-8 sm:px-10 sm:py-10 lg:border-t-0 lg:border-l">
        <h2 className="text-2xl font-extrabold">Join a room</h2>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Type the six-character code your host shared.
        </p>
        <form className="mt-6 space-y-4" onSubmit={submitJoin}>
          <label className={LABEL}>
            <span>Room code</span>
            <span className="group relative block">
              <span aria-hidden="true" className="grid grid-cols-6 gap-1.5 sm:gap-2">
                {Array.from({ length: 6 }, (_, index) => (
                  <span
                    key={index}
                    className={`flex h-14 items-center justify-center rounded-xl border-2 bg-[var(--bg-inset)] text-2xl font-extrabold text-[var(--accent-gold)] ${
                      showCodeError
                        ? "border-rose-500/70"
                        : roomCode[index]
                          ? "border-[var(--accent-gold)]"
                          : "border-[var(--border-strong)]"
                    } ${
                      index === Math.min(roomCode.length, 5)
                        ? "group-focus-within:ring-2 group-focus-within:ring-[var(--accent-gold)]"
                        : ""
                    }`}
                  >
                    {roomCode[index]}
                  </span>
                ))}
              </span>
              {/* The real input sits invisibly over the slots so typing and pasting work normally. */}
              <input
                className="absolute inset-0 h-full w-full cursor-text opacity-0"
                maxLength={6}
                value={roomCode}
                onChange={(event) => setRoomCode(event.target.value.toUpperCase())}
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                aria-label="Room code"
                aria-invalid={roomCodeInvalid}
              />
            </span>
          </label>
          {showCodeError && (
            <p role="alert" className="text-xs text-rose-300">
              Use 6 characters: A–Z and 2–9 (no 0, 1, I, or O).
            </p>
          )}
          <label className={LABEL}>
            <span>Your name (optional)</span>
            <input
              className={NAME_INPUT}
              maxLength={20}
              value={joinName}
              onChange={(event) => setJoinName(event.target.value)}
              placeholder="e.g. Brock"
              aria-label="Join-room display name"
            />
          </label>
          <Button
            type="submit"
            variant="secondary"
            loading={busy}
            disabled={!isValidRoomCode(roomCode)}
            className="min-h-12 w-full !text-base"
          >
            Join room
          </Button>
        </form>
      </section>
    </div>
  );
}
