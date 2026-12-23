import { Search, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchCurrentDataset, fetchPokemonList } from "../../api/pokemonClient";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import { POKEMON_TYPE_KEYS } from "../../design-system/types";
import type { DatasetVersionSummary, PokemonSummary } from "../../types/pokemon";
import { PokemonDetailModal } from "./PokemonDetailModal";

export function PokemonCatalog() {
  const [dataset, setDataset] = useState<DatasetVersionSummary | null>(null);
  const [items, setItems] = useState<PokemonSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [eligibleOnly, setEligibleOnly] = useState(true);
  const [confidence, setConfidence] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchCurrentDataset(controller.signal)
      .then(setDataset)
      .catch(() => {
        /* handled by catalog fetch */
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    fetchPokemonList(
      {
        search,
        type: typeFilter || undefined,
        eligibleOnly,
        confidence: confidence || undefined,
        page,
        pageSize: 24,
      },
      controller.signal,
    )
      .then((res) => {
        setItems(res.items ?? []);
        setTotal(res.total ?? 0);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if ((err as Error).name !== "AbortError") {
          setError("Failed to load Pokémon catalog.");
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [search, typeFilter, eligibleOnly, confidence, page]);

  const totalPages = Math.max(1, Math.ceil(total / 24));

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold">Pokémon Data Explorer</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              {dataset
                ? `Dataset v${dataset.version} • ${dataset.pokemon_forms_count} forms • ${dataset.eligible_forms_count} M-D eligible • ${dataset.mega_evolutions_count} Megas`
                : "Browse reference forms, Mega Evolutions, and Regulation M-D eligibility."}
            </p>
          </div>
          <div className="tabular-nums text-xs text-[var(--text-muted)]">{total} results</div>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="relative flex items-center">
            <Search className="pointer-events-none absolute left-3 h-4 w-4 text-[var(--text-muted)]" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setPage(1);
                setSearch(e.target.value);
              }}
              placeholder="Search Pokémon or Mega..."
              aria-label="Search Pokémon"
              className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] py-2 pr-3 pl-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
            />
          </label>

          <select
            value={typeFilter}
            onChange={(e) => {
              setPage(1);
              setTypeFilter(e.target.value);
            }}
            aria-label="Filter by type"
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Types</option>
            {POKEMON_TYPE_KEYS.map((t) => (
              <option key={t} value={t}>
                {t.charAt(0).toUpperCase() + t.slice(1)}
              </option>
            ))}
          </select>

          <select
            value={confidence}
            onChange={(e) => {
              setPage(1);
              setConfidence(e.target.value);
            }}
            aria-label="Filter by eligibility confidence"
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Confidences</option>
            <option value="confirmed">Confirmed</option>
            <option value="inferred">Inferred</option>
            <option value="unverified">Unverified</option>
          </select>

          <label className="flex items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm">
            <input
              type="checkbox"
              checked={eligibleOnly}
              onChange={(e) => {
                setPage(1);
                setEligibleOnly(e.target.checked);
              }}
            />
            <span>M-D Eligible Only</span>
          </label>
        </div>
      </Card>

      {loading && <StateBanner state="loading" title="Loading Pokémon catalog..." />}
      {error && <StateBanner state="error" title={error} />}
      {!loading && !error && items.length === 0 && (
        <StateBanner
          state="empty"
          title="No Pokémon match your filters"
          description="Try clearing your search or type filter."
        />
      )}

      {!loading && !error && items.length > 0 && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
            {items.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setSelectedId(p.id)}
                className="flex flex-col rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-left transition-colors hover:border-sky-400/60"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="tabular-nums text-xs text-[var(--text-muted)]">
                    #{p.national_dex_number}
                  </span>
                  {p.category === "mega" && (
                    <span className="rounded bg-purple-500/20 px-1.5 py-0.5 text-[10px] font-bold uppercase text-purple-300">
                      Mega
                    </span>
                  )}
                </div>

                <div className="my-3 flex h-28 items-center justify-center rounded-lg bg-[var(--bg-elevated)] p-2">
                  {p.official_artwork_url ? (
                    <img
                      src={p.official_artwork_url}
                      alt={p.display_name}
                      loading="lazy"
                      className="h-full w-full object-contain"
                    />
                  ) : (
                    <Sparkles className="h-8 w-8 text-[var(--text-muted)]" aria-label="No artwork" />
                  )}
                </div>

                <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                  {p.display_name}
                </h3>

                <div className="mt-2 flex flex-wrap gap-1.5">
                  {p.types.map((t) => (
                    <TypeBadge key={t} type={t} />
                  ))}
                </div>

                <div className="mt-3 pt-2">
                  {p.eligibility ? (
                    <StatusPill
                      kind={
                        p.eligibility.confidence === "confirmed"
                          ? "connected"
                          : p.eligibility.confidence === "inferred"
                            ? "reconnecting"
                            : "unavailable"
                      }
                      label={p.eligibility.confidence}
                    />
                  ) : (
                    <StatusPill kind="unavailable" label="not eligible" />
                  )}
                </div>
              </button>
            ))}
          </div>

          <div className="flex items-center justify-between">
            <Button
              variant="secondary"
              disabled={page <= 1}
              onClick={() => setPage((prev) => Math.max(1, prev - 1))}
            >
              Previous
            </Button>
            <span className="tabular-nums text-xs text-[var(--text-secondary)]">
              Page {page} of {totalPages}
            </span>
            <Button
              variant="secondary"
              disabled={page >= totalPages}
              onClick={() => setPage((prev) => Math.min(totalPages, prev + 1))}
            >
              Next
            </Button>
          </div>
        </>
      )}

      {selectedId && (
        <PokemonDetailModal
          pokemonId={selectedId}
          onSelectPokemon={(id) => setSelectedId(id)}
          onClose={() => setSelectedId(null)}
        />
      )}
    </div>
  );
}
