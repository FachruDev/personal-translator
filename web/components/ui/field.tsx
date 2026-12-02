import type { InputHTMLAttributes, ReactNode } from "react";

export function Field({ label, hint, ...props }: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="text-muted">{label}</span>
      <input
        {...props}
        className="rounded-lg border border-border bg-surface-2 px-3 py-2.5 text-base text-foreground outline-none transition focus:border-accent"
      />
      {hint ? <span className="text-xs text-muted">{hint}</span> : null}
    </label>
  );
}

export function Button({
  children,
  pending,
  variant = "primary",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { pending?: boolean; variant?: "primary" | "ghost" | "danger" }) {
  const styles = {
    primary: "bg-accent text-accent-foreground hover:brightness-110",
    ghost: "border border-border text-foreground hover:bg-surface-2",
    danger: "border border-danger/50 text-danger hover:bg-danger/10",
  }[variant];
  return (
    <button
      {...props}
      disabled={pending || props.disabled}
      className={`rounded-lg px-4 py-2.5 text-sm font-semibold transition disabled:opacity-50 ${styles} ${props.className ?? ""}`}
    >
      {pending ? "Memproses…" : children}
    </button>
  );
}

export function ErrorText({ children }: { children?: ReactNode }) {
  if (!children) return null;
  return (
    <p role="alert" className="rounded-lg border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
      {children}
    </p>
  );
}
