import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useAuction } from "../hooks/useAuction";
import type { AuctionSnapshot } from "../types/auction";
import type { RoomSnapshot } from "../types/room";

const roomSnapshot: RoomSnapshot = {
  room_id: "room-1",
  code: "AB234C",
  status: "initialized",
  host_player_id: "player-1",
  room_revision: 4,
  created_at: "2026-12-23T00:00:00Z",
  initialized_at: "2026-12-23T00:01:00Z",
  closed_at: null,
  human_count: 1,
  ai_count: 0,
  players: [],
};

function snapshot(revision: number, lastActionSequence = revision): AuctionSnapshot {
  return {
    auction_id: "auction-1",
    room_id: "room-1",
    room_code: "AB234C",
    status: "running",
    auction_revision: revision,
    last_action_sequence: lastActionSequence,
    valuation: {
      dataset_version_id: 1,
      valuation_version_id: 2,
      ruleset: "test-ruleset",
      formula_version: "v1",
    },
    server_time: "2026-12-23T00:00:00Z",
    created_at: "2026-12-23T00:00:00Z",
    started_at: "2026-12-23T00:00:00Z",
    completed_at: null,
    completion_reason: null,
    participants: [],
    current_lot: {
      lot_id: "lot-1",
      pokemon_id: "pikachu",
      display_name: "Pikachu",
      attempt_no: 1,
      opening_bid: 10,
      current_high_bid: null,
      leader_player_id: null,
      minimum_next_bid: 10,
      deadline_at: "2026-12-23T00:01:00Z",
      paused_remaining_ms: null,
      accepted_bid_count: 0,
    },
    pool_summary: {
      total_count: 1,
      available_count: 1,
      sold_count: 0,
      exhausted_count: 0,
      retry_round: 0,
    },
  };
}

describe("useAuction", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("tracks PASS state from ordered updates and applies snapshots across revision gaps", async () => {
    let authoritative = snapshot(1);
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/rooms/AB234C/auction") {
        return Promise.resolve(new Response(JSON.stringify(authoritative), { status: 200 }));
      }
      if (url.includes("/history?")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              auction_id: "auction-1",
              auction_revision: authoritative.auction_revision,
              last_action_sequence: authoritative.last_action_sequence,
              items: [],
              next_after_sequence: null,
            }),
            { status: 200 },
          ),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    const session = {
      roomCode: "AB234C",
      reconnectCredential: "credential",
      playerId: "player-1",
    };

    const { result } = renderHook(() => useAuction({ session, roomSnapshot }));
    await waitFor(() => expect(result.current.snapshot?.auction_revision).toBe(1));

    const updateEvent = (
      revision: number,
      eventId: string,
      changes: Array<Record<string, unknown>>,
      nextSnapshot: AuctionSnapshot,
    ) => ({
      room_id: "room-1",
      room_revision: 4,
      auction_id: "auction-1",
      auction_revision: revision,
      event_id: eventId,
      event_type: "auction.update",
      timestamp: nextSnapshot.server_time,
      payload: { snapshot: nextSnapshot, changes },
    });

    const passedSnapshot = snapshot(2, 2);
    await act(async () => {
      await result.current.handleSocketEvent(
        updateEvent(2, "event-2", [
          {
            event_id: "action-2",
            action_sequence: 2,
            type: "auction.participant_passed",
            lot_id: "lot-1",
            player_id: "player-1",
          },
        ], passedSnapshot),
      );
    });
    expect(result.current.passedPlayerIds.has("player-1")).toBe(true);

    const bidSnapshot = snapshot(3, 3);
    await act(async () => {
      await result.current.handleSocketEvent(
        updateEvent(3, "event-3", [
          {
            event_id: "action-3",
            action_sequence: 3,
            type: "auction.bid_accepted",
            lot_id: "lot-1",
            player_id: "player-2",
          },
        ], bidSnapshot),
      );
    });
    expect(result.current.passedPlayerIds.has("player-1")).toBe(false);

    authoritative = snapshot(5, 5);
    await act(async () => {
      await result.current.handleSocketEvent(
        updateEvent(5, "event-5", [], authoritative),
      );
    });
    await waitFor(() => expect(result.current.snapshot?.auction_revision).toBe(5));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(result.current.error).toBeNull();
  });

  it("retries an uncertain mutation with the same idempotency key and request body", async () => {
    let bidAttempts = 0;
    const bidRequests: RequestInit[] = [];
    const fetchMock = vi.fn().mockImplementation(
      (input: RequestInfo | URL, options?: RequestInit) => {
        const url = String(input);
        if (url === "/api/rooms/AB234C/auction") {
          return Promise.resolve(
            new Response(JSON.stringify(snapshot(1)), { status: 200 }),
          );
        }
        if (url.includes("/history?")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                auction_id: "auction-1",
                auction_revision: 1,
                last_action_sequence: 1,
                items: [],
                next_after_sequence: null,
              }),
              { status: 200 },
            ),
          );
        }
        if (url.endsWith("/bids")) {
          bidAttempts += 1;
          bidRequests.push(options ?? {});
          if (bidAttempts === 1) {
            throw new TypeError("Connection lost after request");
          }
          return Promise.resolve(
            new Response(
              JSON.stringify({
                accepted: true,
                snapshot: snapshot(2, 2),
              }),
              { status: 201 },
            ),
          );
        }
        throw new Error(`Unexpected request: ${url}`);
      },
    );
    vi.stubGlobal("fetch", fetchMock);
    const session = {
      roomCode: "AB234C",
      reconnectCredential: "credential",
      playerId: "player-1",
    };
    const { result } = renderHook(() => useAuction({ session, roomSnapshot }));
    await waitFor(() => expect(result.current.snapshot?.auction_revision).toBe(1));

    await act(async () => {
      await result.current.submitBid("lot-1", 15);
    });
    expect(result.current.uncertain).toBe(true);
    expect(result.current.error).toContain("result is uncertain");

    await act(async () => {
      await result.current.retryUncertainRequest();
    });
    expect(bidAttempts).toBe(2);
    const firstHeaders = new Headers(bidRequests[0].headers);
    const retryHeaders = new Headers(bidRequests[1].headers);
    expect(retryHeaders.get("Idempotency-Key")).toBe(
      firstHeaders.get("Idempotency-Key"),
    );
    expect(bidRequests[1].body).toBe(bidRequests[0].body);
    expect(result.current.snapshot?.auction_revision).toBe(2);
    expect(result.current.uncertain).toBe(false);
  });
});
