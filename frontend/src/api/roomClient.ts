import type { AiStrategyId } from "../types/room";
import type {
  CreateRoomResponse,
  JoinRoomResponse,
  ReconnectRoomResponse,
  RoomSnapshot,
  WebSocketTicketResponse,
} from "../types/room";
import { normalizeRoomCode } from "../types/room";

export class RoomApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "RoomApiError";
    this.code = code;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, {
    ...options,
    headers,
  });

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const error = typeof payload === "object" && payload !== null
      ? (payload as { code?: unknown; message?: unknown })
      : null;
    throw new RoomApiError(
      typeof error?.code === "string" ? error.code : "ROOM_REQUEST_FAILED",
      typeof error?.message === "string"
        ? error.message
        : `Room request failed (${response.status}).`,
    );
  }
  return payload as T;
}

function authorizationHeaders(reconnectCredential: string): HeadersInit {
  return { Authorization: `Bearer ${reconnectCredential}` };
}

function roomPath(roomCode: string): string {
  return `/api/rooms/${encodeURIComponent(normalizeRoomCode(roomCode))}`;
}

export function createRoomRequest(displayName?: string): Promise<CreateRoomResponse> {
  return request<CreateRoomResponse>("/api/rooms", {
    method: "POST",
    body: JSON.stringify({ display_name: displayName?.trim() || null }),
  });
}

export function joinRoomRequest(
  roomCode: string,
  displayName?: string,
): Promise<JoinRoomResponse> {
  return request<JoinRoomResponse>(`${roomPath(roomCode)}/join`, {
    method: "POST",
    body: JSON.stringify({ display_name: displayName?.trim() || null }),
  });
}

export function fetchRoomSnapshot(
  roomCode: string,
  reconnectCredential: string,
  signal?: AbortSignal,
): Promise<RoomSnapshot> {
  return request<RoomSnapshot>(roomPath(roomCode), {
    method: "GET",
    headers: authorizationHeaders(reconnectCredential),
    signal,
  });
}

export function leaveRoomRequest(
  roomCode: string,
  reconnectCredential: string,
): Promise<RoomSnapshot> {
  return request<RoomSnapshot>(`${roomPath(roomCode)}/leave`, {
    method: "POST",
    headers: authorizationHeaders(reconnectCredential),
  });
}

export function updateDisplayNameRequest(
  roomCode: string,
  reconnectCredential: string,
  displayName: string,
): Promise<RoomSnapshot> {
  return request<RoomSnapshot>(`${roomPath(roomCode)}/display-name`, {
    method: "PATCH",
    headers: authorizationHeaders(reconnectCredential),
    body: JSON.stringify({ display_name: displayName.trim() || null }),
  });
}

export function addAiPlayerRequest(
  roomCode: string,
  reconnectCredential: string,
  displayName?: string,
  strategyId: AiStrategyId = "balanced",
): Promise<RoomSnapshot> {
  return request<RoomSnapshot>(`${roomPath(roomCode)}/players/ai`, {
    method: "POST",
    headers: authorizationHeaders(reconnectCredential),
    body: JSON.stringify({
      display_name: displayName?.trim() || null,
      strategy_id: strategyId,
    }),
  });
}

export function removeAiPlayerRequest(
  roomCode: string,
  reconnectCredential: string,
  playerId: string,
): Promise<RoomSnapshot> {
  return request<RoomSnapshot>(
    `${roomPath(roomCode)}/players/${encodeURIComponent(playerId)}/ai`,
    {
      method: "DELETE",
      headers: authorizationHeaders(reconnectCredential),
    },
  );
}

export function initializeRoomRequest(
  roomCode: string,
  reconnectCredential: string,
): Promise<RoomSnapshot> {
  return request<RoomSnapshot>(`${roomPath(roomCode)}/initialize`, {
    method: "POST",
    headers: authorizationHeaders(reconnectCredential),
  });
}

export function reconnectRoomRequest(
  roomCode: string,
  reconnectCredential: string,
): Promise<ReconnectRoomResponse> {
  return request<ReconnectRoomResponse>(`${roomPath(roomCode)}/reconnect`, {
    method: "POST",
    headers: authorizationHeaders(reconnectCredential),
  });
}

export function issueWebSocketTicketRequest(
  roomCode: string,
  reconnectCredential: string,
  connectionSessionId: string,
): Promise<WebSocketTicketResponse> {
  return request<WebSocketTicketResponse>(`${roomPath(roomCode)}/ws-ticket`, {
    method: "POST",
    headers: authorizationHeaders(reconnectCredential),
    body: JSON.stringify({ connection_session_id: connectionSessionId }),
  });
}
