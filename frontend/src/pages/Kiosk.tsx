import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { Logo } from "../components/icons";
import { useClassrooms } from "../lib/hooks";
import { fmtTime } from "../lib/format";

const KEY = "faceattend.kiosk.classroom";

/**
 * Kapıya takılan ekran. Seçilen derslikteki aktif oturumu kendisi bulur.
 * Kamera ve canlı tanıma (WebSocket: docs/websocket-protocol.md) bu sürümde bağlı değildir;
 * bağlandığında kareler bulunan oturumun /recognize ucuna gönderilecek.
 */
export function KioskPage() {
  const classrooms = useClassrooms();
  const [roomId, setRoomId] = useState(() => localStorage.getItem(KEY) ?? "");
  const [now, setNow] = useState(new Date());
  useEffect(() => { const t = window.setInterval(() => setNow(new Date()), 15_000); return () => window.clearInterval(t); }, []);
  useEffect(() => { if (roomId) localStorage.setItem(KEY, roomId); }, [roomId]);

  const active = useQuery({
    enabled: !!roomId,
    queryKey: ["kiosk-session", roomId],
    queryFn: () => unwrap(api.GET("/api/v1/attendance/sessions", { params: { query: { classroom_id: Number(roomId), status: "active", limit: 1 } } })),
    refetchInterval: 10_000,
  });
  const room = classrooms.data?.find((c) => String(c.id) === roomId);
  const session = active.data?.[0];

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
        <div className="cam" role="img" aria-label="Kamera alanı">
          <div style={{ display: "flex", flexDirection: "column", gap: 10, maxWidth: 420 }}>
            <strong style={{ fontSize: 20, color: "#fff" }}>Kamera henüz bağlı değil</strong>
            <span>Kamera bağlandığında öğrenciler bu çerçeveye bakarak geçecek ve yoklamaları kendiliğinden alınacak.</span>
          </div>
        </div>
        <section className="panel" aria-live="polite">
          {!roomId ? (
            <><h2>Derslik seçin</h2><p>Bu ekranın takılı olduğu dersliği yukarıdan seçin. Seçim bu cihazda hatırlanır.</p></>
          ) : session ? (
            <>
              <h2>Yoklama açık</h2>
              <p>{session.course_code} {session.course_name}. Oturum {fmtTime(session.start_time)}'de başladı; 15 dakika sonra girenler geç sayılır.</p>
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
