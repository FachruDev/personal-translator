import { describe, expect, it } from "vitest";

import { safeNext } from "../../lib/safe-redirect";

describe("safeNext", () => {
  it.each([
    ["/pustaka", "/pustaka"],
    ["/seri/abc?x=1#y", "/seri/abc?x=1#y"],
  ])("menerima path internal %s", (input, out) => expect(safeNext(input)).toBe(out));

  it.each([
    null,
    "",
    "https://evil.com",
    "//evil.com",
    "/\\evil.com",
    "/\t/evil.com",
    "/\n/evil.com",
    "/%09/evil.com".replace("%09", "\t"),
    "/login?next=/x",
    "/daftar?next=/x",
    "/api/auth/sign-out",
    "javascript:alert(1)",
  ])("menolak %j", (input) => expect(safeNext(input)).toBe("/"));
});
