import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, downloadFile, unwrap } from "../api/client";
import { ErrorBox, Loading, PageHead, useToast } from "../components/ui";
import { CountsStack } from "../components/charts";
import { Icon } from "../components/icons";
import { isoDate, pct } from "../lib/format";
import { useCourses } from "../lib/hooks";

export function ReportsPage() {
  const [params, setParams] = useSearchParams();
  const courseId = params.get("ders") ? Number(params.get("ders")) : undefined;
  const today = new Date();
  const [from, setFrom] = useState(isoDate(new Date(today.getFullYear(), today.getMonth() - 2, today.getDate())));
  const [to, setTo] = useState(isoDate(today));
  const courses = useCourses();
  const toast = useToast();
  const range = { date_from: from || undefined, date_to: to || undefined };

  const summary = useQuery({ queryKey: ["report-summary", courseId, from, to], queryFn: () => unwrap(api.GET("/api/v1/reports/summary", { params: { query: { ...range, course_id: courseId } } })) });
  const course = useQuery({ enabled: !!courseId, queryKey: ["report-course", courseId, from, to], queryFn: () => unwrap(api.GET("/api/v1/reports/courses/{course_id}", { params: { path: { course_id: courseId! }, query: range } })) });

  const exportCsv = async () => {
    const qs = new URLSearchParams();
    if (courseId) qs.set("course_id", String(courseId));
    if (from) qs.set("date_from", from);
    if (to) qs.set("date_to", to);
    try {
      await downloadFile(`/api/v1/reports/export.csv?${qs}`, `yoklama-${from || "baslangic"}-${to || "bugun"}.csv`);
    } catch (e) {
      toast((e as Error).message, true);
    }
  };

  const s = summary.data;
  const rows = course.data ? [...course.data.students].sort((a, b) => (a.counts.attendance_rate ?? 2) - (b.counts.attendance_rate ?? 2)) : [];

  return (
    <>
      <PageHead title="Raporlar" sub="Yalnızca bitmiş oturumlar sayılır. Katılım oranına mazeretliler girmez." actions={<button className="btn primary" onClick={() => void exportCsv()}><Icon.download />CSV olarak indir</button>} />
      <div className="card card-pad" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "flex-end" }}>
        <label className="field" style={{ flex: "1 1 260px" }}>Ders
          <select value={courseId ?? ""} onChange={(e) => { const n = new URLSearchParams(params); if (e.target.value) n.set("ders", e.target.value); else n.delete("ders"); setParams(n, { replace: true }); }}>
            <option value="">Tüm dersler</option>
            {courses.data?.map((c) => <option key={c.id} value={c.id}>{c.course_code} {c.course_name}</option>)}
          </select>
        </label>
        <label className="field">Başlangıç<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
        <label className="field">Bitiş<input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
      </div>

      {summary.isLoading ? <Loading /> : summary.error ? <ErrorBox error={summary.error} /> : s && (
        <section className="card card-pad" style={{ flexDirection: "row", flexWrap: "wrap", gap: 28, alignItems: "center" }}>
          <div style={{ flex: "1 1 220px", display: "flex", flexDirection: "column", gap: 4 }}>
            <h2>{course.data ? `${course.data.course_code} ${course.data.course_name}` : "Tüm dersler"}</h2>
            <span className="small muted">{s.session_count} bitmiş oturum · {s.counts.total} kayıt</span>
            <span style={{ fontSize: 52, fontWeight: 800, letterSpacing: "-.03em", lineHeight: 1.05, marginTop: 8 }}>{pct(s.counts.attendance_rate)}</span>
            <span className="small muted">ortalama katılım</span>
          </div>
          <div style={{ flex: "2 1 360px", display: "flex", flexDirection: "column", gap: 12 }}>
            <CountsStack counts={s.counts} />
            <div style={{ display: "grid", gridTemplateColumns: "repeat(4, minmax(0, 1fr))", gap: 10 }}>
              {([["Var", s.counts.present, "var(--primary)"], ["Geç", s.counts.late, "var(--late-bar)"], ["Yok", s.counts.absent, "var(--absent-bar)"], ["Mazeretli", s.counts.excused, "var(--excused-bar)"]] as const).map(([l, v, c]) => (
                <div key={l} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                  <span className="small" style={{ color: "var(--ink-2)" }}><i style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: c, marginRight: 6 }} />{l}</span>
                  <span style={{ fontSize: 22, fontWeight: 700 }}>{v}</span>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}

      {courseId ? (
        <section className="card" style={{ overflow: "hidden" }}>
          <div className="card-pad" style={{ paddingBottom: 6, flexDirection: "row", justifyContent: "space-between", flexWrap: "wrap" }}>
            <h2>Öğrenci bazında</h2>
            <span className="small muted">En düşük katılım üstte</span>
          </div>
          {course.isLoading ? <Loading /> : course.error ? <div style={{ padding: 16 }}><ErrorBox error={course.error} /></div> : rows.length === 0 ? <p className="hint" style={{ padding: "0 20px 20px" }}>Bu derste öğrenci yok.</p> : (
            <div className="table-wrap">
              <table className="table" style={{ minWidth: 640 }}>
                <thead><tr><th>Öğrenci</th><th className="num">Var</th><th className="num">Geç</th><th className="num">Yok</th><th className="num">Mazeretli</th><th style={{ width: "30%" }}>Katılım</th></tr></thead>
                <tbody>
                  {rows.map((r) => {
                    const rate = r.counts.attendance_rate;
                    const low = rate !== null && rate !== undefined && rate < 0.7;
                    return (
                      <tr key={r.student_id}>
                        <td><span style={{ display: "flex", flexDirection: "column" }}><strong style={{ fontWeight: 600 }}>{r.full_name}</strong><span className="small muted">{r.student_number}</span></span></td>
                        <td className="num">{r.counts.present}</td><td className="num">{r.counts.late}</td><td className="num">{r.counts.absent}</td><td className="num">{r.counts.excused}</td>
                        <td><span style={{ display: "flex", alignItems: "center", gap: 10 }}><span className="meter" aria-hidden="true"><span style={{ width: `${(rate ?? 0) * 100}%`, background: low ? "#c2412d" : "var(--primary)" }} /></span><strong style={{ width: 48, textAlign: "right", color: low ? "var(--danger)" : undefined }}>{pct(rate)}</strong></span></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : <p className="hint">Öğrenci bazında tabloyu görmek için bir ders seçin.</p>}
    </>
  );
}
