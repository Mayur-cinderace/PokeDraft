// A live battle against the AI. Nothing is kept in memory: each call replays the seed and the
// recorded choices, so a battle survives refreshes and server restarts.
const { Teams, Dex } = require("pokemon-showdown");
const { Battle, extractChannelMessages } = require("pokemon-showdown/dist/sim/battle");
const { FORMAT, toShowdown } = require("./engine");
const ai = require("./ai");
const annotate = require("./annotate");

const dex = Dex.forFormat(FORMAT);
const WEATHER = { sunnyday: "Harsh sunlight", raindance: "Rain", sandstorm: "Sandstorm", snowscape: "Snow", desolateland: "Extreme sunlight", primordialsea: "Heavy rain" };
const toID = (text) => String(text).toLowerCase().replace(/[^a-z0-9]/g, "");

const needs = (side) => Boolean(side.activeRequest && !side.activeRequest.wait);

function start(sides, seed) {
  const battle = annotate(new Battle({ formatid: FORMAT, seed: [seed, 5, 6, 7] }));
  sides.forEach((s, i) => battle.setPlayer(`p${i + 1}`, { name: s.name, team: Teams.pack(s.sets.map(toShowdown)) }));
  return battle;
}

const publicMon = (p) =>
  p && !p.fainted
    ? {
        name: p.species.name,
        types: p.getTypes(),
        baseStats: p.species.baseStats,
        pct: p.hp / p.maxhp,
        status: p.status,
        boosts: { ...p.boosts },
      }
    : null;

// What the AI may look at. Nothing here comes from the player's sets or pending choice.
function aiView(battle, sides) {
  const [player, computer] = battle.sides;
  const preview = battle.requestState === "teampreview";
  const foes = preview
    ? sides[0].sets.map((set) => {
        const species = dex.species.get(toShowdown(set).species);
        return { types: species.types, baseStats: species.baseStats, pct: 1, boosts: {} };
      })
    : player.active.map(publicMon);
  return {
    foes,
    own: computer.active.map(publicMon),
    lastMoves: computer.active.map((p) => p?.lastMove?.id),
    fresh: computer.active.map((p) => p?.activeMoveActions === 0),
    field: {
      weather: battle.field.weather,
      trickRoom: Boolean(battle.field.pseudoWeather.trickroom),
      ownTailwind: Boolean(computer.sideConditions.tailwind),
    },
  };
}

function aiChoice(battle, sides) {
  return ai.choose(dex, battle.p2.activeRequest, aiView(battle, sides));
}

function apply(battle, side, choice) {
  if (!battle.choose(side, choice)) {
    const error = battle[side].choice.error || "That choice is not allowed.";
    throw new Error(error.replace(/^\[[^\]]*\]\s*/, ""));
  }
}

// The AI's choice is worked out before the player's is applied, and falls back if rejected.
function turn(battle, sides, inputs, choice) {
  const computer = needs(battle.p2) ? aiChoice(battle, sides) : null;
  if (choice !== null) {
    apply(battle, "p1", choice);
    inputs.push(["p1", choice]);
  }
  if (computer !== null) {
    let used = computer;
    if (!battle.choose("p2", used)) {
      used = "default";
      apply(battle, "p2", used);
    }
    inputs.push(["p2", used]);
  }
}

const condition = (p) => ({
  hp: p.hp,
  maxhp: p.maxhp,
  status: p.fainted ? "fnt" : p.status,
  boosts: Object.fromEntries(Object.entries(p.boosts).filter(([, v]) => v)),
});
const label = (p) => p.species.name;

function sideState(battle, side, own) {
  return {
    name: side.name,
    active: side.active.map((p) =>
      p
        ? {
            name: label(p),
            base: p.species.baseSpecies,
            types: p.getTypes(),
            ...condition(p),
            // The foe's exact HP is private: only a percentage is sent.
            ...(own ? {} : { hp: p.hp && Math.max(1, Math.round((100 * p.hp) / p.maxhp)), maxhp: 100 }),
          }
        : null,
    ),
    conditions: Object.keys(side.sideConditions).map((id) => dex.conditions.get(id).name),
    remaining: battle.turn ? side.pokemon.filter((p) => !p.fainted).length : null,
  };
}

const teamInfo = (sides, index) =>
  sides[index].sets.map((set) => {
    const species = dex.species.get(toShowdown(set).species);
    return { name: species.name, base: species.baseSpecies, types: species.types };
  });

