/**
 * HANYA untuk branch `dev`: buat akun uji (owner + reader) dengan kata sandi acak, simpan ke .env.test.local
 * (diabaikan git) untuk tes e2e. Menolak berjalan bila DATABASE_URL bukan endpoint dev.
 *   npm run test-accounts
 */
import { randomBytes } from "node:crypto";
import { writeFileSync } from "node:fs";

process.loadEnvFile(".env.local");
const DEV_ENDPOINT = "ep-solitary-credit-bi543291";

async function main() {
  if (!process.env.DATABASE_URL?.includes(DEV_ENDPOINT)) throw new Error("Bukan database dev — dibatalkan.");
  const { createAccount, linkOwner } = await import("../lib/accounts");
  const pw = () => randomBytes(18).toString("base64url");
  const owner = { username: "uji_owner", password: pw() };
  const reader = { username: "uji_reader", password: pw() };
  const o = await createAccount({ ...owner, name: "Uji Owner", role: "owner", mustChangePassword: false });
  await linkOwner(o.authUserId);
  await createAccount({ ...reader, name: "Uji Reader", role: "reader", mustChangePassword: false });
  writeFileSync(
    ".env.test.local",
    [
      "# Akun uji branch dev (dibuat scripts/create-test-accounts.ts). Jangan di-commit.",
      `TEST_OWNER_USERNAME=${owner.username}`,
      `TEST_OWNER_PASSWORD=${owner.password}`,
      `TEST_READER_USERNAME=${reader.username}`,
      `TEST_READER_PASSWORD=${reader.password}`,
      "",
    ].join("\n"),
  );
  console.log("Akun uji dibuat; kredensial di web/.env.test.local");
  process.exit(0);
}

main().catch((e) => {
  console.error("GAGAL:", e instanceof Error ? e.message : e);
  process.exit(1);
});
