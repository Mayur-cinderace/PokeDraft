import type { AiStrategyId } from "./room";
export type AuctionStatus =
  | "ready"
  | "running"
  | "awaiting_players"
  | "awaiting_ai"
  | "completed"
  | "incomplete";

export type AuctionPresence = "connected" | "reconnecting" | "left";
export type AuctionParticipationStatus = "eligible" | "departed" | "complete";

export interface AuctionRosterEntry {
  pokemon_id: string;
  display_name: string;
  lot_id: string;
  amount: number;
  awarded_at: string;
}

export interface AuctionParticipant {
  player_id: string;
  kind: "human" | "ai";
  ai_strategy?: AiStrategyId | null;
  display_name: string;
  presence: AuctionPresence;
  participation_status: AuctionParticipationStatus;
  starting_credits: number;
  spent_credits: number;
  reserved_credits: number;
  available_credits: number;
  max_bid: number;
  roster_count: number;
  roster: AuctionRosterEntry[];
}

export interface AuctionCurrentLot {
  lot_id: string;
  pokemon_id: string;
  display_name: string;
  attempt_no: number;
  opening_bid: number;
  current_high_bid: number | null;
  leader_player_id: string | null;
  minimum_next_bid: number;
  deadline_at: string | null;
  paused_remaining_ms: number | null;
  accepted_bid_count: number;
}

export interface AuctionSnapshot {
  auction_id: string;
  room_id: string;
  room_code: string;
  status: AuctionStatus;
  execution_phase?: "human" | "ai";
  auction_revision: number;
  last_action_sequence: number;
  valuation: {
    dataset_version_id: number;
    valuation_version_id: number;
    ruleset: string;
    formula_version: string;
  };
  server_time: string;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  completion_reason: string | null;
  participants: AuctionParticipant[];
  current_lot: AuctionCurrentLot | null;
  pool_summary: {
    total_count: number;
    available_count: number;
    sold_count: number;
    exhausted_count: number;
    retry_round: number;
  };
}

export interface AuctionHistoryItem {
  event_id: string;
  action_sequence: number;
  auction_revision: number;
  type: string;
  created_at: string;
  actor_player_id: string | null;
  lot_id: string | null;
  amount: number | null;
  details: Record<string, unknown>;
}

export interface AuctionHistory {
  auction_id: string;
  auction_revision: number;
  last_action_sequence: number;
  items: AuctionHistoryItem[];
  next_after_sequence: number | null;
}

export interface AuctionSocketChange {
  event_id: string;
  action_sequence: number;
  type: string;
  lot_id?: string;
  player_id?: string;
  amount?: number;
  [key: string]: unknown;
}

export interface AuctionSocketEvent {
  room_id: string;
  room_revision: number;
  auction_id: string;
  auction_revision: number;
  event_id: string;
  event_type: "auction.snapshot" | "auction.update";
  timestamp: string;
  payload: {
    snapshot: AuctionSnapshot;
    changes?: AuctionSocketChange[];
  };
}

export interface AuctionMutationResponse {
  accepted?: true;
  action?: {
    event_id: string;
    action_sequence: number;
    auction_revision: number;
  };
  snapshot: AuctionSnapshot;
}

export interface AuctionApiErrorPayload {
  code: string;
  message: string;
  current_auction_revision?: number;
  minimum_next_bid?: number;
  snapshot?: AuctionSnapshot;
}

export function isAuctionSnapshot(value: unknown): value is AuctionSnapshot {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const candidate = value as Partial<AuctionSnapshot>;
  return (
    typeof candidate.auction_id === "string" &&
    typeof candidate.room_id === "string" &&
    typeof candidate.room_code === "string" &&
    typeof candidate.auction_revision === "number" &&
    typeof candidate.last_action_sequence === "number" &&
    typeof candidate.server_time === "string" &&
    Array.isArray(candidate.participants) &&
    candidate.participants.every((participant) => {
      if (
        typeof participant !== "object" ||
        participant === null ||
        !("max_bid" in participant)
      ) {
        return false;
      }
      return (
        typeof participant.max_bid === "number" &&
        Number.isSafeInteger(participant.max_bid) &&
        participant.max_bid >= 0 &&
        participant.max_bid <= 1000
      );
    }) &&
    (candidate.status === "ready" ||
      candidate.status === "running" ||
      candidate.status === "awaiting_players" ||
      candidate.status === "awaiting_ai" ||
      candidate.status === "completed" ||
      candidate.status === "incomplete")
  );
}

export function isAuctionSocketEvent(value: unknown): value is AuctionSocketEvent {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const candidate = value as Partial<AuctionSocketEvent>;
  return (
    typeof candidate.room_id === "string" &&
    typeof candidate.room_revision === "number" &&
    typeof candidate.auction_id === "string" &&
    typeof candidate.auction_revision === "number" &&
    typeof candidate.event_id === "string" &&
    typeof candidate.timestamp === "string" &&
    (candidate.event_type === "auction.snapshot" ||
      candidate.event_type === "auction.update") &&
    typeof candidate.payload === "object" &&
    candidate.payload !== null &&
    isAuctionSnapshot(candidate.payload.snapshot)
  );
}

/**
 * Fill nullable fields that a payload may omit, so the UI never reads `undefined`
 * where it expects `null` (error responses once dropped them and blanked the page).
 */
export function normalizeAuctionSnapshot(snapshot: AuctionSnapshot): AuctionSnapshot {
  const lot = snapshot.current_lot;
  return {
    ...snapshot,
    started_at: snapshot.started_at ?? null,
    completed_at: snapshot.completed_at ?? null,
    completion_reason: snapshot.completion_reason ?? null,
    current_lot: lot
      ? {
          ...lot,
          current_high_bid: lot.current_high_bid ?? null,
          leader_player_id: lot.leader_player_id ?? null,
          deadline_at: lot.deadline_at ?? null,
          paused_remaining_ms: lot.paused_remaining_ms ?? null,
        }
      : null,
  };
}
