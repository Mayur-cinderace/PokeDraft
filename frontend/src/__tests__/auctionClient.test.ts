import { afterEach, describe, expect, it, vi } from "vitest";
import {
  createAuctionRequest,
  fetchAuctionSnapshot,
  passAuctionLotRequest,
  startAuctionRequest,
  submitAuctionBidRequest,
} from "../api/auctionClient";

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("auctionClient", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("uses the authenticated auction endpoints and idempotency keys", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ snapshot: {} }));
    vi.stubGlobal("fetch", fetchMock);

    await createAuctionRequest(" ab234c ", "private-reconnect-token", "create-key");
    await startAuctionRequest("AB234C", "private-reconnect-token", 3, "start-key");
    await submitAuctionBidRequest(
      "AB234C",
      "private-reconnect-token",
      { lot_id: "lot-1", amount: 25, expected_auction_revision: 4 },
      "bid-key",
    );
    await passAuctionLotRequest(
      "AB234C",
      "private-reconnect-token",
      { lot_id: "lot-1", expected_auction_revision: 4 },
      "pass-key",
    );

    const [createUrl, createOptions] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(createUrl).toBe("/api/rooms/AB234C/auction");
    expect(new Headers(createOptions.headers).get("Authorization")).toBe(
      "Bearer private-reconnect-token",
    );
    expect(new Headers(createOptions.headers).get("Idempotency-Key")).toBe("create-key");
    expect(createUrl).not.toContain("private-reconnect-token");

    const [startUrl, startOptions] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(startUrl).toBe("/api/rooms/AB234C/auction/start");
    expect(new Headers(startOptions.headers).get("Idempotency-Key")).toBe("start-key");
    expect(JSON.parse(String(startOptions.body))).toEqual({
      expected_auction_revision: 3,
    });

    const [bidUrl, bidOptions] = fetchMock.mock.calls[2] as [string, RequestInit];
    expect(bidUrl).toBe("/api/rooms/AB234C/auction/bids");
    expect(new Headers(bidOptions.headers).get("Idempotency-Key")).toBe("bid-key");
    expect(JSON.parse(String(bidOptions.body))).toEqual({
      lot_id: "lot-1",
      amount: 25,
      expected_auction_revision: 4,
    });

    const [passUrl, passOptions] = fetchMock.mock.calls[3] as [string, RequestInit];
    expect(passUrl).toBe("/api/rooms/AB234C/auction/pass");
    expect(new Headers(passOptions.headers).get("Idempotency-Key")).toBe("pass-key");
  });

  it("surfaces stable auction errors with current snapshot details", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            code: "BID_TOO_LOW",
            message: "The bid is below the minimum accepted amount.",
            minimum_next_bid: 30,
            snapshot: { auction_revision: 7 },
          },
          409,
        ),
      ),
    );

    await expect(fetchAuctionSnapshot("AB234C", "secret")).rejects.toMatchObject({
      name: "AuctionApiError",
      code: "BID_TOO_LOW",
      minimumNextBid: 30,
      message: "The bid is below the minimum accepted amount.",
    });
  });
});
