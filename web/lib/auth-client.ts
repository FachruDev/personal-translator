import { adminClient, usernameClient } from "better-auth/client/plugins";
import { createAuthClient } from "better-auth/react";

/** Klien auth untuk komponen "use client" (login, ganti sandi). Tidak memuat secret apa pun. */
export const authClient = createAuthClient({
  plugins: [usernameClient(), adminClient()],
});
