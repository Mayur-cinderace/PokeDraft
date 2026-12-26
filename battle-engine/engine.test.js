const test = require("node:test");
const assert = require("node:assert");
const { simulate, autofill, validate } = require("./engine");

test("two drafted teams finish a doubles battle, including a Mega", async () => {
  const sides = [
    { name: "Ash", pokemon_ids: ["venusaur-mega", "incineroar", "garchomp", "sylveon", "kingambit", "sinistcha"] },
    { name: "Misty", pokemon_ids: ["charizard-mega-y", "torkoal", "dragapult", "gengar", "scizor", "blastoise"] },
  ];
  for (const seed of [1, 2, 3]) {
    const result = await simulate(sides, seed);
    assert.ok(["Ash", "Misty"].includes(result.winner), `seed ${seed} had no winner`);
    assert.ok(result.turns > 0);
  }
});

test("auto-fill is legal and illegal sets are explained", () => {
  const ids = ["venusaur-mega", "incineroar", "garchomp", "sylveon", "kingambit", "sinistcha"];
  const sets = autofill(ids);
  assert.deepStrictEqual(validate(sets), []);
  assert.strictEqual(sets[0].item, "Venusaurite");
  const bad = structuredClone(sets);
  bad[0].item = "Leftovers";
  bad[1].moves = ["Surf"];
  bad[2].item = "Venusaurite";
  bad[3].evs = { hp: 32, atk: 32, def: 32, spa: 0, spd: 0, spe: 0 };
  const errors = validate(bad).join(" ");
  for (const text of [/must hold Venusaurite/, /can't learn Surf/, /can't hold Venusaurite/, /66 stat points/]) {
    assert.match(errors, text);
  }
});
