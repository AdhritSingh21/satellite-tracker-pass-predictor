import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { PassInfo } from "../types";
import PassTable from "./PassTable";

const PASSES: PassInfo[] = [
  {
    aos: "2019-12-09T17:57:58.417969+00:00",
    aos_azimuth_deg: 266.0,
    tca: "2019-12-09T18:01:00.639360+00:00",
    max_elevation_deg: 31.646,
    los: "2019-12-09T18:04:02.556152+00:00",
    los_azimuth_deg: 37.1,
    duration_s: 364.1,
    duration: "06:04",
  },
  {
    aos: "2019-12-09T19:37:01.191406+00:00",
    aos_azimuth_deg: 324.0,
    tca: "2019-12-09T19:38:32.879181+00:00",
    max_elevation_deg: 12.53,
    los: "2019-12-09T19:40:04.150391+00:00",
    los_azimuth_deg: 18.3,
    duration_s: 183.0,
    duration: "03:03",
  },
];

afterEach(cleanup);

describe("PassTable", () => {
  it("renders one row per pass with formatted fields", () => {
    render(<PassTable passes={PASSES} minElevation="10" />);
    expect(screen.getAllByRole("row")).toHaveLength(3); // header + 2 passes
    expect(screen.getByText("2019-12-09 17:57:58")).toBeTruthy();
    expect(screen.getByText("31.6°")).toBeTruthy();
    expect(screen.getByText("06:04")).toBeTruthy();
    expect(screen.getByText("266°")).toBeTruthy();
  });

  it("shows the empty state after a computation with no passes", () => {
    render(<PassTable passes={[]} minElevation="10" />);
    expect(screen.getByText(/No passes above 10/)).toBeTruthy();
  });

  it("shows the initial hint before any computation", () => {
    render(<PassTable passes={null} minElevation="10" />);
    expect(screen.getByText(/COMPUTE/)).toBeTruthy();
  });
});
