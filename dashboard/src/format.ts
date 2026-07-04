/** Display helpers. All API times are UTC ISO-8601 strings; formatting is
 * pure string manipulation so no browser-timezone conversion can sneak in. */

export function fmtUtc(iso: string): string {
  return iso.replace("T", " ").slice(0, 19);
}

export function fmtDeg(value: number, digits = 1): string {
  return `${value.toFixed(digits)}°`;
}

/** Current time as an ISO string suitable for the start-time input (UTC, seconds). */
export function nowIsoUtc(): string {
  return new Date().toISOString().slice(0, 19);
}

/** Trim an API epoch (e.g. "2019-12-09T16:38:28.963424Z") to input-friendly seconds. */
export function isoToStartValue(iso: string): string {
  return iso.slice(0, 19);
}
