import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ValuationExplorer } from "../components/valuation/ValuationExplorer";

describe("ValuationExplorer", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders valued and insufficient_data entries with base bids and coverage", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        if (url.includes("/api/valuations/current")) {
          return Promise.resolve({
            ok: true,
            json: async () => ({
              id: 1,
              dataset_version_id: 1,
              ruleset: "champions-md",
              formula_version: "v1",
              config: {},
              is_active: true,
              created_at: "2026-12-23T00:00:00Z",
              valued_count: 1,
              insufficient_data_count: 1,
            }),
          });
        }
        return Promise.resolve({
          ok: true,
          json: async () => ({
            items: [
              {
                pokemon_id: "charizard-mega-y",
                display_name: "Mega Charizard Y",
                national_dex_number: 6,
                category: "mega",
                types: ["fire", "flying"],
                official_artwork_url: null,
                eligibility_confidence: "confirmed",
                status: "valued",
                score: "0.912000",
                percentile: "1.000000",
                base_bid: 150,
                data_coverage: { available_count: 3, total_count: 4, available_metrics: [] },
              },
              {
                pokemon_id: "bulbasaur",
                display_name: "Bulbasaur",
                national_dex_number: 1,
                category: "species_default",
                types: ["grass", "poison"],
                official_artwork_url: null,
                eligibility_confidence: "confirmed",
                status: "insufficient_data",
                score: null,
                percentile: null,
                base_bid: null,
                data_coverage: { available_count: 0, total_count: 4, available_metrics: [] },
              },
            ],
            total: 2,
            page: 1,
            page_size: 24,
          }),
        });
      }),
    );

    render(<ValuationExplorer />);

    await waitFor(() => {
      expect(screen.getByText("Mega Charizard Y")).toBeInTheDocument();
    });
    expect(screen.getByText("150 cr")).toBeInTheDocument();
    expect(screen.getByText("3/4")).toBeInTheDocument();
    expect(screen.getByText("Bulbasaur")).toBeInTheDocument();
    expect(screen.getByText("insufficient_data")).toBeInTheDocument();
  });
});