function targets(battle, index, type) {
  const [me, foe] = battle.sides;
  const foes = foe.active.map((p, i) => p && !p.fainted && { loc: `+${i + 1}`, label: label(p) });
  const ally = me.active[1 - index];
  const partner = ally && !ally.fainted && { loc: `-${2 - index}`, label: `${label(ally)} (ally)` };
  const self = { loc: `-${index + 1}`, label: `${label(me.active[index])} (self)` };
  const list = { normal: [...foes, partner], any: [...foes, partner], adjacentFoe: foes, adjacentAlly: [partner], adjacentAllyOrSelf: [self, partner] }[type];
  return (list || []).filter(Boolean);
}

const AREA = { allAdjacentFoes: "Both foes", allAdjacent: "Everyone nearby", self: "Self", allySide: "Your side", foeSide: "Foe side", all: "Whole field", randomNormal: "Random foe", allies: "Your side" };

function decision(battle) {
  if (battle.ended) return { phase: "over" };
  const request = battle.p1.activeRequest;
  const roster = request.side.pokemon.map((mon, i) => {
    const species = dex.species.get(mon.details.split(",")[0]);
    const [hp, status = ""] = mon.condition.split(" ");
    const [now, max = 0] = hp.split("/").map(Number);
    return { index: i + 1, name: species.name, types: species.types, hp: now, maxhp: max, status, active: mon.active };
  });
  if (request.teamPreview) return { phase: "preview", pick: request.maxChosenTeamSize || 4, roster };
  const reserve = roster.filter((r) => !r.active && r.status !== "fnt");
  if (request.forceSwitch) {
    const slots = request.forceSwitch.map((forced, i) => {
      const reviving = request.side.pokemon[i].reviving;
      const switches = forced ? (reviving ? roster.filter((r) => r.status === "fnt") : reserve) : [];
      return { name: roster[i].name, forced, switches };
    });
    const count = Math.min(slots.filter((s) => s.forced).length, Math.max(...slots.map((s) => s.switches.length)));
    return { phase: "switch", count, slots };
  }
  const slots = request.active.map((active, i) => {
    const mon = request.side.pokemon[i];
    if (mon.condition.endsWith("fnt") || mon.commanding) return { name: roster[i].name, pass: true };
    return {
      name: roster[i].name,
      canMega: Boolean(active.canMegaEvo),
      trapped: Boolean(active.trapped),
      switches: active.trapped ? [] : reserve,
      moves: active.moves.map((entry, m) => {
        const move = dex.moves.get(entry.id);
        return {
          index: m + 1,
          name: entry.move,
          type: move.type,
          category: move.category,
          power: move.basePower,
          pp: entry.pp,
          maxpp: entry.maxpp,
          disabled: Boolean(entry.disabled),
          area: AREA[entry.target] || null,
          targets: targets(battle, i, entry.target),
        };
      }),
    };
  });
  return { phase: "move", slots };
}

function view(battle, sides) {
  const log = extractChannelMessages(battle.log.join("\n"), [1])[1].filter(
    (line) => line.startsWith("|") && !/^\|(t:|upkeep|request|debug|inactive)/.test(line) && line !== "|",
  );
  const { weather, terrain, pseudoWeather } = battle.field;
  return {
    turn: battle.turn,
    winner: battle.ended ? battle.winner || "Tie" : null,
    you: sideState(battle, battle.p1, true),
    foe: sideState(battle, battle.p2, false),
    you_team: teamInfo(sides, 0),
    foe_team: teamInfo(sides, 1),
    field: {
      weather: weather ? WEATHER[weather] || dex.conditions.get(weather).name : null,
      terrain: terrain ? dex.conditions.get(terrain).name : null,
      other: Object.keys(pseudoWeather).map((id) => dex.conditions.get(toID(id)).name),
    },
    decision: decision(battle),
    log,
  };
}

// inputs: the recorded choices. choice: the player's next one, or null to only look.
function play({ sides, seed, inputs = [], choice = null }) {
  const battle = start(sides, seed);
  for (const [side, input] of inputs) apply(battle, side, input);
  const next = [...inputs];
  if (choice !== null) {
    if (battle.ended || !needs(battle.p1)) throw new Error("No choice is needed right now.");
    turn(battle, sides, next, String(choice));
  }
  // The AI replaces its own fainted Pokémon while the player waits.
  while (!battle.ended && !needs(battle.p1) && needs(battle.p2)) turn(battle, sides, next, null);
  return { inputs: next, view: view(battle, sides) };
}

module.exports = { play };
