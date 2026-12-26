const test = require("node:test");
const assert = require("node:assert");
const { autofill } = require("./engine");
const { play } = require("./live");

const side = (name, ids) => ({ name, sets: autofill(ids) });
const SIDES = [
  side("You", ["venusaur-mega", "incineroar", "garchomp", "sylveon", "kingambit", "sinistcha"]),
  side("Bot", ["charizard-mega-y", "torkoal", "dragapult", "gengar", "scizor", "blastoise"]),
];

// Plays the first legal-looking option each time, using only what the screen is given.
function pick({ decision }) {
  if (decision.phase === "preview") return "team 1, 2, 3, 4";
  const used = new Set();
  const take = (list) => {
    const found = list.find((r) => !used.has(r.index));
    if (found) used.add(found.index);
    return found;
  };
  if (decision.phase === "switch") {
    return decision.slots
      .map((s) => {
        const next = s.forced && take(s.switches);
        return next ? `switch ${next.index}` : "pass";
      })
      .join(", ");
  }
  let mega = false;
  return decision.slots
    .map((s) => {
      if (s.pass) return "pass";
      const move = s.moves.find((m) => !m.disabled && m.category !== "Status") ?? s.moves.find((m) => !m.disabled);
      let text = `move ${move.index}${move.targets.length ? ` ${move.targets[0].loc}` : ""}`;
      if (s.canMega && !mega) {
        mega = true;
        text += " mega";
      }
      return text;
    })
    .join(", ");
}

function finish(seed) {
  let state = play({ sides: SIDES, seed });
  let inputs = state.inputs;
  for (let step = 0; !state.view.winner; step++) {
    assert.ok(step < 150, "battle did not end");
    state = play({ sides: SIDES, seed, inputs, choice: pick(state.view) });
    inputs = state.inputs;
  }
  return state;
}

test("a full battle against the AI replays identically", () => {
  for (const seed of [1, 2, 3, 4, 5]) {
    const end = finish(seed);
    assert.ok(["You", "Bot"].includes(end.view.winner));
    assert.ok(!end.inputs.some(([, c]) => c === "default"), "AI made a rejected choice");
    assert.deepStrictEqual(play({ sides: SIDES, seed, inputs: end.inputs }).view, end.view);
  }
});

test("the AI choice does not depend on the player's pending choice", () => {
  let state = play({ sides: SIDES, seed: 9, choice: "team 1, 2, 3, 4" });
  const reply = (choice) => play({ sides: SIDES, seed: 9, inputs: state.inputs, choice }).inputs.at(-1);
  assert.deepStrictEqual(reply(pick(state.view)), reply("switch 3, switch 4"));
});

test("an illegal choice is refused", () => {
  assert.throws(() => play({ sides: SIDES, seed: 1, choice: "team 1, 1, 1, 1" }));
});
