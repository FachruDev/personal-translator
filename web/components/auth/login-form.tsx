"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button, Checkbox, ErrorText, Field } from "@/components/ui/field";
import { authClient } from "@/lib/auth-client";
import { safeNext } from "@/lib/safe-redirect";

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = safeNext(params.get("next"));
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setPending(true);
    setError(null);
    const { error: err } = await authClient.signIn.username({
      username: String(form.get("username") ?? "").trim(),
      password: String(form.get("password") ?? ""),
      rememberMe: form.get("remember") === "on",
    });
    if (err) {
      setPending(false);
      setError(err.status === 429 ? "Terlalu banyak percobaan. Tunggu sebentar lalu coba lagi." : "Username atau kata sandi salah.");
      return;
    }
    router.replace(next);
    router.refresh();
  }

  return (
    <div className="space-y-6">
      <form onSubmit={onSubmit} className="flex flex-col gap-4">
        <Field label="Username" name="username" autoComplete="username" required autoCapitalize="none" spellCheck={false} />
        <Field label="Kata sandi" name="password" type="password" autoComplete="current-password" required />
        <Checkbox name="remember" defaultChecked label="Ingat saya" hint="Tetap masuk di perangkat ini hingga 60 hari." />
        <ErrorText>{error}</ErrorText>
        <Button type="submit" size="lg" pending={pending}>
          Masuk
        </Button>
      </form>
      <p className="text-center text-sm text-muted">
        Belum punya akun?{" "}
        <Link href={`/daftar${next !== "/" ? `?next=${encodeURIComponent(next)}` : ""}`} className="font-medium text-accent-text hover:underline">
          Daftar gratis
        </Link>
      </p>
    </div>
  );
}
