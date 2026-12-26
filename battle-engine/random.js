// Random Battle teams: two legal Reg M-D teams of six, matched slot by slot on base stat total.
const { Dex } = require("pokemon-showdown");
const { PRNG } = require("pokemon-showdown/dist/sim/prng");
const path = require("node:path");
const { FORMAT, options, validate, formFor } = require("./engine");

const dex = Dex.forFormat(FORMAT);
const records = require(path.join(__dirname, "../data/source/pokemon-data/competitive/eligibility.json")).records;
const STATS = ["hp", "atk", "def", "spa", "spd", "spe"];
// Largest base-stat-total difference between the two Pokémon in the same slot.
const SLOT_GAP = 35;

// Not counted as attacks: they ignore the user's offensive stat, need a setup turn or often fail.
const AVOID = new Set(["bodypress", "foulplay", "focuspunch", "lastresort", "dreameater", "steelbeam", "belch", "explosion", "selfdestruct", "mistyexplosion", "synchronoise", "snore", "fling", "steelroller", "upperhand", "mindblown", "finalgambit"]);
const EXTRAS = ["protect", "fakeout", "tailwind", "trickroom", "followme", "ragepowder", "helpinghand", "spore", "willowisp", "thunderwave", "wideguard", "taunt", "encore", "recover", "roost", "swordsdance", "nastyplot", "dragondance", "calmmind", "lightscreen", "reflect", "detect"];
const ITEMS = ["Sitrus Berry", "Focus Sash", "Leftovers", "Lum Berry", "Life Orb", "Choice Scarf", "White Herb", "Mental Herb", "Shell Bell", "Scope Lens", "Wide Lens", "Expert Belt", "Muscle Band", "Wise Glasses", "Black Belt", "Black Glasses", "Charcoal", "Dragon Fang", "Hard Stone", "Magnet", "Metal Coat", "Miracle Seed", "Mystic Water", "Never-Melt Ice", "Poison Barb", "Sharp Beak", "Silk Scarf", "Silver Powder", "Soft Sand", "Spell Tag", "Twisted Spoon", "Fairy Feather", "Chople Berry", "Shuca Berry", "Yache Berry", "Occa Berry"];
const TYPE_ITEMS = { "Black Belt": "Fighting", "Black Glasses": "Dark", Charcoal: "Fire", "Dragon Fang": "Dragon", "Hard Stone": "Rock", Magnet: "Electric", "Metal Coat": "Steel", "Miracle Seed": "Grass", "Mystic Water": "Water", "Never-Melt Ice": "Ice", "Poison Barb": "Poison", "Sharp Beak": "Flying", "Silk Scarf": "Normal", "Silver Powder": "Bug", "Soft Sand": "Ground", "Spell Tag": "Ghost", "Twisted Spoon": "Psychic", "Fairy Feather": "Fairy" };
const BAD_ABILITIES = new Set(["Truant", "Slow Start", "Defeatist", "Klutz", "Stall"]);

const pick = (prng, list) => list[prng.random(list.length)];
const shuffle = (prng, list) => {
  const copy = [...list];
  prng.shuffle(copy);
  return copy;
};

let cached;
function pool() {
  if (cached) return cached;
  cached = [];
  for (const { pokemon_id: id, status } of records) {
    if (status !== "eligible") continue;
    const { drafted, species, stone } = formFor(id);
    // Illusion would show the screen and the AI the wrong Pokémon's true identity.
    if (Object.values(species.abilities).includes("Illusion")) continue;
    const { atk, spa } = drafted.baseStats;
    const category = atk >= spa ? "Physical" : "Special";
    const legal = options([id]).pokemon[0].moves.map((m) => dex.moves.get(m.name));
    const attacks = legal.filter(
      (m) => m.category === category && m.basePower >= 40 && (m.accuracy === true || m.accuracy >= 70) &&
        !m.flags.charge && !m.flags.recharge && !m.flags.futuremove && !AVOID.has(m.id),
    );
    if (attacks.length < 2) continue;
    const rating = Object.values(drafted.baseStats).reduce((a, b) => a + b, 0);
    cached.push({ id, dex: drafted.num, mega: Boolean(drafted.isMega), rating, stats: drafted.baseStats, types: species.types, category, attacks, legal, stone });
  }
  return cached;
}

