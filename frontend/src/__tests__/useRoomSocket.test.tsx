import { act, renderHook, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RoomEvent, RoomSession, RoomSnapshot } from "../types/room";
import { useRoomSocket } from "../hooks/useRoomSocket";

const initialSnapshot: RoomSnapshot = {
  room_id: "room-1",
  code: "AB234C",
  status: "lobby",
  host_player_id: "player-1",
  room_revision: 1,
  created_at: "2026-12-23T00:00:00Z",
  initialized_at: null,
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

class MockWebSocket {
  static readonly OPEN = 1;
  static readonly CONNECTING = 0;
  static instances: MockWebSocket[] = [];

  readonly sent: string[] = [];
  readyState = MockWebSocket.CONNECTING;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent<string>) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;

  constructor(readonly url: string) {
    MockWebSocket.instances.push(this);
    queueMicrotask(() => {
      this.readyState = MockWebSocket.OPEN;
      this.onopen?.(new Event("open"));
    });
  }

  send(message: string): void {
    this.sent.push(message);
  }

  close(code = 1000, reason = ""): void {
    this.readyState = 3;
    this.onclose?.({
      code,
      reason,
      wasClean: code === 1000,
    } as CloseEvent);
  }

  receive(event: unknown): void {
    this.onmessage?.({
      data: JSON.stringify(event),
    } as MessageEvent<string>);
  }
}

