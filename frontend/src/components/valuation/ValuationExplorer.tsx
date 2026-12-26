import { ChevronLeft, ChevronRight, RotateCcw, Search, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchCurrentValuation, fetchValuations } from "../../api/valuationClient";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import type { PokemonValuationItem, ValuationVersionInfo } from "../../types/valuation";

function ArtworkThumb({ url, alt }: { url: string | null; alt: string }) {
  const [failed, setFailed] = useState(false);
  if (!url || failed) {
    return (
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)]">
        <Sparkles className="h-3.5 w-3.5 text-[var(--text-muted)]" aria-hidden="true" />
      </span>
    );
  }
  return (
    <img
      src={url}
      alt={alt}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className="h-8 w-8 shrink-0 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] object-contain p-0.5"
    />
  );
}

export function ValuationExplorer() {
  const [version, setVersion] = useState<ValuationVersionInfo | null>(null);
  const [items, setItems] = useState<PokemonValuationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();
    fetchCurrentValuation(controller.signal)
      .then(setVersion)
      .catch(() => {
        /* handled by list fetch */
      });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    fetchValuations(
      { search: debouncedSearch, status: statusFilter || undefined, page },
      controller.signal,
    )
      .then((res) => {
        setItems(res.items ?? []);
        setTotal(res.total ?? 0);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if ((err as Error).name !== "AbortError") {
          setError("Failed to load valuation snapshot.");
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [debouncedSearch, statusFilter, page]);

  const totalPages = Math.max(1, Math.ceil(total / 24));
  const hasFilters = Boolean(search.trim() || statusFilter);

  const resetFilters = () => {
    setSearch("");
    setDebouncedSearch("");
    setStatusFilter("");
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
            <h2 className="text-lg font-bold">Valuation Explorer</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              {version
                ? `Formula ${version.formula_version} · ${version.ruleset} · ${version.valued_count} valued · ${version.insufficient_data_count} insufficient data`
                : "Inspect dynamic base bids, midrank percentiles, and metric coverage."}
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
              {total} entries
            </span>
          </div>
        </div>

        <div className="mt-3.5 grid gap-2.5 sm:grid-cols-2">
          <label className="relative flex items-center">
            <Search className="pointer-events-none absolute left-3 h-4 w-4 text-[var(--text-muted)]" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setPage(1);
                setSearch(e.target.value);
              }}
              placeholder="Search valued Pokémon..."
              aria-label="Search valued Pokémon"
              className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] py-1.5 pr-3 pl-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
            />
          </label>

          <select
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
            aria-label="Filter by valuation status"
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Statuses</option>
            <option value="valued">Valued</option>
            <option value="insufficient_data">Insufficient Data</option>
          </select>
        </div>
      </Card>

      {loading && <StateBanner state="loading" title="Loading valuations..." />}
      {error && <StateBanner state="error" title={error} />}
      {!loading && !error && items.length === 0 && (
        <StateBanner
          state="empty"
          title="No valuations match your filters"
          action={
            hasFilters ? (
              <Button variant="secondary" onClick={resetFilters}>
                Clear filters
              </Button>
            ) : undefined
          }
        />
      )}

      {!loading && !error && items.length > 0 && (
        <>
          <div className="overflow-x-auto rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-semibold tracking-wider text-[var(--text-muted)] uppercase">
                <tr>
                  <th className="py-2.5 pr-3 pl-4">Pokémon</th>
                  <th className="py-2.5 pr-3">Types</th>
                  <th className="py-2.5 pr-3">Base Bid</th>
                  <th className="py-2.5 pr-3">Score</th>
                  <th className="py-2.5 pr-3">Percentile</th>
                  <th className="py-2.5 pr-3">Coverage</th>
                  <th className="py-2.5 pr-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {items.map((item) => {
                  const pct = item.percentile !== null ? Number(item.percentile) * 100 : null;
                  return (
                    <tr key={item.pokemon_id} className="hover:bg-[var(--bg-elevated)]/50">
                      <td className="py-2.5 pr-3 pl-4">
                        <div className="flex items-center gap-2.5">
                          <ArtworkThumb url={item.official_artwork_url} alt={item.display_name} />
                          <div>
                            <p className="font-bold text-[var(--text-primary)]">
                              {item.display_name}
                            </p>
                            <p className="tabular-nums text-[10px] text-[var(--text-muted)]">
                              #{item.national_dex_number}
                            </p>
                          </div>
                        </div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex flex-wrap gap-1">
                          {item.types.map((t) => (
                            <TypeBadge key={t} type={t} />
                          ))}
                        </div>
                      </td>
                      <td className="tabular-nums py-2.5 pr-3 text-sm font-bold text-emerald-300">
                        {item.base_bid !== null ? `${item.base_bid} cr` : "—"}
                      </td>
                      <td className="tabular-nums py-2.5 pr-3 font-medium text-[var(--text-secondary)]">
                        {item.score !== null ? Number(item.score).toFixed(3) : "—"}
                      </td>
                      <td className="py-2.5 pr-3">
                        {pct !== null ? (
                          <div className="flex items-center gap-2">
                            <div className="hidden h-1.5 w-14 overflow-hidden rounded-full bg-[var(--bg-elevated)] sm:block">
                              <div
                                className="h-full rounded-full bg-[var(--accent-gold)]"
                                style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                              />
                            </div>
                            <span className="tabular-nums font-semibold">
                              {pct.toFixed(1)}%
                            </span>
                          </div>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="tabular-nums py-2.5 pr-3">
                        <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-inset)] px-2 py-0.5 font-semibold text-[var(--text-secondary)]">
                          {item.data_coverage.available_count}/{item.data_coverage.total_count}
                        </span>
                      </td>
                      <td className="py-2.5 pr-4">
                        <StatusPill
                          kind={item.status === "valued" ? "connected" : "unavailable"}
                          label={item.status}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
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
    </div>
  );
}
