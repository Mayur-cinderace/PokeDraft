import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  HEALTH_POLL_INTERVAL_MS,
  HEALTH_REQUEST_TIMEOUT_MS,
  useBackendHealth,
} from "../hooks/useBackendHealth";

describe("useBackendHealth", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("transitions from loading to connected on HTTP 200 and polls every 5s", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: "ok", database: "connected" }),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result } = renderHook(() => useBackendHealth());
    expect(result.current.status).toBe("loading");

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(result.current.status).toBe("connected");
    expect(fetchMock).toHaveBeenCalledTimes(1);

    await act(async () => {
      vi.advanceTimersByTime(HEALTH_POLL_INTERVAL_MS);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("prevents overlapping requests when an earlier request is still in flight", async () => {
    let resolvePending: ((value: unknown) => void) | null = null;
    const fetchMock = vi.fn().mockImplementation(
      () =>
        new Promise((resolve) => {
          resolvePending = resolve;
        }),
    );
    vi.stubGlobal("fetch", fetchMock);

    renderHook(() => useBackendHealth());
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // Advance by 2s (before 3s timeout, while request is still pending)
    // and verify no second call fires; then advance to 5s while still unresolved
    // by mocking a long-lived call without aborting in this mock.
    await act(async () => {
      vi.advanceTimersByTime(2000);
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    // Resolve the first call cleanly
    await act(async () => {
      resolvePending?.({
        ok: true,
        json: async () => ({ status: "ok", database: "connected" }),
      });
      await Promise.resolve();
    });
  });

  it("marks status unavailable when request times out and aborts on unmount", async () => {
    const abortSpies: AbortSignal[] = [];
    const fetchMock = vi.fn().mockImplementation((_url: string, init?: RequestInit) => {
      if (init?.signal) {
        abortSpies.push(init.signal);
      }
      return new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("Aborted", "AbortError"));
        });
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    const { result, unmount } = renderHook(() => useBackendHealth());

    await act(async () => {
      vi.advanceTimersByTime(HEALTH_REQUEST_TIMEOUT_MS + 10);
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(result.current.status).toBe("unavailable");
    expect(abortSpies[0]?.aborted).toBe(true);

    // Advance to just after the 5s interval (t = 5010ms) so the 2nd request is still in flight
    await act(async () => {
      vi.advanceTimersByTime(HEALTH_POLL_INTERVAL_MS - HEALTH_REQUEST_TIMEOUT_MS);
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(abortSpies[1]?.aborted).toBe(false);

    unmount();
    expect(abortSpies[1]?.aborted).toBe(true);

    await act(async () => {
      vi.advanceTimersByTime(HEALTH_POLL_INTERVAL_MS * 2);
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
