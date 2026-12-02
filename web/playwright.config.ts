import { defineConfig, devices } from "@playwright/test";

/**
 * E2E web app terhadap server lokal (branch Neon `dev`). Akun uji: `npm run test-accounts` -> .env.test.local.
 * Login dilakukan sekali per peran (proyek "setup") karena batas percobaan login 5/menit.
 */
try {
  process.loadEnvFile(".env.test.local");
} catch {
  // tes yang butuh akun akan gagal dengan pesan jelas
}

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 60_000,
  fullyParallel: false,
  retries: 0,
  use: { baseURL: "http://localhost:3000", trace: "retain-on-failure" },
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    {
      name: "mobile",
      use: { ...devices["Pixel 7"] },
      dependencies: ["setup"],
      testIgnore: /auth\.setup\.ts/,
    },
  ],
  webServer: {
    command: "npm run dev",
    url: "http://localhost:3000/login",
    reuseExistingServer: true,
    timeout: 120_000,
  },
});
