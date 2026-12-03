import { describe, expect, it } from "vitest";

import { progressDetails, progressLabel, progressPercent, type RunningJob } from "../../lib/progress";

const now = new Date("2026-12-03T04:10:00Z");
const job: RunningJob = {
  kind: "translate",
  attempts: 2,
  max: 5,
  started: "2026-12-03T04:03:00+00:00",
  last_error: "ConnectionError: aborted",
  progress: {
    label: "Menerjemahkan (GLM)",
    done: 132,
    total: 187,
    unit: "area teks",
    step: "permintaan 8/11",
    retries: 2,
    last_retry: "jawaban terpotong",
  },
};

describe("progres job", () => {
  it("sama dengan format engine (pt/progress.py describe)", () => {
    expect(progressLabel(job)).toBe("Menerjemahkan (GLM)");
    expect(progressDetails(job, now).join(" · ")).toBe(
      "132/187 area teks (71%) · permintaan 8/11 · diulang 2× (terakhir: jawaban terpotong) · " +
        "percobaan 2/5 — sebelumnya: ConnectionError: aborted · 7 mnt berjalan",
    );
  });

  it("tanpa hitungan: persen null, bilah tak tentu", () => {
    expect(progressPercent({ label: "Koreksi akhir" })).toBeNull();
    expect(progressPercent({ done: 5, total: 0 })).toBeNull();
    expect(progressPercent({ done: 84, total: 84 })).toBe(100);
  });

  it("job tanpa progres tetap punya label", () => {
    const bare: RunningJob = { kind: "publish", attempts: 1, max: 5, started: null, progress: null, last_error: null };
    expect(progressLabel(bare)).toBe("publish berjalan");
    expect(progressDetails(bare, now)).toEqual([]);
  });
});
