import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { DecisionForm } from "../components/room/BattleScreen";
import { describe as readable } from "../lib/battleLog";

const move = {
  index: 1,
  name: "Crunch",
  type: "Dark",
  category: "Physical",
  power: 80,
  disabled: false,
  area: null,
  targets: [
    { loc: "+1", label: "Gengar" },
    { loc: "+2", label: "Scizor" },
  ],
};

test("sends both slots with a target and Mega Evolution", () => {
  const onSubmit = vi.fn();
  const reserve = { index: 3, name: "Sylveon", types: ["Fairy"], hp: 10, maxhp: 10, status: "", active: false };
  render(
    <DecisionForm
      busy={false}
      onSubmit={onSubmit}
      decision={{
        phase: "move",
        slots: [
          { name: "Venusaur", canMega: true, moves: [move], switches: [] },
          { name: "Garchomp", moves: [], switches: [reserve] },
        ],
      }}
    />,
  );
  const confirm = screen.getByRole("button", { name: "Confirm turn" });
  fireEvent.click(screen.getByRole("button", { name: /Crunch/ }));
  fireEvent.click(screen.getByRole("button", { name: /Sylveon/ }));
  expect(confirm).toHaveProperty("disabled", true);
  fireEvent.click(screen.getByRole("button", { name: "Scizor" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Mega Evolve" }));
  fireEvent.click(confirm);
  expect(onSubmit).toHaveBeenCalledWith("move 1 +2 mega, switch 3");
});

test("reads the log in plain sentences", () => {
  expect(readable("|-damage|p2a: Gengar|50/100")).toBe("The opposing Gengar dropped to 50%.");
  expect(readable("|uhtml|x|y")).toBeNull();
  expect(readable("|-damage|p2a: Gengar|56/100y")).toBe("The opposing Gengar dropped to 56%.");
});
