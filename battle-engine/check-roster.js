// Checks that every drafted-eligible form can be built into a legal Reg M-D team.
const { showdownIds, buildTeam } = require("./engine");
const fillers = ["incineroar", "sinistcha", "kingambit", "garchomp", "sylveon", "dragapult", "torkoal"];
const dex = require("pokemon-showdown").Dex.forFormat("gen9championsvgc2026regmd");
const num = (id) => dex.species.get(showdownIds.get(id) ?? id).num;
const failed = [];
for (const id of showdownIds.keys()) {
  try {
    buildTeam([id, ...fillers.filter((f) => num(f) !== num(id)).slice(0, 5)]);
  } catch (error) {
    failed.push(`${id}: ${error.message}`);
  }
}
console.log(`${showdownIds.size - failed.length}/${showdownIds.size} accepted`);
failed.forEach((line) => console.log(line));
process.exitCode = failed.length ? 1 : 0;
