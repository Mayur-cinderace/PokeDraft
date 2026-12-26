import { expect, test } from "vitest";
import { buildReplay } from "../lib/replay";

test("one sentence and Speed per action", () => {
  const { steps, order } = buildReplay(
    ["|switch|p1a: Garchomp|Garchomp|100/100", "|switch|p2a: Torkoal|Torkoal|100/100", "|turn|1",
      "|-speed|p1a: Garchomp|169|0", "|move|p1a: Garchomp|Earthquake|p2a: Torkoal", "|-damage|p2a: Torkoal|38/100"],
    ["Ash", "Misty"],
  );
  expect(steps.at(-1)!.text).toBe("Ash’s Garchomp used Earthquake on Misty’s Torkoal: 62% damage");
  expect(order[1][0].speed).toBe(169);
});
