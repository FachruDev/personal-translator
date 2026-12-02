import type { Metadata } from "next";
import { Suspense } from "react";

import { LoginForm } from "@/components/auth/login-form";

export const metadata: Metadata = { title: "Masuk" };

export default function LoginPage() {
  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-8 px-5 py-12">
      <div className="space-y-2">
        <p className="text-xs font-semibold uppercase tracking-widest text-accent">Personal Translator</p>
        <h1 className="text-2xl font-bold">Masuk untuk membaca</h1>
        <p className="text-sm text-muted">Akun dibuat oleh pemilik. Belum punya akun? Minta ke pemilik.</p>
      </div>
      <Suspense>
        <LoginForm />
      </Suspense>
    </main>
  );
}
