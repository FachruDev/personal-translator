import { ImageResponse } from "next/og";

import { LOGO_R_PATH } from "@/components/brand/logo";

/** Ikon layar utama iOS/Android (PNG 180×180) dibuat dari logo SVG yang sama. */
export const size = { width: 180, height: 180 };
export const contentType = "image/png";

export default function AppleIcon() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          background: "linear-gradient(135deg, #ff5a64, #c81d2f)",
        }}
      >
        <svg width="150" height="150" viewBox="0 0 32 32">
          <path d={LOGO_R_PATH} fill="#fff" fillRule="evenodd" />
        </svg>
      </div>
    ),
    size,
  );
}
