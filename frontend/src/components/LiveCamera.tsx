import { useCallback, useEffect, useRef, useState } from "react";
import { tokenStore, wsUrl } from "../api/client";
import { STATUS_LABEL, fmtTime, type AttendanceStatus } from "../lib/format";

/**
 * Tarayıcı kamerası ve (açıksa) canlı yoklama. Protokol: docs/websocket-protocol.md.
 *
 * - Kamera yalnızca kullanıcı düğmeye basınca açılır; durdurunca, oturum kapanınca, kalıcı hatada ve bileşen
 *   kaldırılınca tüm kamera izleri (track) bırakılır.
 * - Kareler varsayılan olarak HİÇBİR yere gönderilmez: yalnızca önizleme vardır. Sunucuya gönderim
 *   `VITE_LIVE_RECOGNITION=true` ile açılır (bkz. frontend/README.md).
 * - Gönderim açıkken: token URL'de değil ilk mesajdadır, aynı anda tek kare işlenir, kareler yalnızca bellekte
 *   tutulur ve hiçbir tarayıcı deposuna yazılmaz. Yoklama kararını sunucu verir.
 */

/** Karelerin tanıma için sunucuya gönderilmesi. Açıkça "true" verilmedikçe kapalıdır. */
export const LIVE_RECOGNITION = import.meta.env.VITE_LIVE_RECOGNITION === "true";

type FaceResult = "recognized_and_recorded" | "duplicate_attendance" | "pending_review" | "unknown_face";
interface Face {
  result: FaceResult;
  box: [number, number, number, number];
  student?: { id: number; student_number: string; full_name: string };
  attendance_status?: AttendanceStatus;
}
interface Limits { max_frame_bytes: number; max_width: number; max_height: number; min_frame_interval_ms: number }
type ServerMessage =
  | { type: "ready"; candidate_count: number; limits: Limits }
  | { type: "frame_result"; frame_size: [number, number]; faces: Face[] }
  | { type: "no_face_detected"; frame_size: [number, number] }
  | { type: "invalid_frame"; message: string }
  | { type: "processing_busy" }
  | { type: "session_closed"; message: string }
  | { type: "error"; code: string; message: string };

export interface LiveEvent { id: number; at: Date; kind: Exclude<FaceResult, "unknown_face">; studentId: number; name: string; status?: AttendanceStatus }

/** preview: kamera açık, gönderim kapalı. connecting: kamera açık, sunucuya (yeniden) bağlanılıyor. */
type Phase = "idle" | "starting" | "preview" | "connecting" | "live" | "stopped";

/** Kareler arasındaki hedef süre. Sunucunun en kısa aralığı (varsayılan 200 ms) daha uzunsa o kullanılır. */
const TARGET_INTERVAL_MS = 500;
/** Sunucu 1280 pikselden büyük kareleri zaten küçültür; daha büyüğünü göndermek yalnızca bant genişliği harcar. */
const SEND_LONG_SIDE = 1280;
const EVENT_REPEAT_MS = 10_000;
/** Yeniden bağlanma beklemesi her başarısız denemede ikiye katlanır. */
const RECONNECT_FIRST_MS = 1000;
const RECONNECT_MAX_MS = 15_000;
/** Arada hiç başarılı kare sonucu gelmeden bu kadar deneme yapılırsa vazgeçilir ve kamera bırakılır (yaklaşık 2 dk). */
const RECONNECT_LIMIT = 10;
/** Bağlantı isteğine veya gönderilen kareye bu sürede cevap gelmezse bağlantı kopmuş sayılır. */
const RESPONSE_TIMEOUT_MS = 15_000;
/** Zaman aşımında istemcinin kullandığı kapanış kodu; sunucunun kodlarıyla çakışmaz. */
const CLOSE_TIMEOUT = 4000;
const DEVICE_KEY = "faceattend.camera";

