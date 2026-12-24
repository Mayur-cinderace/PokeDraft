# Known limitations

- Reconnect credentials remain in memory only. A browser refresh or close loses the local
  credential; the server eventually expires the disconnected seat after the reconnect grace
  period. A before-unload warning reduces accidental loss but does not enable recovery.
- The valuation dataset may have incomplete competitive data. Forms without sufficient
  valuation evidence use the 10-credit opening floor; inspect coverage before a live draft.
- AI strategy weights are initial values, abilities and moves are not evaluated, and an
  AI-only auction still uses the normal lot timer.
- Rate limits use the peer address exposed by the ASGI server. Reverse proxies must be
  configured to trust only known proxy addresses; otherwise clients may be grouped under the
  proxy address or forwarded addresses may be spoofed. Address-based counters are retained
  for at most 24 hours.
- Browser/mobile behavior, Docker startup, and multi-process deployment require deployment-
  specific verification beyond the automated test suite.
