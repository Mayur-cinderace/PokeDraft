import { useCallback, useEffect, useRef, useState } from "react";
import {
  AuctionApiError,
  createAuctionRequest,
  fetchAuctionHistory,
  fetchAuctionSnapshot,
  passAuctionLotRequest,
  startAuctionRequest,
  submitAuctionBidRequest,
} from "../api/auctionClient";
import type {
  AuctionSnapshot,
  AuctionSocketChange,
} from "../types/auction";
import {
  isAuctionSnapshot,
  isAuctionSocketEvent,
  normalizeAuctionSnapshot,
} from "../types/auction";
import type { RoomSession, RoomSnapshot } from "../types/room";

// The server records a "pass completely" at this sequence so later bids never reopen it.
const FULL_PASS_SEQUENCE = 1_000_000;

interface UseAuctionOptions {
  session: RoomSession | null;
  roomSnapshot: RoomSnapshot | null;
}

interface UncertainRequest {
  signature: string;
  send: (idempotencyKey: string) => Promise<AuctionSnapshot>;
}

export interface UseAuctionResult {
  snapshot: AuctionSnapshot | null;
  loading: boolean;
  busy: boolean;
  error: string | null;
  uncertain: boolean;
  passedPlayerIds: ReadonlySet<string>;
  fullPassedPlayerIds?: ReadonlySet<string>;
  clearError: () => void;
  refreshSnapshot: () => Promise<void>;
  createAuction: () => Promise<void>;
  startAuction: () => Promise<void>;
  submitBid: (lotId: string, amount: number) => Promise<void>;
  pass: (lotId: string, full?: boolean) => Promise<void>;
  retryUncertainRequest: () => Promise<void>;
  handleSocketEvent: (event: unknown) => Promise<void>;
}

function errorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  return "The auction operation could not be completed.";
}

function makeIdempotencyKey(): string {
  if (!globalThis.crypto?.randomUUID) {
    throw new Error("Secure request IDs are unavailable in this browser.");
  }
  return globalThis.crypto.randomUUID();
}

