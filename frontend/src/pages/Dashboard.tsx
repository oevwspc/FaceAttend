import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap, unwrapPage } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorBox, Loading, PageHead } from "../components/ui";
import { TrendBars } from "../components/charts";
import { Icon } from "../components/icons";
import { fmtRelative, fmtTime, fmtToday, pct } from "../lib/format";

export function DashboardPage() {
  const { isAdmin, user } = useAuth();
  const dash = useQuery({ queryKey: ["dashboard"], queryFn: () => unwrap(api.GET("/api/v1/dashboard")), refetchInterval: 30_000 });
  const pendingEnrollments = useQuery({
    enabled: isAdmin,
    queryKey: ["face-enrollments", "pending-count"],
    queryFn: () => unwrapPage(api.GET("/api/v1/face-enrollments", { params: { query: { status: "pending", limit: 1 } } })),
  });

  if (dash.isLoading) return <Loading />;
  if (dash.error || !dash.data) return <ErrorBox error={dash.error} />;
  const d = dash.data;
  const active = d.active_sessions[0];

  return (
    <>
      <PageHead
        title={isAdmin ? "Yönetici panosu" : "Pano"}
        sub={`${fmtToday()}. ${isAdmin ? "Sistem geneli: bütün dersler ve derslikler." : "Yalnızca kendi derslerinizi görüyorsunuz."}`}
        actions={<Link className="btn primary" to="/oturumlar?yeni=1"><Icon.plus />Yeni yoklama oturumu</Link>}
      />

      {active ? (
        <section className="hero" aria-label="Aktif oturum">
          <div style={{ flex: "1 1 340px", display: "flex", flexDirection: "column", gap: 12 }}>
            <span className="live"><span className="dot" aria-hidden="true" />Şu anda aktif · {fmtTime(active.start_time)}'den beri</span>
            <h2>{active.course_code} {active.course_name}</h2>
            <p>Derslik {active.classroom_name}. {d.active_sessions.length > 1 ? `${d.active_sessions.length - 1} aktif oturum daha var.` : "Gelmeyenler oturum bitince otomatik \"yok\" yazılır."}</p>
            <div className="actions">
              <Link className="btn primary" to={`/oturumlar/${active.id}`}>Yoklamaya git</Link>
              {d.active_sessions.length > 1 && <Link className="btn" to="/oturumlar?durum=active">Tüm aktif oturumlar</Link>}
            </div>
          </div>
          <div className="tiles">
            <div className="tile"><b>{active.counts.present}</b><span>Var</span></div>
            <div className="tile"><b>{active.counts.late}</b><span>Geç</span></div>
            <div className="tile"><b>{active.counts.excused}</b><span>Mazeretli</span></div>
            <div className="tile"><b>{Math.max(0, active.counts.enrolled - active.counts.present - active.counts.late - active.counts.excused - active.counts.absent)}</b><span>Henüz yok</span></div>
          </div>
        </section>
      ) : (
        <section className="card card-pad" aria-label="Aktif oturum">
          <h2>Şu anda aktif oturum yok</h2>
          <p className="hint">Bir oturum başlattığınızda kapıdan girenler burada anlık olarak sayılır.</p>
          <div><Link className="btn" to="/oturumlar">Oturumlara git</Link></div>
        </section>
      )}

      <section className="stats" aria-label="Özet">
        <div className="stat"><span className="label">Bugünkü katılım</span><span className="value">{pct(d.today.attendance_rate)}</span><span className="sub">{d.today.total} kayıt</span></div>
        <div className="stat"><span className="label">Son 30 gün</span><span className="value">{pct(d.last_30_days.attendance_rate)}</span><span className="sub">mazeretliler hariç</span></div>
        <Link className="stat" to="/ogrenciler"><span className="label">{isAdmin ? "Öğrenci" : "Öğrencilerim"}</span><span className="value">{d.totals.students.toLocaleString("tr-TR")}</span><span className="sub">{isAdmin && pendingEnrollments.data ? `${pendingEnrollments.data.total} yüz kaydı tamamlanmadı` : "derslerinize kayıtlı"}</span></Link>
        <Link className="stat" to="/dersler"><span className="label">{isAdmin ? "Ders" : "Derslerim"}</span><span className="value">{d.totals.courses}</span><span className="sub">{d.totals.classrooms} derslik</span></Link>
        {isAdmin && <Link className="stat" to="/ogretmenler"><span className="label">Öğretmen</span><span className="value">{d.totals.teachers ?? 0}</span><span className="sub">kayıtlı öğretmen</span></Link>}
      </section>

      <div className="row">
        <section className="card card-pad grow-3">
          <h2>Son 14 gün</h2>
          {d.trend.some((t) => t.present + t.late + t.absent + t.excused > 0) ? <TrendBars trend={d.trend} /> : <p className="hint">Henüz bitmiş bir oturum yok. Oturumlar kapandıkça günlük dağılım burada görünür.</p>}
        </section>
        <section className="card card-pad grow-2">
          <h2>{isAdmin ? "Son işlemler" : "Son hareketlerim"}</h2>
          {d.recent_activity.length === 0 ? (
            <p className="hint">Henüz bir işlem yok.</p>
          ) : (
            <ul className="list">
              {d.recent_activity.map((a) => (
                <li key={a.id}>
                  <span className="time">{fmtRelative(a.created_at)}</span>
                  <span style={{ lineHeight: 1.45 }}>
                    {isAdmin && a.actor && <strong style={{ display: "block", fontSize: 14 }}>{a.actor === user?.username ? "Siz" : a.actor}</strong>}
                    <span className="small">{a.description}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </>
  );
}
