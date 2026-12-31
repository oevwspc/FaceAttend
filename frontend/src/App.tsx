import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { LoginPage } from "./pages/Login";
import { DashboardPage } from "./pages/Dashboard";
import { SessionsPage } from "./pages/Sessions";
import { SessionDetailPage } from "./pages/SessionDetail";
import { StudentsPage } from "./pages/Students";
import { CoursesPage } from "./pages/Courses";
import { CourseDetailPage } from "./pages/CourseDetail";
import { TeachersPage } from "./pages/Teachers";
import { ClassroomsPage } from "./pages/Classrooms";
import { UsersPage } from "./pages/Users";
import { ReportsPage } from "./pages/Reports";
import { AccountPage } from "./pages/Account";
import { KioskPage } from "./pages/Kiosk";
import { StudentHomePage } from "./pages/StudentHome";

function RequireAuth({ children, admin = false }: { children: ReactNode; admin?: boolean }) {
  const { user, loading, isAdmin } = useAuth();
  const location = useLocation();
  if (loading) return <Loading />;
  if (!user) return <Navigate to="/giris" replace state={{ from: location.pathname }} />;
  if (admin && !isAdmin) return <Navigate to="/" replace />;
  return <>{children}</>;
}

export function App() {
  const { user } = useAuth();
  const isStudent = user?.role === "student";
  return (
    <Routes>
      <Route path="/giris" element={<LoginPage />} />
      <Route path="/kapi" element={<RequireAuth admin><KioskPage /></RequireAuth>} />
      <Route element={<RequireAuth><Layout /></RequireAuth>}>
        {isStudent ? (
          <>
            <Route index element={<StudentHomePage />} />
            <Route path="/hesabim" element={<AccountPage />} />
          </>
        ) : (
          <>
            <Route index element={<DashboardPage />} />
            <Route path="/oturumlar" element={<SessionsPage />} />
            <Route path="/oturumlar/:id" element={<SessionDetailPage />} />
            <Route path="/ogrenciler" element={<StudentsPage />} />
            <Route path="/dersler" element={<CoursesPage />} />
            <Route path="/dersler/:id" element={<CourseDetailPage />} />
            <Route path="/raporlar" element={<ReportsPage />} />
            <Route path="/hesabim" element={<AccountPage />} />
            <Route path="/ogretmenler" element={<RequireAuth admin><TeachersPage /></RequireAuth>} />
            <Route path="/derslikler" element={<RequireAuth admin><ClassroomsPage /></RequireAuth>} />
            <Route path="/kullanicilar" element={<RequireAuth admin><UsersPage /></RequireAuth>} />
          </>
        )}
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
