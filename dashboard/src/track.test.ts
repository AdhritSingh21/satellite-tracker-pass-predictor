import { describe, expect, it } from "vitest";
import { splitTrackSegments } from "./track";

const pt = (lon: number, lat = 0) => ({ latitude_deg: lat, longitude_deg: lon });

describe("splitTrackSegments", () => {
  it("returns no segments for an empty track", () => {
    expect(splitTrackSegments([])).toEqual([]);
  });

  it("keeps a contiguous track as one segment", () => {
    const points = [pt(-10), pt(0), pt(10), pt(20)];
    expect(splitTrackSegments(points)).toEqual([points]);
  });

  it("splits at an antimeridian crossing", () => {
    const segments = splitTrackSegments([pt(170), pt(179), pt(-179), pt(-170)]);
    expect(segments).toHaveLength(2);
    expect(segments[0].map((p) => p.longitude_deg)).toEqual([170, 179]);
    expect(segments[1].map((p) => p.longitude_deg)).toEqual([-179, -170]);
  });

  it("handles multiple crossings", () => {
    const segments = splitTrackSegments([pt(178), pt(-178), pt(-170), pt(175), pt(179)]);
    expect(segments.map((s) => s.length)).toEqual([1, 2, 2]);
  });

  it("does not split on large but sub-180 jumps", () => {
    const points = [pt(-80), pt(80)];
    expect(splitTrackSegments(points)).toEqual([points]);
  });
});
