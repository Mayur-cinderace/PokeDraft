import type {
  DatasetVersionSummary,
  PokemonDetail,
  PokemonListResponse,
  PokemonQueryParams,
} from "../types/pokemon";

export async function fetchCurrentDataset(signal?: AbortSignal): Promise<DatasetVersionSummary> {
  const res = await fetch("/api/datasets/current", { signal });
  if (!res.ok) {
    throw new Error(`Failed to load dataset version (${res.status})`);
  }
  return (await res.json()) as DatasetVersionSummary;
}

export async function fetchPokemonList(
  params: PokemonQueryParams,
  signal?: AbortSignal,
): Promise<PokemonListResponse> {
  const qs = new URLSearchParams();
  if (params.search?.trim()) qs.set("search", params.search.trim());
  if (params.type) qs.set("type", params.type);
  if (params.category) qs.set("category", params.category);
  if (params.eligibleOnly) qs.set("eligible_only", "true");
  if (params.confidence) qs.set("confidence", params.confidence);
  qs.set("page", String(params.page ?? 1));
  qs.set("page_size", String(params.pageSize ?? 24));

  const res = await fetch(`/api/pokemon?${qs.toString()}`, { signal });
  if (!res.ok) {
    throw new Error(`Failed to load Pokémon catalog (${res.status})`);
  }
  return (await res.json()) as PokemonListResponse;
}

export async function fetchPokemonDetail(
  pokemonId: string,
  signal?: AbortSignal,
): Promise<PokemonDetail> {
  const res = await fetch(`/api/pokemon/${encodeURIComponent(pokemonId)}`, { signal });
  if (!res.ok) {
    throw new Error(`Failed to load Pokémon details (${res.status})`);
  }
  return (await res.json()) as PokemonDetail;
}
