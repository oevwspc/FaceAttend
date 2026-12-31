import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, unwrapPage, type Schemas } from "../api/client";
import { Badge, Chips, Empty, ErrorBox, Field, Loading, Modal, PageHead, Pager, Person, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { SESSION_CLASS, SESSION_LABEL, fmtDateTime, type SessionStatus } from "../lib/format";
import { useClassrooms, useCourses } from "../lib/hooks";

type Filter = "all" | SessionStatus;
const LIMIT = 20;

export function SessionsPage() {
  const [params, setParams] = useSearchParams();
  const status = (params.get("durum") as Filter) || "all";
  const courseId = params.get("ders") ? Number(params.get("ders")) : undefined;
  const [skip, setSkip] = useState(0);
  const courses = useCourses();
  const qc = useQueryClient();
  const toast = useToast();

  const list = useQuery({
    queryKey: ["sessions", status, courseId, skip],
    queryFn: () =>
      unwrapPage(api.GET("/api/v1/attendance/sessions", { params: { query: { status: status === "all" ? undefined : status, course_id: courseId, skip, limit: LIMIT } } })),
  });

  const start = useMutation({
    mutationFn: (id: number) => unwrap(api.POST("/api/v1/attendance/sessions/{session_id}/start", { params: { path: { session_id: id } } })),
    onSuccess: (s) => {
      toast(`${s.course_code} oturumu başlatıldı.`);
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (e) => toast(e.message, true),
  });

  const setParam = (k: string, v?: string) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v); else next.delete(k);
    next.delete("yeni");
    setParams(next, { replace: true });
    setSkip(0);
  };

  return (
    <>
      <PageHead
        title="Yoklama oturumları"
        sub="Oturum önce planlı açılır; başlattığınızda dersliğin kapı kamerası öğrencileri tanımaya başlar."
        actions={<button className="btn primary" onClick={() => setParam("yeni", "1")}><Icon.plus />Yeni oturum</button>}
      />
      <section className="card" style={{ overflow: "hidden" }}>
        <div className="toolbar">
          <select className="input" aria-label="Ders" value={courseId ?? ""} onChange={(e) => setParam("ders", e.target.value || undefined)} style={{ flex: "1 1 220px" }}>
            <option value="">Tüm dersler</option>
            {courses.data?.map((c) => <option key={c.id} value={c.id}>{c.course_code} {c.course_name}</option>)}
          </select>
          <Chips<Filter>
            label="Durum"
            value={status}
            onChange={(v) => setParam("durum", v === "all" ? undefined : v)}
            options={[{ value: "all", label: "Tümü" }, { value: "active", label: "Aktif" }, { value: "planned", label: "Planlı" }, { value: "ended", label: "Bitti" }]}
          />
        </div>
        {list.isLoading ? <Loading /> : list.error ? <div style={{ padding: 16 }}><ErrorBox error={list.error} /></div> : list.data!.items.length === 0 ? (
          <Empty title="Oturum bulunamadı">Yeni bir oturum açarak yoklamaya başlayın.</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 760 }}>
              <thead><tr><th>Ders</th><th>Zaman</th><th>Durum</th><th>Yoklama</th><th><span className="sr-only">İşlem</span></th></tr></thead>
              <tbody>
                {list.data!.items.map((s) => (
                  <tr key={s.id}>
                    <td><Link to={`/oturumlar/${s.id}`} style={{ color: "inherit", textDecoration: "none" }}><Person name={`${s.course_code} ${s.course_name}`} sub={s.classroom_name} /></Link></td>
                    <td className="small">{s.start_time ? fmtDateTime(s.start_time) : `Oluşturuldu: ${fmtDateTime(s.created_at)}`}</td>
                    <td><Badge kind={SESSION_CLASS[s.status]}>{SESSION_LABEL[s.status]}</Badge></td>
                    <td className="small">{s.status === "planned" ? <span className="muted">Başlamadı</span> : <Counts s={s} />}</td>
                    <td style={{ textAlign: "right" }}>
                      {s.status === "planned" ? (
                        <button className="btn small primary" disabled={start.isPending} onClick={() => start.mutate(s.id)}>Başlat</button>
                      ) : (
                        <Link className="btn small" to={`/oturumlar/${s.id}`}>{s.status === "active" ? "Yoklamayı aç" : "Kayıtlar"}</Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && <Pager skip={skip} limit={LIMIT} total={list.data.total} onChange={setSkip} />}
      </section>
      {params.get("yeni") && <NewSessionModal onClose={() => setParam("yeni")} />}
    </>
  );
}

function Counts({ s }: { s: Schemas["app__schemas__attendance__SessionResponse"] }) {
  const c = s.counts;
  return (
    <span>
      <strong>{c.present}</strong> var · <strong>{c.late}</strong> geç · <strong>{c.absent}</strong> yok
      {c.excused > 0 && <> · <strong>{c.excused}</strong> mazeretli</>} <span className="muted">/ {c.enrolled}</span>
    </span>
  );
}

function NewSessionModal({ onClose }: { onClose: () => void }) {
  const courses = useCourses();
  const classrooms = useClassrooms();
  const [courseId, setCourseId] = useState("");
  const [classroomId, setClassroomId] = useState("");
  const [startNow, setStartNow] = useState(true);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();

  const create = useMutation({
    mutationFn: async () => {
      const s = await unwrap(api.POST("/api/v1/attendance/sessions", { body: { course_id: Number(courseId), classroom_id: Number(classroomId) } }));
      if (startNow) return unwrap(api.POST("/api/v1/attendance/sessions/{session_id}/start", { params: { path: { session_id: s.id } } }));
      return s;
    },
    onSuccess: (s) => {
      void qc.invalidateQueries({ queryKey: ["sessions"] });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
      toast(startNow ? "Oturum başlatıldı." : "Oturum planlandı.");
      navigate(`/oturumlar/${s.id}`);
    },
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    create.mutate();
  }

  return (
    <Modal title="Yeni oturum" onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <Field label="Ders">
          <select required value={courseId} onChange={(e) => setCourseId(e.target.value)}>
            <option value="" disabled>Ders seçin</option>
            {courses.data?.map((c) => <option key={c.id} value={c.id}>{c.course_code} {c.course_name}</option>)}
          </select>
        </Field>
        <Field label="Derslik">
          <select required value={classroomId} onChange={(e) => setClassroomId(e.target.value)}>
            <option value="" disabled>Derslik seçin</option>
            {classrooms.data?.map((c) => <option key={c.id} value={c.id}>{c.classroom_name} ({c.capacity} kişilik)</option>)}
          </select>
        </Field>
        <label className="check"><input type="checkbox" checked={startNow} onChange={(e) => setStartNow(e.target.checked)} /><span>Hemen başlat<br /><span className="hint">15 dakikadan sonra girenler geç sayılır.</span></span></label>
        <ErrorBox error={create.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={create.isPending}>{startNow ? "Oluştur ve başlat" : "Oturumu planla"}</button>
        </div>
      </form>
    </Modal>
  );
}
