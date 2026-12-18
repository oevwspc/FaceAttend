import { useCallback, useEffect, useRef, useState } from "react";
import { tokenStore } from "../api/client";

/**
 * Tarayıcı kamerasını açar, kareleri canlı tanıma WebSocket ucuna gönderir ve bulunan yüzleri görüntünün
 * üzerine çizer. Protokol: docs/websocket-protocol.md.
 *
 * Kamera yalnızca güvenli bağlamda açılır (https:// veya http://localhost). Uygulama yerel ağdan
 * http://192.168.x.x gibi bir adresle açılırsa tarayıcı kamerayı vermez; bu durumda ekranda açıklama çıkar.
 */

type Box = [number, number, number, number];
type FaceResult = {
  result: "recognized_and_recorded" | "duplicate_attendance" | "pending_review" | "unknown_face";
  box: Box;
  student?: { id: number; student_number: string; full_name: string };
  similarity?: number;
  attendance_status?: string;
};
type ServerMessage =
  | { type: "ready"; candidate_count: number; limits: { min_frame_interval_ms: number; max_frame_bytes: number } }
  | { type: "frame_result"; frame_size: [number, number]; faces: FaceResult[] }
  | { type: "no_face_detected"; frame_size: [number, number] }
  | { type: "invalid_frame"; message: string }
  | { type: "processing_busy" }
  | { type: "session_closed"; message: string }
  | { type: "error"; code: string; message: string };

export type RecognitionEvent = { key: string; name: string; result: FaceResult["result"]; at: Date };

type Phase = "idle" | "starting" | "connecting" | "live" | "error" | "closed";

const SEND_WIDTH = 640; // kareler bu genişliğe küçültülüp JPEG olarak gönderilir
const MIN_GAP_MS = 350; // sunucu sınırı 200 ms; kapı için saniyede ~3 kare yeterli
const RECONNECT_MS = 3000;

const COLORS: Record<FaceResult["result"], string> = {
  recognized_and_recorded: "#2fb36b",
  duplicate_attendance: "#8fb3ff",
  pending_review: "#e08a1e",
  unknown_face: "#c8d0de",
};
export const RESULT_LABEL: Record<FaceResult["result"], string> = {
  recognized_and_recorded: "yoklaması alındı",
  duplicate_attendance: "zaten kayıtlı",
  pending_review: "onay bekliyor",
  unknown_face: "tanınmadı",
};

