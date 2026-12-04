import { expect, test } from "@playwright/test";

const SERIES = "/seri/the-secret-of-the-partner-next-to-you";
const CHAPTER = "/baca/the-secret-of-the-partner-next-to-you/16";

test.describe("tamu", () => {
  test("bisa membaca tanpa akun", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Update terbaru" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Daftar" }).first()).toBeVisible();

    await page.goto(SERIES);
    await expect(page.getByRole("heading", { name: /The Secret of the Partner/ })).toBeVisible();
    await expect(page.getByText(/Diterjemahkan dengan bantuan AI/)).toBeVisible();
    // tombol favorit tamu mengarah ke halaman masuk
    await expect(page.locator('main a[href^="/login?next="]', { hasText: "Favorit" })).toBeVisible();

    await page.goto(CHAPTER);
    await expect(page.getByRole("img", { name: "Halaman 1", exact: true })).toBeVisible();
  });

  test("favorit & riwayat meminta masuk, area kelola diarahkan ke login", async ({ page }) => {
    await page.goto("/favorit");
    await expect(page.getByText("Simpan komik favoritmu")).toBeVisible();
    await page.goto("/admin/akun");
    await expect(page).toHaveURL(/\/login\?next=%2Fadmin%2Fakun/);
  });

  test("login salah menampilkan pesan", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Username").fill("tidak_ada");
    await page.getByLabel("Kata sandi").fill("salah-sekali");
    await page.getByRole("button", { name: "Masuk" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
  });

  test("daftar menolak peran & username terlarang", async ({ request }) => {
    const owner = await request.post("/api/auth/sign-up/email", {
      data: { email: "x@users.local", name: "X", username: "uji_jahat", password: "abcdefgh123", role: "owner" },
    });
    expect([400, 429]).toContain(owner.status()); // 429 = batas daftar per IP sudah tercapai (tetap ditolak)
    const reserved = await request.post("/api/auth/sign-up/email", {
      data: { email: "admin@users.local", name: "X", username: "admin", password: "abcdefgh123" },
    });
    expect([400, 429]).toContain(reserved.status());
  });

  test("cron tanpa secret ditolak", async ({ request }) => {
    const res = await request.get("/api/cron/bersihkan-akun");
    expect(res.status()).toBe(401);
  });

  test("SEO: robots & sitemap", async ({ request }) => {
    const robots = await (await request.get("/robots.txt")).text();
    expect(robots).toContain("Disallow: /admin");
    const sitemap = await (await request.get("/sitemap.xml")).text();
    expect(sitemap).toContain("/seri/the-secret-of-the-partner-next-to-you");
    const admin = await request.get("/admin", { maxRedirects: 0 });
    expect(admin.headers()["x-robots-tag"]).toContain("noindex");
  });
});

test.describe("pembaca", () => {
  test.use({ storageState: "tests/e2e/.auth/reader.json" });

  test("beranda, pustaka, seri, reader EN/ID", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Update terbaru" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Panel kelola" })).toHaveCount(0);

    await page.goto("/pustaka?q=secret");
    await page.getByRole("link", { name: /The Secret of the Partner/ }).first().click();
    await expect(page.getByRole("heading", { name: /The Secret of the Partner/ })).toBeVisible();

    await page.goto(CHAPTER);
    const first = page.getByRole("img", { name: "Halaman 1", exact: true });
    await expect(first).toBeVisible();
    const idSrc = await first.getAttribute("src");
    expect(idSrc).toContain("/out/001.webp");
    expect(idSrc).toContain("X-Amz-Expires=5400"); // presigned, berumur pendek
    // posisi baca terakhir dipulihkan -> bilah atas tersembunyi; kembali ke atas agar bilah muncul
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.getByRole("button", { name: "Gambar asli (Inggris)" }).click();
    await expect(first).toHaveAttribute("src", /\/raw\/001\.webp/);
    await page.getByRole("button", { name: "Gambar bahasa Indonesia" }).click();
  });

  test("tidak bisa membuka area pengelola", async ({ page }) => {
    for (const path of ["/admin", "/admin/akun", "/admin/tambah", "/admin/biaya"]) {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: "Halaman tidak ditemukan" })).toBeVisible();
      await expect(page.getByText("Worker di PC")).toHaveCount(0);
    }
  });

  test("chapter yang tidak ada menampilkan halaman 404", async ({ page }) => {
    // dengan streaming (PPR) status HTTP sudah 200 sebelum notFound(); yang diperiksa isinya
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
