"use client";

import { useEffect, useRef } from "react";

/**
 * Widget Cloudflare Turnstile (verifikasi bot). Token sekali pakai dikirim ke server lewat header
 * `x-captcha-response`; server memverifikasinya ke Cloudflare (lib/auth.ts). Setelah percobaan gagal, ubah
 * `resetSignal` agar widget menerbitkan token baru.
 */
export const TURNSTILE_SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY ?? "";

const SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

type TurnstileApi = {
  render: (el: HTMLElement, opts: Record<string, unknown>) => string;
  reset: (id: string) => void;
  remove: (id: string) => void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

let loader: Promise<TurnstileApi> | null = null;

function loadTurnstile(): Promise<TurnstileApi> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  loader ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = SCRIPT_SRC;
    s.async = true;
    s.defer = true;
    s.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error("turnstile")));
    s.onerror = () => {
      loader = null;
      reject(new Error("turnstile"));
    };
    document.head.appendChild(s);
  });
  return loader;
}

export function Turnstile({
  action,
  onToken,
  onError,
  resetSignal,
}: {
  action: "login" | "daftar";
  onToken: (token: string | null) => void;
  onError: (message: string) => void;
  resetSignal: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const widget = useRef<string | null>(null);
  // simpan callback terbaru tanpa merender ulang widget
  const cb = useRef({ onToken, onError });
  useEffect(() => {
    cb.current = { onToken, onError };
  });

  useEffect(() => {
    if (!TURNSTILE_SITE_KEY) return;
    let cancelled = false;
    loadTurnstile()
      .then((api) => {
        if (cancelled || !box.current) return;
        widget.current = api.render(box.current, {
          sitekey: TURNSTILE_SITE_KEY,
          action,
          theme: "dark",
          size: "flexible",
          language: "id",
          callback: (t: string) => cb.current.onToken(t),
          "expired-callback": () => cb.current.onToken(null),
          "error-callback": () => {
            cb.current.onToken(null);
            cb.current.onError("Verifikasi keamanan gagal dimuat. Muat ulang halaman lalu coba lagi.");
          },
        });
      })
      .catch(() => cb.current.onError("Verifikasi keamanan gagal dimuat. Periksa koneksi lalu muat ulang halaman."));
    return () => {
      cancelled = true;
      if (widget.current) window.turnstile?.remove(widget.current);
      widget.current = null;
    };
  }, [action]);

  useEffect(() => {
    if (resetSignal > 0 && widget.current) {
      cb.current.onToken(null);
      window.turnstile?.reset(widget.current);
    }
  }, [resetSignal]);

  if (!TURNSTILE_SITE_KEY) return null;
  return <div ref={box} className="min-h-[65px] w-full" aria-label="Verifikasi keamanan Cloudflare" />;
}

/** Header untuk permintaan login/daftar (kosong bila Turnstile tidak aktif). */
export function captchaHeaders(token: string | null): Record<string, string> {
  return TURNSTILE_SITE_KEY && token ? { "x-captcha-response": token } : {};
}

export function captchaMessage(code: string | undefined): string | null {
  if (code === "VERIFICATION_FAILED" || code === "MISSING_RESPONSE") {
    return "Verifikasi keamanan gagal atau kedaluwarsa. Tunggu tanda centang Cloudflare lalu coba lagi.";
  }
  return null;
}
