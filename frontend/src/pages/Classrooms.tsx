import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "../api/client";
import { Badge, Confirm, Empty, ErrorBox, Field, Loading, Modal, PageHead, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { WEEKDAYS, hhmm } from "../lib/format";

type Classroom = Schemas["ClassroomResponse"];

export function ClassroomsPage() {
  const [editing, setEditing] = useState<Classroom | "new" | null>(null);
  const [deleting, setDeleting] = useState<Classroom | null>(null);
  const [schedule, setSchedule] = useState<Classroom | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["classrooms", "all"], queryFn: () => unwrap(api.GET("/api/v1/classrooms", { params: { query: { limit: 200 } } })) });
  const active = useQuery({ queryKey: ["sessions", "active-all"], queryFn: () => unwrap(api.GET("/api/v1/attendance/sessions", { params: { query: { status: "active", limit: 200 } } })) });
  const busy = new Map((active.data ?? []).map((s) => [s.classroom_id, s]));
  const remove = useMutation({
    mutationFn: (c: Classroom) => unwrap(api.DELETE("/api/v1/classrooms/{classroom_id}", { params: { path: { classroom_id: c.id } } })),
    onSuccess: () => { toast("Derslik silindi."); void qc.invalidateQueries({ queryKey: ["classrooms"] }); setDeleting(null); },
  });
  return (
    <>
      <PageHead title="Derslikler" sub={list.data ? `${list.data.length} derslik` : " "} actions={<button className="btn primary" onClick={() => setEditing("new")}><Icon.plus />Yeni derslik</button>} />
      {list.isLoading ? <Loading /> : list.error ? <ErrorBox error={list.error} /> : list.data!.length === 0 ? <div className="card"><Empty title="Derslik yok">Oturum açabilmek için önce bir derslik ekleyin.</Empty></div> : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: 14 }}>
          {list.data!.map((c) => {
            const s = busy.get(c.id);
            return (
              <div key={c.id} className="card card-pad">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
                  <h2 style={{ fontSize: 22, fontWeight: 800 }}>{c.classroom_name}</h2>
                  <Badge kind="b-grey">Kamera bağlı değil</Badge>
                </div>
                <span className="small" style={{ color: "var(--ink-2)" }}>{c.capacity} kişilik</span>
                <span className="small muted">{s ? `Şu an ${s.course_code} oturumu açık.` : "Şu an açık oturum yok."}</span>
                <div className="actions" style={{ marginTop: "auto" }}>
                  <button className="btn small" onClick={() => setSchedule(c)}>Programı gör</button>
                  <button className="btn small" onClick={() => setEditing(c)}>Düzenle</button>
                  <button className="btn small danger" onClick={() => setDeleting(c)}>Sil</button>
                </div>
              </div>
            );
          })}
        </div>
      )}
      <p className="hint">Kapı kamerası durumu, kamera entegrasyonu tamamlandığında burada görünecek. API'de bunun için henüz bir uç yok.</p>
      {editing && <ClassroomForm classroom={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {schedule && <ScheduleView classroom={schedule} onClose={() => setSchedule(null)} />}
      {deleting && <Confirm title="Dersliği sil" body={`${deleting.classroom_name} silinecek. Programda veya oturumda kullanılan derslik silinemeyebilir.`} confirmLabel="Sil" busy={remove.isPending} error={remove.error} onConfirm={() => remove.mutate(deleting)} onClose={() => { setDeleting(null); remove.reset(); }} />}
    </>
  );
}

function ClassroomForm({ classroom, onClose }: { classroom: Classroom | null; onClose: () => void }) {
  const [form, setForm] = useState({ classroom_name: classroom?.classroom_name ?? "", capacity: String(classroom?.capacity ?? 40) });
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => {
      const body = { classroom_name: form.classroom_name.trim(), capacity: Number(form.capacity) };
      return classroom ? unwrap(api.PATCH("/api/v1/classrooms/{classroom_id}", { params: { path: { classroom_id: classroom.id } }, body })) : unwrap(api.POST("/api/v1/classrooms", { body }));
    },
    onSuccess: () => { toast(classroom ? "Derslik güncellendi." : "Derslik eklendi."); void qc.invalidateQueries({ queryKey: ["classrooms"] }); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <Modal title={classroom ? "Dersliği düzenle" : "Yeni derslik"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <Field label="Derslik adı"><input required value={form.classroom_name} onChange={(e) => setForm({ ...form, classroom_name: e.target.value })} placeholder="B-201" /></Field>
        <Field label="Kapasite"><input type="number" min={1} max={10000} required value={form.capacity} onChange={(e) => setForm({ ...form, capacity: e.target.value })} /></Field>
        <ErrorBox error={save.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={save.isPending}>{classroom ? "Kaydet" : "Dersliği ekle"}</button>
        </div>
      </form>
    </Modal>
  );
}

function ScheduleView({ classroom, onClose }: { classroom: Classroom; onClose: () => void }) {
  const q = useQuery({ queryKey: ["classroom-schedules", classroom.id], queryFn: () => unwrap(api.GET("/api/v1/classrooms/{classroom_id}/schedules", { params: { path: { classroom_id: classroom.id } } })) });
  const courses = useQuery({ queryKey: ["courses", "all"], queryFn: () => unwrap(api.GET("/api/v1/courses", { params: { query: { limit: 200 } } })) });
  const name = new Map((courses.data ?? []).map((c) => [c.id, `${c.course_code} ${c.course_name}`]));
  return (
    <Modal title={`${classroom.classroom_name} programı`} onClose={onClose}>
      {q.isLoading ? <Loading /> : q.data?.length ? (
        <ul className="list">
          {[...q.data].sort((a, b) => a.weekday - b.weekday || a.start_time.localeCompare(b.start_time)).map((s) => (
            <li key={s.id}><span className="time" style={{ width: 150 }}>{WEEKDAYS[s.weekday]} {hhmm(s.start_time)}–{hhmm(s.end_time)}</span><span className="small">{name.get(s.course_id) ?? "Ders"}</span></li>
          ))}
        </ul>
      ) : <p className="hint">Bu derslikte programlı ders yok.</p>}
    </Modal>
  );
}
