import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PokemonCatalog } from "../components/pokemon/PokemonCatalog";

describe("PokemonCatalog", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders Pokémon cards, Mega badge, null artwork fallback, and opens detail modal", async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url.includes("/api/datasets/current")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            id: 1,
            version: "1.3.2",
            retrieved_at: "2026-12-23",
            source_checksum: "abc",
            pokemon_forms_count: 1579,
            eligible_forms_count: 382,
            mega_evolutions_count: 97,
          }),
        });
      }
      if (url.includes("/api/pokemon/charizard-mega-x")) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            id: "charizard-mega-x",
            national_dex_number: 6,
            species_id: "charizard",
            species_name: "Charizard",
            display_name: "Mega Charizard X",
            form_name: "Mega X",
            category: "mega",
            types: ["fire", "dragon"],
            official_artwork_url: null,
            eligibility: {
              ruleset: "champions-md",
              status: "eligible",
              confidence: "confirmed",
              verification: "officially_announced",
              source_id: "officially_announced",
              source_url: null,
              showdown_id: "charizardmegax",
              showdown_tier: "OU",
              restrictions: null,
            },
            generation: 6,
            is_battle_only: true,
            is_legendary: false,
            is_mythical: false,
            abilities_status: "available",
            base_stats: {
              hp: 78,
              attack: 130,
              defense: 111,
              sp_attack: 130,
              sp_defense: 85,
              speed: 100,
            },
            abilities: [
              { id: "tough-claws", name: "Tough Claws", slot: 1, is_hidden: false, short_effect: null },
            ],
            champions_moves: [
              {
                id: "flare-blitz",
                name: "Flare Blitz",
                type_id: "fire",
                damage_class: "physical",
                power: 120,
                pp: 15,
                accuracy: 100,
                priority: 0,
              },
            ],
            base_pokemon: {
              pokemon_id: "charizard",
              display_name: "Charizard",
              required_item: "Charizardite X",
              required_move: null,
            },
            mega_forms: [],
            competitive_stats: [
              {
                ruleset: "champions-md",
                source_id: "munchstats",
                source_url: null,
                grouping: "online_mega_separate",
                period_label: "2026-12",
                usage_pct: "10.500",
                win_rate_pct: null,
                top_cut_pct: null,
                championship_pct: null,
                sample_size: null,
              },
            ],
          }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: async () => ({
          items: [
            {
              id: "charizard-mega-x",
              national_dex_number: 6,
              species_id: "charizard",
              species_name: "Charizard",
              display_name: "Mega Charizard X",
              form_name: "Mega X",
              category: "mega",
              types: ["fire", "dragon"],
              official_artwork_url: null,
              eligibility: {
                ruleset: "champions-md",
                status: "eligible",
                confidence: "confirmed",
                verification: "officially_announced",
                source_id: "officially_announced",
                source_url: null,
                showdown_id: "charizardmegax",
                showdown_tier: "OU",
                restrictions: null,
              },
            },
          ],
          total: 1,
          page: 1,
          page_size: 24,
        }),
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<PokemonCatalog />);

    await waitFor(() => {
      expect(screen.getByText("Mega Charizard X")).toBeInTheDocument();
    });
    expect(screen.getByText("Mega")).toBeInTheDocument();
    expect(screen.getByLabelText("No artwork")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Mega Charizard X"));

    await waitFor(() => {
      expect(screen.getByText("Tough Claws")).toBeInTheDocument();
    });
    expect(screen.getByText("Flare Blitz")).toBeInTheDocument();
    expect(screen.getAllByText("N/A").length).toBeGreaterThanOrEqual(2);
  });
});
