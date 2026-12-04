import { describe, expect, it } from "vitest";

import { decodeSlug } from "../../lib/slug";

describe("decodeSlug", () => {
  it.each([
    ["the-secret-of-the-partner-next-to-you", "the-secret-of-the-partner-next-to-you"],
    ["e2e-uji", "e2e-uji"],
    ["judul%20baru", "judul baru"],
  ])("menerima %s", (input, out) => expect(decodeSlug(input)).toBe(out));

  it.each(["", "%E0%A4%A", "a%2Fb", "a%5Cb", "a%00b", "x".repeat(201)])("menolak %j", (input) =>
    expect(decodeSlug(input)).toBeNull(),
  );
});
