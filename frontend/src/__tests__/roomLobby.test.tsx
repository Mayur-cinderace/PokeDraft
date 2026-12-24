import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RoomEntry } from "../components/room/RoomEntry";
import { RoomRoster } from "../components/room/RoomRoster";
import type { RoomSnapshot } from "../types/room";

const lobbySnapshot: RoomSnapshot = {
  room_id: "room-1",
  code: "AB234C",
  status: "lobby",
  host_player_id: "host-1",
  room_revision: 4,
  created_at: "2026-12-23T00:00:00Z",
  initialized_at: null,
  closed_at: null,
  human_count: 2,
  ai_count: 1,
  players: [
    {
      player_id: "host-1",
      kind: "human",
      display_name: "May",
      slot: 1,
      join_order: 1,
      presence: "connected",
      is_host: true,
    },
    {
      player_id: "guest-1",
      kind: "human",
      display_name: "Ash",
      slot: 2,
      join_order: 2,
      presence: "reconnecting",
      is_host: false,
    },
    {
      player_id: "ai-1",
      kind: "ai",
      display_name: "CPU",
      slot: 3,
      join_order: 3,
      presence: "connected",
      is_host: false,
    },
  ],
};

describe("RoomEntry", () => {
  it("creates a room and normalizes a joined room code", () => {
    const onCreate = vi.fn();
    const onJoin = vi.fn();
    render(<RoomEntry busy={false} onCreate={onCreate} onJoin={onJoin} />);

    fireEvent.change(screen.getByLabelText("Create-room display name"), {
      target: { value: " May " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create room" }));
    expect(onCreate).toHaveBeenCalledWith("May");

    fireEvent.change(screen.getByLabelText("Room code"), {
      target: { value: "ab23cd" },
    });
    fireEvent.change(screen.getByLabelText("Join-room display name"), {
      target: { value: "Ash" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Join room" }));
    expect(onJoin).toHaveBeenCalledWith("AB23CD", "Ash");
  });

  it("blocks malformed room codes before submitting", () => {
    const onJoin = vi.fn();
    render(
      <RoomEntry busy={false} onCreate={vi.fn()} onJoin={onJoin} />,
    );
    fireEvent.change(screen.getByLabelText("Room code"), {
      target: { value: "AB01IO" },
    });

    expect(screen.getByRole("button", { name: "Join room" })).toBeDisabled();
    expect(onJoin).not.toHaveBeenCalled();
  });
});

describe("RoomRoster", () => {
  const callbacks = () => ({
    onUpdateDisplayName: vi.fn(),
    onAddAi: vi.fn(),
    onRemoveAi: vi.fn(),
    onInitialize: vi.fn(),
    onLeave: vi.fn(),
  });

  it("renders all server-provided AI seats and authoritative lobby counts", () => {
    const snapshot: RoomSnapshot = {
      ...lobbySnapshot,
      human_count: 1,
      ai_count: 7,
      players: [
        lobbySnapshot.players[0],
        ...Array.from({ length: 7 }, (_, index) => ({
          player_id: `ai-${index + 1}`,
          kind: "ai" as const,
          display_name: `AI ${index + 1}`,
          slot: index + 2,
          join_order: index + 2,
          presence: "connected" as const,
          is_host: false,
          ai_strategy: "balanced" as const,
        })),
      ],
    };

    render(
      <RoomRoster
        snapshot={snapshot}
        currentPlayerId="host-1"
        socketStatus="connected"
        busy={false}
        {...callbacks()}
      />,
    );

    expect(screen.getByText("Players").parentElement).toHaveTextContent("8/8");
    expect(screen.getByText("Humans").parentElement).toHaveTextContent("1");
    expect(screen.getByText("AI players").parentElement).toHaveTextContent("7");
    expect(
      screen.getByRole("list", { name: "Room player roster" }).children,
    ).toHaveLength(8);
  });

  it("shows host-only controls and delegates roster changes without optimistic edits", () => {
    const handlers = callbacks();
    render(
      <RoomRoster
        snapshot={lobbySnapshot}
        currentPlayerId="host-1"
        socketStatus="connected"
        busy={false}
        {...handlers}
      />,
    );

    expect(screen.getByText("Host controls")).toBeInTheDocument();
    expect(screen.getByText("CPU")).toBeInTheDocument();
    expect(screen.getByText("Reconnecting")).toBeInTheDocument();
    expect(screen.getByText("AB234C")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("AI player display name"), {
      target: { value: "Bench Bot" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add AI" }));
    expect(handlers.onAddAi).toHaveBeenCalledWith("Bench Bot", "balanced");
    expect(screen.getByText("AI players").parentElement).toHaveTextContent("1");

    fireEvent.click(screen.getByRole("button", { name: "Remove CPU" }));
    expect(handlers.onRemoveAi).toHaveBeenCalledWith("ai-1");

    fireEvent.change(screen.getByLabelText("Your display name"), {
      target: { value: "May New" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save name" }));
    expect(handlers.onUpdateDisplayName).toHaveBeenCalledWith("May New");

    fireEvent.click(screen.getByRole("button", { name: "Initialize room" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm initialization" }));
    expect(handlers.onInitialize).toHaveBeenCalledTimes(1);
  });

  it("hides host controls from non-hosts and locks edits after initialization", () => {
    const handlers = callbacks();
    const { rerender } = render(
      <RoomRoster
        snapshot={lobbySnapshot}
        currentPlayerId="guest-1"
        socketStatus="connected"
        busy={false}
        {...handlers}
      />,
    );
    expect(screen.queryByText("Host controls")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add AI" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Initialize room" })).not.toBeInTheDocument();

    const initialized = {
      ...lobbySnapshot,
      status: "initialized" as const,
      initialized_at: "2026-12-23T00:01:00Z",
    };
    rerender(
      <RoomRoster
        snapshot={initialized}
        currentPlayerId="host-1"
        socketStatus="connected"
        busy={false}
        {...handlers}
      />,
    );
    expect(screen.getAllByText("Roster locked")).toHaveLength(2);
    expect(screen.queryByLabelText("Your display name")).not.toBeInTheDocument();
    expect(screen.queryByText("Host controls")).not.toBeInTheDocument();
  });
});
