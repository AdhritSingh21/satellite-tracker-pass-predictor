import { useEffect, useState } from "react";
import { CircleMarker, MapContainer, Polyline, TileLayer, useMap } from "react-leaflet";
import type { TrackPoint } from "../types";
import { splitTrackSegments } from "../track";

// Carto dark basemap: free with attribution; needs internet. Everything else
// on the map (track, markers) is drawn locally and works offline.
const TILE_URL = "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png";
const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>';

function FitToTrack({ points }: { points: TrackPoint[] }) {
  const map = useMap();
  useEffect(() => {
    if (points.length > 1) {
      const lats = points.map((p) => p.latitude_deg);
      const lons = points.map((p) => p.longitude_deg);
      map.fitBounds(
        [
          [Math.min(...lats), Math.min(...lons)],
          [Math.max(...lats), Math.max(...lons)],
        ],
        { padding: [24, 24] },
      );
    }
  }, [points, map]);
  return null;
}

export default function TrackMap({
  points,
  station,
}: {
  points: TrackPoint[];
  station: { lat: number; lon: number } | null;
}) {
  const [tilesBroken, setTilesBroken] = useState(false);
  const segments = splitTrackSegments(points);

  return (
    <div className="map-wrap">
      {tilesBroken && (
        <div className="tile-notice">
          map tiles unavailable (offline?) — track &amp; station layers still active
        </div>
      )}
      <MapContainer center={[20, 0]} zoom={2} minZoom={1} worldCopyJump scrollWheelZoom>
        <TileLayer
          url={TILE_URL}
          attribution={TILE_ATTRIBUTION}
          eventHandlers={{ tileerror: () => setTilesBroken(true) }}
        />
        {segments.map((seg, i) => (
          <Polyline
            key={i}
            positions={seg.map((p) => [p.latitude_deg, p.longitude_deg])}
            pathOptions={{ color: "#ffffff", weight: 2.5, opacity: 1 }}
          />
        ))}
        {points.length > 0 && (
          <CircleMarker
            center={[points[0].latitude_deg, points[0].longitude_deg]}
            radius={5}
            pathOptions={{ color: "#ffffff", fillColor: "#ffffff", fillOpacity: 1 }}
          />
        )}
        {station && (
          <CircleMarker
            center={[station.lat, station.lon]}
            radius={6}
            pathOptions={{ color: "#ffffff", weight: 2, fillColor: "#9ca3af", fillOpacity: 1 }}
          />
        )}
        <FitToTrack points={points} />
      </MapContainer>
    </div>
  );
}
