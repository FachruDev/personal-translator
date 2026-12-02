"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button, ErrorText, Field } from "@/components/ui/field";
import { authClient } from "@/lib/auth-client";
import { safeNext } from "@/lib/safe-redirect";

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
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
    });
    setPending(false);
    if (err) {
      setError(err.status === 429 ? "Terlalu banyak percobaan. Tunggu sebentar." : "Username atau kata sandi salah.");
      return;
    }
    router.replace(safeNext(params.get("next")));
    router.refresh();
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4">
      <Field label="Username" name="username" autoComplete="username" required autoCapitalize="none" />
      <Field label="Kata sandi" name="password" type="password" autoComplete="current-password" required />
      <ErrorText>{error}</ErrorText>
      <Button type="submit" pending={pending}>
        Masuk
      </Button>
    </form>
  );
}
