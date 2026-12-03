import { describe, expect, it } from "vitest";

import { formatClock, formatDate } from "../../lib/time";
import { CHAPTER_RE, guessChapter } from "../../lib/zip-names";

describe("guessChapter", () => {
  it.each([
    ["ch-016.zip", "16"],
    ["Chapter 15.5.zip", "15.5"],
    ["the-secret-of-the-partner_ch17.ZIP", "17"],
    ["seri 2 - episode 9.zip", "9"],
    ["018.zip", "18"],
    ["season2_20.zip", "20"],
    ["sampul.zip", ""],
  ])("%s -> %s", (name, expected) => {
    expect(guessChapter(name)).toBe(expected);
  });

  it("hasil tebakan lolos validasi server", () => {
    expect(CHAPTER_RE.test(guessChapter("ch-016.zip"))).toBe(true);
    expect(CHAPTER_RE.test("16a")).toBe(false);
  });
});

describe("waktu WIB", () => {
  it("memformat dalam Asia/Jakarta, bukan zona server", () => {
    const d = new Date("2026-12-03T01:48:00Z");
    expect(formatClock(d)).toBe("08.48");
    expect(formatDate(new Date("2026-12-03T18:00:00Z"))).toContain("4 Des");
  });
});
