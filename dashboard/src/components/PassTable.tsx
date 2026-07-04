import type { PassInfo } from "../types";
import { fmtDeg, fmtUtc } from "../format";

export default function PassTable({
  passes,
  minElevation,
}: {
  /** null = nothing computed yet; [] = computed, no passes found */
  passes: PassInfo[] | null;
  minElevation: string;
}) {
  if (passes === null) {
    return <p className="hint">Set parameters and hit COMPUTE to predict passes.</p>;
  }
  if (passes.length === 0) {
    return <p className="hint">No passes above {minElevation}° in this window.</p>;
  }
  return (
    <table className="pass-table">
      <thead>
        <tr>
          <th>#</th>
          <th>AOS (UTC)</th>
          <th>AZ</th>
          <th>TCA (UTC)</th>
          <th>MAX EL</th>
          <th>LOS (UTC)</th>
          <th>AZ</th>
          <th>DUR</th>
        </tr>
      </thead>
      <tbody>
        {passes.map((p, i) => (
          <tr key={p.aos}>
            <td>{i + 1}</td>
            <td>{fmtUtc(p.aos)}</td>
            <td>{fmtDeg(p.aos_azimuth_deg, 0)}</td>
            <td>{fmtUtc(p.tca)}</td>
            <td className="em">{fmtDeg(p.max_elevation_deg)}</td>
            <td>{fmtUtc(p.los)}</td>
            <td>{fmtDeg(p.los_azimuth_deg, 0)}</td>
            <td>{p.duration}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