/** Yeniden denemenin sonucu değiştirmeyeceği kapanış kodları. Diğerlerinde yeniden bağlanılır. */
const FINAL_CLOSE: Record<number, string> = {
  4401: "Kimlik doğrulanamadı veya oturumunuz sona erdi. Lütfen tekrar giriş yapın.",
  4403: "Bu yoklama oturumunda tanıma yapma yetkiniz yok.",
  4404: "Yoklama oturumu bulunamadı.",
  4409: "Yoklama oturumu aktif değil.",
  4503: "Yüz tanıma şu anda kullanılamıyor (model dosyaları veya şifreleme anahtarı eksik).",
  1009: "Kare, sunucunun kabul ettiği boyuttan büyük.",
};

const RESULT_LABEL: Record<FaceResult, string> = {
  recognized_and_recorded: "Yoklama yazıldı",
  duplicate_attendance: "Zaten kayıtlı",
  pending_review: "Öğretmen onayı bekliyor",
  unknown_face: "Tanınmadı",
};
const RESULT_COLOR: Record<FaceResult, string> = {
  recognized_and_recorded: "var(--present)",
  duplicate_attendance: "var(--absent)",
  pending_review: "var(--late-bar)",
  unknown_face: "var(--danger)",
};

const errorName = (error: unknown) => (error as { name?: string } | null)?.name;

function cameraError(error: unknown): string {
  const name = errorName(error);
  if (name === "NotAllowedError" || name === "SecurityError") return "Kamera izni verilmedi. Tarayıcının adres çubuğundan izin verip tekrar deneyin.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "Bu cihazda kullanılabilir bir kamera bulunamadı.";
  if (name === "NotReadableError") return "Kamera başka bir uygulama tarafından kullanılıyor olabilir. O uygulamayı kapatıp tekrar deneyin.";
  return "Kamera açılamadı.";
}

function openCamera(deviceId: string): Promise<MediaStream> {
  const size = { width: { ideal: 1280 }, height: { ideal: 720 } };
  return navigator.mediaDevices.getUserMedia({
    audio: false,
    video: deviceId ? { ...size, deviceId: { exact: deviceId } } : { ...size, facingMode: "user" },
  });
}

const recognizeUrl = (sessionId: number) => wsUrl(`/api/v1/attendance/sessions/${sessionId}/recognize`);
const INVALID_URL = "Tanıma sunucusunun adresi geçersiz. Sistem yöneticinize başvurun (VITE_WS_BASE_URL ayarı ws:// veya wss:// ile başlamalıdır).";

const release = (stream: MediaStream | null) => stream?.getTracks().forEach((t) => t.stop());

