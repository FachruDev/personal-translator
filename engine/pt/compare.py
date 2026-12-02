"""`pt compare`: terjemahkan satu chapter dengan beberapa varian (mis. mode berpikir default/medium/low) dan
bandingkan waktu, token, biaya, serta hasil render. Tidak menulis ke DB/storage: hasil di folder lokal.

Keluaran: <out>/<varian>/NNN.webp, <out>/<varian>/cache.json, <out>/report.json, <out>/side_NNN.jpg
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import db
from .pipeline import context
from .pipeline.context import local_image, page_name, prefetch
from .pipeline.translate_stage import chapter_regions
from .storage import Storage
from .translate.glm import needs_polish, polish_chapter, translate_chapter
from .translate.llm import Usage, settings
from .translate.regions import DEFAULT_TRANSLATE
from .translate.render import encode_webp, render_page


def run_variant(ctx, st: Storage, det: dict, regions: dict, variant: str, out: Path, log=print) -> dict:
    cfg = settings()
    provider, model = cfg["provider"], cfg["glm_model"]
    reasoning = None if variant == "default" else variant
    by_name = {page_name(p["idx"]): p for p in ctx.pages}
    pages = sorted(det)
    load = lambda p: Image.open(local_image(st, ctx, by_name[p], "raw")).convert("RGB")  # noqa: E731
    cache: dict = {}
    usage = Usage()
    t0 = time.time()
    n_req = translate_chapter(pages, regions, load, ctx.glossary, cache, usage, provider=provider, model=model,
                              reasoning=reasoning, log=lambda m: log(f"  [{variant}] {m}"))
    t1 = time.time()
    tr_usage = usage.as_dict(model)
    touched = []
    if needs_polish(pages, cache):
        touched = polish_chapter(pages, regions, ctx.glossary, cache, usage, provider=provider, model=model,
                                 reasoning=reasoning, log=lambda m: log(f"  [{variant}] {m}"))
    t2 = time.time()
    vdir = out / variant
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "cache.json").write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    cats = set(ctx.glossary.get("translate") or DEFAULT_TRANSLATE)
    for p in ctx.pages:
        name = page_name(p["idx"])
        raw = Image.open(local_image(st, ctx, p, "raw"))
        clean = Image.open(local_image(st, ctx, p, "clean")).convert("RGB")
        (vdir / f"{name}.webp").write_bytes(encode_webp(render_page(raw, clean, regions.get(name, []), cache, cats)))
    total = usage.as_dict(model)
    return {
        "variant": variant, "reasoning_param": reasoning or "(tidak ada)", "regions": sum(map(len, regions.values())),
        "translate_seconds": round(t1 - t0, 1), "polish_seconds": round(t2 - t1, 1),
        "total_seconds": round(t2 - t0, 1), "translate_requests": n_req, "translate_usage": tr_usage,
        "total_usage": total, "polish_changed": sum(1 for i in touched if cache[i].get("tr_before_polish")),
        "polish_failed_or_skipped": sum(1 for v in cache.values() if not v.get("polished")),
    }


def side_by_side(out: Path, variants: list[str], published: dict[str, Path], pages: list[str]) -> list[Path]:
    f = ImageFont.truetype("arialbd.ttf", 22)
    paths = []
    for name in pages:
        cols = [("terbit (9/10)", published.get(name))] + [(v, out / v / f"{name}.webp") for v in variants]
        cols = [(t, p) for t, p in cols if p and p.exists()]
        ims = [Image.open(p).convert("RGB") for _, p in cols]
        s = min(1.0, 1100 / ims[0].height)
        ims = [im.resize((int(im.width * s), int(im.height * s))) for im in ims]
        W = Image.new("RGB", (sum(im.width for im in ims) + 15 * (len(ims) - 1), ims[0].height + 40), "white")
        x = 0
        d = ImageDraw.Draw(W)
        for (title, _), im in zip(cols, ims):
            W.paste(im, (x, 40))
            d.text((x + 8, 8), title, fill="black", font=f)
            x += im.width + 15
        p = out / f"side_{name}.jpg"
        W.save(p, quality=88)
        paths.append(p)
    return paths


def compare(chapter_ref: str, variants: list[str], out: Path, sample_pages: list[str] | None = None,
            log=print) -> dict:
    st = Storage.from_settings()
    conn = db.connect()
    try:
        ctx = context.load(conn, context.find_chapter(conn, chapter_ref))
    finally:
        conn.close()
    det = context.load_det(st, ctx)
    regions = chapter_regions(ctx, det)
    prefetch(st, ctx, kinds=("raw", "clean", "out"))
    out.mkdir(parents=True, exist_ok=True)
    report = {"chapter": ctx.label, "pages": len(ctx.pages), "variants": []}
    for v in variants:
        log(f"varian {v}: mulai")
        r = run_variant(ctx, st, det, regions, v, out, log=log)
        report["variants"].append(r)
        log(f"varian {v}: {r['total_seconds']} dtk, {r['total_usage']}")
        (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    published = {page_name(p["idx"]): local_image(st, ctx, p, "out") for p in ctx.pages if p["out_key"]}
    report["side_by_side"] = [str(p) for p in side_by_side(out, variants, published, sample_pages or [])]
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report
