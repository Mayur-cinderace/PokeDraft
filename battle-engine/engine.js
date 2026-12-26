// Builds legal Reg M-D teams from drafted Pokémon and plays them on Pokémon Showdown.
const path = require("node:path");
const { BattleStream, getPlayerStreams, Teams, TeamValidator, Dex, toID } =
  require("pokemon-showdown");
const { RandomPlayerAI } = require("pokemon-showdown/dist/sim/tools/random-player-ai");

const FORMAT = "gen9championsvgc2026regmd";
const DATA = path.join(__dirname, "../data/source/pokemon-data");
const records = (file) => require(path.join(DATA, file)).records;
const showdownIds = new Map(records("competitive/eligibility.json").map((r) => [r.pokemon_id, r.showdown_id]));
const dex = Dex.forFormat(FORMAT);
const validator = new TeamValidator(FORMAT);
function speciesFor(pokemonId) {
  const species = dex.species.get(showdownIds.get(pokemonId) ?? toID(pokemonId));
  if (!species.exists) throw new Error(`Unknown Pokémon: ${pokemonId}`);
  return species;
}

function learnable(species) {
  const ids = new Set();
  for (const entry of dex.species.getFullLearnset(species.id)) {
    for (const id of Object.keys(entry.learnset)) ids.add(id);
  }
  return [...ids].map((id) => dex.moves.get(id)).filter((m) => m.exists);
}

const NATURES = dex.natures.all().map((n) => ({ name: n.name, plus: n.plus ?? null, minus: n.minus ?? null }));
const LEGAL_ITEMS = dex.items.all().filter((i) => i.exists && !i.isNonstandard);
const FREE_ITEMS = LEGAL_ITEMS.filter((i) => !i.megaStone).map((i) => i.name).sort();
const STATS = ["hp", "atk", "def", "spa", "spd", "spe"];

// Auto-fill preferences, best first.
const ITEMS = ["Sitrus Berry", "Focus Sash", "Leftovers", "Lum Berry", "Life Orb", "Choice Scarf", "White Herb", "Mental Herb", "Shell Bell"];
const ABILITIES = ["Intimidate", "Drought", "Drizzle", "Sand Stream", "Snow Warning", "Prankster", "Regenerator", "Friend Guard", "Armor Tail", "Defiant", "Competitive", "Hospitality", "Inner Focus"];
const SUPPORT = ["fakeout", "tailwind", "ragepowder", "followme", "spore", "trickroom", "partingshot", "icywind", "willowisp", "helpinghand", "wideguard", "thunderwave"];
const AVOID = ["focuspunch", "lastresort", "dreameater", "steelbeam", "belch", "explosion", "selfdestruct", "mistyexplosion", "synchronoise", "snore", "fling"];

// A drafted Mega enters as its base form holding the Mega Stone.
function formFor(pokemonId) {
  const drafted = speciesFor(pokemonId);
  const baseName = [drafted.battleOnly, drafted.baseSpecies].flat().find(Boolean);
  const species = drafted.isMega ? dex.species.get(baseName) : drafted;
  const stone = drafted.isMega ? drafted.requiredItem || drafted.requiredItems?.[0] : species.requiredItem;
  return { drafted, species, stone: stone || null };
}

const cache = new Map();
function optionsFor(pokemonId) {
  if (cache.has(pokemonId)) return cache.get(pokemonId);
  const { drafted, species, stone } = formFor(pokemonId);
  const moves = learnable(species)
    .filter((m) => !m.isNonstandard && !validator.checkCanLearn(m, species))
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((m) => ({ name: m.name, type: m.type, category: m.category, power: m.basePower, accuracy: m.accuracy === true ? null : m.accuracy }));
  const options = {
    pokemon_id: pokemonId,
    species: species.name,
    types: [...drafted.types],
    abilities: [...new Set(Object.values(species.abilities))],
    moves,
    // Only a drafted Mega may hold a Mega Stone, and only its own.
    items: stone ? [stone] : FREE_ITEMS,
    required_item: stone,
  };
  cache.set(pokemonId, options);
  return options;
}

const options = (pokemonIds) => ({ pokemon: pokemonIds.map(optionsFor), natures: NATURES });

function pickMoves(pokemonId, physical, choice) {
  const { species } = formFor(pokemonId);
  const legal = optionsFor(pokemonId).moves.map((m) => dex.moves.get(m.name));
  const score = (m) =>
    m.basePower *
    (m.accuracy === true ? 1 : m.accuracy / 100) *
    (species.types.includes(m.type) ? 1.5 : 1) *
    (m.target === "allAdjacentFoes" ? 1.3 : 1) *
    (m.self?.boosts || m.recoil ? 0.85 : 1);
  const attacks = legal
    .filter((m) => m.category === (physical ? "Physical" : "Special") && m.basePower > 0)
    .filter((m) => !m.flags.charge && !m.flags.recharge && !m.flags.futuremove && !AVOID.includes(m.id))
    .sort((a, b) => score(b) - score(a) || a.id.localeCompare(b.id));
  const chosen = [];
  if (!choice) {
    chosen.push(...legal.filter((m) => m.id === "protect"));
    const support = SUPPORT.map((id) => legal.find((m) => m.id === id)).find(Boolean);
    if (support) chosen.push(support);
  }
  const types = new Set();
  for (const m of attacks) {
    if (chosen.length === 4) break;
    if (!types.has(m.type)) {
      chosen.push(m);
      types.add(m.type);
    }
  }
  for (const m of [...attacks, ...legal]) {
    if (chosen.length === 4) break;
    if (!chosen.includes(m)) chosen.push(m);
  }
  return chosen.map((m) => m.name);
}

