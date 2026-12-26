import type { RoomSession } from "../types/room";

export type SavedRoom = RoomSession & { savedAt: number };

const KEY = "pokedraft.rooms";

export function listRooms(): SavedRoom[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]") as SavedRoom[];
  } catch {
    return [];
  }
}

function write(rooms: SavedRoom[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(rooms.slice(0, 10)));
  } catch {
    // Storage blocked: the room still works, it just is not remembered.
  }
}

export function forgetRoom(credential: string) {
  write(listRooms().filter((room) => room.reconnectCredential !== credential));
}

export function rememberRoom(session: RoomSession) {
  forgetRoom(session.reconnectCredential);
  write([{ ...session, savedAt: Date.now() }, ...listRooms()]);
}

// The room open in this tab, so a refresh goes straight back to it.
const ACTIVE = "pokedraft.active";

export function setActiveRoom(credential: string | null) {
  try {
    if (credential) sessionStorage.setItem(ACTIVE, credential);
    else sessionStorage.removeItem(ACTIVE);
  } catch {
    // Storage blocked: rejoin from "My rooms" instead.
  }
}

export function activeRoom(): SavedRoom | undefined {
  try {
    const credential = sessionStorage.getItem(ACTIVE);
    return listRooms().find((room) => room.reconnectCredential === credential);
  } catch {
    return undefined;
  }
}
