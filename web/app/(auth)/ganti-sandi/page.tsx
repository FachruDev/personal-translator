import type { Metadata } from "next";
import { Suspense } from "react";

import { ChangePasswordForm } from "@/components/auth/change-password-form";
import { Skeleton } from "@/components/ui/skeleton";
import { requireViewer } from "@/lib/dal";

export const metadata: Metadata = { title: "Ganti kata sandi" };

async function Content() {
  const v = await requireViewer({ allowPasswordChange: true, next: "/ganti-sandi" });
  return (
    <>
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">Ganti kata sandi</h1>
        <p className="text-sm text-muted">
          {v.mustChangePassword
            ? `Halo ${v.name}! Akun ini dibuat dengan kata sandi sementara. Ganti dulu sebelum mulai membaca.`
            : "Masukkan kata sandi lama dan kata sandi baru. Sesi di perangkat lain akan dikeluarkan."}
        </p>
      </div>
      <ChangePasswordForm forced={v.mustChangePassword} />
    </>
  );
}

export default function ChangePasswordPage() {
  return (
    <div className="space-y-8">
      <Suspense fallback={<Skeleton className="h-80" />}>
        <Content />
      </Suspense>
    </div>
  );
}
