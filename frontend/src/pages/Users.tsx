import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap, unwrapPage, type Schemas } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Badge, Chips, Confirm, Empty, ErrorBox, Field, Loading, Modal, PageHead, Pager, Person, SearchBox, useToast } from "../components/ui";
import { Icon } from "../components/icons";
import { ROLE_LABEL } from "../lib/format";
import { useDebounced, useTeachers } from "../lib/hooks";

type User = Schemas["UserResponse"];
type Role = Schemas["UserRole"];
const LIMIT = 25;
const ROLE_CLASS: Record<Role, string> = { admin: "b-navy", teacher: "b-blue", student: "b-violet" };

export function UsersPage() {
  const { user: me } = useAuth();
  const [search, setSearch] = useState("");
  const [role, setRole] = useState<"all" | Role>("all");
  const [skip, setSkip] = useState(0);
  const [editing, setEditing] = useState<User | "new" | null>(null);
  const [deleting, setDeleting] = useState<User | null>(null);
  const q = useDebounced(search);
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["users", q, role, skip], queryFn: () => unwrapPage(api.GET("/api/v1/users", { params: { query: { search: q || undefined, role: role === "all" ? undefined : role, skip, limit: LIMIT } } })) });
  const remove = useMutation({
    mutationFn: (u: User) => unwrap(api.DELETE("/api/v1/users/{user_id}", { params: { path: { user_id: u.id } } })),
    onSuccess: () => { toast("Kullanıcı silindi."); void qc.invalidateQueries({ queryKey: ["users"] }); setDeleting(null); },
  });
  return (
    <>
      <PageHead title="Kullanıcılar" sub="Sisteme giriş yapabilen hesaplar. Pasif hesaplar giriş yapamaz." actions={<button className="btn primary" onClick={() => setEditing("new")}><Icon.plus />Yeni kullanıcı</button>} />
      <section className="card" style={{ overflow: "hidden" }}>
        <div className="toolbar">
          <SearchBox value={search} onChange={(v) => { setSearch(v); setSkip(0); }} placeholder="Kullanıcı adı veya e-posta" />
          <Chips<"all" | Role> label="Rol" value={role} onChange={(v) => { setRole(v); setSkip(0); }} options={[{ value: "all", label: "Tümü" }, { value: "admin", label: "Yönetici" }, { value: "teacher", label: "Öğretmen" }, { value: "student", label: "Öğrenci" }]} />
        </div>
        {list.isLoading ? <Loading /> : list.error ? <div style={{ padding: 16 }}><ErrorBox error={list.error} /></div> : list.data!.items.length === 0 ? <Empty title="Kullanıcı bulunamadı" /> : (
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 640 }}>
              <thead><tr><th>Kullanıcı</th><th>Rol</th><th>Durum</th><th><span className="sr-only">İşlem</span></th></tr></thead>
              <tbody>
                {list.data!.items.map((u) => (
                  <tr key={u.id}>
                    <td><Person name={u.username} sub={u.email} /></td>
                    <td><Badge kind={ROLE_CLASS[u.role]}>{ROLE_LABEL[u.role]}</Badge></td>
                    <td>{u.is_active ? <Badge kind="b-blue">Aktif</Badge> : <Badge kind="b-red">Pasif</Badge>}</td>
                    <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      <button className="btn small" onClick={() => setEditing(u)}>Düzenle</button>{" "}
                      {u.id !== me?.id && <button className="btn small danger" onClick={() => setDeleting(u)}>Sil</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && <Pager skip={skip} limit={LIMIT} total={list.data.total} onChange={setSkip} />}
      </section>
      {editing === "new" && <NewUser onClose={() => setEditing(null)} />}
      {editing && editing !== "new" && <EditUser user={editing} self={editing.id === me?.id} onClose={() => setEditing(null)} />}
      {deleting && <Confirm title="Kullanıcıyı sil" body={`${deleting.username} hesabı silinecek. Bağlı öğretmen veya öğrenci kaydı silinmez.`} confirmLabel="Sil" busy={remove.isPending} error={remove.error} onConfirm={() => remove.mutate(deleting)} onClose={() => { setDeleting(null); remove.reset(); }} />}
    </>
  );
}

function NewUser({ onClose }: { onClose: () => void }) {
  const teachers = useTeachers();
  const [form, setForm] = useState({ username: "", email: "", password: "", role: "teacher" as Role, teacher_id: "", student_id: "" });
  const [studentSearch, setStudentSearch] = useState("");
  const sq = useDebounced(studentSearch);
  const students = useQuery({ enabled: form.role === "student", queryKey: ["students", "pick", sq], queryFn: () => unwrap(api.GET("/api/v1/students", { params: { query: { search: sq || undefined, limit: 30 } } })) });
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/users", { body: {
      username: form.username.trim(), email: form.email.trim(), password: form.password, role: form.role,
      teacher_id: form.role === "teacher" && form.teacher_id ? Number(form.teacher_id) : null,
      student_id: form.role === "student" && form.student_id ? Number(form.student_id) : null,
    } })),
    onSuccess: () => { toast("Kullanıcı oluşturuldu."); void qc.invalidateQueries({ queryKey: ["users"] }); void qc.invalidateQueries({ queryKey: ["teachers"] }); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <Modal title="Yeni kullanıcı" onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <Field label="Kullanıcı adı" hint="Harf, rakam, nokta, tire ve alt çizgi."><input required minLength={3} pattern="[A-Za-z0-9_.\-]+" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label="E-posta"><input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
        <Field label="Rol"><select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}><option value="teacher">Öğretmen</option><option value="admin">Yönetici</option><option value="student">Öğrenci</option></select></Field>
        {form.role === "teacher" && (
          <Field label="Bağlı öğretmen kaydı" hint="Öğretmen yalnızca bu kayda atanmış dersleri görür.">
            <select required value={form.teacher_id} onChange={(e) => setForm({ ...form, teacher_id: e.target.value })}>
              <option value="" disabled>Öğretmen seçin</option>
              {teachers.data?.filter((t) => !t.user_id).map((t) => <option key={t.id} value={t.id}>{t.full_name}</option>)}
            </select>
          </Field>
        )}
        {form.role === "student" && (
          <Field label="Bağlı öğrenci kaydı">
            <input type="search" placeholder="Öğrenci ara" value={studentSearch} onChange={(e) => setStudentSearch(e.target.value)} />
            <select required value={form.student_id} onChange={(e) => setForm({ ...form, student_id: e.target.value })}>
              <option value="" disabled>Öğrenci seçin</option>
              {students.data?.map((s) => <option key={s.id} value={s.id}>{s.full_name} ({s.student_number})</option>)}
            </select>
          </Field>
        )}
        <Field label="Geçici parola" hint="En az 8 karakter. Kullanıcı ilk girişten sonra Hesabım ekranından değiştirebilir."><input type="password" required minLength={8} autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        <ErrorBox error={save.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={save.isPending}>Kullanıcıyı oluştur</button>
        </div>
      </form>
    </Modal>
  );
}

