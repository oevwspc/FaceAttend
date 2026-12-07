import { NavLink, Outlet, Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { Icon, Logo } from "./icons";
import { ROLE_LABEL, initials } from "../lib/format";

const link = ({ isActive }: { isActive: boolean }) => `nav-link${isActive ? " active" : ""}`;

export function Layout() {
  const { user, isAdmin, logout } = useAuth();
  if (!user) return null;
  const name = user.full_name || user.username;
  return (
    <div className="shell">
      <nav className="side" aria-label="Ana menü">
        <Link to="/" className="brand"><Logo />FaceAttend</Link>
        <div className="nav-group">
          <NavLink to="/" end className={link}><Icon.dashboard />Pano</NavLink>
          <NavLink to="/oturumlar" className={link}><Icon.sessions />Yoklama oturumları</NavLink>
          <NavLink to="/ogrenciler" className={link}><Icon.students />Öğrenciler</NavLink>
          <NavLink to="/dersler" className={link}><Icon.courses />Dersler ve program</NavLink>
          <NavLink to="/raporlar" className={link}><Icon.reports />Raporlar</NavLink>
        </div>
        {isAdmin && (
          <div className="nav-group">
            <span className="nav-label">Yönetim</span>
            <NavLink to="/ogretmenler" className={link}><Icon.teachers />Öğretmenler</NavLink>
            <NavLink to="/derslikler" className={link}><Icon.classrooms />Derslikler</NavLink>
            <NavLink to="/kullanicilar" className={link}><Icon.users />Kullanıcılar</NavLink>
            <NavLink to="/kapi" className={link}><Icon.door />Kapı ekranı</NavLink>
          </div>
        )}
        <div className="user-box">
          <span className="avatar" aria-hidden="true" style={{ background: "var(--primary)", color: "#fff" }}>{initials(name)}</span>
          <Link to="/hesabim">
            <span className="name">{name}</span>
            <span className="role">{ROLE_LABEL[user.role]}</span>
          </Link>
          <button className="icon-btn" aria-label="Çıkış yap" onClick={() => void logout()}><Icon.logout /></button>
        </div>
      </nav>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
