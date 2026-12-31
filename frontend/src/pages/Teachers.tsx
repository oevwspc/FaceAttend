import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, unwrapPage, type Schemas } from "../api/client";
import { Badge, Confirm, Empty, ErrorBox, Field, Loading, Modal, PageHead, Pager, Person, SearchBox, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { useDebounced } from "../lib/hooks";

type Teacher = Schemas["TeacherResponse"];
const LIMIT = 25;

export function TeachersPage() {
  const [search, setSearch] = useState("");
  const [skip, setSkip] = useState(0);
  const [editing, setEditing] = useState<Teacher | "new" | null>(null);
  const [deleting, setDeleting] = useState<Teacher | null>(null);
  const q = useDebounced(search);
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["teachers", q, skip], queryFn: () => unwrapPage(api.GET("/api/v1/teachers", { params: { query: { search: q || undefined, skip, limit: LIMIT } } })) });
  const remove = useMutation({
    mutationFn: (t: Teacher) => unwrap(api.DELETE("/api/v1/teachers/{teacher_id}", { params: { path: { teacher_id: t.id } } })),
    onSuccess: () => { toast("Öğretmen silindi."); void qc.invalidateQueries({ queryKey: ["teachers"] }); setDeleting(null); },
  });
  const withoutAccount = list.data?.items.filter((t) => !t.user_id).length ?? 0;
  return (
    <>
      <PageHead title="Öğretmenler" sub={list.data ? `${list.data.total} öğretmen${withoutAccount ? ` · bu sayfada ${withoutAccount} öğretmenin giriş hesabı yok` : ""}` : " "} actions={<button className="btn primary" onClick={() => setEditing("new")}><Icon.plus />Yeni öğretmen</button>} />
      <section className="card" style={{ overflow: "hidden" }}>
        <div className="toolbar"><SearchBox value={search} onChange={(v) => { setSearch(v); setSkip(0); }} placeholder="Ad veya e-posta" /></div>
        {list.isLoading ? <Loading /> : list.error ? <div style={{ padding: 16 }}><ErrorBox error={list.error} /></div> : list.data!.items.length === 0 ? <Empty title="Öğretmen bulunamadı" /> : (
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 560 }}>
              <thead><tr><th>Öğretmen</th><th>Giriş hesabı</th><th><span className="sr-only">İşlem</span></th></tr></thead>
              <tbody>
                {list.data!.items.map((t) => (
                  <tr key={t.id}>
                    <td><Person name={t.full_name} sub={t.email} /></td>
                    <td>{t.user_id ? <Badge kind="b-blue">Hesabı var</Badge> : <Badge kind="b-orange">Hesap yok</Badge>}</td>
                    <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      <button className="btn small" onClick={() => setEditing(t)}>Düzenle</button>{" "}
                      <button className="btn small danger" onClick={() => setDeleting(t)}>Sil</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && <Pager skip={skip} limit={LIMIT} total={list.data.total} onChange={setSkip} />}
      </section>
      <p className="hint">Öğretmenin sisteme girebilmesi için Kullanıcılar ekranından "Öğretmen" rolüyle bir hesap açıp bu kayda bağlayın.</p>
      {editing && <TeacherForm teacher={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {deleting && <Confirm title="Öğretmeni sil" body={`${deleting.full_name} silinecek. Dersi olan öğretmen silinemez; önce derslerini başka öğretmene verin.`} confirmLabel="Sil" busy={remove.isPending} error={remove.error} onConfirm={() => remove.mutate(deleting)} onClose={() => { setDeleting(null); remove.reset(); }} />}
    </>
  );
}

function TeacherForm({ teacher, onClose }: { teacher: Teacher | null; onClose: () => void }) {
  const [form, setForm] = useState({ full_name: teacher?.full_name ?? "", email: teacher?.email ?? "" });
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => {
      const body = { full_name: form.full_name.trim(), email: form.email.trim() };
      return teacher ? unwrap(api.PATCH("/api/v1/teachers/{teacher_id}", { params: { path: { teacher_id: teacher.id } }, body })) : unwrap(api.POST("/api/v1/teachers", { body }));
    },
    onSuccess: () => { toast(teacher ? "Öğretmen güncellendi." : "Öğretmen eklendi."); void qc.invalidateQueries({ queryKey: ["teachers"] }); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <Modal title={teacher ? "Öğretmeni düzenle" : "Yeni öğretmen"} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <Field label="Ad soyad"><input required minLength={2} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
        <Field label="E-posta"><input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <ErrorBox error={save.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={save.isPending}>{teacher ? "Kaydet" : "Öğretmeni ekle"}</button>
        </div>
      </form>
    </Modal>
  );
}
