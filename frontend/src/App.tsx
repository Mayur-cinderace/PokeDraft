import { Volume2, VolumeX } from "lucide-react";
import { useState } from "react";
import { PokemonCatalog } from "./components/pokemon/PokemonCatalog";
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

export default function App() {
  const { status } = useBackendHealth();
  const [muted, setMuted] = useState(false);
  useBackgroundMusic(muted);
  const [activeTab, setActiveTab] = useState<
    "catalog" | "valuations" | "rooms" | "design-system"
  >("catalog");

  const healthLabel =
    status === "loading"
      ? "Checking Backend..."
      : status === "connected"
        ? "Backend Connected"
        : "Backend Unavailable";

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <header className="border-b-4 border-black/60 bg-[#d92d3a] [&_p]:text-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-4">
          <div className="flex items-center gap-3">
            <div
              aria-hidden="true"
              className="h-11 w-11 rounded-full border-[3px] border-slate-900 bg-[radial-gradient(circle,white_0_5px,#0f172a_6px_9px,transparent_10px),linear-gradient(#ff5a65_0_45%,#0f172a_45%_55%,white_55%)]"
            />
            <div>
              <h1 className="text-2xl font-bold text-white">PokéDraft</h1>
              <p className="text-xs text-[var(--text-muted)]">
                Multiplayer Pokémon auction drafting
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2 rounded-3xl bg-[var(--bg-canvas)] p-2">
            <Button
              variant={activeTab === "catalog" ? "primary" : "ghost"}
              onClick={() => setActiveTab("catalog")}
            >
              Pokémon Catalog
            </Button>
            <Button
              variant={activeTab === "valuations" ? "primary" : "ghost"}
              onClick={() => setActiveTab("valuations")}
            >
              Valuations
            </Button>
            <Button
              variant={activeTab === "rooms" ? "primary" : "ghost"}
              onClick={() => setActiveTab("rooms")}
            >
              Room Lobby
            </Button>
            <Button
              variant={activeTab === "design-system" ? "primary" : "ghost"}
              onClick={() => setActiveTab("design-system")}
            >
              Design System
            </Button>
            <StatusPill kind={status} label={healthLabel} />
            <Button
              variant="ghost"
              aria-label={muted ? "Unmute music" : "Mute music"}
              onClick={() => setMuted((prev) => !prev)}
            >
              {muted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
              <span className="hidden sm:inline">{muted ? "Music off" : "Music on"}</span>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
        {status === "unavailable" && (
          <StateBanner
            state="disconnected"
            title="Backend API is currently unavailable"
            description="Retrying automatically every 5 seconds. Verify FastAPI and PostgreSQL are running."
          />
        )}

        {activeTab === "catalog" && <PokemonCatalog />}
        {activeTab === "valuations" && <ValuationExplorer />}
        <div hidden={activeTab !== "rooms"}>
          <RoomLobby />
        </div>
        {activeTab === "design-system" && (
          <>
            <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <h2 className="text-base font-semibold">18 Pokémon Type Tokens</h2>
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
            <h2 className="text-base font-semibold">Participant &amp; Interactive Primitives</h2>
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

            <div className="mt-5 flex flex-wrap items-center gap-3">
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
          <h2 className="mb-4 text-base font-semibold">System State Banners</h2>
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
          </>
        )}
      </main>
    </div>
  );
}
