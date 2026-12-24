import { useEffect } from "react";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StateBanner } from "../../design-system/components/StateBanner";
import { useRoom } from "../../hooks/useRoom";
import { AuctionPanel } from "./AuctionPanel";
import { MyRooms } from "./MyRooms";
import { RoomEntry } from "./RoomEntry";
import { RoomRoster } from "./RoomRoster";

export function RoomLobby() {
  const room = useRoom();

  useEffect(() => {
    if (!room.session) {
      return;
    }

    const warnBeforeLeaving = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warnBeforeLeaving);
    return () => window.removeEventListener("beforeunload", warnBeforeLeaving);
  }, [room.session]);

  return (
    <div className="space-y-6">
      <Card>
        <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-sky-300">
          Multiplayer
        </p>
        <h2 className="mt-0.5 text-xl font-bold">Room lobby</h2>
        <p className="mt-0.5 max-w-2xl text-xs text-[var(--text-secondary)]">
          Create a room or join with a code. The server owns the roster and player presence.
        </p>
      </Card>

      {room.error && (
        <StateBanner
          state="error"
          title="Room update failed"
          description={room.error}
          action={
            room.socketStatus === "error" || room.socketStatus === "reconnecting" ? (
              <Button variant="secondary" onClick={room.retryConnection}>
                Retry connection
              </Button>
            ) : (
              <Button variant="ghost" onClick={room.clearError}>
                Dismiss
              </Button>
            )
          }
        />
      )}

      {room.socketStatus === "reconnecting" && (
        <StateBanner
          state="disconnected"
          title="Reconnecting to room"
          description="Restoring your membership and fetching the latest room snapshot."
          action={
            <Button variant="secondary" onClick={room.retryConnection}>
              Retry now
            </Button>
          }
        />
      )}

      {room.snapshot?.status === "closed" && (
        <StateBanner
          state="error"
          title="This room is closed"
          description="You can no longer join or change its roster."
        />
      )}

      {!room.session ? (
        <>
          <MyRooms busy={room.busy} onRejoin={(saved) => void room.rejoinRoom(saved)} />
          <RoomEntry
            busy={room.busy}
            onCreate={(displayName) => void room.createRoom(displayName)}
            onJoin={(code, displayName) => void room.joinRoom(code, displayName)}
          />
        </>
      ) : room.snapshot ? (
        <>
          <RoomRoster
            snapshot={room.snapshot}
            currentPlayerId={room.session.playerId}
            socketStatus={room.socketStatus}
            busy={room.busy}
            onUpdateDisplayName={(name) => void room.updateDisplayName(name)}
            onAddAi={(name, strategy) => void room.addAiPlayer(name, strategy)}
            onRemoveAi={(playerId) => void room.removeAiPlayer(playerId)}
            onInitialize={() => void room.initializeRoom()}
            onLeave={() => void room.leaveRoom()}
          />
          {room.snapshot.status === "initialized" && (
            <AuctionPanel
              roomSnapshot={room.snapshot}
              currentPlayerId={room.session.playerId}
              socketConnected={room.socketStatus === "connected"}
              auction={room.auction}
            />
          )}
        </>
      ) : (
        <StateBanner
          state="loading"
          title="Loading your room"
          description="Fetching the authoritative room snapshot and establishing a secure connection."
        />
      )}
    </div>
  );
}
