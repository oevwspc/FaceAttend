import type { ReactNode } from "react";

function Svg({ children, size = 20 }: { children: ReactNode; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

export const Icon = {
  dashboard: () => (
    <Svg><rect x="3" y="3" width="7" height="9" rx="1.5" /><rect x="14" y="3" width="7" height="5" rx="1.5" /><rect x="14" y="12" width="7" height="9" rx="1.5" /><rect x="3" y="16" width="7" height="5" rx="1.5" /></Svg>
  ),
  sessions: () => (
    <Svg><path d="M3 8V5a2 2 0 0 1 2-2h3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M8 21H5a2 2 0 0 1-2-2v-3" /><circle cx="12" cy="12" r="3.5" /></Svg>
  ),
  students: () => (
    <Svg><circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c.8-3.6 3.3-5.5 6.5-5.5s5.7 1.9 6.5 5.5" /><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18.5 14.8c1.6.8 2.6 2.5 3 5.2" /></Svg>
  ),
  courses: () => <Svg><path d="M4 5h16v14H4z" /><path d="M4 9h16M9 5v14" /></Svg>,
  reports: () => <Svg><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></Svg>,
  teachers: () => <Svg><circle cx="12" cy="8" r="4" /><path d="M4 21c1-4 4-6 8-6s7 2 8 6" /></Svg>,
  classrooms: () => <Svg><path d="M3 21V8l9-5 9 5v13" /><path d="M9 21v-6h6v6" /></Svg>,
  users: () => <Svg><circle cx="12" cy="12" r="3" /><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1" /></Svg>,
  door: () => <Svg><path d="M5 21V4a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v17M3 21h18" /><circle cx="15" cy="12" r="1" /></Svg>,
  logout: () => <Svg><path d="M15 4h4a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-4M10 17l5-5-5-5M15 12H3" /></Svg>,
  search: () => <Svg size={18}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></Svg>,
  plus: () => <Svg size={18}><path d="M12 5v14M5 12h14" /></Svg>,
  close: () => <Svg><path d="M6 6l12 12M18 6 6 18" /></Svg>,
  download: () => <Svg size={18}><path d="M12 4v11M7 10l5 5 5-5M5 20h14" /></Svg>,
  camera: () => <Svg size={18}><path d="M4 8h3l2-3h6l2 3h3v11H4z" /><circle cx="12" cy="13" r="3.5" /></Svg>,
};

export function Logo({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 34 34" aria-hidden="true" fill="none" stroke="#8FB3FF" strokeWidth={2.5} strokeLinecap="round">
      <path d="M2 11V4a2 2 0 0 1 2-2h7M23 2h7a2 2 0 0 1 2 2v7M32 23v7a2 2 0 0 1-2 2h-7M11 32H4a2 2 0 0 1-2-2v-7" />
      <circle cx="17" cy="14" r="5" stroke="#FFFFFF" />
      <path d="M8.5 27c1.6-4 4.6-6 8.5-6s6.9 2 8.5 6" stroke="#FFFFFF" />
    </svg>
  );
}
