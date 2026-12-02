import { expect, test as setup } from "@playwright/test";

const ROLES = [
  { file: "tests/e2e/.auth/owner.json", user: "TEST_OWNER_USERNAME", pass: "TEST_OWNER_PASSWORD" },
  { file: "tests/e2e/.auth/reader.json", user: "TEST_READER_USERNAME", pass: "TEST_READER_PASSWORD" },
];

for (const r of ROLES) {
  setup(`login ${r.user}`, async ({ page }) => {
    const username = process.env[r.user];
    const password = process.env[r.pass];
    expect(username && password, "jalankan `npm run test-accounts` dulu").toBeTruthy();
    await page.goto("/login");
    await page.getByLabel("Username").fill(username!);
    await page.getByLabel("Kata sandi").fill(password!);
    await page.getByRole("button", { name: "Masuk" }).click();
    await expect(page.getByRole("heading", { name: "Update terbaru" })).toBeVisible({ timeout: 30_000 });
    await page.context().storageState({ path: r.file });
  });
}
