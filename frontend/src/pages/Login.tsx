import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ErrorBox } from "../components/ui";
import { Logo } from "../components/icons";

export function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/" replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username.trim(), password);
      const from = (location.state as { from?: string } | null)?.from;
      navigate(from && from !== "/giris" ? from : "/", { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <section className="login-art">
        <div className="brand"><Logo size={40} /><span style={{ fontSize: 24 }}>FaceAttend</span></div>
        <p>Öğrenciler sınıfa girerken yoklama kendiliğinden alınır.</p>
        <span className="small" style={{ color: "var(--navy-muted)" }}>Kapı kamerası ile yüz tanıma destekli yoklama sistemi</span>
      </section>
      <section className="login-form-wrap">
        <form className="login-form" onSubmit={submit}>
          <div>
            <h1>Giriş yap</h1>
            <p className="muted" style={{ margin: "8px 0 0" }}>Yönetici veya öğretmen hesabınızla devam edin.</p>
          </div>
          <label className="field">Kullanıcı adı veya e-posta
            <input autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} />
          </label>
          <label className="field">Parola
            <input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <ErrorBox error={error} />
          <button className="btn primary" disabled={busy}>{busy ? "Giriş yapılıyor…" : "Giriş yap"}</button>
          <p className="hint">Parolanızı unuttuysanız sistem yöneticinize başvurun; parolalar Kullanıcılar ekranından sıfırlanır.</p>
        </form>
      </section>
    </div>
  );
}
