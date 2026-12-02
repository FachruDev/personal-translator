"""Tes collector tanpa Claude.

Contoh:
  python collector/cli.py "https://comix.to/title/5zy1m-the-secret-of-the-partner-next-to-you/5624910-chapter-15"
  python collector/cli.py URL --show        (tampilkan browser, untuk verifikasi Cloudflare)
  python collector/cli.py URL --overwrite
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--series")
    ap.add_argument("--chapter")
    ap.add_argument("--show", action="store_true", help="tampilkan jendela browser")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args()
    m = asyncio.run(core.collect_chapter(a.url, a.series, a.chapter, a.show, a.overwrite))
    print(json.dumps({k: v for k, v in m.items() if k != "pages"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
