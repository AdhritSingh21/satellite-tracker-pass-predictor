import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  getHealth,
  getPasses,
  getSatellites,
  getTrack,
  SAMPLE_SOURCE,
  STATIONS_SOURCE,
  type TleSource,
} from "./api";
import { isoToStartValue, nowIsoUtc } from "./format";
import type { HealthResponse, PassesResponse, SatelliteInfo, TrackResponse } from "./types";
import ControlPanel, { type Controls, type SourceKey } from "./components/ControlPanel";
import PassTable from "./components/PassTable";
import StatusBanner from "./components/StatusBanner";
import TrackMap from "./components/TrackMap";

const STALE_DAYS = 7;

function sourceParams(key: SourceKey): TleSource {
  return key === "sample" ? SAMPLE_SOURCE : STATIONS_SOURCE;
}

/** Sensible start default: the TLE epoch when the TLE is old (always true for
 * the 2019 bundled sample), otherwise now. */
function defaultStart(sat: SatelliteInfo): string {
  return Math.abs(sat.age_days) > STALE_DAYS ? isoToStartValue(sat.epoch) : nowIsoUtc();
}

export default function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthDown, setHealthDown] = useState(false);

  const [controls, setControls] = useState<Controls>({
    source: "sample",
    noradId: null,
    lat: "40.0",
    lon: "-83.0",
    altM: "0",
    start: "",
    minutes: "90",
    stepSeconds: "60",
    hours: "24",
    minElevation: "10",
  });
  const patch = useCallback(
    (update: Partial<Controls>) => setControls((c) => ({ ...c, ...update })),
    [],
  );

  const [satellites, setSatellites] = useState<SatelliteInfo[]>([]);
  const [satsLoading, setSatsLoading] = useState(false);
  const [satsError, setSatsError] = useState<string | null>(null);

  const [track, setTrack] = useState<TrackResponse | null>(null);
  const [passes, setPasses] = useState<PassesResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch(() => setHealthDown(true));
  }, []);

  useEffect(() => {
    let cancelled = false;
    setSatsLoading(true);
    setSatsError(null);
    setSatellites([]);
    patch({ noradId: null });
    getSatellites(sourceParams(controls.source))
      .then((resp) => {
        if (cancelled) return;
        setSatellites(resp.satellites);
        const first = resp.satellites[0];
        if (first) patch({ noradId: first.norad_id, start: defaultStart(first) });
      })
      .catch((err) => {
        if (!cancelled) setSatsError(err instanceof ApiError ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setSatsLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [controls.source]);

  const onSatelliteChange = (noradId: number) => {
    const sat = satellites.find((s) => s.norad_id === noradId);
    patch(sat ? { noradId, start: defaultStart(sat) } : { noradId });
  };

  const compute = async () => {
    const c = controls;
    if (c.noradId === null) return;
    const lat = Number(c.lat);
    const lon = Number(c.lon);
    const altM = Number(c.altM);
    if (!Number.isFinite(lat) || lat < -90 || lat > 90) {
      setError(`invalid station latitude ${c.lat} (need -90..90)`);
      return;
    }
    if (!Number.isFinite(lon) || lon < -180 || lon > 180) {
      setError(`invalid station longitude ${c.lon} (need -180..180)`);
      return;
    }
    if (!Number.isFinite(altM)) {
      setError(`invalid station altitude ${c.altM}`);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const src = sourceParams(c.source);
      const [trackResp, passesResp] = await Promise.all([
        getTrack(c.noradId, src, {
          start: c.start || undefined,
          minutes: Number(c.minutes) || 90,
          step_seconds: Number(c.stepSeconds) || 60,
        }),
        getPasses(c.noradId, src, {
          lat,
          lon,
          alt_m: altM,
          start: c.start || undefined,
          hours: Number(c.hours) || 24,
          min_elevation_deg: Number(c.minElevation) || 0,
        }),
      ]);
      setTrack(trackResp);
      setPasses(passesResp);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const stationForMap =
    passes !== null
      ? { lat: passes.station.latitude_deg, lon: passes.station.longitude_deg }
      : Number.isFinite(Number(controls.lat)) && Number.isFinite(Number(controls.lon))
        ? { lat: Number(controls.lat), lon: Number(controls.lon) }
        : null;

  const stale = track?.stale_tle || passes?.stale_tle;
  const staleAge = track?.tle_age_days ?? passes?.tle_age_days;

  return (
    <div className="app">
      <header>
        <h1>
          SATTRACK <span className="sub">// Satellite Tracker &amp; Pass Predictor</span>
        </h1>
        <span className={`chip ${healthDown ? "chip-down" : health ? "chip-ok" : ""}`}>
          {healthDown ? "API unreachable" : health ? `API ${health.version} OK` : "API …"}
        </span>
      </header>

      <div className="layout">
        <aside>
          <ControlPanel
            controls={controls}
            patch={patch}
            satellites={satellites}
            satsLoading={satsLoading}
            satsError={satsError}
            loading={loading}
            onCompute={compute}
            onSatelliteChange={onSatelliteChange}
          />
        </aside>

        <main>
          {error && <StatusBanner kind="error">{error}</StatusBanner>}
          {stale && staleAge !== undefined && (
            <StatusBanner kind="warn">
              TLE is {Math.abs(staleAge).toFixed(1)} days from the requested start — SGP4
              accuracy degrades with TLE age. Fetch fresh elements for real use.
            </StatusBanner>
          )}
          <TrackMap points={track?.points ?? []} station={stationForMap} />
          <section>
            <h2>
              PASSES{" "}
              {passes && (
                <span className="sub">
                  {passes.satellite.name} · {passes.count} above {passes.min_elevation_deg}°
                </span>
              )}
            </h2>
            <PassTable passes={passes?.passes ?? null} minElevation={controls.minElevation} />
          </section>
        </main>
      </div>
    </div>
  );
}
