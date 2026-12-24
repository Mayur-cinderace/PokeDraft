import type { AiStrategyId } from "../types/room";
import { useCallback, useEffect, useState } from "react";
import { forgetRoom, rememberRoom } from "./savedRooms";
import {
  addAiPlayerRequest,
  createRoomRequest,
  fetchRoomSnapshot,
  initializeRoomRequest,
  joinRoomRequest,
  leaveRoomRequest,
  removeAiPlayerRequest,
  RoomApiError,
  updateDisplayNameRequest,
} from "../api/roomClient";
import type { RoomSession, RoomSnapshot } from "../types/room";
import { isValidRoomCode, normalizeRoomCode } from "../types/room";
import { useAuction } from "./useAuction";
import { useRoomSocket } from "./useRoomSocket";

function messageFrom(error: unknown): string {
  if (error instanceof RoomApiError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "The room operation could not be completed.";
}

export function useRoom() {
  const [session, setSession] = useState<RoomSession | null>(null);
  const [snapshot, setSnapshot] = useState<RoomSnapshot | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const applySnapshot = useCallback((next: RoomSnapshot) => {
    setSnapshot((current) =>
      current && next.room_revision < current.room_revision ? current : next,
    );
  }, []);

  const updatePlayerId = useCallback((playerId: string) => {
    setSession((current) => (current ? { ...current, playerId } : current));
  }, []);

  const auction = useAuction({ session, roomSnapshot: snapshot });
  const socket = useRoomSocket({
    session,
    snapshot,
    onSnapshot: applySnapshot,
    onPlayerId: updatePlayerId,
    onAuctionEvent: auction.handleSocketEvent,
  });

  const runAction = useCallback(async (action: () => Promise<void>) => {
    setBusy(true);
    setActionError(null);
    try {
      await action();
    } catch (error: unknown) {
      setActionError(messageFrom(error));
    } finally {
      setBusy(false);
    }
  }, []);

  const createRoom = useCallback(
    (displayName: string) =>
      runAction(async () => {
        const result = await createRoomRequest(displayName);
        setSnapshot(result.room);
        setSession({
          roomCode: result.room.code,
          reconnectCredential: result.reconnect_token,
          playerId: result.player.player_id,
        });
      }),
    [runAction],
  );

  const joinRoom = useCallback(
    (roomCode: string, displayName: string) =>
      runAction(async () => {
        const normalizedCode = normalizeRoomCode(roomCode);
        if (!isValidRoomCode(normalizedCode)) {
          throw new Error("Enter a valid six-character room code.");
        }
        const result = await joinRoomRequest(normalizedCode, displayName);
        setSnapshot(result.room);
        setSession({
          roomCode: result.room.code,
          reconnectCredential: result.reconnect_token,
          playerId: result.player.player_id,
        });
      }),
    [runAction],
  );

  useEffect(() => {
    if (session) rememberRoom(session);
  }, [session]);

  const rejoinRoom = useCallback(
    (saved: RoomSession) =>
      runAction(async () => {
        const next = await fetchRoomSnapshot(saved.roomCode, saved.reconnectCredential);
        setSnapshot(next);
        setSession({
          roomCode: saved.roomCode,
          reconnectCredential: saved.reconnectCredential,
          playerId: saved.playerId,
        });
      }),
    [runAction],
  );

  const updateDisplayName = useCallback(
    (displayName: string) => {
      if (!session) {
        return;
      }
      return runAction(async () => {
        const next = await updateDisplayNameRequest(
          session.roomCode,
          session.reconnectCredential,
          displayName,
        );
        applySnapshot(next);
      });
    },
    [applySnapshot, runAction, session],
  );

  const addAiPlayer = useCallback(
    (displayName: string, strategyId?: AiStrategyId) => {
      if (!session) {
        return;
      }
      return runAction(async () => {
        const next = await addAiPlayerRequest(
          session.roomCode,
          session.reconnectCredential,
          displayName,
          strategyId,
        );
        applySnapshot(next);
      });
    },
    [applySnapshot, runAction, session],
  );

  const removeAiPlayer = useCallback(
    (playerId: string) => {
      if (!session) {
        return;
      }
      return runAction(async () => {
        const next = await removeAiPlayerRequest(
          session.roomCode,
          session.reconnectCredential,
          playerId,
        );
        applySnapshot(next);
      });
    },
    [applySnapshot, runAction, session],
  );

  const initializeRoom = useCallback(() => {
    if (!session) {
      return;
    }
    return runAction(async () => {
      const next = await initializeRoomRequest(
        session.roomCode,
        session.reconnectCredential,
      );
      applySnapshot(next);
    });
  }, [applySnapshot, runAction, session]);

  const leaveRoom = useCallback(() => {
    if (!session) {
      return;
    }
    return runAction(async () => {
      await leaveRoomRequest(session.roomCode, session.reconnectCredential);
      forgetRoom(session.reconnectCredential);
      setSession(null);
      setSnapshot(null);
      setActionError(null);
    });
  }, [runAction, session]);

  const clearError = useCallback(() => setActionError(null), []);

  return {
    session,
    snapshot,
    busy,
    error: actionError ?? socket.error,
    socketStatus: socket.status,
    retryConnection: socket.retry,
    clearError,
    createRoom,
    joinRoom,
    rejoinRoom,
    updateDisplayName,
    addAiPlayer,
    removeAiPlayer,
    initializeRoom,
    leaveRoom,
    auction,
  };
}
