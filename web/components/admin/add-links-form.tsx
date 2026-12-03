"use client";

import { useActionState } from "react";

import { Button } from "@/components/ui/field";
import { addLinks } from "@/lib/actions/admin-requests";

import { GpuModeSelect, ReasoningSelect, ReviewCheckbox } from "./request-options";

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
      <div className="grid gap-3 sm:grid-cols-2">
        <ReasoningSelect />
        <GpuModeSelect />
      </div>
      <ReviewCheckbox />
      {state ? <p className={`text-sm ${state.ok ? "text-success" : "text-danger"}`}>{state.message}</p> : null}
      <Button type="submit" pending={pending}>
        Proses link
      </Button>
    </form>
  );
}
