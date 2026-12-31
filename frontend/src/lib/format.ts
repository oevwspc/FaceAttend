import type { Schemas } from "../api/client";

export type AttendanceStatus = Schemas["AttendanceStatus"];
export type SessionStatus = Schemas["AttendanceSessionStatus"];

export const STATUS_LABEL: Record<AttendanceStatus, string> = {
  present: "Var",
  late: "Geç",
  absent: "Yok",
  excused: "Mazeretli",
};
export const STATUS_CLASS: Record<AttendanceStatus, string> = {
  present: "b-present",
  late: "b-late",
  absent: "b-absent",
  excused: "b-excused",
};
export const SESSION_LABEL: Record<SessionStatus, string> = { planned: "Planlı", active: "Aktif", ended: "Bitti" };
export const SESSION_CLASS: Record<SessionStatus, string> = { planned: "b-grey", active: "b-blue", ended: "b-navy" };
export const METHOD_LABEL: Record<Schemas["RecognitionMethod"], string> = {
  face: "yüz",
  manual: "elle",
  system: "otomatik",
};
export const ROLE_LABEL: Record<Schemas["UserRole"], string> = {
  admin: "Yönetici",
  teacher: "Öğretmen",
  student: "Öğrenci",
};
export const ENROLLMENT_LABEL: Record<Schemas["FaceEnrollmentStatus"], string> = {
  pending: "Örnek bekliyor",
  active: "Aktif",
  revoked: "İptal edildi",
};
export const WEEKDAYS = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"];

const dtf = new Intl.DateTimeFormat("tr-TR", { dateStyle: "medium", timeStyle: "short" });
const df = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "short" });
const tf = new Intl.DateTimeFormat("tr-TR", { hour: "2-digit", minute: "2-digit" });
const longDate = new Intl.DateTimeFormat("tr-TR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export const fmtDateTime = (v?: string | null) => (v ? dtf.format(new Date(v)) : "–");
export const fmtDay = (v?: string | null) => (v ? df.format(new Date(v)) : "–");
export const fmtTime = (v?: string | null) => (v ? tf.format(new Date(v)) : "–");
export const fmtToday = () => longDate.format(new Date());
export const hhmm = (t: string) => t.slice(0, 5);

export function fmtRelative(v: string) {
  const d = new Date(v);
  const now = new Date();
  if (d.toDateString() === now.toDateString()) return tf.format(d);
  return df.format(d);
}

export const pct = (v?: number | null) => (v === null || v === undefined ? "–" : `%${Math.round(v * 100)}`);
export const initials = (name: string) =>
  name
    .replace(/^(Dr\.|Doç\.|Prof\.)\s*/u, "")
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0] ?? "")
    .join("")
    .toLocaleUpperCase("tr");

export function isoDate(d: Date) {
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 10);
}
