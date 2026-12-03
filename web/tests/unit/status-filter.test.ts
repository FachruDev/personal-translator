import { describe, expect, it } from "vitest";

import { countByFilter, FILTERS, parseFilter } from "../../lib/status-filter";

describe("filter status chapter", () => {
  it("nilai URL tak dikenal kembali ke bawaan 'aktif'", () => {
    expect(parseFilter(undefined).key).toBe("aktif");
    expect(parseFilter("x'; drop table").key).toBe("aktif");
    expect(parseFilter(["terbit", "gpu"]).key).toBe("terbit");
    expect(parseFilter("terjemah").statuses).toEqual(["detected", "translating", "translated"]);
  });

  it("menghitung jumlah per kelompok", () => {
    const counts = countByFilter({ published: 12, translating: 3, detected: 1, collected: 2, needs_review: 1, failed: 1 });
    expect(counts).toMatchObject({ aktif: null, semua: 20, terbit: 12, terjemah: 4, gpu: 2, perlu: 2, ambil: 0, render: 0 });
  });

  it("setiap status chapter yang dikenal masuk tepat satu kelompok", () => {
    const known = [
      "queued", "collecting", "collected", "needs_review", "detecting", "detected", "translating", "translated",
      "publishing", "published", "failed", "paused", "blocked", "needs_verification",
    ];
    for (const s of known) {
      const groups = FILTERS.filter((f) => (f.statuses as readonly string[] | null)?.includes(s));
      expect(groups.map((g) => g.key), s).toHaveLength(1);
    }
  });
});
