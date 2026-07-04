// Typed client for the sattrack FastAPI backend. Errors surface the API's
// {"detail": "..."} payload as ApiError.message.

import type {
  HealthResponse,
  PassesResponse,
  SatellitesResponse,
  TrackResponse,
} from "./types";

export const API_BASE: string =
  import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000";

/** Which TLE set the backend should use: bundled/local file XOR CelesTrak group. */
export type TleSource = { tle_file: string } | { group: string };

export const SAMPLE_SOURCE: TleSource = { tle_file: "data/sample_tles.txt" };
export const STATIONS_SOURCE: TleSource = { group: "stations" };

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
  }
}

type Params = Record<string, string | number | undefined>;

async function request<T>(path: string, params: Params = {}): Promise<T> {
  const url = new URL(API_BASE + path);
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) url.searchParams.set(key, String(value));
  }

  let resp: Response;
  try {
    resp = await fetch(url);
  } catch {
    throw new ApiError(0, `API unreachable at ${API_BASE} — is the backend running?`);
  }

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.detail !== undefined) detail = JSON.stringify(body.detail);
    } catch {
      // non-JSON error body: keep the HTTP-status fallback
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health");
}

export function getSatellites(source: TleSource): Promise<SatellitesResponse> {
  return request<SatellitesResponse>("/satellites", { ...source });
}

export interface TrackOptions {
  start?: string;
  minutes?: number;
  step_seconds?: number;
}

export function getTrack(
  noradId: number,
  source: TleSource,
  opts: TrackOptions = {},
): Promise<TrackResponse> {
  return request<TrackResponse>(`/track/${noradId}`, { ...source, ...opts });
}

export interface PassOptions {
  lat: number;
  lon: number;
  alt_m?: number;
  start?: string;
  hours?: number;
  min_elevation_deg?: number;
}

export function getPasses(
  noradId: number,
  source: TleSource,
  opts: PassOptions,
): Promise<PassesResponse> {
  return request<PassesResponse>("/passes", { norad_id: noradId, ...source, ...opts });
}
