import { useSyncExternalStore } from "react";

export interface Track {
  id: string;
  name: string;
  bpm: number;
  /** Four chords, one per bar, as MIDI notes. */
  chords: number[][];
  /** Eighth-note steps per bar: chord-tone index, or null for a rest. */
  melody: (number | null)[];
  bass: (number | null)[];
  kick: number[];
  snare: number[];
  hat: number[];
  lead: OscillatorType;
}

// Original loops synthesised in the browser, so there are no audio files.
export const TRACKS: Track[] = [
  {
    id: "campfire",
    name: "Campfire",
    bpm: 76,
    chords: [[60, 64, 67, 71], [57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 64]],
    melody: [0, 1, 2, 3, 2, 1, 2, 1],
    bass: [0, null, null, null, null, null, null, null],
    kick: [],
    snare: [],
    hat: [],
    lead: "triangle",
  },
  {
    id: "bidding-floor",
    name: "Bidding floor",
    bpm: 112,
    chords: [[57, 60, 64, 67], [53, 57, 60, 64], [55, 59, 62, 65], [52, 56, 59, 62]],
    melody: [0, null, 2, 1, null, 3, 2, null],
    bass: [0, null, 0, null, 2, null, 0, 2],
    kick: [0, 4],
    snare: [2, 6],
    hat: [1, 3, 5, 7],
    lead: "square",
  },
  {
    id: "final-round",
    name: "Final round",
    bpm: 138,
    chords: [[50, 53, 57, 62], [46, 50, 53, 58], [48, 52, 55, 60], [45, 49, 52, 57]],
    melody: [0, 2, 3, 2, 1, 3, 2, 3],
    bass: [0, 0, 0, 0, 0, 0, 2, 2],
    kick: [0, 3, 4],
    snare: [2, 6],
    hat: [0, 1, 2, 3, 4, 5, 6, 7],
    lead: "sawtooth",
  },
  {
    id: "night-drive",
    name: "Night drive",
    bpm: 92,
    chords: [[62, 65, 69, 72], [55, 59, 62, 65], [60, 64, 67, 71], [57, 61, 64, 67]],
    melody: [3, null, null, 2, null, 1, null, null],
    bass: [0, null, null, 0, null, null, 2, null],
    kick: [0, 5],
    snare: [4],
    hat: [2, 6],
    lead: "sine",
  },
];

export const AUTO = "auto";

export interface MusicState {
  trackId: string;
  volume: number;
  muted: boolean;
  /** Set by the auction screen so that "auto" can pick a livelier loop. */
  auctionLive: boolean;
}

const KEY = "pokedraft.music";

function load(): MusicState {
  const defaults: MusicState = { trackId: AUTO, volume: 0.6, muted: false, auctionLive: false };
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<MusicState>;
    return { ...defaults, ...saved, auctionLive: false };
  } catch {
    return defaults;
  }
}

let state = load();
const listeners = new Set<() => void>();

export function setMusic(patch: Partial<MusicState>) {
  state = { ...state, ...patch };
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // Storage blocked: settings last for this visit only.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useMusic(): MusicState {
  return useSyncExternalStore(subscribe, () => state);
}

export function resolveTrack({ trackId, auctionLive }: MusicState): Track {
  const id = trackId === AUTO ? (auctionLive ? "bidding-floor" : "campfire") : trackId;
  return TRACKS.find((track) => track.id === id) ?? TRACKS[0];
}
