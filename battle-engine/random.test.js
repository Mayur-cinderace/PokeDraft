const test = require("node:test");
const assert = require("node:assert/strict");
const { Dex } = require("pokemon-showdown");
const { validate, formFor, FORMAT } = require("./engine");
const { randomTeams, pool } = require("./random");
const { play } = require("./live");

const dex = Dex.forFormat(FORMAT);
const rating = (team) => team.reduce((sum, s) => sum + Object.values(formFor(s.pokemon_id).drafted.baseStats).reduce((a, b) => a + b, 0), 0);
const COUNT = Number(process.env.RANDOM_TEAM_SEEDS || 300);

test("generated teams are legal, usable and balanced", () => {
  const byId = new Map(pool().map((m) => [m.id, m]));
  for (let seed = 1; seed <= COUNT; seed++) {
    const teams = randomTeams(seed * 7919);
    for (const team of teams) {
      assert.deepEqual(validate(team), [], `seed ${seed}`);
      assert.equal(team.length, 6);
      assert.equal(new Set(team.map((s) => formFor(s.pokemon_id).drafted.num)).size, 6);
      assert.equal(new Set(team.map((s) => s.item)).size, 6);
      for (const set of team) {
        const mon = byId.get(set.pokemon_id);
        assert.ok(set.moves.filter((n) => mon.attacks.some((a) => a.name === n)).length >= 2, `${seed} ${set.pokemon_id}`);
        const item = dex.items.get(set.item);
        assert.equal(Boolean(item.megaStone), mon.mega);
        if (mon.mega) assert.equal(set.item, mon.stone);
        assert.equal(Object.values(set.evs).reduce((a, b) => a + b, 0), 66);
      }
    }
    assert.ok(Math.abs(rating(teams[0]) - rating(teams[1])) <= 6 * 45, `seed ${seed} unbalanced`);
  }
});

test("random battles play to the end without leaking the other side", () => {
  for (let seed = 1; seed <= 25; seed++) {
    const teams = randomTeams(seed);
    const sides = [{ name: "You (1)", sets: teams[0] }, { name: "AI (2)", sets: teams[1] }];
    let state = play({ sides, seed });
    assert.deepEqual(state.inputs, []);
    for (let step = 0; step < 150 && !state.view.winner; step++) {
      const { decision } = state.view;
      let choice = "default";
      if (decision.phase === "preview") choice = "team 1, 2, 3, 4";
      state = play({ sides, seed, inputs: state.inputs, choice });
    }
    assert.ok(state.view.winner, `seed ${seed} did not finish`);
    assert.ok(!state.view.log.some((l) => l.startsWith("|showteam|")));
  }
});
