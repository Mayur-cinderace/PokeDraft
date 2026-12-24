import type {
  AuctionHistory,
  AuctionMutationResponse,
  AuctionSnapshot,
  AuctionApiErrorPayload,
} from "../types/auction";
import { normalizeRoomCode } from "../types/room";

export class AuctionApiError extends Error {
  readonly code: string;
  readonly minimumNextBid?: number;
  readonly snapshot?: AuctionSnapshot;

  constructor(payload: AuctionApiErrorPayload, status: number) {
    super(payload.message || `Auction request failed (${status}).`);
    this.name = "AuctionApiError";
    this.code = payload.code || "AUCTION_REQUEST_FAILED";
    this.minimumNextBid = payload.minimum_next_bid;
    this.snapshot = payload.snapshot;
  }
}

async function request<T>(
  path: string,
  reconnectCredential: string,
  options: RequestInit = {},
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  headers.set("Authorization", `Bearer ${reconnectCredential}`);
  if (options.body) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(path, { ...options, headers });
  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }

  if (!response.ok) {
    const error =
      typeof payload === "object" && payload !== null
        ? (payload as Partial<AuctionApiErrorPayload>)
        : {};
    throw new AuctionApiError(
      {
        code: typeof error.code === "string" ? error.code : "AUCTION_REQUEST_FAILED",
        message:
          typeof error.message === "string"
            ? error.message
            : `Auction request failed (${response.status}).`,
        minimum_next_bid:
          typeof error.minimum_next_bid === "number"
            ? error.minimum_next_bid
            : undefined,
        snapshot: error.snapshot,
      },
      response.status,
    );
  }
  return payload as T;
}

function auctionPath(roomCode: string): string {
  return `/api/rooms/${encodeURIComponent(normalizeRoomCode(roomCode))}/auction`;
}

function idempotencyHeaders(key: string): HeadersInit {
  return { "Idempotency-Key": key };
}

export function fetchAuctionSnapshot(
  roomCode: string,
  reconnectCredential: string,
  signal?: AbortSignal,
): Promise<AuctionSnapshot> {
  return request(auctionPath(roomCode), reconnectCredential, { signal });
}

export function createAuctionRequest(
  roomCode: string,
  reconnectCredential: string,
  idempotencyKey: string,
): Promise<AuctionSnapshot> {
  return request(auctionPath(roomCode), reconnectCredential, {
    method: "POST",
    headers: idempotencyHeaders(idempotencyKey),
    body: JSON.stringify({}),
  });
}

export function startAuctionRequest(
  roomCode: string,
  reconnectCredential: string,
  revision: number,
  idempotencyKey: string,
): Promise<AuctionSnapshot> {
  return request(`${auctionPath(roomCode)}/start`, reconnectCredential, {
    method: "POST",
    headers: idempotencyHeaders(idempotencyKey),
    body: JSON.stringify({ expected_auction_revision: revision }),
  });
}

export function submitAuctionBidRequest(
  roomCode: string,
  reconnectCredential: string,
  payload: { lot_id: string; amount: number; expected_auction_revision: number },
  idempotencyKey: string,
): Promise<AuctionMutationResponse> {
  return request(`${auctionPath(roomCode)}/bids`, reconnectCredential, {
    method: "POST",
    headers: idempotencyHeaders(idempotencyKey),
    body: JSON.stringify(payload),
  });
}

export function passAuctionLotRequest(
  roomCode: string,
  reconnectCredential: string,
  payload: { lot_id: string; expected_auction_revision: number; full?: boolean },
  idempotencyKey: string,
): Promise<AuctionMutationResponse> {
  return request(`${auctionPath(roomCode)}/pass`, reconnectCredential, {
    method: "POST",
    headers: idempotencyHeaders(idempotencyKey),
    body: JSON.stringify(payload),
  });
}

export function fetchAuctionHistory(
  roomCode: string,
  reconnectCredential: string,
  afterSequence: number,
  signal?: AbortSignal,
): Promise<AuctionHistory> {
  const query = new URLSearchParams({
    after_sequence: String(afterSequence),
    limit: "200",
  });
  return request(
    `${auctionPath(roomCode)}/history?${query.toString()}`,
    reconnectCredential,
    { signal },
  );
}
