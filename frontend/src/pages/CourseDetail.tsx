import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Confirm, ErrorBox, Field, Loading, Modal, PageHead, Person, SearchBox, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { WEEKDAYS, hhmm } from "../lib/format";
import { useClassrooms, useDebounced } from "../lib/hooks";
import { CourseForm } from "./Courses";

export function CourseDetailPage() {
  const id = Number(useParams().id);
  const { isAdmin } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const navigate = useNavigate();
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [addingSlot, setAddingSlot] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const p = { params: { path: { course_id: id } } };
  const course = useQuery({ queryKey: ["course", id], queryFn: () => unwrap(api.GET("/api/v1/courses/{course_id}", p)) });
  const students = useQuery({ queryKey: ["course-students", id], queryFn: () => unwrap(api.GET("/api/v1/courses/{course_id}/students", p)) });
  const schedules = useQuery({ queryKey: ["course-schedules", id], queryFn: () => unwrap(api.GET("/api/v1/courses/{course_id}/schedules", p)) });
  const classrooms = useClassrooms();
  const roomName = new Map((classrooms.data ?? []).map((c) => [c.id, c.classroom_name]));

  const unenroll = useMutation({
    mutationFn: (sid: number) => unwrap(api.DELETE("/api/v1/courses/{course_id}/students/{student_id}", { params: { path: { course_id: id, student_id: sid } } })),
    onSuccess: () => { toast("Öğrenci dersten çıkarıldı."); void qc.invalidateQueries({ queryKey: ["course-students", id] }); void qc.invalidateQueries({ queryKey: ["course", id] }); },
    onError: (e) => toast(e.message, true),
  });
  const removeSlot = useMutation({
    mutationFn: (sid: number) => unwrap(api.DELETE("/api/v1/courses/{course_id}/schedules/{schedule_id}", { params: { path: { course_id: id, schedule_id: sid } } })),
    onSuccess: () => { toast("Ders saati silindi."); void qc.invalidateQueries({ queryKey: ["course-schedules", id] }); },
    onError: (e) => toast(e.message, true),
  });
  const remove = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/courses/{course_id}", p)),
    onSuccess: () => { toast("Ders silindi."); void qc.invalidateQueries({ queryKey: ["courses"] }); navigate("/dersler"); },
  });

  if (course.isLoading) return <Loading />;
  if (course.error || !course.data) return <ErrorBox error={course.error} />;
  const c = course.data;

  return (
    <>
      <PageHead
        crumb={<Link className="crumb" to="/dersler">Dersler ve program</Link>}
        title={`${c.course_code} ${c.course_name}`}
        sub={`Öğretmen: ${c.teacher?.full_name ?? "atanmadı"} · ${c.student_count} kayıtlı öğrenci`}
        actions={<>
          <Link className="btn" to={`/raporlar?ders=${c.id}`}>Rapor</Link>
          <Link className="btn" to={`/oturumlar?ders=${c.id}`}>Oturumlar</Link>
          {isAdmin && <button className="btn" onClick={() => setEditing(true)}>Düzenle</button>}
          {isAdmin && <button className="btn danger" onClick={() => setDeleting(true)}>Sil</button>}
        </>}
      />
      <section className="card card-pad">
        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10, alignItems: "center" }}>
          <h2>Haftalık program</h2>
          {isAdmin && <button className="btn small" onClick={() => setAddingSlot(true)}><Icon.plus />Ders saati ekle</button>}
        </div>
        {schedules.isLoading ? <Loading /> : schedules.data?.length ? (
          <div className="table-wrap">
            <div className="week">
              {WEEKDAYS.map((day, i) => (
                <div className="day" key={day}>
                  <h3>{day}</h3>
                  {schedules.data!.filter((s) => s.weekday === i).sort((a, b) => a.start_time.localeCompare(b.start_time)).map((s) => (
                    <div className="slot" key={s.id}>
                      <strong>{hhmm(s.start_time)}–{hhmm(s.end_time)}</strong>
                      <span>{roomName.get(s.classroom_id) ?? "Derslik"}</span>
                      {isAdmin && <button className="btn link small" style={{ alignSelf: "flex-start", minHeight: 28, padding: 0, fontSize: 12 }} onClick={() => removeSlot.mutate(s.id)}>Sil</button>}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>
        ) : <p className="hint">Bu dersin programı yok.{isAdmin ? " Ders saati ekleyin." : ""}</p>}
      </section>
      <section className="card" style={{ overflow: "hidden" }}>
        <div className="card-pad" style={{ paddingBottom: 8, flexDirection: "row", justifyContent: "space-between", flexWrap: "wrap", alignItems: "center" }}>
          <h2>Kayıtlı öğrenciler</h2>
          {isAdmin && <button className="btn small" onClick={() => setAdding(true)}><Icon.plus />Öğrenci ekle</button>}
        </div>
        {students.isLoading ? <Loading /> : students.data?.length ? (
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 480 }}>
              <thead><tr><th>Öğrenci</th><th>Numara</th>{isAdmin && <th><span className="sr-only">İşlem</span></th>}</tr></thead>
              <tbody>
                {students.data.map((s) => (
                  <tr key={s.id}>
                    <td><Person name={s.full_name} sub={s.email ?? undefined} /></td>
                    <td className="small">{s.student_number}</td>
                    {isAdmin && <td style={{ textAlign: "right" }}><button className="btn small danger" disabled={unenroll.isPending} onClick={() => unenroll.mutate(s.id)}>Dersten çıkar</button></td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="hint" style={{ padding: "0 20px 20px" }}>Bu derse kayıtlı öğrenci yok.</p>}
      </section>
      {editing && <CourseForm course={c} onClose={() => setEditing(false)} />}
      {adding && <EnrollModal courseId={id} enrolled={new Set((students.data ?? []).map((s) => s.id))} onClose={() => setAdding(false)} />}
      {addingSlot && <ScheduleModal courseId={id} onClose={() => setAddingSlot(false)} />}
      {deleting && <Confirm title="Dersi sil" body={`${c.course_code} kalıcı olarak silinecek. Oturumu olan dersler silinemeyebilir.`} confirmLabel="Dersi sil" busy={remove.isPending} error={remove.error} onConfirm={() => remove.mutate()} onClose={() => setDeleting(false)} />}
    </>
  );
}

function EnrollModal({ courseId, enrolled, onClose }: { courseId: number; enrolled: Set<number>; onClose: () => void }) {
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const q = useDebounced(search);
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["students", "pick", q], queryFn: () => unwrap(api.GET("/api/v1/students", { params: { query: { search: q || undefined, limit: 50 } } })) });
  const save = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/courses/{course_id}/students", { params: { path: { course_id: courseId } }, body: { student_ids: [...picked] } })),
    onSuccess: (r) => { toast(`${r.enrolled.length} öğrenci derse eklendi.`); void qc.invalidateQueries({ queryKey: ["course-students", courseId] }); void qc.invalidateQueries({ queryKey: ["course", courseId] }); onClose(); },
  });
  const toggle = (id: number) => setPicked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  return (
    <Modal title="Derse öğrenci ekle" onClose={onClose}>
      <SearchBox value={search} onChange={setSearch} placeholder="Ad veya numara" />
      <div style={{ maxHeight: 320, overflowY: "auto", display: "flex", flexDirection: "column", gap: 2 }}>
        {list.data?.map((s) => (
          <label key={s.id} className="check" style={{ padding: "8px 4px", borderTop: "1px solid var(--line-2)", alignItems: "center", opacity: enrolled.has(s.id) ? 0.55 : 1 }}>
            <input type="checkbox" disabled={enrolled.has(s.id)} checked={enrolled.has(s.id) || picked.has(s.id)} onChange={() => toggle(s.id)} />
            <span>{s.full_name} <span className="muted small">{s.student_number}{enrolled.has(s.id) ? " · zaten kayıtlı" : ""}</span></span>
          </label>
        ))}
      </div>
      <ErrorBox error={save.error} />
      <div className="actions" style={{ justifyContent: "flex-end" }}>
        <button className="btn" onClick={onClose}>Vazgeç</button>
        <button className="btn primary" disabled={picked.size === 0 || save.isPending} onClick={() => save.mutate()}>{picked.size} öğrenciyi ekle</button>
      </div>
    </Modal>
  );
}

function ScheduleModal({ courseId, onClose }: { courseId: number; onClose: () => void }) {
  const classrooms = useClassrooms();
  const [form, setForm] = useState({ classroom_id: "", weekday: "0", start_time: "09:00", end_time: "10:50" });
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/courses/{course_id}/schedules", { params: { path: { course_id: courseId } }, body: { classroom_id: Number(form.classroom_id), weekday: Number(form.weekday), start_time: form.start_time, end_time: form.end_time } })),
    onSuccess: () => { toast("Ders saati eklendi."); void qc.invalidateQueries({ queryKey: ["course-schedules", courseId] }); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <Modal title="Ders saati ekle" onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <Field label="Gün"><select value={form.weekday} onChange={(e) => setForm({ ...form, weekday: e.target.value })}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>
        <div className="form-row">
          <Field label="Başlangıç"><input type="time" required value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} /></Field>
          <Field label="Bitiş"><input type="time" required value={form.end_time} onChange={(e) => setForm({ ...form, end_time: e.target.value })} /></Field>
        </div>
        <Field label="Derslik"><select required value={form.classroom_id} onChange={(e) => setForm({ ...form, classroom_id: e.target.value })}><option value="" disabled>Derslik seçin</option>{classrooms.data?.map((c) => <option key={c.id} value={c.id}>{c.classroom_name}</option>)}</select></Field>
        <ErrorBox error={save.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={save.isPending}>Ders saatini ekle</button>
        </div>
      </form>
    </Modal>
  );
}
