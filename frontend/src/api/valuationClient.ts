import type { ValuationListResponse, ValuationVersionInfo } from "../types/valuation";

export async function fetchCurrentValuation(signal?: AbortSignal): Promise<ValuationVersionInfo> {
  const res = await fetch("/api/valuations/current", { signal });
  if (!res.ok) {
    throw new Error(`Failed to load valuation version (${res.status})`);
  }
  return (await res.json()) as ValuationVersionInfo;
}

export async function fetchValuations(
  params: { search?: string; status?: string; confidence?: string; page?: number },
  signal?: AbortSignal,
): Promise<ValuationListResponse> {
  const qs = new URLSearchParams();
  if (params.search?.trim()) qs.set("search", params.search.trim());
  if (params.status) qs.set("status", params.status);
  if (params.confidence) qs.set("confidence", params.confidence);
  qs.set("page", String(params.page ?? 1));
  qs.set("page_size", "24");

  const res = await fetch(`/api/valuations?${qs.toString()}`, { signal });
  if (!res.ok) {
    throw new Error(`Failed to load valuations (${res.status})`);
  }
  return (await res.json()) as ValuationListResponse;
}
