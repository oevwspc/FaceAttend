import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, unwrap, unwrapPage, type Schemas } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Badge, Confirm, Empty, ErrorBox, Field, Loading, Modal, PageHead, Pager, Person, SearchBox, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { ENROLLMENT_LABEL, STATUS_CLASS, STATUS_LABEL, fmtDateTime, fmtDay } from "../lib/format";
import { useCourses, useDebounced } from "../lib/hooks";

type Student = Schemas["StudentResponse"];
type Enrollment = Schemas["FaceEnrollmentResponse"];
const LIMIT = 25;
const ENR_CLASS: Record<Enrollment["enrollment_status"], string> = { active: "b-blue", pending: "b-orange", revoked: "b-red" };

export function StudentsPage() {
  const { isAdmin } = useAuth();
  const [search, setSearch] = useState("");
  const [courseId, setCourseId] = useState("");
  const [skip, setSkip] = useState(0);
  const [selected, setSelected] = useState<Student | null>(null);
  const [editing, setEditing] = useState<Student | "new" | null>(null);
  const q = useDebounced(search);
  const courses = useCourses();

  useEffect(() => setSkip(0), [q, courseId]);

  const list = useQuery({
    queryKey: ["students", q, courseId, skip],
    queryFn: () => unwrapPage(api.GET("/api/v1/students", { params: { query: { search: q || undefined, course_id: courseId ? Number(courseId) : undefined, skip, limit: LIMIT } } })),
  });
  const enrollments = useQuery({
    enabled: isAdmin,
    queryKey: ["face-enrollments", "all"],
    queryFn: () => unwrap(api.GET("/api/v1/face-enrollments", { params: { query: { limit: 200 } } })),
  });
  const enrMap = new Map((enrollments.data ?? []).map((e) => [e.student_id, e]));

  useEffect(() => {
    if (!selected && list.data?.items.length) setSelected(list.data.items[0]);
  }, [list.data, selected]);

  return (
    <>
      <PageHead
        title="Öğrenciler"
        sub={list.data ? `${list.data.total.toLocaleString("tr-TR")} öğrenci${isAdmin ? "" : " (derslerinize kayıtlı)"}` : " "}
        actions={isAdmin && <button className="btn primary" onClick={() => setEditing("new")}><Icon.plus />Yeni öğrenci</button>}
      />
      <div className="row">
        <section className="card grow-3" style={{ overflow: "hidden" }}>
          <div className="toolbar">
            <SearchBox value={search} onChange={setSearch} placeholder="Ad, numara veya e-posta" />
            <select className="input" aria-label="Ders" value={courseId} onChange={(e) => setCourseId(e.target.value)} style={{ flex: "0 1 260px" }}>
              <option value="">Tüm dersler</option>
              {courses.data?.map((c) => <option key={c.id} value={c.id}>{c.course_code} {c.course_name}</option>)}
            </select>
          </div>
          {list.isLoading ? <Loading /> : list.error ? <div style={{ padding: 16 }}><ErrorBox error={list.error} /></div> : list.data!.items.length === 0 ? (
            <Empty title="Öğrenci bulunamadı">{isAdmin ? "Aramayı değiştirin veya yeni öğrenci ekleyin." : "Derslerinize kayıtlı öğrenci yok."}</Empty>
          ) : (
            <div className="table-wrap">
              <table className="table" style={{ minWidth: 560 }}>
                <thead><tr><th>Öğrenci</th><th>Numara</th>{isAdmin && <th>Yüz kaydı</th>}</tr></thead>
                <tbody>
                  {list.data!.items.map((s) => {
                    const e = enrMap.get(s.id);
                    return (
                      <tr key={s.id} className={selected?.id === s.id ? "selected" : ""}>
                        <td><button className="row-btn" onClick={() => setSelected(s)} aria-pressed={selected?.id === s.id}><Person name={s.full_name} sub={s.email ?? "e-posta yok"} /></button></td>
                        <td className="small">{s.student_number}</td>
                        {isAdmin && <td>{e ? <Badge kind={ENR_CLASS[e.enrollment_status]}>{ENROLLMENT_LABEL[e.enrollment_status]}{e.enrollment_status === "pending" ? ` (${e.sample_count})` : ""}</Badge> : <Badge kind="b-grey">Kayıt yok</Badge>}</td>}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
          {list.data && <Pager skip={skip} limit={LIMIT} total={list.data.total} onChange={setSkip} />}
        </section>
        {selected && <StudentPanel key={selected.id} student={selected} onEdit={() => setEditing(selected)} onDeleted={() => setSelected(null)} />}
      </div>
      {editing && <StudentForm student={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={(s) => setSelected(s)} />}
    </>
  );
}

function StudentPanel({ student, onEdit, onDeleted }: { student: Student; onEdit: () => void; onDeleted: () => void }) {
  const { isAdmin } = useAuth();
  const [deleting, setDeleting] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const courses = useQuery({ queryKey: ["student-courses", student.id], queryFn: () => unwrap(api.GET("/api/v1/students/{student_id}/courses", { params: { path: { student_id: student.id } } })) });
  const history = useQuery({ queryKey: ["student-attendance", student.id], queryFn: () => unwrap(api.GET("/api/v1/students/{student_id}/attendance", { params: { path: { student_id: student.id }, query: { limit: 6 } } })) });
  const remove = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/students/{student_id}", { params: { path: { student_id: student.id } } })),
    onSuccess: () => { toast("Öğrenci silindi."); void qc.invalidateQueries({ queryKey: ["students"] }); onDeleted(); },
  });
  return (
    <aside className="card card-pad grow-2" aria-label="Öğrenci ayrıntısı">
      <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
        <span className="avatar" style={{ width: 52, height: 52, fontSize: 18, background: "var(--navy)", color: "#fff" }} aria-hidden="true">{student.full_name.split(" ").map((w) => w[0]).slice(0, 2).join("")}</span>
        <div style={{ flex: 1 }}>
          <h2>{student.full_name}</h2>
          <span className="small muted">{student.student_number} · {courses.data ? `${courses.data.length} derse kayıtlı` : "…"}</span>
        </div>
        {isAdmin && <button className="btn small" onClick={onEdit}>Düzenle</button>}
      </div>
      {isAdmin && <FaceEnrollmentPanel studentId={student.id} />}
      <div>
        <h3 style={{ fontSize: 15, marginBottom: 6 }}>Dersleri</h3>
        {courses.data?.length ? <p className="small" style={{ margin: 0 }}>{courses.data.map((c) => c.course_code).join(", ")}</p> : <p className="hint">Kayıtlı olduğu ders yok.</p>}
      </div>
      <div>
        <h3 style={{ fontSize: 15, marginBottom: 2 }}>Son yoklamaları</h3>
        {history.data?.length ? (
          <ul className="list">
            {history.data.map((h) => (
              <li key={h.record_id} style={{ alignItems: "center" }}>
                <span className="time">{fmtDay(h.session_date ?? h.recorded_at)}</span>
                <span className="small" style={{ flex: 1 }}>{h.course_code}</span>
                <Badge kind={STATUS_CLASS[h.attendance_status]}>{STATUS_LABEL[h.attendance_status]}</Badge>
              </li>
            ))}
          </ul>
        ) : <p className="hint">Henüz yoklama kaydı yok.</p>}
      </div>
      {isAdmin && <div><button className="btn danger small" onClick={() => setDeleting(true)}>Öğrenciyi sil</button></div>}
      {deleting && <Confirm title="Öğrenciyi sil" body={<>{student.full_name} kalıcı olarak silinecek. Yoklama kaydı olan öğrenciler silinemeyebilir.</>} confirmLabel="Sil" busy={remove.isPending} error={remove.error} onConfirm={() => remove.mutate()} onClose={() => setDeleting(false)} />}
    </aside>
  );
}

function FaceEnrollmentPanel({ studentId }: { studentId: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const [consent, setConsent] = useState(false);
  const key = ["face-enrollment", studentId];
  const enr = useQuery({
    queryKey: key,
    retry: false,
    queryFn: async () => {
      try {
        return await unwrap(api.GET("/api/v1/face-enrollments/students/{student_id}", { params: { path: { student_id: studentId } } }));
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
  const done = (msg: string) => () => { toast(msg); void qc.invalidateQueries({ queryKey: key }); void qc.invalidateQueries({ queryKey: ["face-enrollments"] }); };
  const p = { params: { path: { student_id: studentId } } };
  const create = useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/face-enrollments/students/{student_id}", { ...p, body: { consent_confirmed: true } })), onSuccess: done("Rıza kaydedildi.") });
  const upload = useMutation({
    mutationFn: async (file: File) => {
      if (!["image/jpeg", "image/png"].includes(file.type)) throw new ApiError(415, "Yalnızca JPEG veya PNG fotoğraf yükleyin.");
      return unwrap(api.POST("/api/v1/face-enrollments/students/{student_id}/samples", { ...p, body: file as unknown as string, bodySerializer: (b) => b as unknown as BodyInit, headers: { "Content-Type": file.type } }));
    },
    onSuccess: done("Örnek eklendi."),
    onError: (e) => toast(e.message, true),
  });
  const activate = useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/face-enrollments/students/{student_id}/activate", p)), onSuccess: done("Yüz kaydı etkinleştirildi."), onError: (e) => toast(e.message, true) });
  const revoke = useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/face-enrollments/students/{student_id}/revoke", p)), onSuccess: done("Yüz kaydı iptal edildi."), onError: (e) => toast(e.message, true) });
  const remove = useMutation({ mutationFn: () => unwrap(api.DELETE("/api/v1/face-enrollments/students/{student_id}", p)), onSuccess: done("Yüz verisi silindi."), onError: (e) => toast(e.message, true) });

  if (enr.isLoading) return <Loading />;
  if (enr.error) return <ErrorBox error={enr.error} />;
  const e = enr.data;
  const n = e?.sample_count ?? 0;
  const status = e?.enrollment_status;
  const MIN = 3, MAX = 10;
  const step = (doneIf: boolean, nowIf: boolean) => `step-n${doneIf ? " done" : nowIf ? " now" : ""}`;

  return (
    <section style={{ borderTop: "1px solid var(--line-2)", borderBottom: "1px solid var(--line-2)", padding: "16px 0", display: "flex", flexDirection: "column", gap: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
        <h3 style={{ fontSize: 16 }}>Yüz kaydı</h3>
        {status && <Badge kind={ENR_CLASS[status]}>{ENROLLMENT_LABEL[status]}</Badge>}
      </div>
      <ol className="steps">
        <li>
          <span className={step(!!e, !e)}>1</span>
          <div style={{ display: "flex", flexDirection: "column", gap: 8, flex: 1 }}>
            <strong>Açık rıza</strong>
            {e ? <span className="hint">{fmtDateTime(e.consent_given_at)} tarihinde kaydedildi.</span> : (
              <>
                <label className="check small"><input type="checkbox" checked={consent} onChange={(ev) => setConsent(ev.target.checked)} /><span>Öğrenci, yüz verisinin yoklama için işlenmesine açık rıza verdi.</span></label>
                <div><button className="btn small primary" disabled={!consent || create.isPending} onClick={() => create.mutate()}>Rızayı kaydet</button></div>
                <ErrorBox error={create.error} />
              </>
            )}
          </div>
        </li>
        <li>
          <span className={step(n >= MIN, !!e && n < MIN && status !== "revoked")}>2</span>
          <div style={{ display: "flex", flexDirection: "column", gap: 8, flex: 1 }}>
            <strong>Fotoğraf örnekleri</strong>
            <span className="hint">Her fotoğrafta tek, net bir yüz olmalı. En az {MIN}, en fazla {MAX} örnek. Fotoğraflar saklanmaz.</span>
            <div className="dots" aria-label={`${n} örnek eklendi`}>{Array.from({ length: MAX }, (_, k) => <span key={k} className={k < n ? "on" : k < MIN ? "need" : ""} />)}</div>
            {e && status === "pending" && n < MAX && (
              <div>
                <input ref={fileRef} type="file" accept="image/jpeg,image/png" className="sr-only" onChange={(ev) => { const f = ev.target.files?.[0]; if (f) upload.mutate(f); ev.target.value = ""; }} />
                <button className="btn small" disabled={upload.isPending} onClick={() => fileRef.current?.click()}><Icon.camera />{upload.isPending ? "Yükleniyor…" : "Fotoğraf yükle"}</button>
              </div>
            )}
          </div>
        </li>
        <li>
          <span className={step(status === "active", status === "pending" && n >= MIN)}>3</span>
          <div style={{ display: "flex", flexDirection: "column", gap: 8, flex: 1 }}>
            <strong>Etkinleştir</strong>
            <span className="hint">
              {status === "active" ? "Kayıt aktif. Öğrenci kayıtlı olduğu derslerde kapıda tanınır." : status === "revoked" ? "Kayıt iptal edildi. Yeniden başlatmak için yüz verisini silip baştan kaydedin." : n >= MIN ? "Örnekler yeterli." : `En az ${MIN} örnek gerekiyor.`}
            </span>
            {status === "pending" && n >= MIN && <div><button className="btn small primary" disabled={activate.isPending} onClick={() => activate.mutate()}>Yüz kaydını etkinleştir</button></div>}
          </div>
        </li>
      </ol>
      {e && (
        <div className="actions">
          {status !== "revoked" && <button className="btn small danger" disabled={revoke.isPending} onClick={() => revoke.mutate()}>Kaydı iptal et</button>}
          <button className="btn small danger" disabled={remove.isPending} onClick={() => window.confirm("Yüz verisi kalıcı olarak silinsin mi?") && remove.mutate()}>Yüz verisini sil</button>
        </div>
      )}
    </section>
  );
}

function StudentForm({ student, onClose, onSaved }: { student: Student | null; onClose: () => void; onSaved: (s: Student) => void }) {
  const [form, setForm] = useState({ full_name: student?.full_name ?? "", student_number: student?.student_number ?? "", email: student?.email ?? "" });
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => {
      const body = { full_name: form.full_name.trim(), student_number: form.student_number.trim(), email: form.email.trim() || null };
      return student
        ? unwrap(api.PATCH("/api/v1/students/{student_id}", { params: { path: { student_id: student.id } }, body }))
        : unwrap(api.POST("/api/v1/students", { body }));
    },
    onSuccess: (s) => { toast(student ? "Öğrenci güncellendi." : "Öğrenci eklendi."); void qc.invalidateQueries({ queryKey: ["students"] }); onSaved(s); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <Modal title={student ? "Öğrenciyi düzenle" : "Yeni öğrenci"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <Field label="Ad soyad"><input required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
        <Field label="Öğrenci numarası"><input required value={form.student_number} onChange={(e) => setForm({ ...form, student_number: e.target.value })} /></Field>
        <Field label="E-posta" hint="İsteğe bağlı"><input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <ErrorBox error={save.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={save.isPending}>{student ? "Değişiklikleri kaydet" : "Öğrenciyi ekle"}</button>
        </div>
      </form>
    </Modal>
  );
}
