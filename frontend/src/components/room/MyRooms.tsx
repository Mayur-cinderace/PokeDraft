import { useState } from "react";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { forgetRoom, listRooms, type SavedRoom } from "../../hooks/savedRooms";

export function MyRooms({ busy, onRejoin }: { busy: boolean; onRejoin: (room: SavedRoom) => void }) {
  const [rooms, setRooms] = useState(listRooms);
  if (rooms.length === 0) return null;

  return (
    <Card>
      <h2 className="text-lg font-semibold">My rooms</h2>
      <p className="text-sm text-[var(--text-secondary)]">
        Disconnected? Rejoin with your same seat and team.
      </p>
      <ul className="mt-3 divide-y divide-[var(--border-subtle)]">
        {rooms.map((room) => (
          <li key={room.reconnectCredential} className="flex flex-wrap items-center gap-3 py-3">
            <strong className="tabular-nums text-xl tracking-widest">{room.roomCode}</strong>
            <span className="mr-auto text-xs text-[var(--text-muted)]">
              Last opened {new Date(room.savedAt).toLocaleString()}
            </span>
            <Button disabled={busy} onClick={() => onRejoin(room)}>
              Rejoin
            </Button>
            <Button
              variant="ghost"
              onClick={() => {
                forgetRoom(room.reconnectCredential);
                setRooms(listRooms());
              }}
            >
              Remove
            </Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}
