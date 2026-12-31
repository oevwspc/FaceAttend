import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Badge, ErrorBox, Field, Loading, PageHead, useToast } from "../components/ui";
import { ROLE_LABEL, fmtDateTime } from "../lib/format";

function deviceName(ua?: string | null) {
  if (!ua) return "Bilinmeyen cihaz";
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Tarayıcı";
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${browser} · ${os}` : browser;
}

export function AccountPage() {
  const { user, logout } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [pw, setPw] = useState({ current: "", next: "", again: "" });
  const [pwError, setPwError] = useState<string | null>(null);
  const sessions = useQuery({ queryKey: ["my-sessions"], queryFn: () => unwrap(api.GET("/api/v1/auth/sessions")) });
  const revoke = useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/api/v1/auth/sessions/{session_id}", { params: { path: { session_id: id } } })),
    onSuccess: () => { toast("Oturum kapatıldı."); void qc.invalidateQueries({ queryKey: ["my-sessions"] }); },
    onError: (e) => toast(e.message, true),
  });
  const change = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/change-password", { body: { current_password: pw.current, new_password: pw.next } })),
    onSuccess: () => { toast("Parolanız değiştirildi."); setPw({ current: "", next: "", again: "" }); void qc.invalidateQueries({ queryKey: ["my-sessions"] }); },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (pw.next !== pw.again) { setPwError("Yeni parolalar birbirini tutmuyor."); return; }
    setPwError(null);
    change.mutate();
  };
  if (!user) return null;
  return (
    <>
      <PageHead title="Hesabım" sub="Profiliniz, parolanız ve açık oturumlarınız." actions={<button className="btn" onClick={() => void logout()}>Çıkış yap</button>} />
      <div className="row">
        <section className="card card-pad grow-2">
          <h2>Profil</h2>
          <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "auto 1fr", gap: "10px 18px", fontSize: 15 }}>
            <dt className="muted">Ad</dt><dd style={{ margin: 0 }}>{user.full_name ?? "–"}</dd>
            <dt className="muted">Kullanıcı adı</dt><dd style={{ margin: 0 }}>{user.username}</dd>
            <dt className="muted">E-posta</dt><dd style={{ margin: 0 }}>{user.email}</dd>
            <dt className="muted">Rol</dt><dd style={{ margin: 0 }}>{ROLE_LABEL[user.role]}</dd>
            <dt className="muted">Hesap açılışı</dt><dd style={{ margin: 0 }}>{fmtDateTime(user.created_at)}</dd>
          </dl>
          <p className="hint">E-posta ve rol değişiklikleri için yöneticinize başvurun.</p>
        </section>
        <section className="card card-pad grow-2">
          <h2>Parolayı değiştir</h2>
          <form className="form" onSubmit={submit}>
            <Field label="Mevcut parola"><input type="password" required autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
            <Field label="Yeni parola" hint="En az 8 karakter."><input type="password" required minLength={8} autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
            <Field label="Yeni parola (tekrar)"><input type="password" required minLength={8} autoComplete="new-password" value={pw.again} onChange={(e) => setPw({ ...pw, again: e.target.value })} /></Field>
            <ErrorBox error={pwError ?? change.error} />
            <div><button className="btn primary" disabled={change.isPending}>Parolayı değiştir</button></div>
          </form>
        </section>
      </div>
      <section className="card" style={{ overflow: "hidden" }}>
        <div className="card-pad" style={{ paddingBottom: 6 }}><h2>Açık oturumlarım</h2></div>
        {sessions.isLoading ? <Loading /> : sessions.error ? <div style={{ padding: 16 }}><ErrorBox error={sessions.error} /></div> : (
          <div className="table-wrap">
            <table className="table" style={{ minWidth: 520 }}>
              <thead><tr><th>Cihaz</th><th>Açılış</th><th>Bitiş</th><th><span className="sr-only">İşlem</span></th></tr></thead>
              <tbody>
                {sessions.data!.map((s) => (
                  <tr key={s.id}>
                    <td>{deviceName(s.user_agent)}</td>
                    <td className="small">{fmtDateTime(s.created_at)}</td>
                    <td className="small">{fmtDateTime(s.expires_at)}</td>
                    <td style={{ textAlign: "right" }}>{s.is_current ? <Badge kind="b-blue">Bu cihaz</Badge> : <button className="btn small danger" disabled={revoke.isPending} onClick={() => revoke.mutate(s.id)}>Oturumu kapat</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
