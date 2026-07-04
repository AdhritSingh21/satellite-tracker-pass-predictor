/** Split a ground track into polyline segments at antimeridian crossings.
 *
 * The API returns longitudes in [-180, 180]; drawing one continuous polyline
 * across a ±180° wrap produces a spurious horizontal line across the whole
 * map, so the track is cut wherever consecutive longitudes jump by more
 * than 180°.
 */
export interface LatLonPoint {
  latitude_deg: number;
  longitude_deg: number;
}

export function splitTrackSegments<T extends LatLonPoint>(points: T[]): T[][] {
  const segments: T[][] = [];
  let current: T[] = [];
  for (const point of points) {
    const prev = current[current.length - 1];
    if (prev && Math.abs(point.longitude_deg - prev.longitude_deg) > 180) {
      segments.push(current);
      current = [point];
    } else {
      current.push(point);
    }
  }
  if (current.length > 0) segments.push(current);
  return segments;
}
