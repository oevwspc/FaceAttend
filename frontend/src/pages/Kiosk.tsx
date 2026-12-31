import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { LiveCamera, type LiveEvent } from "../components/LiveCamera";
import { Logo } from "../components/icons";
import { useClassrooms } from "../lib/hooks";
import { fmtTime } from "../lib/format";

const KEY = "faceattend.kiosk.classroom";
/** Tanınan kişinin mesajı panelde bu kadar kalır. */
const EVENT_MS = 10_000;
/** Aynı anda gösterilen en fazla kişi. */
const EVENT_LIMIT = 4;
const EVENT_TEXT: Record<LiveEvent["kind"], string> = {
  recognized_and_recorded: "Yoklamanız alındı.",
  duplicate_attendance: "Yoklamanız zaten alınmış.",
  pending_review: "Öğretmen onayı bekleniyor.",
};

/**
 * Kapıya takılan ekran. Seçilen derslikteki aktif oturumu kendisi bulur ve bu cihazın kamerasını gösterir.
 * Kamera ve canlı tanıma: components/LiveCamera.tsx.
 */
export function KioskPage() {
  const classrooms = useClassrooms();
  const [roomId, setRoomId] = useState(() => localStorage.getItem(KEY) ?? "");
  const [now, setNow] = useState(new Date());
  /** Yeniden eskiye son tanınanlar; her öğrenci en fazla bir kez. */
  const [recent, setRecent] = useState<LiveEvent[]>([]);
  useEffect(() => { const t = window.setInterval(() => setNow(new Date()), 15_000); return () => window.clearInterval(t); }, []);
  useEffect(() => { if (roomId) localStorage.setItem(KEY, roomId); }, [roomId]);

  const active = useQuery({
    enabled: !!roomId,
    queryKey: ["kiosk-session", roomId],
    queryFn: () => unwrap(api.GET("/api/v1/attendance/sessions", { params: { query: { classroom_id: Number(roomId), status: "active", limit: 1 } } })),
    refetchInterval: 10_000,
    // Oturum bitince kamera kapanabilsin diye sekme arka plandayken de sürer ve sekmeye dönülünce hemen yenilenir.
    refetchIntervalInBackground: true,
    refetchOnWindowFocus: "always",
  });
  const room = classrooms.data?.find((c) => String(c.id) === roomId);
  const session = active.data?.[0];

  useEffect(() => {
    const oldest = recent.at(-1);
    if (!oldest) return;
    const t = window.setTimeout(
      () => setRecent((list) => list.filter((e) => Date.now() - e.at.getTime() < EVENT_MS)),
      Math.max(0, oldest.at.getTime() + EVENT_MS - Date.now()),
    );
    return () => window.clearTimeout(t);
  }, [recent]);
  // Önceki oturumda tanınan kişinin adı yeni oturumun ekranında kalmasın.
  useEffect(() => setRecent([]), [session?.id]);

  return (
    <div className="kiosk">
      <header>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <Logo size={36} />
          <div style={{ display: "flex", flexDirection: "column" }}>
            <h1 style={{ fontSize: 22, color: "#fff" }}>{room?.classroom_name ?? "Derslik seçin"}</h1>
            <span style={{ fontSize: 15, color: "var(--navy-muted)" }}>{session ? `${session.course_code} ${session.course_name} · yoklama açık` : "Aktif ders yok"}</span>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
          <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, color: "var(--navy-muted)" }}>Derslik
            <select value={roomId} onChange={(e) => setRoomId(e.target.value)}>
              <option value="">Seçin</option>
              {classrooms.data?.map((c) => <option key={c.id} value={c.id}>{c.classroom_name}</option>)}
            </select>
          </label>
          <span style={{ fontSize: 36, fontWeight: 700, color: "#fff" }}>{fmtTime(now.toISOString())}</span>
        </div>
      </header>
      <main>
        {session ? (
          <div className="cam cam-live">
            <LiveCamera key={session.id} dark sessionId={session.id} onChange={() => void active.refetch()} onEvent={(e) => setRecent((list) => [e, ...list.filter((r) => r.studentId !== e.studentId)].slice(0, EVENT_LIMIT))} />
          </div>
        ) : (
          <div className="cam" role="img" aria-label="Kamera alanı">
            <div style={{ display: "flex", flexDirection: "column", gap: 10, maxWidth: 420 }}>
              <strong style={{ fontSize: 20, color: "#fff" }}>Kamera beklemede</strong>
              <span>Bu derslikte aktif bir yoklama oturumu başladığında kamerayı buradan başlatabilirsiniz.</span>
            </div>
          </div>
        )}
        <section className="panel" aria-live="polite">
          {!roomId ? (
            <><h2>Derslik seçin</h2><p>Bu ekranın takılı olduğu dersliği yukarıdan seçin. Seçim bu cihazda hatırlanır.</p></>
          ) : session ? (
            <>
              {recent.length > 0 ? recent.map((e) => (
                <div key={e.studentId}>
                  <h2>{e.name}</h2>
                  <p>{EVENT_TEXT[e.kind]}</p>
                </div>
              )) : (
                <>
                  <h2>Yoklama açık</h2>
                  <p>{session.course_code} {session.course_name}. Oturum {fmtTime(session.start_time)}'de başladı; 15 dakika sonra girenler geç sayılır.</p>
                </>
              )}
              <span style={{ marginTop: "auto", fontSize: 15, opacity: .8 }}>Şu ana kadar {session.counts.present + session.counts.late} öğrenci kaydedildi.</span>
            </>
          ) : (
            <><h2>Şu anda yoklama yok</h2><p>Bu derslikte aktif bir ders yok. Öğretmen oturumu başlattığında ekran kendiliğinden güncellenir.</p></>
          )}
        </section>
      </main>
      <footer style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 12, padding: "16px 32px 22px", fontSize: 14, color: "#a9b6d3" }}>
        <span>Görüntünüz kaydedilmez; yalnızca bellekte işlenir.</span>
        <Link to="/" style={{ color: "#a9b6d3" }}>Yönetim paneline dön</Link>
      </footer>
    </div>
  );
}
