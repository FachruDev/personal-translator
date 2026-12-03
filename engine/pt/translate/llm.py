"""Panggilan model (GLM) lewat API OpenAI-compatible: baca+golongkan+terjemah, dan koreksi chapter.

Isi permintaan identik dengan collector/glm_stage.py (D6). Perbedaan yang disengaja:
- pemakaian token dicatat di objek `Usage` yang dioper, bukan variabel global;
- `polish` mengembalikan juga ID yang gagal dikoreksi, supaya tidak ditandai `polished` (lihat glm.py).
Kunci API dibaca dari .env dan tidak pernah dicetak.
"""

from __future__ import annotations

import base64
import io
import json
import re
import threading
import time
from dataclasses import dataclass, field

from .. import config
from .prompts import POLISH_SYSTEM, SYSTEM, style_text

PROVIDERS = {
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", ("OPENROUTER_API_KEY", "OPENROUTER_API")),
    "zai": ("https://api.z.ai/api/paas/v4/chat/completions", ("ZAI_API_KEY", "ZAI_API")),
    # Neon AI Gateway: URL dari NEON_AI_GATEWAY_BASE_URL (per branch) + /v1/chat/completions
    "neon": ("{NEON_AI_GATEWAY_BASE_URL}/v1/chat/completions", ("NEON_AI_GATEWAY_TOKEN",)),
}
# harga per 1 juta token (input, output) untuk perkiraan biaya; None = tidak diketahui
PRICES = {"glm-5-3-flash": (0.15, 0.50), "z-ai/glm-5.3-flash": (0.0525, 0.42), "glm-4.6v-flash": (0.0, 0.0)}


# Beberapa chapter diterjemahkan bersamaan (satu thread per chapter). Jarak minimum antar-permintaan GLM berlaku
# untuk SEMUA thread sekaligus agar total tetap di bawah batas ±20 permintaan/menit penyedia.
MIN_REQUEST_INTERVAL = 3.0
_pace_lock = threading.Lock()
_last_request = 0.0


def pace(sleep=time.sleep) -> None:
    global _last_request
    with _pace_lock:
        wait = _last_request + MIN_REQUEST_INTERVAL - time.monotonic()
        if wait > 0:
            sleep(wait)
        _last_request = time.monotonic()


class QuotaExhausted(RuntimeError):
    """Kuota harian penyedia habis -> job dijeda sampai pergantian hari UTC."""


class Blocked(RuntimeError):
    """Error konfigurasi/akun (key salah, model tidak ada, saldo) -> jangan diulang otomatis."""


def settings() -> dict:
    """Pengaturan model, mis. {"provider": "neon", "glm_model": "glm-5-3-flash"}."""
    cfg = {"provider": "openrouter", "glm_model": "z-ai/glm-5.3-flash"}
    cfg.update(config.engine_options())
    if config.env("PT_GLM_MODEL"):
        cfg["glm_model"] = config.env("PT_GLM_MODEL")
    return cfg


def endpoint(provider: str) -> str:
    url = PROVIDERS[provider][0]
    if "{NEON_AI_GATEWAY_BASE_URL}" in url:
        base = (config.env("NEON_AI_GATEWAY_BASE_URL") or "").rstrip("/")
        if not base:
            raise Blocked("NEON_AI_GATEWAY_BASE_URL tidak ada di .env.")
        url = url.replace("{NEON_AI_GATEWAY_BASE_URL}", base)
    return url