export function useAuction({
  session,
  roomSnapshot,
}: UseAuctionOptions): UseAuctionResult {
  const [snapshot, setSnapshot] = useState<AuctionSnapshot | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [uncertain, setUncertain] = useState(false);
  const [passedPlayerIds, setPassedPlayerIds] = useState<Set<string>>(new Set());
  const [fullPassed, setFullPassed] = useState<{ lotId: string; ids: Set<string> }>({
    lotId: "",
    ids: new Set(),
  });
  const fullPassedRef = useRef(fullPassed);
  const snapshotRef = useRef(snapshot);
  const passedRef = useRef(passedPlayerIds);
  const busyRef = useRef(false);
  const requestKeysRef = useRef(new Map<string, string>());
  const uncertainRequestRef = useRef<UncertainRequest | null>(null);
  const seenEventIdsRef = useRef(new Set<string>());
  const roomId = roomSnapshot?.room_id ?? null;
  const roomStatus = roomSnapshot?.status ?? null;
  const roomCode = session?.roomCode ?? null;
  const credential = session?.reconnectCredential ?? null;

  snapshotRef.current = snapshot;
  passedRef.current = passedPlayerIds;

  const setPassedIds = useCallback((next: Set<string>) => {
    passedRef.current = next;
    setPassedPlayerIds(next);
  }, []);

  const addFullPass = useCallback((lotId: string, playerId: string) => {
    const current = fullPassedRef.current;
    const ids = new Set(current.lotId === lotId ? current.ids : []);
    ids.add(playerId);
    fullPassedRef.current = { lotId, ids };
    setFullPassed(fullPassedRef.current);
  }, []);

  const applySnapshot = useCallback(
    (raw: AuctionSnapshot, changes: AuctionSocketChange[] = []) => {
      // Ignore anything that is not a whole snapshot rather than rendering it.
      if (!raw || !Array.isArray(raw.participants)) {
        return;
      }
      const next = normalizeAuctionSnapshot(raw);
      if (roomId && next.room_id !== roomId) {
        return;
      }

      const current = snapshotRef.current;
      if (
        current &&
        current.auction_id === next.auction_id &&
        next.auction_revision < current.auction_revision
      ) {
        return;
      }
      const sameLot =
        current?.current_lot?.lot_id === next.current_lot?.lot_id &&
        next.current_lot !== null;
      const nextPassed = sameLot ? new Set(passedRef.current) : new Set<string>();

      for (const change of changes) {
        if (change.lot_id && change.lot_id !== next.current_lot?.lot_id) {
          continue;
        }
        if (
          change.type === "auction.participant_passed" &&
          change.bid_sequence === FULL_PASS_SEQUENCE &&
          change.lot_id &&
          typeof change.player_id === "string"
        ) {
          addFullPass(change.lot_id, change.player_id);
        }
        if (change.type === "auction.bid_accepted") {
          nextPassed.clear();
        } else if (
          change.type === "auction.participant_passed" &&
          typeof change.player_id === "string"
        ) {
          nextPassed.add(change.player_id);
        } else if (
          change.type === "auction.lot_opened" ||
          change.type === "auction.lot_awarded" ||
          change.type === "auction.lot_unsold" ||
          change.type === "auction.lot_voided"
        ) {
          nextPassed.clear();
        }
      }

      // A new bid reopens ordinary passes, never complete ones.
      if (next.current_lot?.lot_id === fullPassedRef.current.lotId) {
        fullPassedRef.current.ids.forEach((id) => nextPassed.add(id));
      }

      snapshotRef.current = next;
      setSnapshot(next);
      setPassedIds(nextPassed);
    },
    [addFullPass, roomId, setPassedIds],
  );

  const restorePassedState = useCallback(
    async (current: AuctionSnapshot, requestSignal?: AbortSignal) => {
      const lot = current.current_lot;
      if (!roomCode || !credential || !lot) {
        setPassedIds(new Set());
        return;
      }
      const history = await fetchAuctionHistory(
        roomCode,
        credential,
        Math.max(0, current.last_action_sequence - 200),
        requestSignal,
      );
      if (history.auction_id !== current.auction_id) {
        return;
      }
      const next = new Set<string>();
      for (const item of history.items) {
        if (item.lot_id !== lot.lot_id) {
          continue;
        }
        if (
          item.type === "pass_recorded" &&
          item.actor_player_id &&
          item.details?.bid_sequence === FULL_PASS_SEQUENCE
        ) {
          addFullPass(lot.lot_id, item.actor_player_id);
        }
        if (item.type === "pass_recorded" && item.actor_player_id) {
          next.add(item.actor_player_id);
        } else if (item.type === "bid_accepted") {
          next.clear();
        }
      }
      if (fullPassedRef.current.lotId === lot.lot_id) {
        fullPassedRef.current.ids.forEach((id) => next.add(id));
      }
      if (
        snapshotRef.current?.auction_id === current.auction_id &&
        snapshotRef.current.auction_revision === current.auction_revision
      ) {
        setPassedIds(next);
      }
    },
    [addFullPass, credential, roomCode, setPassedIds],
  );

  const synchronize = useCallback(
    async (restorePasses: boolean) => {
      if (!roomCode || !credential) {
        return;
      }
      const next = await fetchAuctionSnapshot(roomCode, credential);
      if (!isAuctionSnapshot(next)) {
        throw new Error("The server returned an invalid auction snapshot.");
      }
      applySnapshot(next);
      if (restorePasses) {
        await restorePassedState(next);
      }
    },
    [applySnapshot, credential, restorePassedState, roomCode],
  );

  const refreshSnapshot = useCallback(async () => {
    setError(null);
    try {
      await synchronize(true);
    } catch (caught: unknown) {
      if (caught instanceof AuctionApiError && caught.code === "AUCTION_NOT_FOUND") {
        snapshotRef.current = null;
        setSnapshot(null);
        setPassedIds(new Set());
        return;
      }
      setError(errorMessage(caught));
    }
  }, [setPassedIds, synchronize]);

  useEffect(() => {
    setPassedIds(new Set());
    requestKeysRef.current.clear();
    uncertainRequestRef.current = null;
    setUncertain(false);
    setError(null);

    if (!roomCode || !credential || roomStatus !== "initialized") {
      snapshotRef.current = null;
      setSnapshot(null);
      setLoading(false);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    fetchAuctionSnapshot(roomCode, credential, controller.signal)
      .then(async (next) => {
        if (!isAuctionSnapshot(next)) {
          throw new Error("The server returned an invalid auction snapshot.");
        }
        applySnapshot(next);
        await restorePassedState(next, controller.signal);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) {
          return;
        }
        if (caught instanceof AuctionApiError && caught.code === "AUCTION_NOT_FOUND") {
          snapshotRef.current = null;
          setSnapshot(null);
          setPassedIds(new Set());
          return;
        }
        setError(errorMessage(caught));
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [
    applySnapshot,
    credential,
    roomCode,
    roomStatus,
    restorePassedState,
    setPassedIds,
  ]);

  const runMutation = useCallback(
    async (
      signature: string,
      send: (idempotencyKey: string) => Promise<AuctionSnapshot>,
    ) => {
      if (busyRef.current) {
        return;
      }
      busyRef.current = true;
      setBusy(true);
      setError(null);

      let idempotencyKey = requestKeysRef.current.get(signature);
      let requestStarted = false;
      try {
        idempotencyKey ??= makeIdempotencyKey();
        requestKeysRef.current.set(signature, idempotencyKey);
        requestStarted = true;
        const next = await send(idempotencyKey);
        applySnapshot(next);
        requestKeysRef.current.delete(signature);
        uncertainRequestRef.current = null;
        setUncertain(false);
      } catch (caught: unknown) {
        if (caught instanceof AuctionApiError) {
          if (caught.snapshot) {
            applySnapshot(caught.snapshot);
          }
          requestKeysRef.current.delete(signature);
          uncertainRequestRef.current = null;
          setUncertain(false);
          setError(caught.message);
        } else if (!requestStarted) {
          setError(errorMessage(caught));
        } else {
          uncertainRequestRef.current = { signature, send };
          setUncertain(true);
          try {
            await synchronize(true);
            setError(
              "The request result is uncertain. Auction state was refreshed; retry the same request to confirm it.",
            );
          } catch (syncError: unknown) {
            setError(
              `The request result is uncertain, and the latest auction state could not be loaded: ${errorMessage(syncError)}`,
            );
          }
        }
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [applySnapshot, synchronize],
  );

  const createAuction = useCallback(() => {
    if (!roomCode || !credential) {
      return Promise.resolve();
    }
    return runMutation("create", (key) =>
      createAuctionRequest(roomCode, credential, key),
    );
  }, [credential, roomCode, runMutation]);

  const startAuction = useCallback(() => {
    const current = snapshotRef.current;
    if (!roomCode || !credential || !current) {
      return Promise.resolve();
    }
    const signature = `start:${current.auction_revision}`;
    return runMutation(signature, (key) =>
      startAuctionRequest(roomCode, credential, current.auction_revision, key),
    );
  }, [credential, roomCode, runMutation]);

  const submitBid = useCallback(
    (lotId: string, amount: number) => {
      const current = snapshotRef.current;
      if (!roomCode || !credential || !current) {
        return Promise.resolve();
      }
      const payload = {
        lot_id: lotId,
        amount,
        expected_auction_revision: current.auction_revision,
      };
      return runMutation(`bid:${JSON.stringify(payload)}`, async (key) => {
        const result = await submitAuctionBidRequest(
          roomCode,
          credential,
          payload,
          key,
        );
        return result.snapshot;
      });
    },
    [credential, roomCode, runMutation],
  );

  const pass = useCallback(
    (lotId: string, full?: boolean) => {
      const current = snapshotRef.current;
      if (!roomCode || !credential || !current) {
        return Promise.resolve();
      }
      const payload = {
        lot_id: lotId,
        expected_auction_revision: current.auction_revision,
        ...(full ? { full: true } : {}),
      };
      return runMutation(`pass:${JSON.stringify(payload)}`, async (key) => {
        const result = await passAuctionLotRequest(
          roomCode,
          credential,
          payload,
          key,
        );
        if (session?.playerId) {
          const passed = new Set(passedRef.current);
          passed.add(session.playerId);
          setPassedIds(passed);
          if (full) {
            addFullPass(lotId, session.playerId);
          }
        }
        return result.snapshot;
      });
    },
    [addFullPass, credential, roomCode, runMutation, session?.playerId, setPassedIds],
  );

  const retryUncertainRequest = useCallback(() => {
    const pending = uncertainRequestRef.current;
    if (!pending) {
      return Promise.resolve();
    }
    return runMutation(pending.signature, pending.send);
  }, [runMutation]);

  const handleSocketEvent = useCallback(
    async (raw: unknown) => {
      if (!isAuctionSocketEvent(raw)) {
        setError("The room sent an invalid auction update. Refreshing auction state.");
        try {
          await synchronize(true);
        } catch (caught: unknown) {
          setError(`Auction resynchronization failed: ${errorMessage(caught)}`);
        }
        return;
      }
      if (raw.room_id !== roomId || raw.payload.snapshot.room_id !== roomId) {
        return;
      }
      if (
        raw.auction_id !== raw.payload.snapshot.auction_id ||
        raw.auction_revision !== raw.payload.snapshot.auction_revision
      ) {
        setError("The room sent a mismatched auction update. Refreshing auction state.");
        try {
          await synchronize(true);
        } catch (caught: unknown) {
          setError(`Auction resynchronization failed: ${errorMessage(caught)}`);
        }
        return;
      }

      if (seenEventIdsRef.current.has(raw.event_id)) {
        return;
      }
      seenEventIdsRef.current.add(raw.event_id);
      if (seenEventIdsRef.current.size > 256) {
        const oldest = seenEventIdsRef.current.values().next().value as
          | string
          | undefined;
        if (oldest) {
          seenEventIdsRef.current.delete(oldest);
        }
      }

      const current = snapshotRef.current;
      if (current && current.auction_id !== raw.auction_id) {
        return;
      }
      if (current && raw.auction_revision <= current.auction_revision) {
        return;
      }
      const changes = raw.payload.changes ?? [];
      applySnapshot(raw.payload.snapshot, changes);
      if (raw.event_type === "auction.snapshot") {
        try {
          await restorePassedState(raw.payload.snapshot);
        } catch (caught: unknown) {
          setError(`PASS state could not be restored: ${errorMessage(caught)}`);
        }
      }
    },
    [applySnapshot, restorePassedState, roomId, synchronize],
  );

  const clearError = useCallback(() => setError(null), []);

  return {
    snapshot,
    loading,
    busy,
    error,
    uncertain,
    passedPlayerIds,
    fullPassedPlayerIds: fullPassed.lotId === snapshot?.current_lot?.lot_id ? fullPassed.ids : undefined,
    clearError,
    refreshSnapshot,
    createAuction,
    startAuction,
    submitBid,
    pass,
    retryUncertainRequest,
    handleSocketEvent,
  };
}