function EditUser({ user, self, onClose }: { user: User; self: boolean; onClose: () => void }) {
  const [email, setEmail] = useState(user.email);
  const [active, setActive] = useState(user.is_active);
  const [password, setPassword] = useState("");
  const qc = useQueryClient();
  const toast = useToast();
  const save = useMutation({
    mutationFn: () => unwrap(api.PATCH("/api/v1/users/{user_id}", { params: { path: { user_id: user.id } }, body: { email: email.trim(), is_active: active, password: password || null } })),
    onSuccess: () => { toast("Kullanıcı güncellendi."); void qc.invalidateQueries({ queryKey: ["users"] }); onClose(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  return (
    <Modal title={`${user.username} hesabı`} onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <p className="small muted" style={{ margin: 0 }}>Rol: {ROLE_LABEL[user.role]}</p>
        <Field label="E-posta"><input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        {!self && <label className="check"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /><span>Hesap aktif<br /><span className="hint">Pasif hesaplar giriş yapamaz; açık oturumları kapanır.</span></span></label>}
        <Field label="Parolayı sıfırla" hint="Boş bırakırsanız parola değişmez."><input type="password" minLength={8} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <ErrorBox error={save.error} />
        <div className="actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn" onClick={onClose}>Vazgeç</button>
          <button className="btn primary" disabled={save.isPending}>Kaydet</button>
        </div>
      </form>
    </Modal>
  );
}
