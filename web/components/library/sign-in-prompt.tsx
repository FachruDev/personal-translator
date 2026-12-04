import Link from "next/link";

import { buttonClass } from "@/components/ui/field";

/** Pengganti isi halaman pribadi (favorit, riwayat) untuk tamu. */
export function SignInPrompt({ title, text, next, icon }: { title: string; text: string; next: string; icon: React.ReactNode }) {
  const q = `?next=${encodeURIComponent(next)}`;
  return (
    <div className="flex flex-col items-center gap-5 rounded-2xl border border-border bg-surface px-6 py-14 text-center">
      <span className="grid size-12 place-items-center rounded-2xl bg-accent/15 text-accent-text">{icon}</span>
      <div className="space-y-1.5">
        <p className="text-base font-semibold">{title}</p>
        <p className="max-w-sm text-sm text-muted">{text}</p>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        <Link href={`/daftar${q}`} className={buttonClass("primary")}>
          Buat akun gratis
        </Link>
        <Link href={`/login${q}`} className={buttonClass("secondary")}>
          Masuk
        </Link>
      </div>
    </div>
  );
}
