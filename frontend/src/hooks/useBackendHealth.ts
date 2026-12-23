import { useEffect, useRef, useState } from "react";

export type BackendHealthStatus = "loading" | "connected" | "unavailable";

export interface BackendHealthState {
  status: BackendHealthStatus;
  lastCheckedAt: Date | null;
}

export const HEALTH_POLL_INTERVAL_MS = 5000;
export const HEALTH_REQUEST_TIMEOUT_MS = 3000;

export function useBackendHealth(): BackendHealthState {
  const [state, setState] = useState<BackendHealthState>({
    status: "loading",
    lastCheckedAt: null,
  });

  const inFlightRef = useRef(false);
  const activeControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let isMounted = true;

    async function checkHealth() {
      if (inFlightRef.current) {
        return;
      }

      inFlightRef.current = true;
      const controller = new AbortController();
      activeControllerRef.current = controller;
      const timeoutId = setTimeout(() => controller.abort(), HEALTH_REQUEST_TIMEOUT_MS);

      try {
        const response = await fetch("/api/health", {
          method: "GET",
          signal: controller.signal,
          headers: { Accept: "application/json" },
        });

        if (!response.ok) {
          throw new Error(`Health check HTTP ${response.status}`);
        }

        const payload = (await response.json()) as { status?: string; database?: string };
        const healthy = payload.status === "ok" && payload.database === "connected";

        if (isMounted) {
          setState({
            status: healthy ? "connected" : "unavailable",
            lastCheckedAt: new Date(),
          });
        }
      } catch {
        if (isMounted) {
          setState({
            status: "unavailable",
            lastCheckedAt: new Date(),
          });
        }
      } finally {
        clearTimeout(timeoutId);
        if (activeControllerRef.current === controller) {
          activeControllerRef.current = null;
        }
        inFlightRef.current = false;
      }
    }

    void checkHealth();
    const intervalId = setInterval(() => {
      void checkHealth();
    }, HEALTH_POLL_INTERVAL_MS);

    return () => {
      isMounted = false;
      clearInterval(intervalId);
      activeControllerRef.current?.abort();
      activeControllerRef.current = null;
      inFlightRef.current = false;
    };
  }, []);

  return state;
}
