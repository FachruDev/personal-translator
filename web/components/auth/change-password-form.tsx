"use client";

import { useActionState } from "react";

import { Button, ErrorText, Field } from "@/components/ui/field";
import { changePassword } from "@/lib/actions/account";

export function ChangePasswordForm({ forced }: { forced: boolean }) {
  const [state, action, pending] = useActionState(changePassword, null);
  return (
    <form action={action} className="flex flex-col gap-4">
      <Field
        label={forced ? "Kata sandi sementara" : "Kata sandi lama"}
        name="current"
        type="password"
        autoComplete="current-password"
        required
      />
      <Field label="Kata sandi baru" name="next" type="password" autoComplete="new-password" minLength={8} required />
      <Field label="Ulangi kata sandi baru" name="confirm" type="password" autoComplete="new-password" required />
      <ErrorText>{state && !state.ok ? state.message : null}</ErrorText>
      <Button type="submit" size="lg" pending={pending}>
        Simpan kata sandi
      </Button>
    </form>
  );
}
