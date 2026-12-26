// Adds Speed notes to the log for the battle screen. It only reads cached values,
// so it cannot consume random numbers or change how a battle resolves.
module.exports = function annotate(battle) {
  const speed = (p) => (battle.field.pseudoWeather.trickroom && p.speed > 5000 ? 10000 - p.speed : p.speed);
  const add = battle.add.bind(battle);
  const addMove = battle.addMove.bind(battle);
  battle.add = (...parts) => {
    add(...parts);
    if (parts[0] !== "turn") return;
    for (const p of battle.getAllActive()) add("-speed", p, speed(p), "[start]");
  };
  battle.addMove = (...args) => {
    const p = args[1];
    if (args[0] === "move" && p && typeof p === "object") {
      add("-speed", p, speed(p), String(battle.activeMove?.priority ?? 0));
    }
    addMove(...args);
  };
  return battle;
};
