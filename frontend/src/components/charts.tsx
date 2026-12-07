import type { Schemas } from "../api/client";
import { fmtDay } from "../lib/format";

export function TrendBars({ trend }: { trend: Schemas["TrendPoint"][] }) {
  const max = Math.max(1, ...trend.map((d) => d.present + d.late + d.absent + d.excused));
  const h = (v: number) => `${(v / max) * 100}%`;
  return (
    <>
      <div className="legend">
        <span><i style={{ background: "var(--primary)" }} />Var</span>
        <span><i style={{ background: "var(--late-bar)" }} />Geç</span>
        <span><i style={{ background: "var(--excused-bar)" }} />Mazeretli</span>
        <span><i style={{ background: "var(--absent-bar)" }} />Yok</span>
      </div>
      <div className="bars" role="img" aria-label="Günlük yoklama dağılımı">
        {trend.map((d) => (
          <div className="col" key={d.day} title={`${fmtDay(d.day)}: ${d.present} var, ${d.late} geç, ${d.absent} yok`}>
            <span style={{ height: h(d.absent), background: "var(--absent-bar)" }} />
            <span style={{ height: h(d.excused), background: "var(--excused-bar)" }} />
            <span style={{ height: h(d.late), background: "var(--late-bar)" }} />
            <span style={{ height: h(d.present), background: "var(--primary)" }} />
          </div>
        ))}
      </div>
      {trend.length > 0 && (
        <div className="small muted" style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
          <span>{fmtDay(trend[0].day)}</span>
          <span>{fmtDay(trend[trend.length - 1].day)}</span>
        </div>
      )}
    </>
  );
}

export function CountsStack({ counts }: { counts: { present: number; late: number; absent: number; excused: number } }) {
  const total = counts.present + counts.late + counts.absent + counts.excused || 1;
  const w = (v: number) => `${(v / total) * 100}%`;
  return (
    <div className="stack" aria-hidden="true">
      <span style={{ width: w(counts.present), background: "var(--primary)" }} />
      <span style={{ width: w(counts.late), background: "var(--late-bar)" }} />
      <span style={{ width: w(counts.absent), background: "var(--absent-bar)" }} />
      <span style={{ width: w(counts.excused), background: "var(--excused-bar)" }} />
    </div>
  );
}