def api_key(provider: str) -> str:
    names = PROVIDERS[provider][1]
    key = next((config.env(n) for n in names if config.env(n)), "")
    if not key:
        raise Blocked(f"API key {provider} tidak ditemukan di .env ({' atau '.join(names)}).")
    return key


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    requests: int = 0
    reasoning_tokens: int = 0  # bagian dari completion_tokens (ditagih sebagai output)
    calls: list[dict] = field(default_factory=list)  # per permintaan: kind, token (untuk tabel usage)

    def add(self, data: dict, kind: str) -> None:
        u = data.get("usage") or {}
        p, c = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
        r = int(u.get("reasoning_tokens") or (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
        self.prompt_tokens += p
        self.completion_tokens += c
        self.reasoning_tokens += r
        self.requests += 1
        self.calls.append({"kind": kind, "prompt_tokens": p, "completion_tokens": c, "reasoning_tokens": r})

    def cost_usd(self, model: str) -> float | None:
        price = PRICES.get(model)
        if not price or not self.prompt_tokens:
            return None
        return round(self.prompt_tokens / 1e6 * price[0] + self.completion_tokens / 1e6 * price[1], 5)

    def as_dict(self, model: str | None = None) -> dict:
        d = {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens,
             "reasoning_tokens": self.reasoning_tokens, "requests": self.requests}
        cost = self.cost_usd(model) if model else None
        if cost is not None:
            d["cost_usd"] = cost
        return d


def crop_b64(img, box, pad: int = 10, max_side: int = 768) -> str:
    x0, y0, x1, y1 = box
    c = img.crop((max(0, x0 - pad), max(0, y0 - pad), min(img.width, x1 + pad), min(img.height, y1 + pad)))
    s = max(c.size)
    if s > max_side:
        c = c.resize((int(c.width * max_side / s), int(c.height * max_side / s)))
    buf = io.BytesIO()
    c.convert("RGB").save(buf, "JPEG", quality=88)
    return base64.b64encode(buf.getvalue()).decode()


def _content_text(data: dict) -> str:
    content = data["choices"][0]["message"].get("content") or ""
    if isinstance(content, list):  # beberapa model mengembalikan array bagian teks
        content = "".join(c.get("text", "") for c in content if isinstance(c, dict))
    return content


MAX_TOKENS_CAP = 64_000


# Batas awal max_tokens. Lewat Neon, GLM 5.3 Flash berpikir dulu dan token berpikir ikut memakai jatah ini.
# Data 3 Des 2026: dengan batas lama (2000+250/area; koreksi 6000+60/balon) 9% permintaan terjemah dan 45% koreksi
# terpotong lalu diulang; sebagian besar cukup dengan batas 2x. Yang ditagih hanya token yang terpakai, sedangkan
# percobaan yang terpotong tetap ditagih penuh tanpa hasil -> batas awal 2x lebih hemat waktu dan biaya.
# Batas tetap digandakan bila masih terpotong (_grow_if_truncated), maksimal MAX_TOKENS_CAP.
def translate_max_tokens(n_regions: int) -> int:
    return min(MAX_TOKENS_CAP, 4000 + 500 * n_regions)


def polish_max_tokens(n_items: int) -> int:
    return min(MAX_TOKENS_CAP, 12000 + 120 * n_items)


def _grow_if_truncated(data: dict, body: dict, log, what: str) -> bool:
    """Lewat Neon, GLM 5.3 Flash berpikir (reasoning) secara default dan token berpikir ikut memakai max_tokens.
    Bila jawaban terpotong (finish_reason=length) tanpa isi, gandakan batasnya untuk percobaan berikutnya.
    Isi prompt TIDAK berubah (D6); hanya batas atas token."""
    finish = (data.get("choices") or [{}])[0].get("finish_reason")
    if finish != "length" or body["max_tokens"] >= MAX_TOKENS_CAP:
        return False
    body["max_tokens"] = min(MAX_TOKENS_CAP, body["max_tokens"] * 2)
    log(f"    {what}: jawaban terpotong (reasoning), max_tokens -> {body['max_tokens']}")
    return True


def _json_array(text: str):
    m = re.search(r"\[.*\]", text, re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        return None


def body_extra(reasoning: str | None) -> dict:
    """Parameter tambahan untuk mode berpikir. None/"default" = tidak ada (perilaku 9/10 saat ini).
    Neon Gateway hanya menghormati `reasoning_effort` (dicek 2 Des 2026): "low" ±0 token berpikir;
    `thinking`/`reasoning`/`enable_thinking` diabaikan."""
    if not reasoning or reasoning == "default":
        return {}
    if reasoning not in ("low", "medium", "high"):
        raise ValueError(f"reasoning tidak dikenal: {reasoning}")
    return {"reasoning_effort": reasoning}


def _noop(_reason: str) -> None:
    pass


def call_glm(regions: list[dict], images: dict, glossary: dict, context: list[str], usage: Usage, log=print,
             provider: str | None = None, model: str | None = None, sleep=time.sleep,
             reasoning: str | None = None, on_retry=_noop) -> list[dict]:
    """on_retry(alasan) dipanggil setiap kali permintaan diulang (untuk progres di halaman Status)."""
    import requests

    content = []
    for r in regions:
        content.append({"type": "text", "text": f"ID {r['id']}:"})
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + crop_b64(images[r["page"]], r["box"])}})
    tail = style_text(glossary)
    if context:
        tail += "\nKonteks terjemahan sebelumnya (jangan diterjemahkan ulang): " + json.dumps(context[-10:], ensure_ascii=False)
    tail += f"\nBalas JSON array untuk {len(regions)} potongan di atas (ID: {regions[0]['id']} s.d. {regions[-1]['id']})."
    content.append({"type": "text", "text": tail})
    cfg = settings()
    provider = provider or cfg["provider"]
    body = {
        "model": model or cfg["glm_model"],
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}],
        "temperature": 0.2,
        "max_tokens": translate_max_tokens(len(regions)),  # model "reasoning" ikut memakai jatah token
    }
    if provider == "openrouter":
        body["reasoning"] = {"exclude": True}
    elif provider == "zai":
        body["thinking"] = {"type": "disabled"}
    body.update(body_extra(reasoning))
    headers = {"Authorization": f"Bearer {api_key(provider)}", "Content-Type": "application/json",
               "X-Title": "personal-translator"}
    last = ""
    for attempt in range(5):
        pace(sleep)
        resp = requests.post(endpoint(provider), headers=headers, json=body, timeout=300)
        if resp.status_code == 429:
            msg = resp.text[:300]
            if "per day" in msg.lower() or "free-models-per-day" in msg.lower():
                raise QuotaExhausted(f"Kuota harian {provider} habis. Lanjut setelah pergantian hari (UTC).")
            wait = 20 * (attempt + 1)
            log(f"    batas per menit, tunggu {wait} dtk")
            on_retry(f"batas per menit penyedia, tunggu {wait} dtk")
            sleep(wait)
            continue
        if resp.status_code >= 400:
            last = config.redact(f"HTTP {resp.status_code}: {resp.text[:300]}")
            if resp.status_code in (400, 401, 402, 403, 404):
                raise Blocked(last)
            on_retry(f"server GLM error HTTP {resp.status_code}")
            sleep(5 * (attempt + 1))
            continue
        data = resp.json()
        if data.get("error"):
            last = config.redact(str(data["error"])[:300])
            on_retry("server GLM mengembalikan error")
            sleep(5 * (attempt + 1))
            continue
        usage.add(data, "translate")
        text = _content_text(data).strip()
        arr = _json_array(text)
        if isinstance(arr, list):
            got = {str(o.get("id")): o for o in arr if isinstance(o, dict)}
            missing = [r["id"] for r in regions if r["id"] not in got]
            if len(missing) <= max(0, len(regions) // 10):
                return [got.get(r["id"], {"id": r["id"], "cat": "other", "en": "", "tr": ""}) for r in regions]
            last = f"jawaban kurang {len(missing)} ID: {missing[:5]}"
        else:
            last = f"bukan JSON: {text[:200]}"
        if _grow_if_truncated(data, body, log, "terjemah"):
            on_retry(f"jawaban terpotong (reasoning terlalu panjang), batas token -> {body['max_tokens']}")
        else:
            on_retry("jawaban tidak lengkap" if isinstance(arr, list) else "jawaban bukan JSON")
        log(f"    ulang ({last[:120]})")
        sleep(3)
    raise RuntimeError(f"GLM gagal: {last}")


def polish(items: list[dict], glossary: dict, usage: Usage, log=print, provider=None, model=None,
           sleep=time.sleep, reasoning: str | None = None, on_retry=_noop) -> tuple[dict, set[str]]:
    """Koreksi akhir satu chapter (teks saja). items: [{id, cat, en, tr}].
    Hasil: ({id: {tr, cat}} yang berubah, {id yang chunk-nya gagal dikoreksi})."""
    import requests

    cfg = settings()
    provider = provider or cfg["provider"]
    changes: dict = {}
    failed: set[str] = set()
    for start in range(0, len(items), 120):
        chunk = items[start:start + 120]
        user = (style_text(glossary) + "\nBalon:\n" + json.dumps(chunk, ensure_ascii=False))
        body = {"model": model or cfg["glm_model"], "temperature": 0.1, "max_tokens": polish_max_tokens(len(chunk)),
                "messages": [{"role": "system", "content": POLISH_SYSTEM}, {"role": "user", "content": user}]}
        if provider == "openrouter":
            body["reasoning"] = {"exclude": True}
        body.update(body_extra(reasoning))
        headers = {"Authorization": f"Bearer {api_key(provider)}", "Content-Type": "application/json"}
        ok = False
        for attempt in range(3):
            pace(sleep)
            resp = requests.post(endpoint(provider), headers=headers, json=body, timeout=300)
            if resp.status_code >= 400:
                log(config.redact(f"    koreksi: HTTP {resp.status_code} {resp.text[:150]}"))
                on_retry(f"koreksi: server GLM error HTTP {resp.status_code}")
                sleep(5 * (attempt + 1))
                continue
            data = resp.json()
            usage.add(data, "polish")
            text = _content_text(data)
            arr = _json_array(text)
            if isinstance(arr, list):
                ids = {it["id"] for it in chunk}
                for o in arr:
                    if isinstance(o, dict) and o.get("id") in ids and (o.get("tr") or o.get("cat")):
                        changes[o["id"]] = {k: str(o[k]) for k in ("tr", "cat") if o.get(k)}
                ok = True
                break
            if _grow_if_truncated(data, body, log, "koreksi"):
                on_retry(f"koreksi: jawaban terpotong (reasoning terlalu panjang), batas token -> {body['max_tokens']}")
            else:
                on_retry("koreksi: jawaban tidak terbaca")
            log(f"    koreksi: jawaban tidak terbaca, ulang ({text[:80]})")
            sleep(3)
        if not ok:
            failed |= {it["id"] for it in chunk}
    return changes, failed
