import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fetchRoomSnapshot,
  issueWebSocketTicketRequest,
  joinRoomRequest,
} from "../api/roomClient";

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("roomClient", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("normalizes room codes and keeps reconnect credentials in the HTTPS authorization header", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        room: { code: "AB234C" },
        player: { player_id: "player-1" },
        reconnect_token: "memory-only-secret",
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await joinRoomRequest(" ab234c ", "Ash");

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/rooms/AB234C/join");
    expect(url).not.toContain("memory-only-secret");
    expect(new Headers(options.headers).get("Authorization")).toBeNull();
    expect(JSON.parse(String(options.body))).toEqual({ display_name: "Ash" });
  });

  it("uses an authorized snapshot request without putting credentials in its URL", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ room_revision: 2 }));
    vi.stubGlobal("fetch", fetchMock);

    await fetchRoomSnapshot("AB234C", "memory-only-secret");

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/rooms/AB234C");
    expect(url).not.toContain("memory-only-secret");
    expect(new Headers(options.headers).get("Authorization")).toBe(
      "Bearer memory-only-secret",
    );
  });

  it("sends the logical session ID in the ticket request body", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        ticket: "short-lived-ticket",
        connection_session_id: "session-1",
        expires_at: "2026-12-23T00:00:30Z",
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await issueWebSocketTicketRequest("AB234C", "reconnect-secret", "session-1");

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/rooms/AB234C/ws-ticket");
    expect(url).not.toContain("reconnect-secret");
    expect(url).not.toContain("short-lived-ticket");
    expect(JSON.parse(String(options.body))).toEqual({
      connection_session_id: "session-1",
    });
    expect(new Headers(options.headers).get("Authorization")).toBe(
      "Bearer reconnect-secret",
    );
  });

  it("surfaces stable API errors without exposing request credentials", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { code: "ROOM_NOT_FOUND", message: "Room not found." },
          404,
        ),
      ),
    );

    await expect(fetchRoomSnapshot("AB234C", "private-token")).rejects.toMatchObject({
      code: "ROOM_NOT_FOUND",
      message: "Room not found.",
    });
  });
});
