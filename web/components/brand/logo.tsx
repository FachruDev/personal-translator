/**
 * Identitas ryuartcomic: logo huruf R geometris di kotak merah membulat. Digambar sebagai path SVG (bukan font)
 * agar sama persis di semua perangkat; versi berkas statisnya ada di app/icon.svg.
 */
export const LOGO_R_PATH =
  "M9 7h8.2a5.3 5.3 0 0 1 1.9 10.25L23.4 25h-4.7l-3.85-7.2H13V25H9Zm4 3.6v3.9h4a1.95 1.95 0 0 0 0-3.9Z";

export function LogoMark({ className = "size-8", title }: { className?: string; title?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} role={title ? "img" : undefined} aria-hidden={title ? undefined : true}>
      {title ? <title>{title}</title> : null}
      <defs>
        <linearGradient id="ryu-logo-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ff5a64" />
          <stop offset="1" stopColor="#c81d2f" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="url(#ryu-logo-bg)" />
      <path d={LOGO_R_PATH} fill="#fff" fillRule="evenodd" />
    </svg>
  );
}

export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`text-[15px] font-semibold tracking-tight ${className}`}>
      ryuart<span className="text-accent-text">comic</span>
    </span>
  );
}

export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <LogoMark className="size-7" />
      <Wordmark />
    </span>
  );
}