export function LiveCamera({ sessionId, onChange, onEvent, dark = false, recognition = LIVE_RECOGNITION }: {
  /** Değişirse çağıran `key={sessionId}` vermelidir; bileşen açık bir akışı başka oturuma taşımaz. */
  sessionId: number;
  /** Yoklama veya onay listesinde değişiklik olabileceğinde çağrılır (listeleri yenilemek için). */
  onChange?: () => void;
  onEvent?: (event: LiveEvent) => void;
  /** Kapı ekranı gibi koyu zeminler için. */
  dark?: boolean;
  /** Kareler tanıma için sunucuya gönderilsin mi? Varsayılan: VITE_LIVE_RECOGNITION. */
  recognition?: boolean;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const frameTimer = useRef<number | undefined>(undefined);
  const reconnectTimer = useRef<number | undefined>(undefined);
  const responseTimer = useRef<number | undefined>(undefined);
  /** Son başarılı kare sonucundan beri yapılan yeniden bağlanma denemeleri. */
  const attempts = useRef(0);
  const limitsRef = useRef<Limits | null>(null);
  const sentAtRef = useRef(0);
  /**
   * Kamera isteği sayacı. getUserMedia iptal edilemez: izin beklenirken durdurulur, bileşen kaldırılır veya başka
   * kamera seçilirse sayaç değişir ve geç gelen akış kullanılmadan kapatılır.
   */
  const cameraRequest = useRef(0);
  const lastEventRef = useRef(new Map<string, number>());
  const eventId = useRef(0);
  const callbacks = useRef({ onChange, onEvent });
  callbacks.current = { onChange, onEvent };

  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [candidates, setCandidates] = useState<number | null>(null);
  const [overlay, setOverlay] = useState<{ size: [number, number]; faces: Face[] } | null>(null);
  const [events, setEvents] = useState<LiveEvent[]>([]);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState(() => localStorage.getItem(DEVICE_KEY) ?? "");
  /** Ön kamera ayna gibi gösterilir; arka kamera gösterilmez. Gönderilen kare hiçbir zaman çevrilmez. */
  const [mirrored, setMirrored] = useState(true);

  const releaseCamera = useCallback(() => {
    cameraRequest.current++;
    release(streamRef.current);
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }, []);

  const teardown = useCallback(() => {
    window.clearTimeout(frameTimer.current);
    window.clearTimeout(reconnectTimer.current);
    window.clearTimeout(responseTimer.current);
    const ws = wsRef.current;
    wsRef.current = null; // önce bırakılır: bu soketten sonra gelen olaylar yok sayılır
    if (ws && ws.readyState <= WebSocket.OPEN) ws.close(1000);
    limitsRef.current = null;
    releaseCamera();
  }, [releaseCamera]);

  const stop = useCallback((reason?: string) => {
    teardown();
    setOverlay(null);
    setNote(null);
    setPhase("stopped");
    if (reason) setMessage(reason);
  }, [teardown]);

  useEffect(() => teardown, [teardown]);

  // --- kareler ---

  /** Sunucudan cevap beklemeye başlar. Süre dolarsa bağlantı, kopmuş gibi ele alınır (bkz. ws.onclose). */
  const awaitResponse = useCallback((ws: WebSocket) => {
    window.clearTimeout(responseTimer.current);
    responseTimer.current = window.setTimeout(() => {
      if (wsRef.current !== ws) return;
      const lost = new CloseEvent("close", { code: CLOSE_TIMEOUT });
      const onclose = ws.onclose;
      ws.close(CLOSE_TIMEOUT);
      // Karşı taraf cevap vermiyorsa tarayıcının kendi close olayı gecikebilir; beklemeden işlenir.
      onclose?.call(ws, lost);
    }, RESPONSE_TIMEOUT_MS);
  }, []);

  const sendFrame = useCallback(() => {
    const ws = wsRef.current;
    const video = videoRef.current;
    const limits = limitsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN || !video || !limits) return;
    const later = (ms: number) => { frameTimer.current = window.setTimeout(sendFrame, ms); };
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    if (!vw || !vh) return later(200); // kamera açılıyor veya değiştiriliyor
    const scale = Math.min(1, limits.max_width / vw, limits.max_height / vh, SEND_LONG_SIDE / Math.max(vw, vh));
    const canvas = (canvasRef.current ??= document.createElement("canvas"));
    canvas.width = Math.round(vw * scale);
    canvas.height = Math.round(vh * scale);
    canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      if (wsRef.current !== ws || ws.readyState !== WebSocket.OPEN) return;
      if (!blob) return later(TARGET_INTERVAL_MS);
      if (blob.size > limits.max_frame_bytes) {
        setNote("Kare çok büyük olduğu için atlandı.");
        return later(TARGET_INTERVAL_MS);
      }
      sentAtRef.current = performance.now();
      ws.send(blob);
      awaitResponse(ws);
    }, "image/jpeg", 0.8);
  }, [awaitResponse]);

  /** Karenin cevabı geldi: beklemeyi bitirir ve sıradaki kareyi zamanlar. */
  const scheduleNext = useCallback(() => {
    window.clearTimeout(responseTimer.current);
    window.clearTimeout(frameTimer.current);
    const interval = Math.max(TARGET_INTERVAL_MS, limitsRef.current?.min_frame_interval_ms ?? 0);
    const wait = Math.max(0, interval - (performance.now() - sentAtRef.current));
    frameTimer.current = window.setTimeout(sendFrame, wait);
  }, [sendFrame]);

  const record = useCallback((faces: Face[]) => {
    let changed = false;
    const now = Date.now();
    const fresh: LiveEvent[] = [];
    for (const f of faces) {
      if (f.result === "unknown_face" || !f.student) continue;
      const key = `${f.result}:${f.student.id}`;
      if (now - (lastEventRef.current.get(key) ?? 0) < EVENT_REPEAT_MS) continue;
      lastEventRef.current.set(key, now);
      // Kaydı yeni yazılan öğrenci sonraki karede "zaten kayıtlı" döner; başarı mesajının yerini almasın.
      if (f.result === "recognized_and_recorded") lastEventRef.current.set(`duplicate_attendance:${f.student.id}`, now);
      if (f.result !== "duplicate_attendance") changed = true;
      fresh.push({ id: ++eventId.current, at: new Date(), kind: f.result, studentId: f.student.id, name: f.student.full_name, status: f.attendance_status });
    }
    if (fresh.length) {
      setEvents((prev) => [...[...fresh].reverse(), ...prev].slice(0, 8));
      fresh.forEach((e) => callbacks.current.onEvent?.(e));
    }
    if (changed) callbacks.current.onChange?.();
  }, []);

  // --- sunucu bağlantısı ---

  const handleMessage = useCallback((raw: MessageEvent) => {
    let msg: ServerMessage;
    try {
      msg = JSON.parse(String(raw.data)) as ServerMessage;
    } catch {
      return;
    }
    switch (msg.type) {
      case "ready":
        window.clearTimeout(responseTimer.current);
        limitsRef.current = msg.limits;
        setCandidates(msg.candidate_count);
        setPhase("live");
        sendFrame();
        return;
      case "frame_result":
        attempts.current = 0; // yalnızca işlenmiş bir kare bağlantının sağlıklı olduğunu gösterir ("ready" yetmez)
        setNote(null);
        setOverlay({ size: msg.frame_size, faces: msg.faces });
        record(msg.faces);
        scheduleNext();
        return;
      case "no_face_detected":
        attempts.current = 0;
        setNote(null);
        setOverlay({ size: msg.frame_size, faces: [] });
        scheduleNext();
        return;
      case "invalid_frame":
        setNote(msg.message);
        scheduleNext();
        return;
      case "processing_busy":
        scheduleNext();
        return;
      case "session_closed":
        callbacks.current.onChange?.();
        stop(msg.message);
        return;
      case "error":
        if (msg.code === "internal" || msg.code === "unexpected_message") {
          setNote(msg.message);
          scheduleNext();
        } else {
          stop(msg.message);
        }
    }
  }, [record, scheduleNext, sendFrame, stop]);

  const connect = useCallback(() => {
    const token = tokenStore.get();
    if (!token) return stop("Oturumunuz bulunamadı. Lütfen tekrar giriş yapın.");
    const url = recognizeUrl(sessionId);
    if (!url) return stop(INVALID_URL);
    let ws: WebSocket;
    try {
      ws = new WebSocket(url);
    } catch {
      return stop(INVALID_URL); // ör. HTTPS sayfasında ws:// adresi
    }
    setPhase("connecting");
    wsRef.current = ws;
    awaitResponse(ws);
    ws.onopen = () => { if (wsRef.current === ws) ws.send(JSON.stringify({ type: "auth", token })); };
    ws.onmessage = (event) => { if (wsRef.current === ws) handleMessage(event); };
    ws.onclose = (event) => {
      if (wsRef.current !== ws) return; // biz kapattık
      const final = FINAL_CLOSE[event.code];
      if (final) return stop(final);
      // Geçici kopma: kamera açık kalır, kare gönderimi durur, artan aralıklarla yeniden bağlanılır.
      wsRef.current = null;
      limitsRef.current = null;
      window.clearTimeout(frameTimer.current);
      window.clearTimeout(responseTimer.current);
      if (attempts.current >= RECONNECT_LIMIT) return stop("Tanıma sunucusuna bağlanılamadı. Kamera kapatıldı; sunucuyu denetleyip yeniden başlatın.");
      setOverlay(null);
      setPhase("connecting");
      const wait = Math.min(RECONNECT_MAX_MS, RECONNECT_FIRST_MS * 2 ** attempts.current++);
      setNote(`Sunucuya ulaşılamıyor veya cevap gelmiyor; yeniden deneniyor (${attempts.current}/${RECONNECT_LIMIT}).`);
      window.clearTimeout(reconnectTimer.current);
      reconnectTimer.current = window.setTimeout(connect, wait);
    };
  }, [awaitResponse, handleMessage, sessionId, stop]);

  // --- kamera ---

  /** Kamerayı açar. İstek bu arada geçersiz kaldıysa (durdurma, kaldırma, kamera değişimi) false döner. */
  const attachCamera = useCallback(async (wanted: string): Promise<boolean> => {
    releaseCamera();
    const request = cameraRequest.current;
    let stream: MediaStream;
    try {
      try {
        stream = await openCamera(wanted);
      } catch (error) {
        const missing = errorName(error) === "OverconstrainedError" || errorName(error) === "NotFoundError";
        if (!wanted || !missing || request !== cameraRequest.current) throw error;
        // Hatırlanan kamera artık takılı değil: varsayılana dön.
        localStorage.removeItem(DEVICE_KEY);
        setDeviceId("");
        stream = await openCamera("");
      }
    } catch (error) {
      if (request === cameraRequest.current) stop(cameraError(error));
      return false;
    }
    if (request !== cameraRequest.current) {
      release(stream);
      return false;
    }
    streamRef.current = stream;
    const track = stream.getVideoTracks()[0];
    // Kamera çıkarılınca veya izin geri alınınca tetiklenir; bizim stop() çağrımız tetiklemez.
    track?.addEventListener("ended", () => { if (streamRef.current === stream) stop("Kamera bağlantısı kesildi."); });
    setMirrored(track?.getSettings().facingMode !== "environment");
    if (videoRef.current) {
      videoRef.current.srcObject = stream;
      await videoRef.current.play().catch(() => undefined);
    }
    // Kamera adları ancak izin verildikten sonra okunabilir.
    const list = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    if (request !== cameraRequest.current) return false;
    setDevices(list.filter((d) => d.kind === "videoinput" && d.deviceId));
    return true;
  }, [releaseCamera, stop]);

  const start = async () => {
    setMessage(null);
    setNote(null);
    setEvents([]);
    setCandidates(null);
    attempts.current = 0;
    if (!navigator.mediaDevices?.getUserMedia) {
      setMessage("Tarayıcı bu adreste kameraya izin vermiyor. Sayfayı http://localhost üzerinden veya HTTPS ile açın.");
      return;
    }
    if (recognition && !recognizeUrl(sessionId)) {
      setMessage(INVALID_URL); // kamera hiç açılmaz
      return;
    }
    setPhase("starting");
    if (!(await attachCamera(deviceId))) return;
    if (recognition) connect();
    else setPhase("preview");
  };

  const chooseDevice = (id: string) => {
    setDeviceId(id);
    if (id) localStorage.setItem(DEVICE_KEY, id);
    else localStorage.removeItem(DEVICE_KEY);
    setOverlay(null);
    void attachCamera(id); // sunucu bağlantısı açık kalır; yeni görüntü gelince gönderim sürer
  };

  const running = phase !== "idle" && phase !== "stopped";
  const status = {
    idle: null,
    stopped: null,
    starting: "Kamera açılıyor…",
    preview: "Önizleme · kareler gönderilmiyor",
    connecting: "Tanıma sunucusuna bağlanılıyor…",
    live: overlay ? (overlay.faces.length ? `${overlay.faces.length} yüz` : "Yüz bulunamadı") : "Bağlandı, ilk sonuç bekleniyor…",
  }[phase];

  return (
    <div className={`live-cam${dark ? " dark" : ""}`}>
      <div className="live-cam-view">
        <video ref={videoRef} className={mirrored ? "mirrored" : undefined} muted playsInline aria-label="Kamera görüntüsü" />
        {overlay && overlay.faces.length > 0 && (
          <svg className="live-cam-boxes" viewBox={`0 0 ${overlay.size[0]} ${overlay.size[1]}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
            {overlay.faces.map((f, i) => {
              const [bx, y, w, h] = f.box;
              const [fw, fh] = overlay.size;
              const x = mirrored ? fw - bx - w : bx; // kutu görüntüyle birlikte çevrilir, yazı düz kalır
              const alignEnd = x + w / 2 > fw / 2;
              const label = f.student ? `${f.student.full_name} · ${RESULT_LABEL[f.result]}` : RESULT_LABEL[f.result];
              const fs = Math.max(14, fh / 32);
              return (
                <g key={i}>
                  <rect x={x} y={y} width={w} height={h} fill="none" stroke={RESULT_COLOR[f.result]} strokeWidth={Math.max(3, fw / 320)} rx={6} />
                  <text x={alignEnd ? x + w : x} textAnchor={alignEnd ? "end" : "start"} y={Math.max(fs, y - 6)} fontSize={fs} fill="#fff" stroke="#000" strokeWidth={fs / 6} paintOrder="stroke">{label}</text>
                </g>
              );
            })}
          </svg>
        )}
        {!running && (
          <div className="live-cam-placeholder">
            <strong>{phase === "stopped" ? "Kamera durduruldu" : "Kamera kapalı"}</strong>
            <span>
              {recognition
                ? "Başlattığınızda kareler yüz tanıma için sunucuya gönderilir. Görüntü kaydedilmez."
                : "Başlattığınızda görüntü yalnızca bu ekranda gösterilir; sunucuya gönderilmez ve kaydedilmez."}
            </span>
          </div>
        )}
      </div>

      <div className="live-cam-bar">
        {running ? (
          <button type="button" className="btn danger" onClick={() => stop()}>Kamerayı durdur</button>
        ) : (
          <button type="button" className="btn primary" onClick={() => void start()}>Kamerayı başlat</button>
        )}
        {running && devices.length > 1 && (
          <select aria-label="Kamera seç" value={deviceId} disabled={phase === "starting"} onChange={(e) => chooseDevice(e.target.value)}>
            <option value="">Varsayılan kamera</option>
            {devices.map((d, i) => <option key={d.deviceId} value={d.deviceId}>{d.label || `Kamera ${i + 1}`}</option>)}
          </select>
        )}
        <span className="small" role="status" aria-live="polite">
          {status}
          {phase === "live" && candidates !== null && <> · tanınabilecek öğrenci: {candidates}</>}
        </span>
      </div>

      {phase === "live" && candidates === 0 && (
        <div className="alert warn">Bu derste yüz kaydı aktif öğrenci yok; kimse tanınmaz. Yoklamayı elle alabilirsiniz.</div>
      )}
      {message && <div role="alert" className="alert error">{message}</div>}
      {note && <p className="hint" style={{ margin: 0 }}>{note}</p>}

      {events.length > 0 && (
        <ul className="list live-cam-events" aria-label="Son tanımalar">
          {events.map((e) => (
            <li key={e.id}>
              <span className="time">{fmtTime(e.at.toISOString())}</span>
              <span className="small" style={{ flex: 1 }}>
                <strong>{e.name}</strong> · {RESULT_LABEL[e.kind]}{e.status ? ` (${STATUS_LABEL[e.status]})` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="hint" style={{ margin: 0 }}>
        {recognition
          ? "Kareler yalnızca sunucu belleğinde işlenir; görüntü ve yüz verisi saklanmaz. Benzerlik bir olasılık değildir; sınırda kalan eşleşmeler öğretmen onayına düşer."
          : "Yüz tanıma bu kurulumda kapalı: kamera yoklama almaz. Yoklamayı oturum ekranındaki listeden elle alın."}
      </p>
    </div>
  );
}
