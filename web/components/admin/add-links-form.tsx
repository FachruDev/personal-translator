"use client";

import { useActionState } from "react";

import { Button } from "@/components/ui/field";
import { addLinks } from "@/lib/actions/admin-requests";

export function ReasoningSelect({ name = "reasoning" }: { name?: string }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="text-muted">Mode berpikir GLM</span>
      <select name={name} defaultValue="default" className="rounded-lg border border-border bg-surface-2 px-3 py-2.5">
        <option value="default">Default (kualitas 9/10)</option>
        <option value="medium">Medium</option>
        <option value="low">Low (±3× lebih cepat, ⅓ biaya)</option>
      </select>
    </label>
  );
}

export function AddLinksForm() {
  const [state, action, pending] = useActionState(addLinks, null);
  return (
    <form action={action} className="space-y-3">
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="text-muted">Link chapter (satu per baris, boleh beda situs, maks 50)</span>
        <textarea
          name="urls"
          rows={6}
          required
          placeholder="https://comix.to/title/.../chapter-19"
          className="rounded-lg border border-border bg-surface-2 px-3 py-2.5 font-mono text-sm outline-none focus:border-accent"
        />
      </label>
      <ReasoningSelect />
      {state ? <p className={`text-sm ${state.ok ? "text-success" : "text-danger"}`}>{state.message}</p> : null}
      <Button type="submit" pending={pending}>
        Proses link
      </Button>
    </form>
  );
}
