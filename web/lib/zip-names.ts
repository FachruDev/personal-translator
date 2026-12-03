/** Tebak nomor chapter dari nama berkas zip ("ch-016.zip", "Chapter 15.5.zip", "seri_17.zip"). "" bila tidak ada. */
export function guessChapter(fileName: string): string {
  const base = fileName.replace(/\.zip$/i, "");
  const tagged = base.match(/(?:ch(?:apter)?|ep(?:isode)?)[\s._-]*(\d{1,5}(?:\.\d{1,2})?)/i);
  const all = base.match(/\d{1,5}(?:\.\d{1,2})?/g);
  const raw = tagged?.[1] ?? all?.[all.length - 1];
  return raw ? String(Number(raw)) : "";
}

export const CHAPTER_RE = /^\d{1,5}(\.\d{1,2})?$/;
