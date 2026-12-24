export type RoomStatus = "lobby" | "initialized" | "closed";
export type PlayerKind = "human" | "ai";
export type AiStrategyId = "conservative" | "aggressive" | "balanced" | "adaptive";
export const AI_STRATEGY_LABELS: Record<AiStrategyId, string> = {
  conservative: "Conservative",
  aggressive: "Aggressive",
  balanced: "Balanced",
  adaptive: "Adaptive",
};
export type PlayerPresence = "connected" | "reconnecting" | "left";

export interface RoomPlayer {
  player_id: string;
  kind: PlayerKind;
  display_name: string;
  slot: number;
  join_order: number;
  presence: PlayerPresence;
  is_host: boolean;
  ai_strategy?: AiStrategyId | null;
}

export interface RoomSnapshot {
  room_id: string;
  code: string;
  status: RoomStatus;
  host_player_id: string | null;
  room_revision: number;
  created_at: string;
  initialized_at: string | null;
  closed_at: string | null;
  players: RoomPlayer[];
  human_count: number;
  ai_count: number;
}

export interface CreateRoomResponse {
  room: RoomSnapshot;
  player: RoomPlayer;
  reconnect_token: string;
}

export type JoinRoomResponse = CreateRoomResponse;

export interface ReconnectRoomResponse {
  room: RoomSnapshot;
  player: RoomPlayer;
}

export interface WebSocketTicketResponse {
  ticket: string;
  connection_session_id: string;
  expires_at: string;
}

export interface WebSocketAuthenticateMessage {
  type: "authenticate";
  ticket: string;
  connection_session_id: string;
}

export type RoomEventType =
  | "room.snapshot"
  | "room.player_joined"
  | "room.player_left"
  | "room.presence_changed"
  | "room.host_changed"
  | "room.initialized"
  | "room.closed"
  | "room.error";

export interface RoomEvent<TPayload = unknown> {
  room_id: string;
  room_revision: number;
  event_id: string;
  event_type: RoomEventType;
  timestamp: string;
  payload: TPayload;
}

export interface RoomErrorPayload {
  code: string;
  message: string;
}

export interface RoomSession {
  roomCode: string;
  reconnectCredential: string;
  playerId: string;
}

export function normalizeRoomCode(value: string): string {
  return value.trim().toUpperCase();
}

export function isValidRoomCode(value: string): boolean {
  return /^[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{6}$/.test(normalizeRoomCode(value));
}

export function isRoomSnapshot(value: unknown): value is RoomSnapshot {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const candidate = value as Partial<RoomSnapshot>;
  return (
    typeof candidate.room_id === "string" &&
    typeof candidate.code === "string" &&
    typeof candidate.room_revision === "number" &&
    Array.isArray(candidate.players) &&
    (candidate.status === "lobby" ||
      candidate.status === "initialized" ||
      candidate.status === "closed")
  );
}
