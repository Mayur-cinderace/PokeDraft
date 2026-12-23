import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";

describe("App Shell", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("displays Checking Backend initially and transitions to Backend Connected", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ status: "ok", database: "connected" }),
      }),
    );

    render(<App />);
    expect(screen.getByText("Checking Backend...")).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText("Backend Connected")).toBeInTheDocument();
    });
  });

  it("displays Backend Unavailable banner when health check fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
      }),
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Backend Unavailable")).toBeInTheDocument();
    });
    expect(screen.getByText("Backend API is currently unavailable")).toBeInTheDocument();
  });
});
