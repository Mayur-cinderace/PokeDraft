# Room and auction lifecycle

1. A player creates a room or joins an open room. The server assigns the seat, host, and
   reconnect credential.
2. Connected players may configure the lobby roster. The host initializes the room, which
   locks the roster.
3. The host creates an auction from the current valuation snapshot and starts it. The
   server grants each participant 1,000 credits and opens one timed lot at a time.
4. Each bid is revalidated against the current auction revision, room presence, lot deadline,
   available credits, roster capacity, and minimum completion reserve. The minimum opening
   bid is 10 credits; bids use increments of five.
5. When a lot expires, the server settles its accepted leader or records an unsold lot, then
   advances the persisted pool. Unsuccessful items may be retried within the configured
   auction rules.
6. When all applicable rosters are complete, the auction completes. If the available pool
   is exhausted first, the auction is marked incomplete while preserving settled purchases.

WebSocket snapshots may skip revision numbers when they combine committed updates. Clients
apply the latest authoritative snapshot and do not interpret every revision gap as data loss.
Presence leases, reconnect grace, auction deadlines, and settlement use PostgreSQL time/state.

Reconnecting is supported while the client still has its credential. The browser warns before
leaving an active room, but credentials are intentionally not persisted in browser storage;
refreshing or closing the page can therefore forfeit the seat after the grace period.
