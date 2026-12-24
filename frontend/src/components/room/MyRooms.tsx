import { useState } from "react";
import { Clock3, RotateCcw, Trash2 } from "lucide-react";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { forgetRoom, listRooms, type SavedRoom } from "../../hooks/savedRooms";

export function MyRooms({ busy, onRejoin }: { busy: boolean; onRejoin: (room: SavedRoom) => void }) {
  const [rooms, setRooms] = useState(listRooms);
  if (rooms.length === 0) return null;

  return (
    <Card>
      <div className="flex items-center gap-2.5">
        <Clock3 className="h-5 w-5 text-sky-300" aria-hidden="true" />
        <div>
          <h2 className="text-lg font-bold">My rooms</h2>
          <p className="text-xs text-[var(--text-secondary)]">
            Disconnected? Rejoin with your same seat and team.
          </p>
        </div>
      </div>
      <ul className="mt-4 divide-y divide-[var(--border-subtle)]">
        {rooms.map((room) => (
          <li
            key={room.reconnectCredential}
            className="flex flex-wrap items-center gap-3 py-3 first:pt-1 last:pb-1"
          >
            <strong className="tabular-nums rounded-lg border border-sky-400/25 bg-sky-500/10 px-3 py-1 text-lg tracking-[0.2em] text-sky-300">
              {room.roomCode}
            </strong>
            <span className="mr-auto text-xs text-[var(--text-muted)]">
              Last opened {new Date(room.savedAt).toLocaleString()}
            </span>
            <Button disabled={busy} onClick={() => onRejoin(room)} className="px-4 py-1.5 text-xs">
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              Rejoin
            </Button>
            <Button
              variant="ghost"
              className="px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/10 hover:text-rose-200"
              onClick={() => {
                forgetRoom(room.reconnectCredential);
                setRooms(listRooms());
              }}
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Remove
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}
