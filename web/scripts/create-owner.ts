/**
 * Buat akun PEMILIK pertama (sekali). Jalankan sendiri — kata sandi diketik di terminal, tidak ditampilkan:
 *   npm run create-owner            (lokal, .env.local / branch dev)
 *   npm run create-owner -- --env .env.production.local   (produksi; isi env produksi dulu)
 */
import { createInterface } from "node:readline";

const envArg = process.argv.indexOf("--env");
process.loadEnvFile(envArg > -1 ? process.argv[envArg + 1] : ".env.local");
// alamat web tidak dipakai untuk membuat akun; di produksi nilainya diambil otomatis oleh Vercel
process.env.BETTER_AUTH_URL ??= "http://localhost:3000";

function ask(q: string, hidden = false): Promise<string> {
  return new Promise((resolve) => {
    const rl = createInterface({ input: process.stdin, output: process.stdout, terminal: true });
    if (hidden) {
      const write = (rl as unknown as { _writeToOutput: (s: string) => void })._writeToOutput;
      (rl as unknown as { _writeToOutput: (s: string) => void })._writeToOutput = (s: string) =>
        write.call(rl, s.startsWith(q) ? s : "*");
    }
    rl.question(q, (a) => {
      rl.close();
      if (hidden) process.stdout.write("\n");
      resolve(a);
    });
  });
}

async function main() {
  const { createAccount, linkOwner } = await import("../lib/accounts");
  const username = (await ask("Username pemilik: ")).trim();
  const name = (await ask("Nama tampilan: ")).trim() || username;
  const password = await ask("Kata sandi (min 8): ", true);
  const again = await ask("Ulangi kata sandi: ", true);
  if (password !== again) throw new Error("Kata sandi tidak sama.");
  const { authUserId } = await createAccount({ username, name, password, role: "owner", mustChangePassword: false });
  await linkOwner(authUserId);
  console.log(`Akun pemilik '${username}' dibuat dan dihubungkan ke library.`);
  process.exit(0);
}

main().catch((e) => {
  console.error("GAGAL:", e instanceof Error ? e.message : e);
  process.exit(1);
});
