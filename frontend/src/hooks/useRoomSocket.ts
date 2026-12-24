import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchRoomSnapshot,
  issueWebSocketTicketRequest,
  reconnectRoomRequest,
  RoomApiError,
} from "../api/roomClient";
import type {
  RoomEvent,
  RoomErrorPayload,
  RoomSession,
  RoomSnapshot,
} from "../types/room";
import { isRoomSnapshot } from "../types/room";

export type RoomSocketStatus =
  | "idle"
  | "connecting"
  | "connected"
  | "reconnecting"
  | "error"
  | "closed";

interface UseRoomSocketOptions {
  session: RoomSession | null;
  snapshot: RoomSnapshot | null;
  onSnapshot: (snapshot: RoomSnapshot) => void;
  onPlayerId: (playerId: string) => void;
  onAuctionEvent?: (event: unknown) => void | Promise<void>;
}

interface UseRoomSocketResult {
  status: RoomSocketStatus;
  error: string | null;
  retry: () => void;
}

const HEARTBEAT_INTERVAL_MS = 10_000;
const AUTHENTICATION_TIMEOUT_MS = 12_000;
const RECONNECT_DELAYS_MS = [1_000, 2_000, 4_000, 8_000, 15_000] as const;

function createConnectionSessionId(): string {
  if (!globalThis.crypto?.randomUUID) {
    throw new Error("Secure random session IDs are unavailable in this browser.");
  }
  return globalThis.crypto.randomUUID();
}

