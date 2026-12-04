"use client";

import { useRouter } from "next/navigation";

import { ChevronDownIcon } from "@/components/ui/icons";

/** Pemilih chapter ringkas di bilah atas pembaca (select bawaan: aksesibel & nyaman di HP). */
export function ChapterSelect({
  current,
  numbers,
  hrefFor,
}: {
  current: string;
  numbers: string[];
  hrefFor: (n: string) => string;
}) {
  const router = useRouter();
  return (
    <label className="relative inline-flex max-w-full items-center gap-1 text-xs text-muted hover:text-foreground">
      <span className="sr-only">Pilih chapter</span>
      <select
        value={current}
        onChange={(e) => router.push(hrefFor(e.target.value))}
        className="cursor-pointer appearance-none bg-transparent pr-4 outline-none"
      >
        {numbers.map((n) => (
          <option key={n} value={n} className="bg-surface text-foreground">
            Chapter {n}
          </option>
        ))}
      </select>
      <ChevronDownIcon size={14} className="pointer-events-none absolute right-0" />
    </label>
  );
}
