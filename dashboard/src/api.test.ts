import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, getPasses, getSatellites, getTrack, SAMPLE_SOURCE } from "./api";

function mockFetchOk(body: unknown) {
  const fn = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: () => Promise.resolve(body),
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("builds /track URLs with tle_file source and options", async () => {
    const fn = mockFetchOk({ points: [] });
    await getTrack(25544, SAMPLE_SOURCE, {
      start: "2019-12-09T16:38:29",
      minutes: 90,
      step_seconds: 60,
    });
    const url = fn.mock.calls[0][0] as URL;
    expect(url.pathname).toBe("/track/25544");
    expect(url.searchParams.get("tle_file")).toBe("data/sample_tles.txt");
    expect(url.searchParams.get("start")).toBe("2019-12-09T16:38:29");
    expect(url.searchParams.get("minutes")).toBe("90");
    expect(url.searchParams.get("step_seconds")).toBe("60");
  });

  it("builds /passes URLs with group source and station params", async () => {
    const fn = mockFetchOk({ passes: [] });
    await getPasses(25544, { group: "stations" }, { lat: 40, lon: -83, hours: 24 });
    const url = fn.mock.calls[0][0] as URL;
    expect(url.pathname).toBe("/passes");
    expect(url.searchParams.get("group")).toBe("stations");
    expect(url.searchParams.get("norad_id")).toBe("25544");
    expect(url.searchParams.get("lat")).toBe("40");
    expect(url.searchParams.get("lon")).toBe("-83");
    expect(url.searchParams.get("tle_file")).toBeNull();
  });

  it("omits undefined optional params", async () => {
    const fn = mockFetchOk({ passes: [] });
    await getPasses(25544, SAMPLE_SOURCE, { lat: 40, lon: -83 });
    const url = fn.mock.calls[0][0] as URL;
    expect(url.searchParams.has("start")).toBe(false);
    expect(url.searchParams.has("alt_m")).toBe(false);
  });

  it("surfaces the API detail string on non-2xx responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        json: () => Promise.resolve({ detail: "no satellite matched; available: 25544" }),
      }),
    );
    const err = await getSatellites(SAMPLE_SOURCE).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(404);
    expect(err.message).toContain("no satellite matched");
  });

  it("maps network failures to a friendly ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const err = await getSatellites(SAMPLE_SOURCE).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.message).toContain("backend running");
  });
});
