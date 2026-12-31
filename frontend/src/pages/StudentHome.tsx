import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Badge, ErrorBox, Loading, PageHead } from "../components/ui";
import { STATUS_CLASS, STATUS_LABEL, fmtDateTime, pct } from "../lib/format";

/** Öğrenci rolü için basit görünüm: kendi yoklama geçmişi ve ders bazında oranlar. */
export function StudentHomePage() {
  const { user } = useAuth();
  const sid = user?.student_id;
  const report = useQuery({ enabled: !!sid, queryKey: ["my-report"], queryFn: () => unwrap(api.GET("/api/v1/reports/students/{student_id}", { params: { path: { student_id: sid! } } })) });
  const history = useQuery({ enabled: !!sid, queryKey: ["my-attendance"], queryFn: () => unwrap(api.GET("/api/v1/students/{student_id}/attendance", { params: { path: { student_id: sid! }, query: { limit: 30 } } })) });
  if (!sid) return <><PageHead title="Yoklamalarım" /><div className="alert warn">Hesabınız bir öğrenci kaydına bağlı değil. Yöneticinize başvurun.</div></>;
  return (
    <>
      <PageHead title="Yoklamalarım" sub={report.data ? `Genel katılım ${pct(report.data.counts.attendance_rate)}` : " "} />
      {report.isLoading ? <Loading /> : report.error ? <ErrorBox error={report.error} /> : (
        <section className="stats">
          {report.data!.courses.map((c) => (
            <div className="stat" key={c.course_id}><span className="label">{c.course_code}</span><span className="value">{pct(c.counts.attendance_rate)}</span><span className="sub">{c.counts.present} var · {c.counts.late} geç · {c.counts.absent} yok</span></div>
          ))}
        </section>
      )}
      <section className="card card-pad">
        <h2>Son kayıtlar</h2>
        {history.data?.length ? (
          <ul className="list">{history.data.map((h) => <li key={h.record_id} style={{ alignItems: "center" }}><span className="time" style={{ width: 150 }}>{fmtDateTime(h.session_date ?? h.recorded_at)}</span><span style={{ flex: 1 }}>{h.course_code} {h.course_name}</span><Badge kind={STATUS_CLASS[h.attendance_status]}>{STATUS_LABEL[h.attendance_status]}</Badge></li>)}</ul>
        ) : <p className="hint">Henüz yoklama kaydınız yok.</p>}
      </section>
    </>
  );
}
