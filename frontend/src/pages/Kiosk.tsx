import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import { Logo } from "../components/icons";
import { LiveCamera, RESULT_LABEL, type RecognitionEvent } from "../components/LiveCamera";
import { useClassrooms } from "../lib/hooks";
import { fmtTime } from "../lib/format";

const KEY = "faceattend.kiosk.classroom";

/**
 * Kapıya takılan ekran. Seçilen derslikteki aktif oturumu kendisi bulur, cihazın kamerasını açar ve
 * kareleri o oturumun canlı tanıma ucuna gönderir (WebSocket: docs/websocket-protocol.md).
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

  // Son tanınanlar: aynı öğrenci-sonuç çifti 10 sn içinde tekrar listelenmez.
  const [recent, setRecent] = useState<RecognitionEvent[]>([]);
  const onEvent = useCallback((e: RecognitionEvent) => {
    setRecent((list) => {
      if (list.some((r) => r.key === e.key && e.at.getTime() - r.at.getTime() < 10_000)) return list;
      return [e, ...list].slice(0, 6);
    });
  }, []);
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
        <LiveCamera sessionId={session?.id ?? null} onEvent={onEvent} />
        <section className="panel" aria-live="polite">
          {!roomId ? (
            <><h2>Derslik seçin</h2><p>Bu ekranın takılı olduğu dersliği yukarıdan seçin. Seçim bu cihazda hatırlanır.</p></>
          ) : session ? (
            <>
              <h2>Yoklama açık</h2>
              <p>{session.course_code} {session.course_name}. Oturum {fmtTime(session.start_time)}'de başladı; 15 dakika sonra girenler geç sayılır.</p>
              {recent.length > 0 && (
                <ul className="recent" aria-label="Son tanınanlar">
                  {recent.map((r) => <li key={r.key + r.at.getTime()}><strong>{r.name}</strong><span style={{ opacity: .8 }}>{RESULT_LABEL[r.result]}</span></li>)}
                </ul>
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
