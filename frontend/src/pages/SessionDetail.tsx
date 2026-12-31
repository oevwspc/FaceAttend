import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api, unwrap, type Schemas } from "../api/client";
import { LiveCamera } from "../components/LiveCamera";
import { Badge, Confirm, ErrorBox, Loading, Modal, PageHead, useToast } from "../components/ui";
import { METHOD_LABEL, SESSION_CLASS, SESSION_LABEL, STATUS_CLASS, STATUS_LABEL, fmtDateTime, fmtTime, type AttendanceStatus } from "../lib/format";

type Roster = Schemas["RosterEntry"];
type RosterFilter = "all" | "none" | AttendanceStatus;
const LIVE_REFRESH_MS = 5000;

export function SessionDetailPage() {
  const id = Number(useParams().id);
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [ending, setEnding] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [filter, setFilter] = useState<RosterFilter>("all");
  const [history, setHistory] = useState<Roster | null>(null);

  const session = useQuery({
    queryKey: ["session", id],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/attendance/sessions/{session_id}", { params: { path: { session_id: id } }, signal })),
    // Oturum başka bir cihazdan bitirilebilir. Aktifken durum izlenir ki kamera açık kalmasın; sekme arka plandayken de
    // sürer (tarayıcı seyrekleştirebilir) ve sekmeye dönülünce hemen yenilenir. Oturum bitince sorgu durur.
    refetchInterval: (q) => (q.state.data?.status === "active" ? LIVE_REFRESH_MS : false),
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: (q) => (q.state.data?.status === "active" ? "always" : false),
  });
  const live = session.data?.status === "active";
  const roster = useQuery({
    enabled: !!session.data,
    queryKey: ["roster", id],
    queryFn: () => unwrap(api.GET("/api/v1/attendance/sessions/{session_id}/roster", { params: { path: { session_id: id } } })),
    refetchInterval: live ? 5000 : false,
  });
  const candidates = useQuery({
    enabled: !!session.data,
    queryKey: ["candidates", id],
    queryFn: () => unwrap(api.GET("/api/v1/attendance/sessions/{session_id}/candidates", { params: { path: { session_id: id }, query: { status: "pending" } } })),
    refetchInterval: live ? 5000 : false,
  });

  const refreshAll = () => {
    void qc.invalidateQueries({ queryKey: ["session", id] });
    void qc.invalidateQueries({ queryKey: ["roster", id] });
    void qc.invalidateQueries({ queryKey: ["candidates", id] });
    void qc.invalidateQueries({ queryKey: ["sessions"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };

  // Oturum bu sayfa açıkken bittiyse (başka cihazdan da olabilir) listeler son hâline getirilir: "yok" kayıtları, düşen adaylar.
  const wasLive = useRef(false);
  useEffect(() => {
    if (wasLive.current && session.data?.status === "ended") {
      void qc.invalidateQueries({ queryKey: ["roster", id] });
      void qc.invalidateQueries({ queryKey: ["candidates", id] });
    }
    wasLive.current = live;
  }, [id, live, qc, session.data?.status]);

  const start = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/attendance/sessions/{session_id}/start", { params: { path: { session_id: id } } })),
    onSuccess: () => { toast("Oturum başlatıldı."); refreshAll(); },
    onError: (e) => toast(e.message, true),
  });
  const remove = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/attendance/sessions/{session_id}", { params: { path: { session_id: id } } })),
    onSuccess: () => { toast("Planlı oturum silindi."); void qc.invalidateQueries({ queryKey: ["sessions"] }); navigate("/oturumlar"); },
  });
  const decide = useMutation({
    mutationFn: ({ cid, approve }: { cid: number; approve: boolean }) =>
      unwrap(api.POST(approve ? "/api/v1/attendance/sessions/{session_id}/candidates/{candidate_id}/approve" : "/api/v1/attendance/sessions/{session_id}/candidates/{candidate_id}/reject", { params: { path: { session_id: id, candidate_id: cid } } })),
    onSuccess: (c, v) => { toast(v.approve ? `${c.student.full_name} için yoklama yazıldı.` : "Eşleşme reddedildi."); refreshAll(); },
    onError: (e) => toast(e.message, true),
  });
  const mark = useMutation({
    mutationFn: async ({ entry, status }: { entry: Roster; status: AttendanceStatus }) => {
      if (entry.record) {
        return unwrap(api.PATCH("/api/v1/attendance/records/{record_id}", { params: { path: { record_id: entry.record.id } }, body: { attendance_status: status, reason: session.data?.status === "ended" ? "Oturum bittikten sonra düzeltildi" : null } }));
      }
      return unwrap(api.POST("/api/v1/attendance/sessions/{session_id}/records", { params: { path: { session_id: id } }, body: { student_id: entry.student_id, attendance_status: status } }));
    },
    onSuccess: (_r, v) => { toast(`${v.entry.full_name}: ${STATUS_LABEL[v.status]}`); refreshAll(); },
    onError: (e) => toast(e.message, true),
  });

  const counts = useMemo(() => {
    const c = { all: 0, none: 0, present: 0, late: 0, absent: 0, excused: 0 } as Record<RosterFilter, number>;
    for (const r of roster.data ?? []) { c.all++; c[r.record ? r.record.attendance_status : "none"]++; }
    return c;
  }, [roster.data]);
  const shown = (roster.data ?? []).filter((r) => filter === "all" || (filter === "none" ? !r.record : r.record?.attendance_status === filter));

  if (session.isLoading) return <Loading />;
  // Geçici bir yenileme hatası oturumun bittiği anlamına gelmez: eldeki veri ve kamera korunur. Kayıt silinmişse
  // veya yetki kalkmışsa ekran (ve kamera) kapanır.
  const denied = session.error instanceof ApiError && [403, 404].includes(session.error.status);
  if (!session.data || denied) return <ErrorBox error={session.error} />;
  const s = session.data;
  const pending = candidates.data ?? [];

  return (
    <>
      <PageHead
        crumb={<Link className="crumb" to="/oturumlar">Yoklama oturumları</Link>}
        title={`${s.course_code} ${s.course_name}`}
        sub={<>Derslik {s.classroom_name} · {s.start_time ? `${fmtDateTime(s.start_time)}'de başladı` : "henüz başlamadı"}{s.end_time ? ` · ${fmtTime(s.end_time)}'de bitti` : ""} · <Badge kind={SESSION_CLASS[s.status]}>{SESSION_LABEL[s.status]}</Badge></>}
        actions={
          s.status === "planned" ? (
            <>
              <button className="btn danger" onClick={() => setDeleting(true)}>Sil</button>
              <button className="btn primary" disabled={start.isPending} onClick={() => start.mutate()}>Oturumu başlat</button>
            </>
          ) : s.status === "active" ? (
            <button className="btn danger solid" onClick={() => setEnding(true)}>Oturumu bitir</button>
          ) : (
            <Link className="btn" to={`/raporlar?ders=${s.course_id}`}>Ders raporu</Link>
          )
        }
      />

      {session.error && <div className="alert warn" role="status">Oturumun durumu yenilenemedi; yeniden deneniyor. Ekrandaki bilgiler güncel olmayabilir.</div>}
      {s.status === "active" && (
        <section className="card card-pad" aria-label="Kamera">
          <h2>Kamera</h2>
          <p className="hint">Bu cihazın kamerası kullanılır. Yoklamayı aşağıdaki listeden her zaman elle alabilirsiniz; liste her 5 saniyede yenilenir.</p>
          <LiveCamera key={s.id} sessionId={s.id} onChange={refreshAll} />
        </section>
      )}
      {s.status === "planned" && <div className="alert warn">Oturum planlı. Başlatmadan yoklama alınamaz.</div>}

      <section className="stats" aria-label="Sayılar">
        <div className="stat"><span className="label">Var</span><span className="value">{s.counts.present}</span></div>
        <div className="stat"><span className="label">Geç</span><span className="value">{s.counts.late}</span></div>
        <div className="stat"><span className="label">Mazeretli</span><span className="value">{s.counts.excused}</span></div>
        <div className="stat"><span className="label">Yok</span><span className="value">{s.counts.absent}</span></div>
        <div className="stat"><span className="label">Kaydı yok</span><span className="value">{counts.none}</span><span className="sub">{s.counts.enrolled} kayıtlı öğrenci</span></div>
      </section>

      {(pending.length > 0 || s.status === "active") && (
        <section className="card card-pad">
          <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap", alignItems: "baseline" }}>
            <h2>Onay bekleyen eşleşmeler</h2>
            <span className="small muted">{pending.length} eşleşme</span>
          </div>
          {pending.length === 0 ? (
            <p className="hint">Bekleyen eşleşme yok. Kapıda benzerliği düşük çıkan öğrenciler burada belirir; öğrenciyi sınıfta görünce onaylayın.</p>
          ) : pending.map((c) => (
            <div className="candidate" key={c.id}>
              <span style={{ flex: "1 1 200px", display: "flex", flexDirection: "column", gap: 2 }}>
                <strong>{c.student.full_name}</strong>
                <span className="small" style={{ color: "var(--wait)" }}>{c.student.student_number} · benzerlik {c.similarity.toFixed(2).replace(".", ",")} · {c.seen_count} kez görüldü · son {fmtTime(c.last_seen_at)}</span>
              </span>
              <span className="actions">
                <button className="btn small" disabled={decide.isPending} onClick={() => decide.mutate({ cid: c.id, approve: false })}>Reddet</button>
                <button className="btn small primary" disabled={decide.isPending} onClick={() => decide.mutate({ cid: c.id, approve: true })}>Onayla</button>
              </span>
            </div>
          ))}
          {pending.length > 0 && <p className="hint">Benzerlik bir olasılık değildir. Oturum bitince karar verilmemiş eşleşmeler düşer.</p>}
        </section>
      )}

      <section className="card card-pad">
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
          <h2>Sınıf listesi</h2>
          <div className="chips" role="group" aria-label="Filtre">
            {([["all", "Tümü"], ["none", "Kaydı yok"], ["present", "Var"], ["late", "Geç"], ["absent", "Yok"], ["excused", "Mazeretli"]] as [RosterFilter, string][]).map(([k, l]) => (
              <button key={k} className="chip" aria-pressed={filter === k} onClick={() => setFilter(k)}>{l} ({counts[k]})</button>
            ))}
          </div>
        </div>
        {roster.isLoading ? <Loading /> : roster.error ? <ErrorBox error={roster.error} /> : shown.length === 0 ? (
          <p className="hint">{counts.all === 0 ? "Bu derse kayıtlı öğrenci yok. Ders ekranından öğrenci ekleyin." : "Bu filtrede öğrenci yok."}</p>
        ) : (
          <div className="roster">
            {shown.map((r) => (
              <div key={r.student_id} className={`r ${r.record?.attendance_status ?? ""}`}>
                <span style={{ fontWeight: 600 }}>{r.full_name}</span>
                <span style={{ fontSize: 12 }} className="muted">
                  {r.student_number}
                  {r.record && <> · {METHOD_LABEL[r.record.recognition_method]} · {fmtTime(r.record.recorded_at)}</>}
                </span>
                {s.status !== "planned" && (
                  <select
                    aria-label={`${r.full_name} yoklama durumu`}
                    value={r.record?.attendance_status ?? ""}
                    disabled={mark.isPending}
                    onChange={(e) => e.target.value && mark.mutate({ entry: r, status: e.target.value as AttendanceStatus })}
                  >
                    {!r.record && <option value="">Durum seçin</option>}
                    {(Object.keys(STATUS_LABEL) as AttendanceStatus[]).map((k) => <option key={k} value={k}>{STATUS_LABEL[k]}</option>)}
                  </select>
                )}
                {r.record && r.record.correction_count > 0 && (
                  <button className="btn link small" style={{ alignSelf: "flex-start", fontSize: 12 }} onClick={() => setHistory(r)}>{r.record.correction_count} düzeltme</button>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {ending && <EndModal session={s} pending={pending.length} onClose={() => setEnding(false)} onDone={refreshAll} />}
      {deleting && (
        <Confirm title="Planlı oturumu sil" body="Bu oturum silinecek. Başlamış oturumlar silinemez." confirmLabel="Oturumu sil" busy={remove.isPending} error={remove.error} onConfirm={() => remove.mutate()} onClose={() => setDeleting(false)} />
      )}
      {history?.record && <HistoryModal entry={history} onClose={() => setHistory(null)} />}
    </>
  );
}

function EndModal({ session, pending, onClose, onDone }: { session: Schemas["app__schemas__attendance__SessionResponse"]; pending: number; onClose: () => void; onDone: () => void }) {
  const [markAbsent, setMarkAbsent] = useState(true);
  const toast = useToast();
  const end = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/attendance/sessions/{session_id}/end", { params: { path: { session_id: session.id }, query: { mark_absent: markAbsent, force: pending > 0 } } })),
    onSuccess: (r) => {
      toast(`Oturum bitti. ${r.marked_absent} öğrenci "yok" yazıldı${r.expired_candidates ? `, ${r.expired_candidates} eşleşme düştü` : ""}.`);
      onDone();
      onClose();
    },
  });
  return (
    <Modal title="Oturumu bitir" onClose={onClose}>
      <p className="small" style={{ margin: 0, lineHeight: 1.5 }}>{session.course_code} oturumu kapanacak. Bitmiş oturumda kayıtlar sonradan düzeltilebilir.</p>
      <label className="check"><input type="checkbox" checked={markAbsent} onChange={(e) => setMarkAbsent(e.target.checked)} /><span>Kaydı olmayan öğrencileri "yok" yaz</span></label>
      {pending > 0 && <div className="alert warn">{pending} eşleşme hâlâ onay bekliyor. Bitirirseniz bu eşleşmeler düşer ve o öğrencilerin yoklaması yazılmaz.</div>}
      <ErrorBox error={end.error} />
      <div className="actions" style={{ justifyContent: "flex-end" }}>
        <button className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn danger solid" disabled={end.isPending} onClick={() => end.mutate()}>Oturumu bitir</button>
      </div>
    </Modal>
  );
}

function HistoryModal({ entry, onClose }: { entry: Roster; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["corrections", entry.record!.id],
    queryFn: () => unwrap(api.GET("/api/v1/attendance/records/{record_id}/corrections", { params: { path: { record_id: entry.record!.id } } })),
  });
  return (
    <Modal title={`${entry.full_name}: düzeltme geçmişi`} onClose={onClose}>
      {q.isLoading ? <Loading /> : q.error ? <ErrorBox error={q.error} /> : (
        <ul className="list">
          {q.data!.map((c) => (
            <li key={c.id}>
              <span className="time" style={{ width: 120 }}>{fmtDateTime(c.corrected_at)}</span>
              <span className="small"><Badge kind={STATUS_CLASS[c.previous_status]}>{STATUS_LABEL[c.previous_status]}</Badge> → <Badge kind={STATUS_CLASS[c.new_status]}>{STATUS_LABEL[c.new_status]}</Badge>{c.reason && <><br /><span className="muted">{c.reason}</span></>}</span>
            </li>
          ))}
        </ul>
      )}
    </Modal>
  );
}
