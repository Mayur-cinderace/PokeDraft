import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchCurrentValuation, fetchValuations } from "../../api/valuationClient";
import { Button } from "../../design-system/components/Button";
import { Card } from "../../design-system/components/Card";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import type { PokemonValuationItem, ValuationVersionInfo } from "../../types/valuation";

export function ValuationExplorer() {
  const [version, setVersion] = useState<ValuationVersionInfo | null>(null);
  const [items, setItems] = useState<PokemonValuationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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

    fetchValuations({ search, status: statusFilter || undefined, page }, controller.signal)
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
  }, [search, statusFilter, page]);

  const totalPages = Math.max(1, Math.ceil(total / 24));

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold">Valuation Explorer</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              {version
                ? `Formula ${version.formula_version} • ${version.ruleset} • ${version.valued_count} valued • ${version.insufficient_data_count} insufficient data`
                : "Inspect dynamic base bids, midrank percentiles, and metric coverage."}
            </p>
          </div>
          <div className="tabular-nums text-xs text-[var(--text-muted)]">{total} entries</div>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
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
              className="w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] py-2 pr-3 pl-9 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
            />
          </label>

          <select
            value={statusFilter}
            onChange={(e) => {
              setPage(1);
              setStatusFilter(e.target.value);
            }}
            aria-label="Filter by valuation status"
            className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-2 text-sm text-[var(--text-primary)]"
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
        <StateBanner state="empty" title="No valuations match your filters" />
      )}

      {!loading && !error && items.length > 0 && (
        <>
          <Card>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
                  <tr>
                    <th className="py-2 pr-3">Pokémon</th>
                    <th className="py-2 pr-3">Types</th>
                    <th className="py-2 pr-3">Base Bid</th>
                    <th className="py-2 pr-3">Score</th>
                    <th className="py-2 pr-3">Percentile</th>
                    <th className="py-2 pr-3">Coverage</th>
                    <th className="py-2 pr-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {items.map((item) => (
                    <tr key={item.pokemon_id}>
                      <td className="py-2.5 pr-3 font-semibold text-[var(--text-primary)]">
                        {item.display_name}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex flex-wrap gap-1">
                          {item.types.map((t) => (
                            <TypeBadge key={t} type={t} />
                          ))}
                        </div>
                      </td>
                      <td className="tabular-nums py-2.5 pr-3 font-bold text-emerald-300">
                        {item.base_bid !== null ? `${item.base_bid} cr` : "—"}
                      </td>
                      <td className="tabular-nums py-2.5 pr-3">
                        {item.score !== null ? Number(item.score).toFixed(3) : "—"}
                      </td>
                      <td className="tabular-nums py-2.5 pr-3">
                        {item.percentile !== null
                          ? `${(Number(item.percentile) * 100).toFixed(1)}%`
                          : "—"}
                      </td>
                      <td className="tabular-nums py-2.5 pr-3">
                        {item.data_coverage.available_count}/{item.data_coverage.total_count}
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusPill
                          kind={item.status === "valued" ? "connected" : "unavailable"}
                          label={item.status}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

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
    </div>
  );
}
