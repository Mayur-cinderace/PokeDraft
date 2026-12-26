// The computer opponent. It only receives its own request and what is publicly visible about the
// foe: species, HP fraction, status, boosts and the field. It never sees the player's sets or choice.

const BOOST = (n) => (n >= 0 ? (2 + n) / 2 : 2 / (2 - n));
const hpOf = (condition) => {
  const [hp, status = ""] = condition.split(" ");
  const [now, max] = hp.split("/").map(Number);
  return { pct: status === "fnt" ? 0 : now / (max || 1), status };
};

function effectiveness(dex, type, defender) {
  if (!dex.getImmunity(type, defender.types)) return 0;
  return 2 ** dex.getEffectiveness(type, defender.types);
}

// Rough fraction of the foe's HP that a move removes, assuming an average spread on the foe.
function damage(dex, move, me, foe, field) {
  if (move.category === "Status") return 0;
  const physical = move.category === "Physical";
  const attack = (physical ? me.stats.atk : me.stats.spa) * BOOST(me.boosts?.[physical ? "atk" : "spa"] ?? 0);
  const base = foe.baseStats;
  const defence = ((physical ? base.def : base.spd) + 30) * BOOST(foe.boosts[physical ? "def" : "spd"] ?? 0);
  let amount = ((22 * (move.basePower || 60) * attack) / defence / 50 + 2) / (base.hp + 90);
  amount *= effectiveness(dex, move.type, foe);
  if (me.types.includes(move.type)) amount *= 1.5;
  if (physical && me.status === "brn") amount *= 0.5;
  if (field.weather === "sunnyday") amount *= move.type === "Fire" ? 1.5 : move.type === "Water" ? 0.5 : 1;
  if (field.weather === "raindance") amount *= move.type === "Water" ? 1.5 : move.type === "Fire" ? 0.5 : 1;
  return amount * (move.accuracy === true ? 1 : move.accuracy / 100) * 0.92;
}

// How well a species does against the visible foes, by typing alone.
function matchup(dex, types, foes) {
  let score = 0;
  for (const foe of foes) {
    score += Math.max(...types.map((t) => effectiveness(dex, t, foe)));
    score -= Math.max(...foe.types.map((t) => effectiveness(dex, t, { types })));
  }
  return score;
}

function memberInfo(dex, mon) {
  const species = dex.species.get(mon.details.split(",")[0]);
  return { species, types: species.types, stats: mon.stats, ...hpOf(mon.condition), moves: mon.moves };
}

function preview(dex, request, foes) {
  const count = request.maxChosenTeamSize || 4;
  const early = ["fakeout", "tailwind", "followme", "ragepowder", "trickroom"];
  const ranked = request.side.pokemon
    .map((mon, i) => {
      const info = memberInfo(dex, mon);
      const power = Object.values(info.species.baseStats).reduce((a, b) => a + b, 0) / 200;
      return { i: i + 1, value: matchup(dex, info.types, foes) + power, lead: mon.moves.some((m) => early.includes(m)) };
    })
    .sort((a, b) => b.value - a.value)
    .slice(0, count);
  ranked.sort((a, b) => b.lead - a.lead || b.value - a.value);
  return `team ${ranked.map((r) => r.i).join(", ")}`;
}

function bench(request) {
  return request.side.pokemon
    .map((mon, i) => ({ mon, slot: i + 1 }))
    .filter(({ mon }) => !mon.active && !mon.condition.endsWith("fnt"));
}

function switchValue(dex, mon, foes) {
  const info = memberInfo(dex, mon);
  return matchup(dex, info.types, foes) + info.pct * 2;
}

function replacements(dex, request, foes) {
  const taken = new Set();
  return request.forceSwitch
    .map((forced, i) => {
      if (!forced) return "pass";
      const reviving = request.side.pokemon[i].reviving;
      const pool = reviving
        ? request.side.pokemon.map((mon, j) => ({ mon, slot: j + 1 })).filter(({ mon }) => mon.condition.endsWith("fnt"))
        : bench(request);
      const best = pool
        .filter(({ slot }) => !taken.has(slot))
        .sort((a, b) => switchValue(dex, b.mon, foes) - switchValue(dex, a.mon, foes))[0];
      if (!best) return "pass";
      taken.add(best.slot);
      return `switch ${best.slot}`;
    })
    .join(", ");
}

const SETUP = ["swordsdance", "nastyplot", "dragondance", "calmmind", "quiverdance", "bulkup"];
const PROTECT = ["protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap", "burningbulwark"];

