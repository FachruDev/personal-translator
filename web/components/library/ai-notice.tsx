import { SparklesIcon } from "@/components/ui/icons";
import { AI_NOTICE } from "@/lib/site";

/** Catatan kecil bahwa terjemahan dibuat dengan bantuan AI (di halaman komik & pembaca). */
export function AiNotice({ className = "", compact = false }: { className?: string; compact?: boolean }) {
  return (
    <p
      className={`flex items-start gap-2.5 rounded-xl border border-border bg-surface/80 text-muted ${
        compact ? "px-3 py-2 text-xs" : "px-3.5 py-3 text-[13px] leading-relaxed"
      } ${className}`}
    >
      <SparklesIcon size={compact ? 14 : 16} className="mt-0.5 shrink-0 text-accent-text" />
      <span>{AI_NOTICE}</span>
    </p>
  );
}
