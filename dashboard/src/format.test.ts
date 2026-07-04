import { describe, expect, it } from "vitest";
import { fmtDeg, fmtUtc, isoToStartValue } from "./format";

describe("format helpers", () => {
  it("formats API UTC timestamps without timezone conversion", () => {
    expect(fmtUtc("2019-12-09T17:57:58.123456+00:00")).toBe("2019-12-09 17:57:58");
    expect(fmtUtc("2019-12-09T17:57:58Z")).toBe("2019-12-09 17:57:58");
    expect(fmtUtc("2019-12-09T17:57:58")).toBe("2019-12-09 17:57:58");
  });

  it("formats degrees", () => {
    expect(fmtDeg(31.6464, 1)).toBe("31.6°");
    expect(fmtDeg(266.04, 0)).toBe("266°");
  });

  it("trims epochs to input-friendly start values", () => {
    expect(isoToStartValue("2019-12-09T16:38:28.963424+00:00")).toBe("2019-12-09T16:38:28");
  });
});
