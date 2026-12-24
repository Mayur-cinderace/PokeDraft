import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RoomRoster } from "../components/room/RoomRoster";
import type { RoomSnapshot } from "../types/room";

const player = {
  slot: 1,
  join_order: 1,
  presence: "connected" as const,
  is_host: false,
};

const snapshot: RoomSnapshot = {
  room_id: "r",
  code: "ABCDEF",
  status: "lobby",
  host_player_id: "h",
  room_revision: 1,
  created_at: "2026-01-01T00:00:00Z",
  initialized_at: null,
  closed_at: null,
  human_count: 1,
  ai_count: 1,
  players: [
    { ...player, player_id: "h", kind: "human", display_name: "Host", is_host: true },
    {
      ...player,
      player_id: "a",
      kind: "ai",
      display_name: "Bot",
      slot: 2,
      join_order: 2,
      ai_strategy: "aggressive",
    },
  ],
};

describe("AI seats", () => {
  it("shows each strategy and sends the chosen one", () => {
    const onAddAi = vi.fn();
    render(
      <RoomRoster
        snapshot={snapshot}
        currentPlayerId="h"
        socketStatus="connected"
        busy={false}
        onUpdateDisplayName={vi.fn()}
        onAddAi={onAddAi}
        onRemoveAi={vi.fn()}
        onInitialize={vi.fn()}
        onLeave={vi.fn()}
      />,
    );
    expect(screen.getAllByText("Aggressive").length).toBeGreaterThan(1);
    fireEvent.change(screen.getByLabelText("AI strategy"), { target: { value: "adaptive" } });
    fireEvent.click(screen.getByRole("button", { name: /add ai/i }));
    expect(onAddAi).toHaveBeenCalledWith("", "adaptive");
  });
});