function wsUrl(sessionId: number) {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}/api/v1/attendance/sessions/${sessionId}/recognize`;
}

function cameraError(e: unknown): string {
  const name = (e as { name?: string })?.name;
  if (name === "NotAllowedError" || name === "SecurityError")
    return "Kamera izni verilmedi. Adres çubuğundaki kamera simgesinden bu siteye izin verin ve tekrar deneyin.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "Bu cihazda kamera bulunamadı.";
  if (name === "NotReadableError") return "Kamera başka bir uygulama tarafından kullanılıyor. O uygulamayı kapatıp tekrar deneyin.";
  return "Kamera açılamadı.";
}

export function LiveCamera({
  sessionId,
  onEvent,
  className,
}: {
  sessionId: number | null;
  onEvent?: (e: RecognitionEvent) => void;
  className?: string;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState<string | null>(null);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState(() => localStorage.getItem("faceattend.camera") ?? "");
  const [enabled, setEnabled] = useState(true);
  const [faceCount, setFaceCount] = useState<number | null>(null);

  const secure = typeof window !== "undefined" && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;

  // --- kamera ---
  useEffect(() => {
    if (!enabled || !secure) return;
    let cancelled = false;
    setPhase("starting");
    setMessage(null);
    navigator.mediaDevices
      .getUserMedia({
        audio: false,
        video: deviceId ? { deviceId: { exact: deviceId }, width: { ideal: 1280 } } : { facingMode: "user", width: { ideal: 1280 } },
      })
      .then(async (stream) => {
        if (cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
        streamRef.current = stream;
        const video = videoRef.current;
        if (video) {
          video.srcObject = stream;
          await video.play().catch(() => undefined);
        }
        const list = await navigator.mediaDevices.enumerateDevices();
        if (!cancelled) setDevices(list.filter((d) => d.kind === "videoinput"));
        if (!cancelled) setPhase("connecting");
      })
      .catch((e) => {
        if (cancelled) return;
        // Kayıtlı kamera artık yoksa varsayılan kamerayla yeniden dene.
        if (deviceId && (e as { name?: string })?.name === "OverconstrainedError") { setDeviceId(""); return; }
        setPhase("error");
        setMessage(cameraError(e));
      });
    return () => {
      cancelled = true;
      streamRef.current?.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
      if (videoRef.current) videoRef.current.srcObject = null;
    };
  }, [enabled, deviceId, secure]);

  const draw = useCallback((faces: FaceResult[], frameSize: [number, number]) => {
    const canvas = overlayRef.current;
    const video = videoRef.current;
    if (!canvas || !video) return;
    const w = video.clientWidth, h = video.clientHeight;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = w * dpr; canvas.height = h * dpr;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    // video "object-fit: contain" ile gösteriliyor: görüntünün ekrandaki yerini hesapla.
    const scale = Math.min(w / frameSize[0], h / frameSize[1]);
    const ox = (w - frameSize[0] * scale) / 2, oy = (h - frameSize[1] * scale) / 2;
    ctx.lineWidth = 3;
    ctx.font = "600 15px system-ui, sans-serif";
    for (const f of faces) {
      const [x, y, bw, bh] = f.box;
      // Görüntü ayna gibi (yatay çevrilmiş) gösterildiği için x eksenini çevir.
      const sx = w - (ox + (x + bw) * scale), sy = oy + y * scale;
      ctx.strokeStyle = COLORS[f.result];
      ctx.strokeRect(sx, sy, bw * scale, bh * scale);
      const label = f.student ? `${f.student.full_name} · ${RESULT_LABEL[f.result]}` : RESULT_LABEL[f.result];
      const tw = ctx.measureText(label).width + 12;
      ctx.fillStyle = COLORS[f.result];
      ctx.fillRect(sx, Math.max(0, sy - 24), tw, 22);
      ctx.fillStyle = "#0f1830";
      ctx.fillText(label, sx + 6, Math.max(16, sy - 8));
    }
  }, []);

  // --- WebSocket + kare gönderme ---
  const cameraReady = phase === "connecting" || phase === "live";
  useEffect(() => {
    if (!cameraReady || !sessionId) return;
    let stopped = false;
    let ws: WebSocket | null = null;
    let timer: number | undefined;
    let reconnect: number | undefined;
    let gap = MIN_GAP_MS;
    let inFlight = false;
    const capture = document.createElement("canvas");

    const sendFrame = () => {
      timer = undefined;
      const video = videoRef.current;
      if (stopped || !ws || ws.readyState !== WebSocket.OPEN || inFlight || !video || !video.videoWidth) {
        if (!stopped) timer = window.setTimeout(sendFrame, gap);
        return;
      }
      const scale = Math.min(1, SEND_WIDTH / video.videoWidth);
      capture.width = Math.round(video.videoWidth * scale);
      capture.height = Math.round(video.videoHeight * scale);
      capture.getContext("2d")?.drawImage(video, 0, 0, capture.width, capture.height);
      inFlight = true;
      capture.toBlob((blob) => {
        if (stopped || !blob || !ws || ws.readyState !== WebSocket.OPEN) { inFlight = false; return; }
        ws.send(blob);
      }, "image/jpeg", 0.8);
    };
    const schedule = () => { if (!stopped && timer === undefined) timer = window.setTimeout(sendFrame, gap); };

    const connect = () => {
      const token = tokenStore.get();
      if (!token) { setPhase("error"); setMessage("Oturumunuz sona ermiş. Tekrar giriş yapın."); return; }
      setPhase("connecting");
      ws = new WebSocket(wsUrl(sessionId));
      ws.binaryType = "arraybuffer";
      ws.onopen = () => ws?.send(JSON.stringify({ type: "auth", token }));
      ws.onmessage = (ev) => {
        if (typeof ev.data !== "string") return;
        let msg: ServerMessage;
        try { msg = JSON.parse(ev.data); } catch { return; }
        switch (msg.type) {
          case "ready":
            gap = Math.max(MIN_GAP_MS, msg.limits?.min_frame_interval_ms ?? 0);
            setPhase("live");
            setMessage(msg.candidate_count === 0 ? "Bu derste yüz kaydı olan öğrenci yok; yüzler bulunur ama kimse tanınmaz." : null);
            inFlight = false;
            schedule();
            break;
          case "frame_result":
            inFlight = false;
            setFaceCount(msg.faces.length);
            draw(msg.faces, msg.frame_size);
            for (const f of msg.faces) {
              if (f.student && f.result !== "unknown_face")
                onEventRef.current?.({ key: `${f.student.id}:${f.result}`, name: f.student.full_name, result: f.result, at: new Date() });
            }
            schedule();
            break;
          case "no_face_detected":
            inFlight = false;
            setFaceCount(0);
            draw([], msg.frame_size);
            schedule();
            break;
          case "invalid_frame":
          case "processing_busy":
            inFlight = false;
            schedule();
            break;
          case "session_closed":
            stopped = true;
            setPhase("closed");
            setMessage("Yoklama oturumu kapandı; tanıma durdu.");
            break;
          case "error":
            if (msg.code === "internal" || msg.code === "unexpected_message") { inFlight = false; schedule(); break; }
            stopped = true;
            setPhase("error");
            setMessage(msg.message);
            break;
        }
      };
      ws.onclose = (ev) => {
        ws = null;
        inFlight = false;
        if (stopped) return;
        if ([4401, 4403, 4404, 4409, 4503].includes(ev.code)) { stopped = true; return; }
        setPhase("connecting");
        setMessage("Sunucu bağlantısı koptu; yeniden bağlanılıyor…");
        reconnect = window.setTimeout(connect, RECONNECT_MS);
      };
    };
    connect();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      window.clearTimeout(reconnect);
      ws?.close(1000);
      overlayRef.current?.getContext("2d")?.clearRect(0, 0, overlayRef.current.width, overlayRef.current.height);
    };
  }, [cameraReady, sessionId, draw]);

  const chooseDevice = (id: string) => {
    setDeviceId(id);
    if (id) localStorage.setItem("faceattend.camera", id); else localStorage.removeItem("faceattend.camera");
  };

  let status: string;
  if (!secure) status = "Kamera bu adreste açılamıyor";
  else if (!enabled) status = "Kamera kapalı";
  else if (phase === "starting") status = "Kamera açılıyor…";
  else if (phase === "connecting") status = sessionId ? "Tanıma sunucusuna bağlanılıyor…" : "Kamera açık · aktif oturum yok";
  else if (phase === "live") status = faceCount ? `Canlı · ${faceCount} yüz görülüyor` : "Canlı · yüz aranıyor";
  else if (phase === "closed") status = "Tanıma durdu";
  else status = "Kamera hatası";

  return (
    <div className={`live-cam ${className ?? ""}`}>
      <div className="live-cam-view">
        <video ref={videoRef} muted playsInline autoPlay aria-label="Kamera görüntüsü" />
        <canvas ref={overlayRef} aria-hidden="true" />
        {(!secure || !enabled || phase === "error") && (
          <div className="live-cam-msg">
            {!secure ? (
              <>
                <strong>Kamera bu adreste açılamıyor</strong>
                <span>Tarayıcılar kamerayı yalnızca güvenli adreslerde verir: <code>https://</code> ya da <code>http://localhost</code>. Uygulamayı bu bilgisayarda localhost ile açın veya sunucuyu HTTPS arkasına alın.</span>
              </>
            ) : !enabled ? (
              <strong>Kamera kapalı</strong>
            ) : (
              <>
                <strong>Kamera kullanılamıyor</strong>
                <span>{message}</span>
                <button className="btn small" onClick={() => { setEnabled(false); window.setTimeout(() => setEnabled(true), 0); }}>Tekrar dene</button>
              </>
            )}
          </div>
        )}
      </div>
      <div className="live-cam-bar">
        <span className={`live-dot ${phase === "live" ? "on" : ""}`} aria-hidden="true" />
        <span className="live-cam-status" role="status">{status}{message && phase !== "error" ? ` · ${message}` : ""}</span>
        {secure && devices.length > 1 && (
          <select aria-label="Kamera seç" value={deviceId} onChange={(e) => chooseDevice(e.target.value)}>
            <option value="">Varsayılan kamera</option>
            {devices.map((d, i) => <option key={d.deviceId} value={d.deviceId}>{d.label || `Kamera ${i + 1}`}</option>)}
          </select>
        )}
        {secure && (
          <button className="btn small" onClick={() => setEnabled((v) => !v)}>{enabled ? "Kamerayı kapat" : "Kamerayı aç"}</button>
        )}
      </div>
    </div>
  );
}
