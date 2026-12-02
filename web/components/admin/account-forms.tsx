"use client";

import { useActionState, useState, useTransition } from "react";

import { Button, Field } from "@/components/ui/field";
import { type AccountState, createReader, resetPassword, setBanned } from "@/lib/actions/admin-accounts";

function TempPassword({ state }: { state: AccountState }) {
  if (!state?.tempPassword) return null;
  return (
    <div className="rounded-lg border border-accent/40 bg-accent/10 p-3 text-sm">
      <p>
        Kata sandi sementara{state.username ? ` untuk ${state.username}` : ""}:{" "}
        <code className="select-all rounded bg-background px-1.5 py-0.5 font-mono">{state.tempPassword}</code>
      </p>
      <p className="mt-1 text-xs text-muted">Ditampilkan sekali saja. Berikan ke temanmu; ia wajib menggantinya saat login pertama.</p>
    </div>
  );
}

export function CreateReaderForm() {
  const [state, action, pending] = useActionState(createReader, null);
  return (
    <form action={action} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Username" name="username" autoCapitalize="none" required hint="huruf kecil, angka, titik, _" />
        <Field label="Nama tampilan" name="name" required />
      </div>
      {state && !state.ok ? <p className="text-sm text-danger">{state.message}</p> : null}
      <TempPassword state={state} />
      <Button type="submit" pending={pending}>
        Buat akun pembaca
      </Button>
    </form>
  );
}

export function AccountActions({ id, banned }: { id: string; banned: boolean }) {
  const [pending, start] = useTransition();
  const [state, setState] = useState<AccountState>(null);
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Button
          type="button"
          variant={banned ? "ghost" : "danger"}
          pending={pending}
          onClick={() => start(async () => setState(await setBanned(id, !banned)))}
          className="px-3 py-1.5 text-xs"
        >
          {banned ? "Aktifkan" : "Nonaktifkan"}
        </Button>
        <Button
          type="button"
          variant="ghost"
          pending={pending}
          onClick={() => confirm("Reset kata sandi akun ini?") && start(async () => setState(await resetPassword(id)))}
          className="px-3 py-1.5 text-xs"
        >
          Reset sandi
        </Button>
      </div>
      {state && !state.tempPassword ? <p className={`text-xs ${state.ok ? "text-success" : "text-danger"}`}>{state.message}</p> : null}
      <TempPassword state={state} />
    </div>
  );
}