function response(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function roomEvent(
  snapshot: RoomSnapshot,
  eventType: RoomEvent["event_type"] = "room.snapshot",
): RoomEvent<RoomSnapshot> {
  return {
    room_id: snapshot.room_id,
    room_revision: snapshot.room_revision,
    event_id: `${snapshot.room_id}:${snapshot.room_revision}`,
    event_type: eventType,
    timestamp: snapshot.created_at,
    payload: snapshot,
  };
}

const session: RoomSession = {
  roomCode: initialSnapshot.code,
  reconnectCredential: "memory-only-reconnect-credential",
  playerId: "player-1",
};

describe("useRoomSocket", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    MockWebSocket.instances = [];
  });

  it("authenticates with a memory-only ticket and reconciles event revisions", async () => {
    const snapshotTwo = { ...initialSnapshot, room_revision: 2 };
    const snapshotFour = { ...initialSnapshot, room_revision: 4 };
    let snapshotReads = 0;
    let ticketReads = 0;
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/rooms/AB234C") {
        snapshotReads += 1;
        return Promise.resolve(response(snapshotReads === 1 ? initialSnapshot : snapshotFour));
      }
      if (url.endsWith("/ws-ticket")) {
        ticketReads += 1;
        return Promise.resolve(
          response({
            ticket: `ticket-${ticketReads}`,
            connection_session_id: "server-ignored",
            expires_at: "2026-12-23T00:00:30Z",
          }),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("WebSocket", MockWebSocket);
    const localStorageWrite = vi.fn();
    const sessionStorageWrite = vi.fn();
    vi.stubGlobal("localStorage", { setItem: localStorageWrite });
    vi.stubGlobal("sessionStorage", { setItem: sessionStorageWrite });

    const { result } = renderHook(() => {
      const [snapshot, setSnapshot] = useState(initialSnapshot);
      const socket = useRoomSocket({
        session,
        snapshot,
        onSnapshot: setSnapshot,
        onPlayerId: vi.fn(),
      });
      return { ...socket, snapshot };
    });

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    const websocket = MockWebSocket.instances[0];
    await waitFor(() => expect(websocket.sent).toHaveLength(1));
    const authentication = JSON.parse(websocket.sent[0]) as {
      type: string;
      ticket: string;
      connection_session_id: string;
    };
    expect(authentication.type).toBe("authenticate");
    expect(authentication.ticket).toBe("ticket-1");
    expect(authentication.connection_session_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
    );
    expect(new URL(websocket.url).pathname).toBe("/api/ws/rooms/AB234C");
    expect(new URL(websocket.url).search).toBe("");
    expect(websocket.url).not.toContain(authentication.ticket);
    expect(localStorageWrite).not.toHaveBeenCalled();
    expect(sessionStorageWrite).not.toHaveBeenCalled();

    act(() => websocket.receive(roomEvent(initialSnapshot)));
    await waitFor(() => expect(result.current.status).toBe("connected"));

    act(() => websocket.receive(roomEvent(snapshotTwo, "room.player_joined")));
    await waitFor(() => expect(result.current.snapshot.room_revision).toBe(2));

    act(() => {
      websocket.receive(roomEvent(snapshotTwo, "room.player_joined"));
      websocket.receive(roomEvent(initialSnapshot, "room.presence_changed"));
    });
    expect(result.current.snapshot.room_revision).toBe(2);
    expect(snapshotReads).toBe(1);

    act(() => websocket.receive(roomEvent(snapshotFour, "room.host_changed")));
    await waitFor(() => expect(result.current.snapshot.room_revision).toBe(4));
    expect(snapshotReads).toBe(1);
    expect(result.current.error).toBeNull();
  });

  it("reclaims membership and obtains a fresh ticket after a dropped socket", async () => {
    let ticketReads = 0;
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/rooms/AB234C") {
        return Promise.resolve(response(initialSnapshot));
      }
      if (url.endsWith("/reconnect")) {
        return Promise.resolve(
          response({
            room: initialSnapshot,
            player: initialSnapshot.players[0],
          }),
        );
      }
      if (url.endsWith("/ws-ticket")) {
        ticketReads += 1;
        return Promise.resolve(
          response({
            ticket: `ticket-${ticketReads}`,
            connection_session_id: "ignored-response-id",
            expires_at: "2026-12-23T00:00:30Z",
          }),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("WebSocket", MockWebSocket);

    const { result } = renderHook(() => {
      const [snapshot, setSnapshot] = useState(initialSnapshot);
      const socket = useRoomSocket({
        session,
        snapshot,
        onSnapshot: setSnapshot,
        onPlayerId: vi.fn(),
      });
      return { ...socket, snapshot };
    });

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    act(() => MockWebSocket.instances[0].receive(roomEvent(initialSnapshot)));
    await waitFor(() => expect(result.current.status).toBe("connected"));

    act(() => MockWebSocket.instances[0].close(1006, "network_lost"));
    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(2), {
      timeout: 4_000,
    });

    const reconnectCall = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/reconnect"),
    );
    expect(reconnectCall).toBeDefined();
    const reconnectOptions = reconnectCall?.[1] as RequestInit;
    expect(reconnectOptions.method).toBe("POST");
    expect(new Headers(reconnectOptions.headers).get("Authorization")).toBe(
      `Bearer ${session.reconnectCredential}`,
    );
    expect(ticketReads).toBe(2);
    await waitFor(() =>
      expect(MockWebSocket.instances[1].sent).toHaveLength(1),
    );
    const reconnectAuth = JSON.parse(MockWebSocket.instances[1].sent[0]) as {
      type: string;
      ticket: string;
    };
    expect(reconnectAuth.type).toBe("authenticate");
    expect(reconnectAuth.ticket).toBe("ticket-2");
  }, 10_000);

  it("applies room closure events and stops reconnecting", async () => {
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/rooms/AB234C") {
        return Promise.resolve(response(initialSnapshot));
      }
      if (url.endsWith("/ws-ticket")) {
        return Promise.resolve(
          response({
            ticket: "ticket-closed",
            connection_session_id: "ignored-response-id",
            expires_at: "2026-12-23T00:00:30Z",
          }),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("WebSocket", MockWebSocket);

    const { result } = renderHook(() => {
      const [snapshot, setSnapshot] = useState(initialSnapshot);
      const socket = useRoomSocket({
        session,
        snapshot,
        onSnapshot: setSnapshot,
        onPlayerId: vi.fn(),
      });
      return { ...socket, snapshot };
    });

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    const websocket = MockWebSocket.instances[0];
    act(() => websocket.receive(roomEvent(initialSnapshot)));
    await waitFor(() => expect(result.current.status).toBe("connected"));

    const closedSnapshot: RoomSnapshot = {
      ...initialSnapshot,
      room_revision: 2,
      status: "closed",
      host_player_id: null,
      closed_at: "2026-12-23T00:01:00Z",
    };
    act(() => websocket.receive(roomEvent(closedSnapshot, "room.closed")));

    await waitFor(() => expect(result.current.status).toBe("closed"));
    expect(result.current.snapshot.status).toBe("closed");
    expect(MockWebSocket.instances).toHaveLength(1);
  });

  it("surfaces authenticated server errors without exposing transport details", async () => {
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/rooms/AB234C") {
        return Promise.resolve(response(initialSnapshot));
      }
      if (url.endsWith("/ws-ticket")) {
        return Promise.resolve(
          response({
            ticket: "ticket-error",
            connection_session_id: "ignored-response-id",
            expires_at: "2026-12-23T00:00:30Z",
          }),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("WebSocket", MockWebSocket);

    const { result } = renderHook(() =>
      useRoomSocket({
        session,
        snapshot: initialSnapshot,
        onSnapshot: vi.fn(),
        onPlayerId: vi.fn(),
      }),
    );

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    const websocket = MockWebSocket.instances[0];
    act(() => websocket.receive(roomEvent(initialSnapshot)));
    await waitFor(() => expect(result.current.status).toBe("connected"));

    act(() => {
      websocket.receive({
        ...roomEvent(initialSnapshot, "room.error"),
        payload: {
          code: "INVALID_MESSAGE",
          message: "The room message is not supported.",
        },
      });
      websocket.close(1008, "invalid_message");
    });

    await waitFor(() => expect(result.current.status).toBe("error"));
    expect(result.current.error).toBe("The room message is not supported.");
  });

  it("routes auction events before applying room revision filtering", async () => {
    let snapshotReads = 0;
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url === "/api/rooms/AB234C") {
        snapshotReads += 1;
        return Promise.resolve(response(initialSnapshot));
      }
      if (url.endsWith("/ws-ticket")) {
        return Promise.resolve(
          response({
            ticket: "ticket-auction",
            connection_session_id: "session-auction",
            expires_at: "2026-12-23T00:00:30Z",
          }),
        );
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    const onAuctionEvent = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    vi.stubGlobal("WebSocket", MockWebSocket);

    renderHook(() =>
      useRoomSocket({
        session,
        snapshot: initialSnapshot,
        onSnapshot: vi.fn(),
        onPlayerId: vi.fn(),
        onAuctionEvent,
      }),
    );

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    const websocket = MockWebSocket.instances[0];
    act(() => websocket.receive(roomEvent(initialSnapshot)));
    await waitFor(() => expect(snapshotReads).toBe(1));

    act(() => {
      websocket.receive({
        room_id: "room-1",
        room_revision: 1,
        auction_id: "auction-1",
        auction_revision: 2,
        event_id: "auction-1:update:2",
        event_type: "auction.update",
        timestamp: "2026-12-23T00:01:00Z",
        payload: { snapshot: {} },
      });
    });
    await waitFor(() => expect(onAuctionEvent).toHaveBeenCalledTimes(1));
    expect(snapshotReads).toBe(1);
  });
});
