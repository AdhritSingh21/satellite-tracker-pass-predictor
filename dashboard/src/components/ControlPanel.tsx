import type { SatelliteInfo } from "../types";

export type SourceKey = "sample" | "stations";

export interface Controls {
  source: SourceKey;
  noradId: number | null;
  lat: string;
  lon: string;
  altM: string;
  start: string;
  minutes: string;
  stepSeconds: string;
  hours: string;
  minElevation: string;
}

export default function ControlPanel({
  controls,
  patch,
  satellites,
  satsLoading,
  satsError,
  loading,
  onCompute,
  onSatelliteChange,
}: {
  controls: Controls;
  patch: (update: Partial<Controls>) => void;
  satellites: SatelliteInfo[];
  satsLoading: boolean;
  satsError: string | null;
  loading: boolean;
  onCompute: () => void;
  onSatelliteChange: (noradId: number) => void;
}) {
  const c = controls;
  return (
    <div className="panel">
      <fieldset>
        <legend>TLE SOURCE</legend>
        <select
          id="source-select"
          value={c.source}
          onChange={(e) => patch({ source: e.target.value as SourceKey })}
        >
          <option value="sample">Bundled sample (offline, 2019)</option>
          <option value="stations">CelesTrak stations (live)</option>
        </select>

        <label htmlFor="sat-select">Satellite</label>
        {satsLoading ? (
          <p className="hint">loading satellites…</p>
        ) : satsError ? (
          <p className="hint error-text">{satsError}</p>
        ) : (
          <select
            id="sat-select"
            value={c.noradId ?? ""}
            onChange={(e) => onSatelliteChange(Number(e.target.value))}
          >
            {satellites.map((s) => (
              <option key={s.norad_id} value={s.norad_id}>
                {s.name} ({s.norad_id})
              </option>
            ))}
          </select>
        )}
      </fieldset>

      <fieldset>
        <legend>GROUND STATION</legend>
        <div className="row3">
          <label>
            Lat °N
            <input id="lat-input" value={c.lat} onChange={(e) => patch({ lat: e.target.value })} />
          </label>
          <label>
            Lon °E
            <input id="lon-input" value={c.lon} onChange={(e) => patch({ lon: e.target.value })} />
          </label>
          <label>
            Alt m
            <input id="alt-input" value={c.altM} onChange={(e) => patch({ altM: e.target.value })} />
          </label>
        </div>
      </fieldset>

      <fieldset>
        <legend>TIME &amp; TRACK</legend>
        <label>
          Start (UTC, ISO)
          <input id="start-input" value={c.start} onChange={(e) => patch({ start: e.target.value })} />
        </label>
        <div className="row2">
          <label>
            Track min
            <input value={c.minutes} onChange={(e) => patch({ minutes: e.target.value })} />
          </label>
          <label>
            Step s
            <input value={c.stepSeconds} onChange={(e) => patch({ stepSeconds: e.target.value })} />
          </label>
        </div>
      </fieldset>

      <fieldset>
        <legend>PASS SEARCH</legend>
        <div className="row2">
          <label>
            Window h
            <input value={c.hours} onChange={(e) => patch({ hours: e.target.value })} />
          </label>
          <label>
            Min el °
            <input value={c.minElevation} onChange={(e) => patch({ minElevation: e.target.value })} />
          </label>
        </div>
      </fieldset>

      <button id="compute-btn" onClick={onCompute} disabled={loading || c.noradId === null}>
        {loading ? "COMPUTING…" : "COMPUTE"}
      </button>
    </div>
  );
}