// Picks at random among the eight strongest attacks, one per type where possible.
function chooseAttacks(prng, mon, count) {
  const value = (m) => m.basePower * (m.accuracy === true ? 1 : m.accuracy / 100) *
    (mon.types.includes(m.type) ? 1.5 : 1) * (m.target === "allAdjacentFoes" ? 1.3 : 1) * (m.self?.boosts || m.recoil ? 0.85 : 1);
  const ranked = [...mon.attacks].sort((a, b) => value(b) - value(a) || a.id.localeCompare(b.id));
  const shuffled = shuffle(prng, ranked.slice(0, 8));
  const chosen = [];
  // The first attack always shares the user's type, if it has one.
  const stab = shuffled.find((m) => mon.types.includes(m.type));
  if (stab) chosen.push(stab);
  for (const m of shuffled) if (chosen.length < count && !chosen.some((c) => c.type === m.type)) chosen.push(m);
  for (const m of ranked) if (chosen.length < count && !chosen.includes(m)) chosen.push(m);
  return chosen;
}

function makeSet(prng, mon, usedItems) {
  const fast = mon.stats.spe >= 80;
  const slow = mon.stats.spe <= 50;
  const extras = shuffle(prng, mon.legal.filter((m) => EXTRAS.includes(m.id)));
  const attackCount = extras.length ? 2 + prng.random(2) : 4;
  const attacks = chooseAttacks(prng, mon, attackCount);
  const moves = [...attacks];
  const protect = extras.find((m) => m.id === "protect");
  if (protect && moves.length < 4 && prng.random(3) > 0) moves.push(protect);
  for (const m of extras) if (moves.length < 4 && !moves.includes(m)) moves.push(m);
  for (const m of chooseAttacks(prng, mon, 4)) if (moves.length < 4 && !moves.includes(m)) moves.push(m);

  let item = mon.stone;
  if (!item) {
    const free = new Set(options([mon.id]).pokemon[0].items);
    const allAttacks = moves.every((m) => mon.attacks.includes(m));
    item = pick(prng, ITEMS.filter((i) => free.has(i) && !usedItems.has(i) &&
      (i !== "Choice Scarf" || allAttacks) &&
      (!TYPE_ITEMS[i] || attacks.some((m) => m.type === TYPE_ITEMS[i])) &&
      (i !== "Muscle Band" || mon.category === "Physical") &&
      (i !== "Wise Glasses" || mon.category === "Special")));
  }
  usedItems.add(item);

  const abilities = options([mon.id]).pokemon[0].abilities;
  const good = abilities.filter((a) => !BAD_ABILITIES.has(a));
  const physical = mon.category === "Physical";
  const natures = physical ? ["Adamant", ...(fast ? ["Jolly"] : slow ? ["Brave"] : [])] : ["Modest", ...(fast ? ["Timid"] : slow ? ["Quiet"] : [])];

  // 66 stat points, at most 32 per stat: the attacking stat is maxed and the rest is shared out.
  const evs = Object.fromEntries(STATS.map((s) => [s, 0]));
  evs[physical ? "atk" : "spa"] = 32;
  if (fast) evs.spe = 20 + prng.random(13);
  let left = 66 - 32 - evs.spe;
  for (const stat of ["hp", ...shuffle(prng, ["def", "spd"])]) {
    const amount = Math.min(left, stat === "hp" ? 16 + prng.random(17) : 32);
    evs[stat] = amount;
    left -= amount;
  }
  return { pokemon_id: mon.id, ability: pick(prng, good.length ? good : abilities), item, moves: moves.map((m) => m.name), nature: pick(prng, natures), evs };
}

// Six species for each side. Slot 0 is each team's only Mega.
function pickSpecies(prng) {
  const all = pool();
  const teams = [[], []];
  const used = [new Set(), new Set()];
  for (let slot = 0; slot < 6; slot++) {
    const open = (side) => all.filter((m) => m.mega === (slot === 0) && !used[side].has(m.dex));
    const first = pick(prng, open(0));
    let matches = [];
    for (let gap = SLOT_GAP; !matches.length; gap += 10) {
      matches = open(1).filter((m) => Math.abs(m.rating - first.rating) <= gap && m.dex !== first.dex);
    }
    [first, pick(prng, matches)].forEach((mon, side) => {
      teams[side].push(mon);
      used[side].add(mon.dex);
    });
  }
  return teams;
}

function randomTeams(seed) {
  const prng = PRNG.get([seed % 65536, Math.floor(seed / 65536) % 65536, 17, 29]);
  let problems = [];
  // Showdown has the last word; a rejected pair is drawn again.
  for (let attempt = 0; attempt < 20; attempt++) {
    const teams = pickSpecies(prng).map((team) => {
      const usedItems = new Set();
      return shuffle(prng, team.map((mon) => makeSet(prng, mon, usedItems)));
    });
    problems = teams.flatMap(validate);
    if (!problems.length) return teams;
  }
  throw new Error(`Could not build legal teams: ${problems.join(" ")}`);
}

module.exports = { randomTeams, pool };