// Every option for one active Pokémon: { choice, score, hits: [damage per foe], mega }.
function options(dex, request, index, view) {
  const mon = request.side.pokemon[index];
  const active = request.active[index];
  if (mon.condition.endsWith("fnt") || mon.commanding) return [{ choice: "pass", score: 0 }];
  const me = { ...memberInfo(dex, mon), boosts: view.own[index]?.boosts };
  const { foes, field } = view;
  const present = foes.filter(Boolean);
  const danger = Math.max(0, ...present.map((f) => Math.max(...f.types.map((t) => effectiveness(dex, t, me)))));
  const lastMove = view.lastMoves[index];
  const fresh = view.fresh[index];
  const list = [];

  active.moves.forEach((entry, i) => {
    if (entry.disabled) return;
    const move = dex.moves.get(entry.id);
    const base = `move ${i + 1}`;
    const single = ["normal", "any", "adjacentFoe"].includes(entry.target);
    const spread = ["allAdjacentFoes", "allAdjacent"].includes(entry.target);
    if (move.category !== "Status") {
      if (move.id === "fakeout" && !fresh) return;
      const priority = move.priority > 0 ? 0.08 : 0;
      const hits = foes.map((foe) => (foe ? damage(dex, move, me, foe, field) * (spread ? 0.75 : 1) : 0));
      const flinch = move.id === "fakeout" ? 0.45 : 0;
      if (single || !entry.target) {
        foes.forEach((foe, t) => {
          if (!foe || hits[t] === 0) return;
          const only = hits.map((h, j) => (j === t ? h : 0));
          list.push({ choice: entry.target ? `${base} +${t + 1}` : base, bonus: priority + flinch, hits: only });
        });
      } else {
        const ally = view.own[1 - index];
        const friendly = entry.target === "allAdjacent" && ally ? effectiveness(dex, move.type, ally) * 0.3 : 0;
        list.push({ choice: base, bonus: priority - friendly, hits });
      }
      return;
    }
    let score = 0.05;
    let target = "";
    if (PROTECT.includes(move.id)) {
      score = PROTECT.includes(lastMove) ? -1 : (me.pct < 0.4 ? 0.55 : 0.15) + (danger >= 2 ? 0.3 : 0);
    } else if (move.id === "tailwind") score = field.ownTailwind ? -1 : 0.9;
    else if (move.id === "trickroom") {
      const slow = present.filter((f) => me.stats.spe < f.baseStats.spe + 20).length;
      score = field.trickRoom ? -1 : slow ? 0.45 * slow : -0.5;
    } else if (["followme", "ragepowder"].includes(move.id)) score = view.own[1 - index] ? 0.4 : -1;
    else if (move.heal || move.flags.heal) score = me.pct < 0.5 ? 0.7 : -0.5;
    else if (SETUP.includes(move.id)) score = me.pct > 0.7 && danger < 2 ? 0.45 : 0;
    else if (move.id === "helpinghand") score = view.own[1 - index] ? 0.25 : -1;
    else if (move.status || move.id === "leechseed") {
      const status = move.status || "seed";
      const wanted = foes.findIndex(
        (f) => f && !f.status && effectiveness(dex, move.type, f) > 0 &&
          !(["spore", "sleeppowder", "leechseed"].includes(move.id) && f.types.includes("Grass")) &&
          !(status === "brn" && f.types.includes("Fire")),
      );
      score = wanted < 0 ? -1 : status === "slp" ? 0.8 : 0.4;
      target = wanted;
    } else if (move.weather) score = field.weather === dex.toID(move.weather) ? -1 : 0.4;

    let choice = base;
    if (single) {
      const t = typeof target === "number" && target >= 0 ? target : foes.findIndex(Boolean);
      choice += ` +${t + 1}`;
    } else if (entry.target === "adjacentAlly") {
      if (!view.own[1 - index]) return;
      choice += ` -${2 - index}`;
    } else if (entry.target === "adjacentAllyOrSelf") choice += ` -${index + 1}`;
    list.push({ choice, score });
  });

  // Switching is worth it mainly when the current Pokémon is badly matched.
  if (!active.trapped && !active.maybeTrapped) {
    const current = matchup(dex, me.types, present);
    for (const { mon: other, slot } of bench(request)) {
      const gain = switchValue(dex, other, present) - current - me.pct * 2;
      list.push({ choice: `switch ${slot}`, score: gain * 0.12 - 0.15, switchTo: slot });
    }
  }
  if (!list.length) list.push({ choice: "move 1", score: 0 });
  if (active.canMegaEvo) {
    for (const option of list) if (option.choice.startsWith("move")) option.mega = true;
  }
  return list;
}

// Scores both slots together, so that damage is not wasted on a foe that is already knocked out.
function pairScore(a, b, foes) {
  let score = (a.score ?? a.bonus) + (b.score ?? b.bonus);
  foes.forEach((foe, t) => {
    if (!foe) return;
    const total = (a.hits?.[t] ?? 0) + (b.hits?.[t] ?? 0);
    score += Math.min(total, foe.pct) + (total >= foe.pct ? 0.5 : 0);
  });
  return score;
}

function moves(dex, request, view) {
  const first = options(dex, request, 0, view);
  const second = request.active.length > 1 ? options(dex, request, 1, view) : [{ choice: "pass", score: 0 }];
  let best;
  for (const a of first) {
    for (const b of second) {
      if (a.switchTo && a.switchTo === b.switchTo) continue;
      const score = pairScore(a, b, view.foes);
      if (!best || score > best.score) best = { score, a, b };
    }
  }
  const mega = best.a.mega ? best.a : best.b.mega ? best.b : null;
  return [best.a, best.b]
    .slice(0, request.active.length)
    .map((o) => (o === mega ? `${o.choice} mega` : o.choice))
    .join(", ");
}

function choose(dex, request, view) {
  if (request.teamPreview) return preview(dex, request, view.foes);
  if (request.forceSwitch) return replacements(dex, request, view.foes.filter(Boolean));
  return moves(dex, request, view);
}

module.exports = { choose };
