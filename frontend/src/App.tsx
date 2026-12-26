import { useState } from "react";
import { PokemonCatalog } from "./components/pokemon/PokemonCatalog";
import { ErrorBoundary } from "./design-system/components/ErrorBoundary";
import { MusicControl } from "./design-system/components/MusicControl";
import { RandomBattle } from "./components/random/RandomBattle";
import { RoomLobby } from "./components/room/RoomLobby";
import { ValuationExplorer } from "./components/valuation/ValuationExplorer";
import { Button } from "./design-system/components/Button";
import { Card } from "./design-system/components/Card";
import { StateBanner } from "./design-system/components/StateBanner";
import { StatusPill } from "./design-system/components/StatusPill";
import { TypeBadge } from "./design-system/components/TypeBadge";
import { POKEMON_TYPE_KEYS } from "./design-system/types";
import { useBackgroundMusic } from "./hooks/useBackgroundMusic";
import { useBackendHealth } from "./hooks/useBackendHealth";

type TabId = "catalog" | "valuations" | "rooms" | "random" | "design-system";

const NAV_TABS: { id: TabId; label: string }[] = [
  { id: "catalog", label: "Pokémon Catalog" },
  { id: "valuations", label: "Valuations" },
  { id: "rooms", label: "Room Lobby" },
  { id: "random", label: "Random Battle" },
  { id: "design-system", label: "Design System" },
];

export default function App() {
  const { status } = useBackendHealth();
  useBackgroundMusic();
  // An invite link (?room=CODE) goes straight to the lobby.
  const [activeTab, setTab] = useState<TabId>(() =>
    // #random keeps a refresh on the random battle, so it can resume.
    window.location.hash === "#random"
      ? "random"
      : new URLSearchParams(window.location.search).has("room")
        ? "rooms"
        : "catalog",
  );
  const setActiveTab = (id: TabId) => {
    setTab(id);
    const { pathname, search } = window.location;
    window.history.replaceState(null, "", `${pathname}${search}${id === "random" ? "#random" : ""}`);
  };

  const healthLabel =
    status === "loading"
      ? "Checking Backend..."
      : status === "connected"
        ? "Backend Connected"
        : "Backend Unavailable";

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <header className="sticky top-0 z-40 border-b border-[var(--border-subtle)] bg-[var(--bg-canvas)]/85 backdrop-blur-xl">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div
              aria-hidden="true"
              className="h-9 w-9 shrink-0 rounded-full border-2 border-[#0b0e1a] bg-[radial-gradient(circle,white_0_4px,#0b0e1a_4.5px_7px,transparent_7.5px),linear-gradient(#ef4444_0_44%,#0b0e1a_44%_56%,#f8fafc_56%)]"
            />
            <div className="leading-tight">
              <h1 className="text-xl font-bold tracking-tight text-white">PokéDraft</h1>
              <p className="hidden text-[11px] text-[var(--text-secondary)] sm:block">
                Competitive Pokémon Auction
              </p>
            </div>
          </div>

          <nav
            aria-label="Primary navigation"
            className="order-3 flex w-full items-center gap-1 overflow-x-auto rounded-full border border-[var(--border-subtle)] bg-[var(--bg-inset)] p-1 sm:order-2 sm:w-auto"
          >
            {NAV_TABS.map(({ id, label }) => {
              const isActive = activeTab === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveTab(id)}
                  aria-current={isActive ? "page" : undefined}
                  className={`shrink-0 cursor-pointer rounded-full px-4 py-1.5 text-xs font-semibold transition-colors sm:text-sm ${
                    isActive
                      ? "bg-[var(--accent-gold)] text-[var(--ink)]"
                      : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {label}
                </button>
              );
            })}
          </nav>

          <div className="order-2 flex items-center gap-2 sm:order-3">
            <StatusPill kind={status} label={healthLabel} />
            <MusicControl />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-5 px-4 py-5 sm:px-6 sm:py-6">
        {status === "unavailable" && (
          <StateBanner
            state="disconnected"
            title="Backend API is currently unavailable"
            description="Retrying automatically every 5 seconds. Verify FastAPI and PostgreSQL are running."
          />
        )}

        {activeTab === "catalog" && <PokemonCatalog />}
        {activeTab === "valuations" && <ValuationExplorer />}
        {activeTab === "random" && <RandomBattle />}
        <div hidden={activeTab !== "rooms"}>
          <ErrorBoundary>
            <RoomLobby />
          </ErrorBoundary>
        </div>
        {activeTab === "design-system" && (
          <div className="space-y-5">
            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <h2 className="text-base font-bold">18 Pokémon Type Tokens</h2>
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  Centralized CSS variables tuned for WCAG AA contrast on dark surfaces.
                </p>
                <div className="mt-4 flex flex-wrap gap-2">
                  {POKEMON_TYPE_KEYS.map((typeKey) => (
                    <TypeBadge key={typeKey} type={typeKey} />
                  ))}
                </div>
              </Card>

              <Card accentType="dragon">
                <h2 className="text-base font-bold">Participant &amp; Interactive Primitives</h2>
                <p className="mt-1 text-xs text-[var(--text-secondary)]">
                  Semantic status pills, tabular numeric typography, and accessible button states.
                </p>

                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <StatusPill kind="human" />
                  <StatusPill kind="ai" />
                  <StatusPill kind="connected" />
                  <StatusPill kind="reconnecting" />
                  <StatusPill kind="unavailable" />
                </div>

                <div className="mt-5 flex flex-wrap items-center gap-2.5">
                  <Button variant="primary">Primary Action</Button>
                  <Button variant="secondary">Secondary</Button>
                  <Button variant="danger">Danger</Button>
                  <Button variant="primary" disabled>
                    Disabled
                  </Button>
                  <Button variant="secondary" loading>
                    Loading
                  </Button>
                </div>

                <div className="mt-5 flex items-baseline gap-6 border-t border-[var(--border-subtle)] pt-4">
                  <div>
                    <span className="block text-xs text-[var(--text-muted)]">Sample Timer</span>
                    <span className="tabular-nums text-2xl font-bold text-sky-300">00:60</span>
                  </div>
                  <div>
                    <span className="block text-xs text-[var(--text-muted)]">Starting Budget</span>
                    <span className="tabular-nums text-2xl font-bold text-emerald-300">1,000</span>
                  </div>
                </div>
              </Card>
            </div>

            <Card>
              <h2 className="mb-3 text-base font-bold">System State Banners</h2>
              <div className="grid gap-3 md:grid-cols-2">
                <StateBanner
                  state="loading"
                  title="Loading state"
                  description="Skeleton or pending async synchronization."
                />
                <StateBanner
                  state="empty"
                  title="Empty state"
                  description="No items present yet."
                />
                <StateBanner
                  state="error"
                  title="Error state"
                  description="Actionable error feedback without raw internals."
                />
                <StateBanner
                  state="disconnected"
                  title="Disconnected state"
                  description="Reconnecting automatically..."
                />
              </div>
            </Card>
          </div>
        )}
      </main>
    </div>
  );
}
