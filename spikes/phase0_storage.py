"""Spike fase 0 (docs/worker-design.md §4.1, §11): apakah Neon Object Storage bisa dipakai
sebagai jalur pertukaran data PC <-> Kaggle lewat URL presigned?

Pakai interpreter venv collector:
  collector\\.venv\\Scripts\\python.exe spikes\\phase0_storage.py pc
  collector\\.venv\\Scripts\\python.exe spikes\\phase0_storage.py kaggle-push
  collector\\.venv\\Scripts\\python.exe spikes\\phase0_storage.py kaggle-check
  collector\\.venv\\Scripts\\python.exe spikes\\phase0_storage.py cleanup

Semua objek uji ada di bucket storage-private dengan prefix _spike/phase0/. Nilai secret tidak pernah dicetak.
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import boto3
import requests
from botocore.config import Config
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
BUCKET = os.environ.get("PT_BUCKET", "storage-private")
PREFIX = "_spike/phase0/"
SAMPLE_DIR = Path(os.environ.get(
    "PT_SPIKE_SAMPLE",
    r"G:\My Drive\personal-translator\library\the-secret-of-the-partner-next-to-you\ch-016\raw"))
STATE = ROOT / "spikes" / ".phase0-state.json"
KERNEL_SLUG = "personal-translator-spike"
EXPIRES = 3 * 3600


def s3(addressing: str = "path"):
    return boto3.client(
        "s3",
        endpoint_url=os.environ["AWS_ENDPOINT_URL_S3"],
        region_name=os.environ.get("AWS_REGION", "ap-southeast-1"),
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4", s3={"addressing_style": addressing},
                      retries={"max_attempts": 3}, max_pool_connections=16),
    )


def redact(msg: str) -> str:
    for k in ("AWS_SECRET_ACCESS_KEY", "AWS_ACCESS_KEY_ID", "KAGGLE_API", "KAGGLE_API_TOKEN"):
        v = os.environ.get(k)
        if v:
            msg = msg.replace(v, "***")
    return msg


def sample_files() -> list[Path]:
    files = sorted(p for p in SAMPLE_DIR.iterdir() if p.suffix.lower() in (".webp", ".jpg", ".png"))
    if not files:
        raise SystemExit(f"Tidak ada gambar contoh di {SAMPLE_DIR}")
    return files


def mb(n: int) -> float:
    return n / 1e6


# --------------------------------------------------------------------------- PC
def cmd_pc() -> None:
    c = s3()
    out: dict = {}
    files = sample_files()
    total = sum(p.stat().st_size for p in files)
    print(f"Contoh: {len(files)} file, {mb(total):.1f} MB dari {SAMPLE_DIR}")

    # 1. put/get biasa via SDK
    t = time.time()
    c.put_object(Bucket=BUCKET, Key=PREFIX + "hello.txt", Body=b"halo", ContentType="text/plain")
    body = c.get_object(Bucket=BUCKET, Key=PREFIX + "hello.txt")["Body"].read()
    out["sdk_put_get_ok"] = body == b"halo"
    out["sdk_roundtrip_s"] = round(time.time() - t, 2)
    print("1. SDK put/get:", out["sdk_put_get_ok"], f"({out['sdk_roundtrip_s']} dtk)")

    # 2. presigned GET tanpa kredensial
    url = c.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": PREFIX + "hello.txt"},
                                   ExpiresIn=600)
    r = requests.get(url, timeout=30)
    out["presigned_get"] = {"status": r.status_code, "ok": r.content == b"halo"}
    print("2. presigned GET:", out["presigned_get"])

    # 3. presigned PUT tanpa kredensial (kernel Kaggle akan memakai cara ini)
    data = files[0].read_bytes()
    url = c.generate_presigned_url("put_object", Params={"Bucket": BUCKET, "Key": PREFIX + "put-test.webp"},
                                   ExpiresIn=600)
    r = requests.put(url, data=data, headers={"Content-Type": "image/webp"}, timeout=60)
    head = c.head_object(Bucket=BUCKET, Key=PREFIX + "put-test.webp") if r.ok else {}
    out["presigned_put"] = {"status": r.status_code, "size_match": head.get("ContentLength") == len(data),
                            "content_type": head.get("ContentType"), "error": None if r.ok else r.text[:300]}
    print("3. presigned PUT:", out["presigned_put"])

    # 4. URL kedaluwarsa harus ditolak (beri jeda > selisih jam PC vs server, ±5 dtk saat diuji)
    url = c.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": PREFIX + "hello.txt"},
                                   ExpiresIn=5)
    time.sleep(20)
    out["expired_get_status"] = requests.get(url, timeout=30).status_code
    print("4. URL kedaluwarsa ->", out["expired_get_status"], "(harus 403)")

    # 5. unggah satu chapter (paralel 8) via SDK
    def up(p: Path):
        c.put_object(Bucket=BUCKET, Key=f"{PREFIX}raw/{p.name}", Body=p.read_bytes(), ContentType="image/webp")
    for workers in (1, 8):
        if workers == 1:
            subset = files[:10]
            t = time.time()
            for p in subset:
                up(p)
            dt = time.time() - t
            sz = sum(p.stat().st_size for p in subset)
            out["upload_seq_10"] = {"seconds": round(dt, 1), "MBps": round(mb(sz) / dt, 2)}
            print(f"5a. unggah berurutan 10 file: {dt:.1f} dtk, {mb(sz) / dt:.2f} MB/dtk")
        else:
            t = time.time()
            with ThreadPoolExecutor(workers) as ex:
                list(ex.map(up, files))
            dt = time.time() - t
            out["upload_par8_all"] = {"files": len(files), "MB": round(mb(total), 1), "seconds": round(dt, 1),
                                      "MBps": round(mb(total) / dt, 2)}
            print(f"5b. unggah paralel 8, {len(files)} file: {dt:.1f} dtk, {mb(total) / dt:.2f} MB/dtk")

    # 6. unduh lewat presigned GET (paralel 8)
    urls = [c.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": f"{PREFIX}raw/{p.name}"},
                                     ExpiresIn=600) for p in files]
    t = time.time()
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda u: requests.get(u, timeout=60).content, urls))
    dt = time.time() - t
    ok = all(g == p.read_bytes() for g, p in zip(got, files))
    out["download_presigned_par8"] = {"seconds": round(dt, 1), "MBps": round(mb(total) / dt, 2), "bytes_match": ok}
    print(f"6. unduh presigned paralel 8: {dt:.1f} dtk, {mb(total) / dt:.2f} MB/dtk, isi sama: {ok}")

    STATE.write_text(json.dumps({"pc": out}, indent=1), encoding="utf-8")
    print("\nHasil disimpan di", STATE)


# --------------------------------------------------------------------------- Kaggle
KERNEL_CODE = r'''# Spike fase 0 personal-translator: uji unduh/unggah Neon Object Storage via URL presigned.
import json, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
MANIFEST_URL = %(manifest_url)r
def get(u):
    with urllib.request.urlopen(u, timeout=120) as r:
        return r.read()
def put(u, data, ctype):
    req = urllib.request.Request(u, data=data, method="PUT", headers={"Content-Type": ctype})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.status
res = {"started": time.time()}
try:
    t = time.time(); m = json.loads(get(MANIFEST_URL)); res["manifest_s"] = round(time.time() - t, 2)
    t = time.time()
    with ThreadPoolExecutor(8) as ex:
        blobs = list(ex.map(get, [g["url"] for g in m["get"]]))
    dt = time.time() - t; total = sum(len(b) for b in blobs)
    res["download"] = {"files": len(blobs), "MB": round(total / 1e6, 1), "seconds": round(dt, 1),
                       "MBps": round(total / 1e6 / dt, 2)}
    print("download", res["download"], flush=True)
    t = time.time()
    with ThreadPoolExecutor(8) as ex:
        st = list(ex.map(lambda a: put(a[0]["url"], a[1], "image/webp"), zip(m["put"], blobs)))
    dt = time.time() - t
    res["upload"] = {"files": len(st), "seconds": round(dt, 1), "MBps": round(total / 1e6 / dt, 2),
                     "statuses": sorted(set(st))}
    print("upload", res["upload"], flush=True)
    res["ok"] = True
except Exception as e:
    import traceback; traceback.print_exc(); res["ok"] = False; res["error"] = repr(e)[:500]
try:
    put(m["result_put"], json.dumps(res).encode(), "application/json")
except Exception as e:
    print("gagal menulis result.json:", repr(e)[:300], flush=True)
print(json.dumps(res), flush=True)
'''


def _kaggle_api():
    sys.path.insert(0, str(ROOT / "collector"))
    import kaggle_job  # noqa: E402  (memakai login dari .env, sama seperti collector)
    return kaggle_job._api()


def cmd_kaggle_push() -> None:
    import tempfile

    c = s3()
    files = sample_files()
    keys = [f"{PREFIX}raw/{p.name}" for p in files]
    missing = [k for k in keys[:3] if not _exists(c, k)]
    if missing:
        raise SystemExit("Jalankan perintah 'pc' dulu (raw contoh belum ada di storage).")
    pg = lambda k: c.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": k}, ExpiresIn=EXPIRES)
    pp = lambda k: c.generate_presigned_url("put_object", Params={"Bucket": BUCKET, "Key": k}, ExpiresIn=EXPIRES)
    manifest = {"get": [{"name": p.name, "url": pg(k)} for p, k in zip(files, keys)],
                "put": [{"name": p.name, "url": pp(f"{PREFIX}kaggle-copy/{p.name}")} for p in files],
                "result_put": pp(PREFIX + "kaggle-result.json")}
    c.put_object(Bucket=BUCKET, Key=PREFIX + "manifest.json", Body=json.dumps(manifest).encode(),
                 ContentType="application/json")
    try:
        c.delete_object(Bucket=BUCKET, Key=PREFIX + "kaggle-result.json")
    except Exception:  # noqa: BLE001
        pass
    code = KERNEL_CODE % {"manifest_url": pg(PREFIX + "manifest.json")}
    print(f"Kode kernel: {len(code)} karakter (manifest berisi {len(manifest['get'])} GET + "
          f"{len(manifest['put'])} PUT, {len(json.dumps(manifest)) / 1e3:.0f} KB)")

    api, user = _kaggle_api()
    kdir = Path(tempfile.mkdtemp(prefix="pt-spike-"))
    (kdir / "run.py").write_text(code, encoding="utf-8")
    (kdir / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{user}/{KERNEL_SLUG}", "title": KERNEL_SLUG, "code_file": "run.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": False, "enable_internet": True,
        "dataset_sources": [], "competition_sources": [], "kernel_sources": [],
    }), encoding="utf-8")
    t = time.time()
    res = api.kernels_push(str(kdir))
    err = getattr(res, "error", None)
    if err:
        raise SystemExit(redact(f"Kaggle menolak kernel: {err}"))
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    st["kaggle"] = {"pushed_at": time.time(), "push_s": round(time.time() - t, 1),
                    "version": getattr(res, "version_number", None), "user": user}
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
    print(f"Kernel dipush ({st['kaggle']['push_s']} dtk): https://www.kaggle.com/code/{user}/{KERNEL_SLUG}")


def _exists(c, key: str) -> bool:
    try:
        c.head_object(Bucket=BUCKET, Key=key)
        return True
    except Exception:  # noqa: BLE001
        return False


def cmd_kaggle_check() -> None:
    c = s3()
    st = json.loads(STATE.read_text(encoding="utf-8"))
    api, user = _kaggle_api()
    k = api.kernels_status(f"{user}/{KERNEL_SLUG}")
    status = getattr(getattr(k, "status", k), "name", str(getattr(k, "status", k))).split(".")[-1].lower()
    print("Status kernel:", status, "| sejak push:", round(time.time() - st["kaggle"]["pushed_at"]), "dtk")
    if _exists(c, PREFIX + "kaggle-result.json"):
        res = json.loads(c.get_object(Bucket=BUCKET, Key=PREFIX + "kaggle-result.json")["Body"].read())
        copies = c.list_objects_v2(Bucket=BUCKET, Prefix=PREFIX + "kaggle-copy/").get("KeyCount", 0)
        res["copies_in_storage"] = copies
        st["kaggle"]["result"] = res
        st["kaggle"]["status"] = status
        STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
        print(json.dumps(res, indent=1))
    elif status not in ("queued", "running"):
        print("result.json tidak ada; ambil log kernel...")
        import tempfile
        d = tempfile.mkdtemp(prefix="pt-spike-out-")
        api.kernels_output(f"{user}/{KERNEL_SLUG}", d, force=True, quiet=True)
        for p in Path(d).rglob("*.log"):
            print(redact(p.read_text(encoding="utf-8", errors="replace")[-3000:]))


def cmd_cleanup() -> None:
    c = s3()
    n = 0
    token = None
    while True:
        kw = {"Bucket": BUCKET, "Prefix": PREFIX}
        if token:
            kw["ContinuationToken"] = token
        page = c.list_objects_v2(**kw)
        objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        for o in objs:  # satu per satu: tidak bergantung pada dukungan DeleteObjects
            c.delete_object(Bucket=BUCKET, Key=o["Key"])
        n += len(objs)
        if not page.get("IsTruncated"):
            break
        token = page.get("NextContinuationToken")
    print(f"Dihapus {n} objek uji di {BUCKET}/{PREFIX}")


if __name__ == "__main__":
    cmds = {"pc": cmd_pc, "kaggle-push": cmd_kaggle_push, "kaggle-check": cmd_kaggle_check, "cleanup": cmd_cleanup}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        raise SystemExit("pakai: " + " | ".join(cmds))
    try:
        cmds[sys.argv[1]]()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001
        raise SystemExit(redact(f"{type(e).__name__}: {e}"))
