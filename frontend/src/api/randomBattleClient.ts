import type { LiveBattle } from "./battleClient";

const KEY = "pokedraft.random.key";
let memoryKey = "";

/** A secret made once per browser; it is what makes saved random battles yours. */
function ownerKey() {
  try {
    memoryKey = localStorage.getItem(KEY) ?? memoryKey;
  } catch {
    // Storage blocked: the key lasts until the page closes.
  }
  if (!memoryKey) {
    // getRandomValues also works over plain http, e.g. a phone on the local network.
    memoryKey = Array.from(crypto.getRandomValues(new Uint8Array(32)), (b) => b.toString(16).padStart(2, "0")).join("");
  }
  try {
    localStorage.setItem(KEY, memoryKey);
  } catch {
    // Ignored, as above.
  }
  return memoryKey;
}

export interface RandomBattleSummary {
  id: string;
  status: "live" | "finished";
  winner: string | null;
  turns: number;
  log: string[];
  names?: string[];
  art?: Record<string, string | null>;
}

async function request<T>(path: string, method = "GET", body?: unknown) {
  const response = await fetch(`/api/random-battles${path}`, {
    method,
    headers: { Authorization: `Bearer ${ownerKey()}`, "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.detail ?? data?.message ?? `Battle request failed (${response.status}).`);
  return data as T;
}

export const listRandomBattles = () => request<{ battles: RandomBattleSummary[] }>("");
export const startRandomBattle = () => request<LiveBattle>("", "POST");

export const randomBattleSource = (id: string) => ({
  load: () => request<LiveBattle>(`/${id}`),
  choose: (choice: string, step: number) => request<LiveBattle>(`/${id}/choose`, "POST", { choice, step }),
  forfeit: () => request<unknown>(`/${id}/forfeit`, "POST"),
  reroll: () => request<LiveBattle>(`/${id}/reroll`, "POST"),
});
