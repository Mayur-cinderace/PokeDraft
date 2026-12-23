import { Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchPokemonDetail } from "../../api/pokemonClient";
import { Button } from "../../design-system/components/Button";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import type { PokemonDetail } from "../../types/pokemon";

export interface PokemonDetailModalProps {
  pokemonId: string;
  onSelectPokemon: (id: string) => void;
  onClose: () => void;
}

function formatMetric(value: string | null): string {
  return value === null ? "N/A" : `${value}%`;
}

export function PokemonDetailModal({
  pokemonId,
  onSelectPokemon,
  onClose,
}: PokemonDetailModalProps) {
  const [detail, setDetail] = useState<PokemonDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [imgError, setImgError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    setImgError(false);

    fetchPokemonDetail(pokemonId, controller.signal)
      .then((data) => {
        setDetail(data);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if ((err as Error).name !== "AbortError") {
          setError("Unable to load Pokémon details.");
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [pokemonId]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Pokémon Details"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
    >
      <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-surface)] p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div>
            <h2 className="text-xl font-bold text-[var(--text-primary)]">
              {detail ? detail.display_name : pokemonId}
            </h2>
            {detail && (
              <p className="text-xs text-[var(--text-muted)]">
                #{detail.national_dex_number} • {detail.category} • Gen {detail.generation}
              </p>
            )}
          </div>
          <Button variant="ghost" aria-label="Close modal" onClick={onClose}>
            <X className="h-4 w-4" />
          </Button>
        </div>

        <div className="mt-5 space-y-6">
          {loading && <StateBanner state="loading" title="Loading Pokémon details..." />}
          {error && <StateBanner state="error" title={error} />}

          {detail && !loading && !error && (
            <>
              <div className="grid gap-6 sm:grid-cols-[180px_1fr]">
                <div className="flex h-44 items-center justify-center rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
                  {detail.official_artwork_url && !imgError ? (
                    <img
                      src={detail.official_artwork_url}
                      alt={detail.display_name}
                      onError={() => setImgError(true)}
                      className="h-full w-full object-contain"
                    />
                  ) : (
                    <div className="text-center text-xs text-[var(--text-muted)]">
                      <Sparkles className="mx-auto mb-1 h-6 w-6 text-sky-400" />
                      No Official Artwork
                    </div>
                  )}
                </div>

                <div className="space-y-4">
                  <div className="flex flex-wrap items-center gap-2">
                    {detail.types.map((t) => (
                      <TypeBadge key={t} type={t} />
                    ))}
                    {detail.eligibility ? (
                      <StatusPill
                        kind={
                          detail.eligibility.confidence === "confirmed"
                            ? "connected"
                            : detail.eligibility.confidence === "inferred"
                              ? "reconnecting"
                              : "unavailable"
                        }
                        label={`${detail.eligibility.ruleset}: ${detail.eligibility.confidence}`}
                      />
                    ) : (
                      <StatusPill kind="unavailable" label="Not M-D Eligible" />
                    )}
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-xs sm:grid-cols-6">
                    {(
                      [
                        ["HP", detail.base_stats.hp],
                        ["ATK", detail.base_stats.attack],
                        ["DEF", detail.base_stats.defense],
                        ["SPA", detail.base_stats.sp_attack],
                        ["SPD", detail.base_stats.sp_defense],
                        ["SPE", detail.base_stats.speed],
                      ] as const
                    ).map(([label, val]) => (
                      <div
                        key={label}
                        className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-2 text-center"
                      >
                        <span className="block text-[10px] text-[var(--text-muted)]">{label}</span>
                        <span className="tabular-nums text-sm font-bold">{val}</span>
                      </div>
                    ))}
                  </div>

                  {(detail.base_pokemon || detail.mega_forms.length > 0) && (
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="text-[var(--text-muted)]">Forms:</span>
                      {detail.base_pokemon && (
                        <Button
                          variant="secondary"
                          onClick={() => onSelectPokemon(detail.base_pokemon!.pokemon_id)}
                        >
                          Base: {detail.base_pokemon.display_name}
                        </Button>
                      )}
                      {detail.mega_forms.map((mg) => (
                        <Button
                          key={mg.pokemon_id}
                          variant="secondary"
                          onClick={() => onSelectPokemon(mg.pokemon_id)}
                        >
                          {mg.display_name}
                        </Button>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              <div>
                <h3 className="text-sm font-semibold">Abilities ({detail.abilities_status})</h3>
                {detail.abilities.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    No abilities available for this form.
                  </p>
                ) : (
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {detail.abilities.map((ab) => (
                      <div
                        key={`${ab.slot}-${ab.id}`}
                        className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-2.5 text-xs"
                      >
                        <span className="font-semibold text-[var(--text-primary)]">
                          {ab.name ?? ab.id}
                        </span>
                        {ab.is_hidden && (
                          <span className="ml-2 text-[10px] uppercase text-sky-300">Hidden</span>
                        )}
                        {ab.short_effect && (
                          <p className="mt-1 text-[var(--text-secondary)]">{ab.short_effect}</p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-sm font-semibold">Competitive Statistics</h3>
                {detail.competitive_stats.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    No competitive statistics recorded.
                  </p>
                ) : (
                  <div className="mt-2 overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-[var(--border-subtle)] text-[var(--text-muted)]">
                        <tr>
                          <th className="py-1.5 pr-3">Ruleset</th>
                          <th className="py-1.5 pr-3">Source</th>
                          <th className="py-1.5 pr-3">Grouping</th>
                          <th className="py-1.5 pr-3">Usage</th>
                          <th className="py-1.5 pr-3">Win Rate</th>
                          <th className="py-1.5 pr-3">Top Cut</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-subtle)]">
                        {detail.competitive_stats.map((st, idx) => (
                          <tr key={`${st.ruleset}-${st.source_id}-${st.grouping}-${idx}`}>
                            <td className="py-1.5 pr-3 font-medium">{st.ruleset}</td>
                            <td className="py-1.5 pr-3">{st.source_id}</td>
                            <td className="py-1.5 pr-3 text-[var(--text-muted)]">{st.grouping}</td>
                            <td className="tabular-nums py-1.5 pr-3">
                              {formatMetric(st.usage_pct)}
                            </td>
                            <td className="tabular-nums py-1.5 pr-3">
                              {formatMetric(st.win_rate_pct)}
                            </td>
                            <td className="tabular-nums py-1.5 pr-3">
                              {formatMetric(st.top_cut_pct)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-sm font-semibold">
                  Champions Learnset ({detail.champions_moves.length} moves)
                </h3>
                {detail.champions_moves.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    No Champions learnset recorded.
                  </p>
                ) : (
                  <div className="mt-2 flex max-h-36 flex-wrap gap-1.5 overflow-y-auto">
                    {detail.champions_moves.map((mv) => (
                      <span
                        key={mv.id}
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-0.5 text-xs text-[var(--text-secondary)]"
                      >
                        {mv.name}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
