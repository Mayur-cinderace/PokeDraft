import { ChevronLeft, ChevronRight, RotateCcw, Search, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchCurrentDataset, fetchPokemonList } from "../../api/pokemonClient";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import { POKEMON_TYPE_KEYS, POKEMON_TYPES } from "../../design-system/types";
import type { DatasetVersionSummary, PokemonSummary } from "../../types/pokemon";
import { PokemonDetailModal } from "./PokemonDetailModal";

const PAGE_SIZE = 24;

function PokemonCardItem({
  pokemon,
  onSelect,
}: {
  pokemon: PokemonSummary;
  onSelect: (id: string) => void;
}) {
  const [imgError, setImgError] = useState(false);
  const primaryType = pokemon.types[0];
  const accentBorder = primaryType ? POKEMON_TYPES[primaryType]?.borderVar : "var(--border-subtle)";

  return (
    <button
      type="button"
      onClick={() => onSelect(pokemon.id)}
      className="card-interactive group flex cursor-pointer flex-col rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 text-left hover:border-[#f5c518]/60"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="tabular-nums text-[11px] font-semibold text-[var(--text-muted)]">
          #{String(pokemon.national_dex_number).padStart(3, "0")}
        </span>
        {pokemon.category === "mega" && (
          <span className="rounded border border-purple-400/40 bg-purple-500/15 px-1.5 py-0.5 text-[10px] font-bold tracking-wider text-purple-200 uppercase">
            Mega
          </span>
        )}
      </div>

      <div
        className="my-2.5 flex h-28 items-center justify-center rounded-lg border border-white/5 bg-[#0e1324] p-2"
        style={{ borderBottomColor: accentBorder, borderBottomWidth: "2px" }}
      >
        {pokemon.official_artwork_url && !imgError ? (
          <img
            src={pokemon.official_artwork_url}
            alt={pokemon.display_name}
            loading="lazy"
            decoding="async"
            onError={() => setImgError(true)}
            className="h-full w-full object-contain"
          />
        ) : (
          <Sparkles className="h-7 w-7 text-[var(--text-muted)]" aria-label="No artwork" />
        )}
      </div>

      <h3 className="truncate text-sm font-bold text-[var(--text-primary)] group-hover:text-[#ffd84d]">
        {pokemon.display_name}
      </h3>

      <div className="mt-1.5 flex flex-wrap gap-1">
        {pokemon.types.map((t) => (
          <TypeBadge key={t} type={t} />
        ))}
      </div>

      <div className="mt-auto pt-2.5">
        {pokemon.eligibility ? (
          <StatusPill
            kind={
              pokemon.eligibility.confidence === "confirmed"
                ? "connected"
                : pokemon.eligibility.confidence === "inferred"
                  ? "reconnecting"
                  : "unavailable"
            }
            label={pokemon.eligibility.confidence}
          />
        ) : (
          <StatusPill kind="unavailable" label="not eligible" />
        )}
      </div>
    </button>
  );
}

export function PokemonCatalog() {
  const [dataset, setDataset] = useState<DatasetVersionSummary | null>(null);
  const [items, setItems] = useState<PokemonSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [eligibleOnly, setEligibleOnly] = useState(true);
  const [confidence, setConfidence] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [search]);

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
        search: debouncedSearch,
        type: typeFilter || undefined,
        eligibleOnly,
        confidence: confidence || undefined,
        page,
        pageSize: PAGE_SIZE,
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
  }, [debouncedSearch, typeFilter, eligibleOnly, confidence, page]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const hasFilters = Boolean(search.trim() || typeFilter || confidence || !eligibleOnly);

  const resetFilters = () => {
    setSearch("");
    setDebouncedSearch("");
    setTypeFilter("");
    setConfidence("");
    setEligibleOnly(true);
    setPage(1);
  };

  const changePage = (nextPage: number) => {
    setPage(nextPage);
    if (typeof window !== "undefined" && typeof window.scrollTo === "function") {
      window.scrollTo({ top: 0, behavior: "auto" });
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold">Pokémon Catalog</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              {dataset
                ? `Dataset v${dataset.version} · ${dataset.pokemon_forms_count} forms · ${dataset.eligible_forms_count} M-D eligible · ${dataset.mega_evolutions_count} Megas`
                : "Browse reference forms, Mega Evolutions, and Regulation M-D eligibility."}
            </p>
          </div>
          <div className="flex items-center gap-2">
            {hasFilters && (
              <Button variant="ghost" onClick={resetFilters} className="px-2.5 py-1 text-xs">
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Reset
              </Button>
            )}
            <span className="tabular-nums rounded-md border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-1 text-xs font-semibold text-[var(--text-secondary)]">
              {total} results
            </span>
          </div>
        </div>

        <div className="mt-3.5 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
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
              className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] py-1.5 pr-3 pl-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
            />
          </label>

          <select
            value={typeFilter}
            onChange={(e) => {
              setPage(1);
              setTypeFilter(e.target.value);
            }}
            aria-label="Filter by type"
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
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
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Confidences</option>
            <option value="confirmed">Confirmed</option>
            <option value="inferred">Inferred</option>
            <option value="unverified">Unverified</option>
          </select>

          <label className="flex min-h-[2.5rem] cursor-pointer items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 text-sm">
            <input
              type="checkbox"
              checked={eligibleOnly}
              onChange={(e) => {
                setPage(1);
                setEligibleOnly(e.target.checked);
              }}
              className="h-4 w-4 accent-[#f5c518]"
            />
            <span className="font-medium">M-D Eligible Only</span>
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
          action={
            hasFilters ? (
              <Button variant="secondary" onClick={resetFilters}>
                Reset filters
              </Button>
            ) : undefined
          }
        />
      )}

      {!loading && !error && items.length > 0 && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4">
            {items.map((p) => (
              <PokemonCardItem key={p.id} pokemon={p} onSelect={setSelectedId} />
            ))}
          </div>

          <div className="flex items-center justify-between pt-1">
            <Button
              variant="secondary"
              disabled={page <= 1}
              onClick={() => changePage(Math.max(1, page - 1))}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
              Previous
            </Button>
            <span className="tabular-nums text-xs font-semibold text-[var(--text-secondary)]">
              Page {page} of {totalPages}
            </span>
            <Button
              variant="secondary"
              disabled={page >= totalPages}
              onClick={() => changePage(Math.min(totalPages, page + 1))}
            >
              Next
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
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