function autoSet(pokemonId, usedItems) {
  const { drafted } = formFor(pokemonId);
  const opts = optionsFor(pokemonId);
  const item = opts.required_item || ITEMS.find((i) => FREE_ITEMS.includes(i) && !usedItems.has(i)) || "";
  usedItems.add(item);
  const stats = drafted.baseStats;
  const physical = stats.atk >= stats.spa;
  const fast = stats.spe >= 80;
  return {
    pokemon_id: pokemonId,
    ability: ABILITIES.find((a) => opts.abilities.includes(a)) ?? opts.abilities[0],
    item,
    moves: pickMoves(pokemonId, physical, item.startsWith("Choice")),
    nature: fast ? (physical ? "Jolly" : "Timid") : physical ? "Adamant" : "Modest",
    // Champions "stat points": 66 in total, at most 32 per stat.
    evs: { hp: fast ? 2 : 32, atk: physical ? 32 : 0, def: fast ? 0 : 2, spa: physical ? 0 : 32, spd: 0, spe: fast ? 32 : 0 },
  };
}

function autofill(pokemonIds) {
  const usedItems = new Set();
  return pokemonIds.map((id) => autoSet(id, usedItems));
}

function toShowdown(set) {
  const { species } = formFor(set.pokemon_id);
  return {
    name: species.baseSpecies,
    species: species.name,
    item: set.item,
    ability: set.ability,
    moves: [...set.moves],
    nature: set.nature,
    evs: { ...set.evs },
    level: 50,
  };
}

function checkSet(set) {
  const opts = optionsFor(set.pokemon_id);
  const problems = [];
  const moves = Array.isArray(set.moves) ? set.moves : [];
  const legal = new Set(opts.moves.map((m) => m.name));
  if (!moves.length || moves.length > 4) problems.push("choose 1 to 4 moves.");
  if (new Set(moves).size !== moves.length) problems.push("each move can only be chosen once.");
  for (const move of moves) if (!legal.has(move)) problems.push(`can't learn ${move} in Reg M-D.`);
  if (!opts.abilities.includes(set.ability)) problems.push(`can't have the ability ${set.ability || "(none)"}.`);
  if (opts.required_item && set.item !== opts.required_item) problems.push(`must hold ${opts.required_item}.`);
  else if (set.item && !opts.items.includes(set.item)) problems.push(`can't hold ${set.item}.`);
  if (!NATURES.some((n) => n.name === set.nature)) problems.push("choose a nature.");
  const points = STATS.map((stat) => set.evs?.[stat]);
  if (points.some((p) => !Number.isInteger(p) || p < 0 || p > 32)) problems.push("each stat takes 0 to 32 stat points.");
  else if (points.reduce((a, b) => a + b, 0) > 66) problems.push("uses more than 66 stat points.");
  return problems.map((p) => `${opts.species}: ${p}`);
}

// Returns a list of readable problems; an empty list means the team is legal.
function validate(sets) {
  const problems = sets.flatMap(checkSet);
  if (problems.length) return problems;
  return validator.validateTeam(sets.map(toShowdown)) ?? [];
}

function buildTeam(pokemonIds) {
  const sets = autofill(pokemonIds);
  const problems = validate(sets);
  if (problems.length) throw new Error(problems.join(" "));
  return sets;
}

// The bot occasionally needs a retry when Showdown rejects a choice (for example a trapped switch).
const annotate = require("./annotate");
const { extractChannelMessages } = require("pokemon-showdown/dist/sim/battle");

async function simulate(sides, seed) {
  const teams = sides.map((s) => {
    const sets = s.sets ?? autofill(s.pokemon_ids);
    const problems = validate(sets);
    if (problems.length) throw new Error(`${s.name}: ${problems.join(" ")}`);
    return sets.map(toShowdown);
  });
  const stream = new BattleStream();
  const streams = getPlayerStreams(stream);
  const bots = [streams.p1, streams.p2].map(
    (stream, i) => new RandomPlayerAI(stream, { seed: [seed + i, 2, 3, 4], mega: 1 }),
  );
  bots.forEach((bot) => void bot.start().catch(() => {}));
  const spec = { formatid: FORMAT, seed: [seed, 5, 6, 7] };
  const player = (i) => JSON.stringify({ name: sides[i].name, team: Teams.pack(teams[i]) });
  void streams.omniscient.write(`>start ${JSON.stringify(spec)}\n>player p1 ${player(0)}\n>player p2 ${player(1)}`);
  annotate(stream.battle);

  const log = [];
  let winner = null;
  let turns = 0;
  for await (const chunk of streams.omniscient) {
    for (const line of chunk.split("\n")) {
      if (line.startsWith("|turn|")) turns = Number(line.slice(6));
      if (line.startsWith("|win|")) winner = line.slice(5);
      if (/^\|(turn|switch|move|faint|-damage|-supereffective|-mega|win|tie)\|/.test(line)) log.push(line);
    }
    if (winner || log.at(-1) === "|tie" || turns > 100) break;
  }
  // The same player-one view a live battle records.
  return { winner, turns, log: extractChannelMessages(stream.battle.log.join("\n"), [1])[1] };
}

module.exports = { FORMAT, formFor, toShowdown, showdownIds, options, autofill, validate, buildTeam, simulate };
