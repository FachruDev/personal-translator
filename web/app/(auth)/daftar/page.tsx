import type { Metadata } from "next";
import { Suspense } from "react";

import { RegisterForm } from "@/components/auth/register-form";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = { title: "Buat akun" };

export default function RegisterPage() {
  return (
    <div className="space-y-8">
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">Buat akun gratis</h1>
        <p className="text-sm text-muted">
          Membaca tidak perlu akun. Akun hanya untuk menyimpan favorit dan riwayat bacaanmu.
        </p>
      </div>
      <Suspense fallback={<Skeleton className="h-96" />}>
        <RegisterForm />
      </Suspense>
    </div>
  );
}
