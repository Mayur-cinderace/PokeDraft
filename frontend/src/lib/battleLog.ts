// Turns Showdown protocol lines into readable sentences.

const STATUS: Record<string, string> = {
  brn: "was burned",
  par: "was paralysed",
  slp: "fell asleep",
  frz: "was frozen",
  psn: "was poisoned",
  tox: "was badly poisoned",
};
const STAT: Record<string, string> = {
  atk: "Attack",
  def: "Defense",
  spa: "Sp. Atk",
  spd: "Sp. Def",
  spe: "Speed",
  accuracy: "accuracy",
  evasion: "evasion",
};

const clean = (text: string) => text.replace(/^(move|item|ability): /, "");

/** A sentence for one line, or null when the line is only bookkeeping. */
export function describe(line: string): string | null {
  const [, kind, a = "", b = "", c = "", d = ""] = line.split("|");
  // Side p1 is the player who started the battle.
  const who = (ref: string) => {
    const name = ref.replace(/^p\d[a-d]?: /, "");
    return ref.startsWith("p2") ? `the opposing ${name}` : name;
  };
  const cap = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
  const say = (text: string) => cap(text);
  const from = (tag: string) => (tag.startsWith("[from] ") ? ` (${clean(tag.slice(7))})` : "");
  switch (kind) {
    case "turn":
      return `Turn ${a}`;
    case "move":
      return say(`${who(a)} used ${b}.`);
    case "switch":
    case "drag":
      return say(`${who(a)} came in.`);
    case "faint":
      return say(`${who(a)} fainted.`);
    case "-damage":
    case "-heal": {
      const hp = b.split(" ")[0];
      // Some lines add a colour letter after the maximum, as in 48/100y.
      const [now, max] = hp.split("/").map((n) => parseInt(n, 10));
      const left = hp === "0" || !max ? 0 : Math.round((100 * now) / max);
      return say(`${who(a)} ${kind === "-heal" ? "recovered to" : "dropped to"} ${left}%${from(c)}.`);
    }
    case "-supereffective":
      return "It’s super effective!";
    case "-resisted":
      return "It’s not very effective.";
    case "-immune":
      return say(`${who(a)} is immune.`);
    case "-crit":
      return "A critical hit!";
    case "-miss":
      return say(`${who(a)} missed.`);
    case "-fail":
      return "But it failed.";
    case "-status":
      return say(`${who(a)} ${STATUS[b] ?? b}.`);
    case "-curestatus":
      return say(`${who(a)} recovered from its status.`);
    case "-boost":
    case "-unboost":
      return say(
        `${who(a)}’s ${STAT[b] ?? b} ${kind === "-boost" ? "rose" : "fell"}${Number(c) > 1 ? " sharply" : ""}.`,
      );
    case "-ability":
      return say(`${who(a)}’s ${b} activated.`);
    case "-item":
      return say(`${who(a)} has ${b}.`);
    case "-enditem":
      return say(`${who(a)} used up its ${b}.`);
    case "-weather":
      if (c === "[upkeep]") return null;
      return a === "none" ? "The weather cleared." : `The weather is now ${weather(a)}.`;
    case "-fieldstart":
      return `${clean(a)} began.`;
    case "-fieldend":
      return `${clean(a)} ended.`;
    case "-sidestart":
    case "-sideend":
      return `${clean(b)} ${kind === "-sidestart" ? "started" : "ended"} on ${a.startsWith("p2") ? "the opposing side" : "your side"}.`;
    case "-singleturn":
    case "-singlemove":
      return say(`${who(a)} used ${clean(b)} to prepare.`);
    case "-activate":
      return b.includes("Protect") ? say(`${who(a)} protected itself.`) : null;
    case "-mega":
      return say(`${who(a)} is Mega Evolving with ${c || d}.`);
    case "cant":
      return say(`${who(a)} couldn’t move.`);
    case "forfeit":
      return `${a} forfeited.`;
    case "win":
      return `${a} wins!`;
    case "tie":
      return "The battle is a tie.";
    default:
      return null;
  }
}

function weather(id: string) {
  const names: Record<string, string> = {
    SunnyDay: "harsh sunlight",
    RainDance: "rain",
    Sandstorm: "a sandstorm",
    Snowscape: "snow",
  };
  return names[id] ?? id;
}
