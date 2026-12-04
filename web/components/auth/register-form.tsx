"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button, Checkbox, ErrorText, Field } from "@/components/ui/field";
import { authClient } from "@/lib/auth-client";
import { safeNext } from "@/lib/safe-redirect";
import { INACTIVE_DAYS } from "@/lib/site";

import { captchaHeaders, captchaMessage, Turnstile, TURNSTILE_SITE_KEY } from "./turnstile";

const USERNAME_RE = /^[a-z0-9_.]{3,30}$/;

/** Pesan ramah untuk kode galat Better Auth (tanpa membocorkan detail server). */
function message(err: { status?: number; code?: string; message?: string }): string {
  if (err.status === 429) return "Terlalu banyak pendaftaran dari jaringan ini. Coba lagi nanti.";
  const captcha = captchaMessage(err.code);
  if (captcha) return captcha;
  if (err.status && err.status >= 500) return "Layanan sedang bermasalah. Coba lagi sebentar.";
  switch (err.code) {
    case "USERNAME_IS_ALREADY_TAKEN":
    case "USER_ALREADY_EXISTS":
    case "USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL":
      return "Username sudah dipakai. Coba yang lain.";
    case "USERNAME_TOO_SHORT":
    case "USERNAME_TOO_LONG":
    case "INVALID_USERNAME":
      return "Username 3–30 karakter: huruf kecil, angka, titik, atau garis bawah.";
    case "PASSWORD_TOO_SHORT":
      return "Kata sandi minimal 8 karakter.";
    case "PASSWORD_TOO_LONG":
      return "Kata sandi terlalu panjang.";
    default:
      return err.status === 400 && err.message ? err.message : "Pendaftaran gagal. Coba lagi.";
  }
}

export function RegisterForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [resetSignal, setResetSignal] = useState(0);
  const needsToken = Boolean(TURNSTILE_SITE_KEY) && !token;

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const name = String(form.get("name") ?? "").trim();
    const username = String(form.get("username") ?? "").trim().toLowerCase();
    const password = String(form.get("password") ?? "");
    if (!USERNAME_RE.test(username)) return setError("Username 3–30 karakter: huruf kecil, angka, titik, atau garis bawah.");
    if (password.length < 8) return setError("Kata sandi minimal 8 karakter.");
    if (password !== String(form.get("confirm") ?? "")) return setError("Konfirmasi kata sandi tidak sama.");
    setPending(true);
    setError(null);
    // email tidak dipakai (tanpa SMTP); server selalu menimpanya dengan placeholder dari username.
    // rememberMe didukung endpoint /sign-up/email tetapi belum ada di tipe klien Better Auth 1.7 -> cast.
    const body = {
      email: `${username}@users.local`,
      name: name || username,
      username,
      password,
      rememberMe: form.get("remember") === "on",
    } as Parameters<typeof authClient.signUp.email>[0];
    const { error: err } = await authClient.signUp.email(body, { headers: captchaHeaders(token) });
    if (err) {
      setPending(false);
      setResetSignal((n) => n + 1); // token Turnstile sekali pakai
      setError(message(err));
      return;
    }
    router.replace(next);
    router.refresh();
  }

  return (
    <div className="space-y-6">
      <form onSubmit={onSubmit} className="flex flex-col gap-4">
        <Field label="Nama tampilan" name="name" autoComplete="nickname" maxLength={40} required />
        <Field
          label="Username"
          name="username"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          minLength={3}
          maxLength={30}
          pattern="[a-zA-Z0-9_.]{3,30}"
          hint="Untuk masuk. Huruf kecil, angka, titik, garis bawah."
          required
        />
        <Field label="Kata sandi" name="password" type="password" autoComplete="new-password" minLength={8} maxLength={128} required />
        <Field label="Ulangi kata sandi" name="confirm" type="password" autoComplete="new-password" required />
        <Checkbox name="remember" defaultChecked label="Ingat saya" hint="Tetap masuk di perangkat ini hingga 60 hari." />
        <Turnstile action="daftar" onToken={setToken} onError={setError} resetSignal={resetSignal} />
        <ErrorText>{error}</ErrorText>
        <Button type="submit" size="lg" pending={pending} disabled={needsToken}>
          {needsToken ? "Menunggu verifikasi…" : "Buat akun"}
        </Button>
        <p className="text-xs leading-relaxed text-subtle">
          Akun yang tidak dipakai masuk selama {INACTIVE_DAYS / 30} bulan dihapus otomatis beserta favorit dan riwayatnya.
          Simpan kata sandimu baik-baik — belum ada fitur lupa sandi.
        </p>
      </form>
      <p className="text-center text-sm text-muted">
        Sudah punya akun?{" "}
        <Link href={`/login${next !== "/" ? `?next=${encodeURIComponent(next)}` : ""}`} className="font-medium text-accent-text hover:underline">
          Masuk
        </Link>
      </p>
    </div>
  );
}
