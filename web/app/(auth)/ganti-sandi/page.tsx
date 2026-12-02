import type { Metadata } from "next";
import { Suspense } from "react";

import { ChangePasswordForm } from "@/components/auth/change-password-form";
import { requireViewer } from "@/lib/dal";

export const metadata: Metadata = { title: "Ganti kata sandi" };

async function Content() {
  const v = await requireViewer({ allowPasswordChange: true });
  return (
    <>
      <div className="space-y-2">
        <h1 className="text-2xl font-bold">Ganti kata sandi</h1>
        <p className="text-sm text-muted">
          {v.mustChangePassword
            ? `Halo ${v.name}! Akun ini dibuat dengan kata sandi sementara. Ganti dulu sebelum mulai membaca.`
            : "Masukkan kata sandi lama dan kata sandi baru."}
        </p>
      </div>
      <ChangePasswordForm forced={v.mustChangePassword} />
    </>
  );
}

export default function ChangePasswordPage() {
  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-8 px-5 py-12">
      <Suspense fallback={<p className="text-sm text-muted">Memuat…</p>}>
        <Content />
      </Suspense>
    </main>
  );
}
