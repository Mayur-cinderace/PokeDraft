import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TeamExport } from "../components/room/TeamExport";
import { exportTeams, showdownName } from "../lib/teamExport";
import { normalizeAuctionSnapshot, type AuctionSnapshot } from "../types/auction";

const snapshot = {
  room_code: "ABC234",
  status: "running",
  current_lot: { lot_id: "lot-1", opening_bid: 10, minimum_next_bid: 10 },
  participants: [
    {
      player_id: "p1",
      kind: "human",
      display_name: "=Ash",
      spent_credits: 20,
      available_credits: 980,
      roster_count: 1,
      roster: [
        { lot_id: "l0", pokemon_id: "charizard-mega-x", display_name: "Mega Charizard X", amount: 20 },
      ],
    },
  ],
} as unknown as AuctionSnapshot;

describe("auction hardening", () => {
  it("restores null fields that an error payload omitted", () => {
    const next = normalizeAuctionSnapshot(snapshot);
    expect(next.current_lot?.current_high_bid).toBeNull();
    expect(next.current_lot?.leader_player_id).toBeNull();
    expect(next.current_lot?.paused_remaining_ms).toBeNull();
    expect(normalizeAuctionSnapshot({ ...snapshot, current_lot: undefined as never }).current_lot).toBeNull();
  });

  it("exports teams and neutralises spreadsheet formulas", () => {
    expect(showdownName("charizard-mega-x")).toBe("Charizard-Mega-X");
    expect(showdownName("indeedee-female")).toBe("Indeedee-F");
    expect(exportTeams(snapshot, "showdown")).toContain("Charizard-Mega-X");
    expect(exportTeams(snapshot, "csv")).toContain("\"'=Ash\"");
    render(<TeamExport snapshot={snapshot} />);
    expect(screen.getByLabelText("Export preview")).toHaveValue(exportTeams(snapshot, "showdown"));
  });
});
