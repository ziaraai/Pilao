/** The line icons of the application (24×24, stroke = current text colour). */
export type IconName =
  | "dashboard"
  | "tenders"
  | "bids"
  | "vault"
  | "documents"
  | "profile"
  | "logout"
  | "menu"
  | "close"
  | "todo"
  | "start"
  | "results"
  | "settings"
  | "clients"
  | "quotes"
  | "requests"
  | "contracts"
  | "planning"
  | "projects"
  | "team"
  | "invoice"
  | "chart"
  | "pick"
  | "stock"
  | "orders"
  | "bell"
  | "chevron"
  | "comment"
  | "more"
  | "archive"
  | "restore"
  | "plus"
  | "camera"
  | "assistant"
  | "send"
  | "compose"
  | "history"
  | "trash"
  | "expand"
  | "shrink"
  | "copy"
  | "check"
  | "mic"
  | "listen"
  | "mute"
  | "stop"
  | "pause"
  | "minus"
  | "back"
  | "up"
  | "down"
  | "rotate"
  | "panel"
  | "download"
  | "photo"
  | "star"
  | "pin"
  | "web"
  | "external";

const PATHS: Record<IconName, React.ReactNode> = {
  dashboard: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </>
  ),
  tenders: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="m20 20-4.2-4.2" />
    </>
  ),
  star: (
    <path d="m12 3.8 2.5 5.2 5.7.8-4.1 4 1 5.7-5.1-2.7-5.1 2.7 1-5.7-4.1-4 5.7-.8L12 3.8Z" />
  ),
  pin: (
    <>
      <path d="M12 20.5c4-4.2 6-7.5 6-10.3a6 6 0 0 0-12 0c0 2.8 2 6.1 6 10.3Z" />
      <circle cx="12" cy="10" r="2.2" />
    </>
  ),
  bids: (
    <path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-10Z" />
  ),
  vault: (
    <>
      <path d="M12 3.5 5 6.2v5.3c0 4.3 3 7.6 7 9 4-1.4 7-4.7 7-9V6.2L12 3.5Z" />
      <path d="m9 12 2 2 4-4" />
    </>
  ),
  documents: (
    <>
      <path d="M7 3.5h7l5 5v10.5a1.5 1.5 0 0 1-1.5 1.5h-10.5a1.5 1.5 0 0 1-1.5-1.5v-14a1.5 1.5 0 0 1 1.5-1.5Z" />
      <path d="M14 3.5v5h5M9 13h6M9 16.5h6" />
    </>
  ),
  profile: (
    <>
      <path d="M4.5 20.5v-15a2 2 0 0 1 2-2h7a2 2 0 0 1 2 2v15" />
      <path d="M15.5 9.5h2a2 2 0 0 1 2 2v9M3 20.5h18M8.5 7.5h3M8.5 11h3M8.5 14.5h3" />
    </>
  ),
  logout: (
    <>
      <path d="M14.5 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" />
      <path d="m10 16.5-4.5-4.5L10 7.5M5.5 12h10" />
    </>
  ),
  menu: <path d="M4 6.5h16M4 12h16M4 17.5h16" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  todo: (
    <>
      <rect x="3.5" y="3.5" width="17" height="17" rx="2.5" />
      <path d="m8 12 3 3 5-6" />
    </>
  ),
  start: (
    <>
      <path d="M5.5 21V4" />
      <path d="M5.5 4.5h11l-2.5 4 2.5 4h-11" />
    </>
  ),
  results: <path d="M4 20.5h16M7 17v-5M12 17V7M17 17v-8" />,
  settings: (
    <>
      <path d="M4 7h9M17 7h3M4 17h3M11 17h9" />
      <circle cx="15" cy="7" r="2" />
      <circle cx="9" cy="17" r="2" />
    </>
  ),
  clients: (
    <>
      <circle cx="9" cy="8.5" r="3.5" />
      <path d="M3 20c.6-3.4 3-5.5 6-5.5s5.4 2.1 6 5.5" />
      <path d="M15.5 5.2a3.5 3.5 0 0 1 0 6.6M17.5 14.8c1.9.7 3.1 2.6 3.5 5.2" />
    </>
  ),
  quotes: (
    <>
      <path d="M6.5 3.5h11a1.5 1.5 0 0 1 1.5 1.5v15.5l-2.5-1.5-2.5 1.5-2.5-1.5-2.5 1.5-2.5-1.5V5a1.5 1.5 0 0 1 1.5-1.5Z" />
      <path d="M9 8h6M9 11.5h6M9 15h3.5" />
    </>
  ),
  requests: (
    <>
      <path d="M3 5.5h18v11h-8l-5 4v-4H3z" />
      <path d="M7.5 9.5h9M7.5 12.5h5.5" />
    </>
  ),
  contracts: (
    <>
      <rect x="4" y="5" width="16" height="15.5" rx="2" />
      <path d="M4 9.5h16M8.5 3v4M15.5 3v4" />
      <path d="m9 15 2 2 4-4" />
    </>
  ),
  planning: (
    <>
      <rect x="3.5" y="5" width="17" height="15.5" rx="2" />
      <path d="M3.5 9.5h17M8 3v4M16 3v4" />
      <path d="M7.5 13.5h2M11 13.5h2M14.5 13.5h2M7.5 17h2M11 17h2" />
    </>
  ),
  projects: (
    <>
      <path d="M5.5 16.5v-2a6.5 6.5 0 0 1 13 0v2" />
      <path d="M10 8.3V6h4v2.3" />
      <path d="M3.5 16.5h17v2.5h-17z" />
    </>
  ),
  team: (
    <>
      <rect x="3.5" y="5" width="17" height="14" rx="2" />
      <circle cx="9" cy="10.5" r="2" />
      <path d="M5.8 15.8c.5-1.6 1.7-2.6 3.2-2.6s2.7 1 3.2 2.6" />
      <path d="M14.5 10h3.5M14.5 13.5h3.5" />
    </>
  ),
  invoice: (
    <>
      <path d="M6.5 3h8l4 4v13.5a.5.5 0 0 1-.5.5h-11.5a.5.5 0 0 1-.5-.5v-17a.5.5 0 0 1 .5-.5Z" />
      <path d="M14.5 3v4h4" />
      <path d="M13.5 10.5h-2.2a1.6 1.6 0 0 0 0 3.2h1.4a1.6 1.6 0 0 1 0 3.2H10M12 9.5v1M12 16.9v1" />
    </>
  ),
  chart: (
    <>
      <path d="M4 3.5v17h16.5" />
      <path d="M8 16v-4M12 16V8M16 16v-6.5" />
    </>
  ),
  pick: (
    <>
      <path d="M5 8.5h14l-1.2 11.1a1 1 0 0 1-1 .9H7.2a1 1 0 0 1-1-.9Z" />
      <path d="M9 8.5V7a3 3 0 0 1 6 0v1.5" />
      <path d="m9.5 14 1.8 1.8 3.4-3.6" />
    </>
  ),
  stock: (
    <>
      <path d="M3.5 20.5v-11L12 4l8.5 5.5v11" />
      <path d="M7.5 20.5v-6h4v6M11.5 20.5v-4h4v4M9.5 14.5v-3h4v3" />
    </>
  ),
  orders: (
    <>
      <path d="M3 4.5h2.2l2.3 10.5h10.3l2.2-7.5H6.4" />
      <circle cx="9" cy="19" r="1.3" />
      <circle cx="16.5" cy="19" r="1.3" />
    </>
  ),
  bell: (
    <path d="M6.5 16.5v-5.5a5.5 5.5 0 0 1 11 0v5.5l1.5 2h-14l1.5-2ZM10 21h4M12 3.5v2" />
  ),
  chevron: <path d="m9 6 6 6-6 6" />,
  web: (
    <path d="M12 3.5a8.5 8.5 0 1 1 0 17 8.5 8.5 0 0 1 0-17ZM3.5 12h17M12 3.5c2.3 2.4 3.4 5.2 3.4 8.5s-1.1 6.1-3.4 8.5c-2.3-2.4-3.4-5.2-3.4-8.5s1.1-6.1 3.4-8.5Z" />
  ),
  external: (
    <path d="M13.5 5H19v5.5M19 5l-8 8M10 6.5H6A1.5 1.5 0 0 0 4.5 8v10A1.5 1.5 0 0 0 6 19.5h10a1.5 1.5 0 0 0 1.5-1.5v-4" />
  ),
  assistant: (
    <>
      <path d="M11 4.5c.8 4.5 2.7 6.4 7.2 7.2-4.5.8-6.4 2.7-7.2 7.2-.8-4.5-2.7-6.4-7.2-7.2 4.5-.8 6.4-2.7 7.2-7.2Z" />
      <path d="M19 3.5v4M17 5.5h4" />
    </>
  ),
  send: <path d="M12 19V5.5M6 11.5l6-6 6 6" />,
  compose: (
    <path d="M12 4.5H6.5a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V12M17.2 3.9a1.7 1.7 0 0 1 2.4 2.4l-7.1 7.1-3.2.8.8-3.2Z" />
  ),
  history: (
    <path d="M4.5 12a7.5 7.5 0 1 0 2.4-5.5M4.5 4.5v3.8h3.8M12 8v4.3l2.8 1.7" />
  ),
  trash: (
    <path d="M5 7h14M10 7V5h4v2M7 7l.8 11.5a1.5 1.5 0 0 0 1.5 1.4h5.4a1.5 1.5 0 0 0 1.5-1.4L17 7M10.3 10.5v6M13.7 10.5v6" />
  ),
  expand: <path d="M14 4.5h5.5V10M10 19.5H4.5V14M19.5 4.5l-6 6M4.5 19.5l6-6" />,
  shrink: (
    <path d="M19 10.5h-5.5V5M5 13.5h5.5V19M13.5 10.5l6-6M10.5 13.5l-6 6" />
  ),
  copy: (
    <>
      <rect x="9" y="9" width="10.5" height="10.5" rx="2.5" />
      <path d="M15 9V6.5a2 2 0 0 0-2-2H6.5a2 2 0 0 0-2 2V13a2 2 0 0 0 2 2H9" />
    </>
  ),
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  mic: (
    <>
      <rect x="9" y="3.5" width="6" height="11" rx="3" />
      <path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5" />
    </>
  ),
  listen: (
    <path d="M4.5 9.5v5h3.2L12.5 19V5L7.7 9.5ZM16 9a4.2 4.2 0 0 1 0 6M18.6 6.4a8 8 0 0 1 0 11.2" />
  ),
  mute: (
    <path d="M4.5 9.5v5h3.2L12.5 19V5L7.7 9.5ZM16.5 9.8l4.4 4.4M20.9 9.8l-4.4 4.4" />
  ),
  pause: (
    <>
      <path d="M9 6v12" />
      <path d="M15 6v12" />
    </>
  ),
  stop: (
    <rect x="6" y="6" width="12" height="12" rx="2.5" fill="currentColor" />
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  minus: <path d="M5 12h14" />,
  back: <path d="m15 6-6 6 6 6" />,
  up: <path d="m6 15 6-6 6 6" />,
  down: <path d="m6 9 6 6 6-6" />,
  rotate: <path d="M19.5 5v4.5H15M19 9.5A7.5 7.5 0 1 0 19.5 13" />,
  panel: (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
      <path d="M9.5 4.5v15M5.8 8h1.4M5.8 11h1.4" />
    </>
  ),
  download: <path d="M12 4.5v10M7.5 10.5 12 15l4.5-4.5M5 19.5h14" />,
  photo: (
    <>
      <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
      <circle cx="8.5" cy="9.5" r="1.5" />
      <path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4" />
    </>
  ),
  camera: (
    <>
      <path d="M4.5 8h3.2l1.5-2.5h5.6L16.3 8h3.2A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5v-8A1.5 1.5 0 0 1 4.5 8Z" />
      <circle cx="12" cy="13.2" r="3.3" />
    </>
  ),
  comment: (
    <path d="M5.5 5h13a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H12l-4.5 4v-4h-2A1.5 1.5 0 0 1 4 14.5v-8A1.5 1.5 0 0 1 5.5 5Z" />
  ),
  more: (
    <g fill="currentColor" stroke="none">
      <circle cx="5.5" cy="12" r="1.8" />
      <circle cx="12" cy="12" r="1.8" />
      <circle cx="18.5" cy="12" r="1.8" />
    </g>
  ),
  archive: (
    <path d="M4 5h16v4H4ZM5.5 9v9A1.5 1.5 0 0 0 7 19.5h10a1.5 1.5 0 0 0 1.5-1.5V9M10 12.5h4" />
  ),
  restore: <path d="M8.5 5 4.5 9l4 4M4.5 9H14a5.5 5.5 0 0 1 0 11H8" />,
};

export function Icon({
  name,
  className = "h-5 w-5",
}: {
  name: IconName;
  className?: string;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={`shrink-0 ${className}`}
    >
      {PATHS[name]}
    </svg>
  );
}
