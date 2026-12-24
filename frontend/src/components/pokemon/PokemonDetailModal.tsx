import { Sparkles, X } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchPokemonDetail } from "../../api/pokemonClient";
import { Button } from "../../design-system/components/Button";
import { StateBanner } from "../../design-system/components/StateBanner";
import { StatusPill } from "../../design-system/components/StatusPill";
import { TypeBadge } from "../../design-system/components/TypeBadge";
import { POKEMON_TYPES } from "../../design-system/types";
import type { PokemonDetail } from "../../types/pokemon";

export interface PokemonDetailModalProps {
  pokemonId: string;
  onSelectPokemon: (id: string) => void;
  onClose: () => void;
}

function formatMetric(value: string | null): string {
  return value === null ? "N/A" : `${value}%`;
}

function statBarColor(value: number): string {
  if (value >= 130) return "#38bdf8";
  if (value >= 100) return "#10b981";
  if (value >= 75) return "#f59e0b";
  return "#f43f5e";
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

  useEffect(() => {
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [onClose]);

  const primaryType = detail?.types[0];
  const accentColor = primaryType ? POKEMON_TYPES[primaryType]?.borderVar : "var(--border-strong)";

  const statsList = detail
    ? ([
        ["HP", detail.base_stats.hp],
        ["ATK", detail.base_stats.attack],
        ["DEF", detail.base_stats.defense],
        ["SPA", detail.base_stats.sp_attack],
        ["SPD", detail.base_stats.sp_defense],
        ["SPE", detail.base_stats.speed],
      ] as const)
    : [];
  const baseStatTotal = statsList.reduce((sum, [, val]) => sum + val, 0);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Pokémon Details"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#060811]/85 p-4"
    >
      <div
        style={{ borderTopColor: accentColor }}
        className="animate-modal-enter max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-xl border border-[var(--border-strong)] border-t-4 bg-[var(--bg-surface)] p-5 sm:p-6"
      >
        <div className="flex items-start justify-between gap-4 border-b border-[var(--border-subtle)] pb-3.5">
          <div>
            <h2 className="text-xl font-bold text-[var(--text-primary)]">
              {detail ? detail.display_name : "Loading Pokémon..."}
            </h2>
            {detail && (
              <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                #{detail.national_dex_number} · {detail.category} · Gen {detail.generation}
              </p>
            )}
          </div>
          <Button variant="ghost" aria-label="Close modal" onClick={onClose} className="px-2 py-2">
            <X className="h-5 w-5" />
          </Button>
        </div>

        <div className="mt-5 space-y-5">
          {loading && <StateBanner state="loading" title="Loading Pokémon details..." />}
          {error && <StateBanner state="error" title={error} />}

          {detail && !loading && !error && (
            <>
              <div className="grid gap-5 sm:grid-cols-[190px_1fr]">
                <div className="flex h-44 items-center justify-center rounded-xl border border-[var(--border-subtle)] bg-[#0e1324] p-3">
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

                <div className="space-y-3.5">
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

                  <div className="space-y-2 rounded-lg border border-[var(--border-subtle)] bg-[#0e1324] p-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-semibold text-[var(--text-secondary)]">Base Stats</span>
                      <span className="tabular-nums font-bold text-[#ffd84d]">
                        BST {baseStatTotal}
                      </span>
                    </div>
                    <div className="space-y-1.5">
                      {statsList.map(([label, val]) => {
                        const widthPct = Math.min(100, Math.round((val / 180) * 100));
                        return (
                          <div key={label} className="grid grid-cols-[34px_34px_1fr] items-center gap-2 text-xs">
                            <span className="font-semibold text-[var(--text-muted)]">{label}</span>
                            <span className="tabular-nums text-right font-bold">{val}</span>
                            <div className="h-2 overflow-hidden rounded-full bg-[#1a223d]">
                              <div
                                className="h-full rounded-full"
                                style={{
                                  width: `${widthPct}%`,
                                  backgroundColor: statBarColor(val),
                                }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {(detail.base_pokemon || detail.mega_forms.length > 0) && (
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <span className="font-medium text-[var(--text-muted)]">Forms:</span>
                      {detail.base_pokemon && (
                        <Button
                          variant="secondary"
                          onClick={() => onSelectPokemon(detail.base_pokemon!.pokemon_id)}
                          className="px-3 py-1 text-xs"
                        >
                          Base: {detail.base_pokemon.display_name}
                        </Button>
                      )}
                      {detail.mega_forms.map((mg) => (
                        <Button
                          key={mg.pokemon_id}
                          variant="secondary"
                          onClick={() => onSelectPokemon(mg.pokemon_id)}
                          className="px-3 py-1 text-xs"
                        >
                          {mg.display_name}
                        </Button>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              <div>
                <h3 className="text-sm font-bold">Abilities ({detail.abilities_status})</h3>
                {detail.abilities.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    No abilities available for this form.
                  </p>
                ) : (
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    {detail.abilities.map((ab) => (
                      <div
                        key={`${ab.slot}-${ab.id}`}
                        className="rounded-lg border border-[var(--border-subtle)] bg-[#0e1324] p-2.5 text-xs"
                      >
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-[var(--text-primary)]">
                            {ab.name ?? ab.id}
                          </span>
                          {ab.is_hidden && (
                            <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-bold text-amber-300 uppercase">
                              Hidden
                            </span>
                          )}
                        </div>
                        {ab.short_effect && (
                          <p className="mt-1 text-[var(--text-secondary)]">{ab.short_effect}</p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-sm font-bold">Competitive Statistics</h3>
                {detail.competitive_stats.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    No competitive statistics recorded.
                  </p>
                ) : (
                  <div className="mt-2 overflow-x-auto rounded-lg border border-[var(--border-subtle)]">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-[var(--border-subtle)] bg-[#0e1324] text-[var(--text-muted)]">
                        <tr>
                          <th className="px-3 py-2">Ruleset</th>
                          <th className="px-3 py-2">Source</th>
                          <th className="px-3 py-2">Grouping</th>
                          <th className="px-3 py-2">Usage</th>
                          <th className="px-3 py-2">Win Rate</th>
                          <th className="px-3 py-2">Top Cut</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-subtle)]">
                        {detail.competitive_stats.map((st, idx) => (
                          <tr key={`${st.ruleset}-${st.source_id}-${st.grouping}-${idx}`}>
                            <td className="px-3 py-2 font-medium">{st.ruleset}</td>
                            <td className="px-3 py-2">{st.source_id}</td>
                            <td className="px-3 py-2 text-[var(--text-muted)]">{st.grouping}</td>
                            <td className="tabular-nums px-3 py-2">{formatMetric(st.usage_pct)}</td>
                            <td className="tabular-nums px-3 py-2">{formatMetric(st.win_rate_pct)}</td>
                            <td className="tabular-nums px-3 py-2">{formatMetric(st.top_cut_pct)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div>
                <h3 className="text-sm font-bold">
                  Champions Learnset ({detail.champions_moves.length} moves)
                </h3>
                {detail.champions_moves.length === 0 ? (
                  <p className="mt-1 text-xs text-[var(--text-muted)]">
                    No Champions learnset recorded.
                  </p>
                ) : (
                  <div className="mt-2 flex max-h-36 flex-wrap gap-1.5 overflow-y-auto rounded-lg border border-[var(--border-subtle)] bg-[#0e1324] p-2.5">
                    {detail.champions_moves.map((mv) => (
                      <span
                        key={mv.id}
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-xs text-[var(--text-secondary)]"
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
