// TypeScript mirrors of the sattrack API response models (sattrack/api.py).
// Field names are the frozen M3 contract — do not rename.

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
  time_utc: string;
}

export interface SatelliteInfo {
  name: string;
  norad_id: number;
  intl_designator: string;
  epoch: string;
  inclination_deg: number;
  raan_deg: number;
  eccentricity: number;
  arg_perigee_deg: number;
  mean_anomaly_deg: number;
  mean_motion_rev_per_day: number;
  period_minutes: number;
  age_days: number;
}

export interface SatelliteBrief {
  name: string;
  norad_id: number;
  epoch: string;
}

export interface SatellitesResponse {
  source: string;
  count: number;
  satellites: SatelliteInfo[];
}

export interface TrackPoint {
  time: string;
  latitude_deg: number;
  longitude_deg: number;
  altitude_km: number;
}

export interface TrackResponse {
  satellite: SatelliteBrief;
  start: string;
  minutes: number;
  step_seconds: number;
  tle_age_days: number;
  stale_tle: boolean;
  points: TrackPoint[];
}

export interface StationInfo {
  latitude_deg: number;
  longitude_deg: number;
  altitude_m: number;
}

export interface PassInfo {
  aos: string;
  aos_azimuth_deg: number;
  tca: string;
  max_elevation_deg: number;
  los: string;
  los_azimuth_deg: number;
  duration_s: number;
  duration: string;
}

export interface PassesResponse {
  satellite: SatelliteBrief;
  station: StationInfo;
  start: string;
  hours: number;
  min_elevation_deg: number;
  tle_age_days: number;
  stale_tle: boolean;
  count: number;
  passes: PassInfo[];
}
