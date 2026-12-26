export interface BattleTeam {
  player_id: string;
  display_name: string;
  is_you: boolean;
  is_ai: boolean;
  drafted: { pokemon_id: string; display_name: string; amount: number }[];
  selected: string[];
  saved: boolean;
  sets: BattleSet[] | null;
}

export type StatName = "hp" | "atk" | "def" | "spa" | "spd" | "spe";

export interface BattleSet {
  pokemon_id: string;
  moves: string[];
  ability: string;
  item: string;
  nature: string;
  evs: Record<StatName, number>;
}

export interface PokemonOptions {
  pokemon_id: string;
  species: string;
  types: string[];
  abilities: string[];
  moves: { name: string; type: string; category: string; power: number; accuracy: number | null }[];
  items: string[];
  required_item: string | null;
}

export interface TeamOptions {
  pokemon: PokemonOptions[];
  natures: { name: string; plus: string | null; minus: string | null }[];
}

export interface BattleMatch {
  id: string;
  sides: { name: string; pokemon_ids: string[] }[];
  winner: string | null;
  turns: number;
  log: string[];
  status: "live" | "finished";
  mine: boolean;
  art?: Record<string, string | null>;
}

export interface BattleRoomData {
  teams: BattleTeam[];
  matches: BattleMatch[];
}

async function request<T>(code: string, path: string, token: string, init: RequestInit = {}) {
  const response = await fetch(`/api/rooms/${code}/battle${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(body?.detail ?? body?.message ?? `Battle request failed (${response.status}).`);
  }
  return body as T;
}

export const getBattleRoom = (code: string, token: string) =>
  request<BattleRoomData>(code, "", token);

const prepare = <T>(code: string, action: string, token: string, ids: string[]) =>
  request<T>(code, `/team/${action}`, token, {
    method: "POST",
    body: JSON.stringify({ pokemon_ids: ids }),
  });

export const getTeamOptions = (code: string, token: string, ids: string[]) =>
  prepare<TeamOptions>(code, "options", token, ids);

export const autofillTeam = (code: string, token: string, ids: string[]) =>
  prepare<{ sets: BattleSet[] }>(code, "autofill", token, ids);

export const saveBattleTeam = (code: string, token: string, sets: BattleSet[]) =>
  request<unknown>(code, "/team", token, { method: "PUT", body: JSON.stringify({ sets }) });

export const runTestBattle = (code: string, token: string, opponentId: string) =>
  request<BattleMatch>(code, "/test", token, {
    method: "POST",
    body: JSON.stringify({ opponent_player_id: opponentId }),
  });

export interface Reserve {
  index: number;
  name: string;
  types: string[];
  hp: number;
  maxhp: number;
  status: string;
  active: boolean;
}

export interface MoveChoice {
  index: number;
  name: string;
  type: string;
  category: string;
  power: number;
  pp?: number;
  maxpp?: number;
  disabled: boolean;
  area: string | null;
  targets: { loc: string; label: string }[];
}

export interface MoveSlot {
  name: string;
  pass?: boolean;
  canMega?: boolean;
  trapped?: boolean;
  switches?: Reserve[];
  moves?: MoveChoice[];
}

export type Decision =
  | { phase: "preview"; pick: number; roster: Reserve[] }
  | { phase: "move"; slots: MoveSlot[] }
  | { phase: "switch"; count: number; slots: { name: string; forced: boolean; switches: Reserve[] }[] }
  | { phase: "over" };

export interface ActiveMon {
  name: string;
  base: string;
  types: string[];
  hp: number;
  maxhp: number;
  status: string;
  boosts: Record<string, number>;
}

export interface SideState {
  name: string;
  active: (ActiveMon | null)[];
  conditions: string[];
  remaining: number | null;
}

export interface LiveBattle {
  id: string;
  status: "live" | "finished";
  step: number;
  /** Random battles only. */
  rerolls?: number;
  team?: BattleSet[];
  winner: string | null;
  art: (string | null)[][];
  view: {
    turn: number;
    winner: string | null;
    you: SideState;
    foe: SideState;
    you_team: { name: string; base: string; types: string[] }[];
    foe_team: { name: string; base: string; types: string[] }[];
    field: { weather: string | null; terrain: string | null; other: string[] };
    decision: Decision;
    log: string[];
  };
}

export const startBattle = (code: string, token: string, opponentId: string) =>
  request<LiveBattle>(code, "/live", token, {
    method: "POST",
    body: JSON.stringify({ opponent_player_id: opponentId }),
  });

export const getBattle = (code: string, token: string, id: string) =>
  request<LiveBattle>(code, `/live/${id}`, token);

export const sendChoice = (code: string, token: string, id: string, choice: string, step: number) =>
  request<LiveBattle>(code, `/live/${id}/choose`, token, {
    method: "POST",
    body: JSON.stringify({ choice, step }),
  });

export const forfeitBattle = (code: string, token: string, id: string) =>
  request<BattleMatch>(code, `/live/${id}/forfeit`, token, { method: "POST" });
