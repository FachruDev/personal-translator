import { expect, test } from "@playwright/test";

test.describe("tamu", () => {
  test("halaman konten mengarah ke login", async ({ page }) => {
    await page.goto("/pustaka");
    await expect(page).toHaveURL(/\/login\?next=%2Fpustaka/);
  });

  test("login salah menampilkan pesan", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Username").fill("tidak_ada");
    await page.getByLabel("Kata sandi").fill("salah-sekali");
    await page.getByRole("button", { name: "Masuk" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
  });

  test("API gambar/aksi tanpa sesi tidak membocorkan konten", async ({ request }) => {
    const res = await request.get("/baca/the-secret-of-the-partner-next-to-you/16", { maxRedirects: 0 });
    expect([302, 307, 308]).toContain(res.status());
  });
});

test.describe("pembaca", () => {
  test.use({ storageState: "tests/e2e/.auth/reader.json" });

  test("beranda, pustaka, seri, reader EN/ID", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Update terbaru" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Kelola" })).toHaveCount(0);

    await page.goto("/pustaka?q=secret");
    await page.getByRole("link", { name: /The Secret of the Partner/ }).first().click();
    await expect(page.getByRole("heading", { name: /The Secret of the Partner/ })).toBeVisible();

    await page.goto("/baca/the-secret-of-the-partner-next-to-you/16");
    const first = page.getByRole("img", { name: "Halaman 1", exact: true });
    await expect(first).toBeVisible();
    const idSrc = await first.getAttribute("src");
    expect(idSrc).toContain("/out/001.webp");
    expect(idSrc).toContain("X-Amz-Expires=3600"); // presigned, berumur pendek
    await page.getByRole("button", { name: "Ganti bahasa gambar" }).click();
    await expect(first).toHaveAttribute("src", /\/raw\/001\.webp/);
    await page.getByRole("button", { name: "Ganti bahasa gambar" }).click();
  });

  test("tidak bisa membuka area pengelola", async ({ page }) => {
    for (const path of ["/admin", "/admin/akun", "/admin/tambah", "/admin/biaya"]) {
      await page.goto(path);
      await expect(page).toHaveURL("http://localhost:3000/");
    }
  });

  test("chapter yang tidak ada menampilkan halaman 404", async ({ page }) => {
    // dengan streaming (PPR) status HTTP sudah 200 sebelum notFound(); yang diperiksa isinya + noindex
    await page.goto("/baca/the-secret-of-the-partner-next-to-you/9999");
    await expect(page.getByRole("heading", { name: "Halaman tidak ditemukan" })).toBeVisible();
  });
});

test.describe("pemilik", () => {
  test.use({ storageState: "tests/e2e/.auth/owner.json" });

  test("status, validasi tambah link, akun, biaya", async ({ page }) => {
    await page.goto("/admin");
    await expect(page.getByText("Worker di PC")).toBeVisible();

    await page.goto("/admin/tambah");
    await page.getByLabel(/Link chapter/).fill("bukan-link ftp://x");
    await page.getByRole("button", { name: "Proses link" }).click();
    await expect(page.getByText(/Isi 1–50 link http\/https/)).toBeVisible();

    await page.goto("/admin/akun");
    await expect(page.getByRole("heading", { name: "Buat akun teman" })).toBeVisible();
    await page.goto("/admin/biaya");
    await expect(page.getByRole("heading", { name: "Per bulan" })).toBeVisible();
  });
});