function roomWebSocketUrl(roomCode: string): string {
  const url = new URL(
    `/api/ws/rooms/${encodeURIComponent(roomCode)}`,
    window.location.href,
  );
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

function errorMessage(error: unknown): string {
  if (error instanceof RoomApiError) {
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "The room connection could not be established.";
}

function isTerminalApiError(error: unknown): boolean {
  return (
    error instanceof RoomApiError &&
    [
      "INVALID_RECONNECT_CREDENTIAL",
      "RECONNECT_EXPIRED",
      "ROOM_CLOSED",
      "PLAYER_NOT_ACTIVE",
    ].includes(error.code)
  );
}

export function useRoomSocket({
  session,
  snapshot,
  onSnapshot,
  onPlayerId,
  onAuctionEvent,
}: UseRoomSocketOptions): UseRoomSocketResult {
  const [status, setStatus] = useState<RoomSocketStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);
  const snapshotRef = useRef(snapshot);
  const onSnapshotRef = useRef(onSnapshot);
  const onPlayerIdRef = useRef(onPlayerId);
  const onAuctionEventRef = useRef(onAuctionEvent);
  const hasBootstrappedRef = useRef(false);

  snapshotRef.current = snapshot;
  onSnapshotRef.current = onSnapshot;
  onPlayerIdRef.current = onPlayerId;
  onAuctionEventRef.current = onAuctionEvent;

  const retry = useCallback(() => {
    setError(null);
    setRetryCount((current) => current + 1);
  }, []);

  const roomCode = session?.roomCode ?? null;
  const reconnectCredential = session?.reconnectCredential ?? null;

  useEffect(() => {
    if (!roomCode || !reconnectCredential) {
      hasBootstrappedRef.current = false;
      setStatus("idle");
      setError(null);
      return;
    }
    const activeRoomCode = roomCode;
    const activeReconnectCredential = reconnectCredential;

    let stopped = false;
    let reconnectTimer: number | undefined;
    let heartbeatTimer: number | undefined;
    let authenticationTimer: number | undefined;
    let socket: WebSocket | null = null;
    let reconnectAttempt = 0;
    let terminalSocketError = false;
    let reconnectAfterClose = false;
    let roomClosed = false;
    let authenticated = false;

    const clearSocketTimers = () => {
      if (heartbeatTimer !== undefined) {
        window.clearInterval(heartbeatTimer);
      }
      if (authenticationTimer !== undefined) {
        window.clearTimeout(authenticationTimer);
      }
    };

    const scheduleReconnect = () => {
      if (stopped || roomClosed) {
        return;
      }
      setStatus("reconnecting");
      const delay =
        RECONNECT_DELAYS_MS[
          Math.min(reconnectAttempt, RECONNECT_DELAYS_MS.length - 1)
        ];
      reconnectAttempt += 1;
      reconnectTimer = window.setTimeout(() => {
        void connect(true);
      }, delay);
    };

    const syncSnapshot = async () => {
      const authoritative = await fetchRoomSnapshot(
        activeRoomCode,
        activeReconnectCredential,
      );
      if (stopped) {
        return;
      }
      onSnapshotRef.current(authoritative);
      if (authoritative.status === "closed") {
        roomClosed = true;
        setStatus("closed");
      }
    };

    const handleEvent = async (raw: string) => {
      let parsed: unknown;
      try {
        parsed = JSON.parse(raw) as unknown;
      } catch {
        setError("The room sent an unreadable update. Resynchronizing.");
        await syncSnapshot();
        return;
      }

      if (
        typeof parsed === "object" &&
        parsed !== null &&
        "event_type" in parsed &&
        typeof parsed.event_type === "string" &&
        parsed.event_type.startsWith("auction.")
      ) {
        await onAuctionEventRef.current?.(parsed);
        return;
      }

      const event = parsed as RoomEvent;
      if (
        typeof event !== "object" ||
        event === null ||
        typeof event.event_type !== "string" ||
        typeof event.room_revision !== "number"
      ) {
        setError("The room sent an invalid update.");
        return;
      }

      if (event.event_type === "room.error") {
        const payload = event.payload as Partial<RoomErrorPayload>;
        const message =
          typeof payload?.message === "string"
            ? payload.message
            : "The room could not complete that request.";
        setError(message);
        if (payload?.code === "PRESENCE_EXPIRED") {
          reconnectAfterClose = true;
        } else {
          terminalSocketError = true;
        }
        return;
      }

      const current = snapshotRef.current;
      if (
        current &&
        (event.room_revision < current.room_revision ||
          (event.room_revision === current.room_revision &&
            event.event_type !== "room.snapshot" &&
            event.event_type !== "room.closed"))
      ) {
        return;
      }

      if (
        current &&
        event.room_revision > current.room_revision + 1
      ) {
        setError("Room updates were missed. Fetching the latest snapshot.");
        await syncSnapshot();
        return;
      }

      if (
        isRoomSnapshot(event.payload) &&
        event.payload.room_revision === event.room_revision
      ) {
        onSnapshotRef.current(event.payload);
      } else {
        await syncSnapshot();
      }

      if (event.event_type === "room.closed") {
        roomClosed = true;
        setStatus("closed");
        socket?.close(1000, "room_closed");
      } else if (event.event_type === "room.snapshot") {
        authenticated = true;
        if (authenticationTimer !== undefined) {
          window.clearTimeout(authenticationTimer);
        }
        reconnectAttempt = 0;
        setStatus("connected");
        setError(null);
        if (heartbeatTimer === undefined && socket?.readyState === WebSocket.OPEN) {
          heartbeatTimer = window.setInterval(() => {
            if (socket?.readyState === WebSocket.OPEN) {
              socket.send(JSON.stringify({ type: "room.heartbeat" }));
            }
          }, HEARTBEAT_INTERVAL_MS);
        }
      }
    };

    async function connect(reconnecting: boolean): Promise<void> {
      if (stopped) {
        return;
      }
      setStatus(reconnecting ? "reconnecting" : "connecting");

      try {
        if (reconnecting) {
          const reclaimed = await reconnectRoomRequest(
            activeRoomCode,
            activeReconnectCredential,
          );
          onPlayerIdRef.current(reclaimed.player.player_id);
          onSnapshotRef.current(reclaimed.room);
        }
        await syncSnapshot();
        hasBootstrappedRef.current = true;
        if (stopped || roomClosed) {
          return;
        }

        const connectionSessionId = createConnectionSessionId();
        const ticketResponse = await issueWebSocketTicketRequest(
          activeRoomCode,
          activeReconnectCredential,
          connectionSessionId,
        );
        if (stopped) {
          return;
        }

        const nextSocket = new WebSocket(roomWebSocketUrl(activeRoomCode));
        socket = nextSocket;
        authenticated = false;
        terminalSocketError = false;
        reconnectAfterClose = false;
        authenticationTimer = window.setTimeout(() => {
          if (!authenticated) {
            nextSocket.close(1008, "authentication_timeout");
          }
        }, AUTHENTICATION_TIMEOUT_MS);

        nextSocket.onopen = () => {
          const authMessage = {
            type: "authenticate" as const,
            ticket: ticketResponse.ticket,
            connection_session_id: connectionSessionId,
          };
          nextSocket.send(JSON.stringify(authMessage));
        };
        nextSocket.onmessage = (message: MessageEvent<string>) => {
          void handleEvent(message.data).catch(() => {
            setError("Could not synchronize the room. Retrying the connection.");
            nextSocket.close();
          });
        };
        nextSocket.onerror = () => {
          setStatus("reconnecting");
        };
        nextSocket.onclose = (event: CloseEvent) => {
          clearSocketTimers();
          if (stopped) {
            return;
          }
          if (roomClosed || snapshotRef.current?.status === "closed") {
            setStatus("closed");
            return;
          }
          if (reconnectAfterClose) {
            scheduleReconnect();
            return;
          }
          if (terminalSocketError || event.code === 1008 || event.code === 1003) {
            setStatus("error");
            setError(
              (current) =>
                current ?? "Room authentication or protocol validation failed.",
            );
            return;
          }
          scheduleReconnect();
        };
      } catch (caught: unknown) {
        if (stopped) {
          return;
        }
        setError(errorMessage(caught));
        if (isTerminalApiError(caught)) {
          setStatus(caught instanceof RoomApiError && caught.code === "ROOM_CLOSED"
            ? "closed"
            : "error");
          return;
        }
        scheduleReconnect();
      }
    }

    void connect(hasBootstrappedRef.current);
    return () => {
      stopped = true;
      if (reconnectTimer !== undefined) {
        window.clearTimeout(reconnectTimer);
      }
      clearSocketTimers();
      socket?.close(1000, "client_cleanup");
    };
  }, [reconnectCredential, retryCount, roomCode]);

  return { status, error, retry };
}
