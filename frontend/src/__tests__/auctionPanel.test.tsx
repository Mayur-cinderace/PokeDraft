import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuctionPanel } from "../components/room/AuctionPanel";
import type { UseAuctionResult } from "../hooks/useAuction";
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
  players: [
    {
      player_id: "player-1",
      kind: "human",
      display_name: "May",
      slot: 1,
      join_order: 1,
      presence: "connected",
      is_host: true,
    },
  ],
};

function auctionSnapshot(
  overrides: Partial<AuctionSnapshot["participants"][number]> = {},
): AuctionSnapshot {
  return {
    auction_id: "auction-1",
    room_id: "room-1",
    room_code: "AB234C",
    status: "running",
    auction_revision: 3,
    last_action_sequence: 4,
    valuation: {
      dataset_version_id: 1,
      valuation_version_id: 2,
      ruleset: "Regulation M-D",
      formula_version: "v1",
    },
    server_time: "2026-12-23T00:00:00Z",
    created_at: "2026-12-23T00:00:00Z",
    started_at: "2026-12-23T00:00:00Z",
    completed_at: null,
    completion_reason: null,
    participants: [
      {
        player_id: "player-1",
        kind: "human",
        display_name: "May",
        presence: "connected",
        participation_status: "eligible",
        starting_credits: 1000,
        spent_credits: 0,
        reserved_credits: 0,
        available_credits: 1000,
        max_bid: 910,
        roster_count: 0,
        roster: [],
        ...overrides,
      },
    ],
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

function auctionState(
  snapshot: AuctionSnapshot,
  overrides: Partial<UseAuctionResult> = {},
): UseAuctionResult {
  return {
    snapshot,
    loading: false,
    busy: false,
    error: null,
    uncertain: false,
    passedPlayerIds: new Set(),
    clearError: vi.fn(),
    refreshSnapshot: vi.fn().mockResolvedValue(undefined),
    createAuction: vi.fn().mockResolvedValue(undefined),
    startAuction: vi.fn().mockResolvedValue(undefined),
    submitBid: vi.fn().mockResolvedValue(undefined),
    pass: vi.fn().mockResolvedValue(undefined),
    retryUncertainRequest: vi.fn().mockResolvedValue(undefined),
    handleSocketEvent: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
}

describe("AuctionPanel", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows bid presets, validates custom bids, and allows PASS for an eligible participant", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ id: 99 }), { status: 200 }),
      ),
    );
    const state = auctionState(auctionSnapshot());
    render(
      <AuctionPanel
        roomSnapshot={roomSnapshot}
        currentPlayerId="player-1"
        socketConnected
        auction={state}
      />,
    );

    expect(await screen.findAllByText("Pikachu")).toHaveLength(2);
    expect(screen.getByRole("button", { name: /Bid at opening/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /\+5/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: "PASS" })).toBeEnabled();
    expect(screen.getByText(/Maximum bid: 910/)).toBeInTheDocument();
    expect(screen.getByText(/PASS does not reset the lot timer/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Custom bid amount"), {
      target: { value: "17" },
    });
    expect(screen.getByRole("button", { name: "Submit custom bid" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("multiple of 5");

    fireEvent.change(screen.getByLabelText("Custom bid amount"), {
      target: { value: "20" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit custom bid" }));
    await waitFor(() => expect(state.submitBid).toHaveBeenCalledWith("lot-1", 20));
  });

  it("disables bidding and PASS for the current leader", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ id: 99 }), { status: 200 }),
      ),
    );
    const snapshot = auctionSnapshot();
    snapshot.current_lot!.leader_player_id = "player-1";
    snapshot.current_lot!.current_high_bid = 15;
    snapshot.current_lot!.minimum_next_bid = 20;
    render(
      <AuctionPanel
        roomSnapshot={roomSnapshot}
        currentPlayerId="player-1"
        socketConnected
        auction={auctionState(snapshot)}
      />,
    );

    expect(await screen.findByText(/cannot bid against yourself/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "PASS" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /\+5/ })).toBeDisabled();
  });

  it("disables bid and PASS controls while the participant socket is disconnected", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ id: 99 }), { status: 200 }),
      ),
    );
    render(
      <AuctionPanel
        roomSnapshot={roomSnapshot}
        currentPlayerId="player-1"
        socketConnected={false}
        auction={auctionState(auctionSnapshot())}
      />,
    );

    expect(await screen.findByText(/Only connected, eligible human participants/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "PASS" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /\+5/ })).toBeDisabled();
  });

  it("disables bid and PASS controls when the roster is full", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ id: 99 }), { status: 200 }),
      ),
    );
    render(
      <AuctionPanel
        roomSnapshot={roomSnapshot}
        currentPlayerId="player-1"
        socketConnected
        auction={auctionState(auctionSnapshot({ roster_count: 10, max_bid: 0 }))}
      />,
    );

    expect(await screen.findByRole("button", { name: "PASS" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Bid at opening/ })).toBeDisabled();
  });
});
