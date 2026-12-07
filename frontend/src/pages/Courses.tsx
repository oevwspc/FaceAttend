import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrapPage, unwrap, type Schemas } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Badge, Empty, ErrorBox, Field, Loading, Modal, PageHead, Pager, Person, SearchBox, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { useDebounced, useTeachers } from "../lib/hooks";

const LIMIT = 25;

export function CoursesPage() {
  const { isAdmin, user } = useAuth();
  const [search, setSearch] = useState("");
  const [skip, setSkip] = useState(0);
  const [creating, setCreating] = useState(false);
  const q = useDebounced(search);
  const teachers = useTeachers(isAdmin);
  const tMap = new Map((teachers.data ?? []).map((t) => [t.id, t.full_name]));
  const list = useQuery({
    queryKey: ["courses", q, skip],
    queryFn: () => unwrapPage(api.GET("/api/v1/courses", { params: { query: { search: q || undefined, skip, limit: LIMIT } } })),
  });
  return (
    <>
      <PageHead
        title="Dersler ve program"
        sub={list.data ? `${list.data.total} ders${isAdmin ? "" : " (size atanmış)"}` : " "}
        actions={isAdmin && <button className="btn primary" onClick={() => setCreating(true)}><Icon.plus />Yeni ders</button>}
      />
      <section className="card" style={{ overflow: "hidden" }}>
        <div className="toolbar"><SearchBox value={search} onChange={(v) => { setSearch(v); setSkip(0); }} placeholder="Ders kodu veya adı" /></div>
        {list.isLoading ? <Loading /> : list.error ? <div style={{ padding: 16 }}><ErrorBox error={list.error} /></div> : list.data!.items.length === 0 ? (
          <Empty title="Ders bulunamadı">{isAdmin ? "Yeni ders ekleyerek başlayın." : "Size atanmış ders yok."}</Empty>
        ) : (
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 560 }}>
              <thead><tr><th>Ders</th><th>Öğretmen</th><th><span className="sr-only">İşlem</span></th></tr></thead>
              <tbody>
                {list.data!.items.map((c) => (
                  <tr key={c.id}>
                    <td><Link to={`/dersler/${c.id}`} style={{ color: "inherit", textDecoration: "none" }}><Person name={c.course_name} sub={c.course_code} /></Link></td>
                    <td className="small">{c.teacher_id ? (isAdmin ? tMap.get(c.teacher_id) ?? "…" : user?.full_name ?? "Siz") : <Badge kind="b-orange">Öğretmen yok</Badge>}</td>
                    <td style={{ textAlign: "right" }}><Link className="btn small" to={`/dersler/${c.id}`}>Ayrıntı ve program</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && <Pager skip={skip} limit={LIMIT} total={list.data.total} onChange={setSkip} />}
      </section>
      {creating && <CourseForm onClose={() => setCreating(false)} />}
    </>
  );
}

export function CourseForm({ course, onClose }: { course?: Schemas["CourseResponse"]; onClose: () => void }) {
  const teachers = useTeachers();
  const [form, setForm] = useState({ course_name: course?.course_name ?? "", course_code: course?.course_code ?? "", teacher_id: course?.teacher_id ? String(course.teacher_id) : "" });
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => {
      const body = { course_name: form.course_name.trim(), course_code: form.course_code.trim(), teacher_id: form.teacher_id ? Number(form.teacher_id) : null };
      return course ? unwrap(api.PATCH("/api/v1/courses/{course_id}", { params: { path: { course_id: course.id } }, body })) : unwrap(api.POST("/api/v1/courses", { body }));
    },
    onSuccess: () => { toast(course ? "Ders güncellendi." : "Ders eklendi."); void qc.invalidateQueries({ queryKey: ["courses"] }); void qc.invalidateQueries({ queryKey: ["course"] }); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <Modal title={course ? "Dersi düzenle" : "Yeni ders"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <Field label="Ders kodu"><input required minLength={2} value={form.course_code} onChange={(e) => setForm({ ...form, course_code: e.target.value })} placeholder="BIL301" /></Field>
        <Field label="Ders adı"><input required minLength={2} value={form.course_name} onChange={(e) => setForm({ ...form, course_name: e.target.value })} /></Field>
        <Field label="Öğretmen" hint="Öğretmeni olmayan dersle oturum açılamaz.">
          <select value={form.teacher_id} onChange={(e) => setForm({ ...form, teacher_id: e.target.value })}>
            <option value="">Atanmadı</option>
            {teachers.data?.map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}
          </select>
        </Field>
        <ErrorBox error={save.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={save.isPending}>{course ? "Kaydet" : "Dersi ekle"}</button>
        </div>
      </form>
    </Modal>
  );
}
