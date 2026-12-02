"""Neon Object Storage (S3-compatible) lewat boto3.

Terbukti di spike fase 0: addressing `path`, SigV4, presigned GET/PUT berfungsi dari PC dan dari kernel Kaggle.
Bucket default `storage-private`; gambar komik tidak pernah ditaruh di bucket publik.
"""

from __future__ import annotations

import mimetypes
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from . import config

CONTENT_TYPES = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
                 ".avif": "image/avif", ".gif": "image/gif", ".json": "application/json"}


def content_type(name: str) -> str:
    ext = Path(name).suffix.lower()
    return CONTENT_TYPES.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"


# --------------------------------------------------------------------------- tata letak kunci (§7 rancangan)

def chapter_number_str(number) -> str:
    """15 -> "15", Decimal("15.50") -> "15.5", "015" -> "15"."""
    d = Decimal(str(number)).normalize()
    s = format(d, "f")
    return s


def chapter_prefix(owner_id: str, series_slug: str, number) -> str:
    return f"{owner_id}/{series_slug}/{chapter_number_str(number)}/"


def page_key(owner_id: str, series_slug: str, number, kind: str, idx: int, ext: str = ".webp") -> str:
    if kind not in ("raw", "clean", "out"):
        raise ValueError(f"jenis gambar tidak dikenal: {kind}")
    return f"{chapter_prefix(owner_id, series_slug, number)}{kind}/{idx:03d}{ext}"


def det_key(owner_id: str, series_slug: str, number) -> str:
    return chapter_prefix(owner_id, series_slug, number) + "det.json"


# --------------------------------------------------------------------------- klien

@dataclass
class Storage:
    bucket: str
    _client: object

    @classmethod
    def from_settings(cls) -> "Storage":
        import boto3
        from botocore.config import Config

        s = config.settings()
        client = boto3.client(
            "s3", endpoint_url=s.s3_endpoint, region_name=s.s3_region,
            aws_access_key_id=s.s3_access_key, aws_secret_access_key=s.s3_secret_key,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                          retries={"max_attempts": 5, "mode": "standard"}, max_pool_connections=16),
        )
        return cls(bucket=s.bucket, _client=client)

    def _wrap(self, fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except Exception as e:  # noqa: BLE001
            raise RuntimeError(config.redact(f"Storage: {type(e).__name__}: {e}")) from None

    def put_bytes(self, key: str, data: bytes, ctype: str | None = None) -> None:
        self._wrap(self._client.put_object, Bucket=self.bucket, Key=key, Body=data,
                   ContentType=ctype or content_type(key))

    def put_file(self, key: str, path: Path, ctype: str | None = None) -> None:
        self.put_bytes(key, Path(path).read_bytes(), ctype or content_type(path.name))

    def get_bytes(self, key: str) -> bytes:
        return self._wrap(self._client.get_object, Bucket=self.bucket, Key=key)["Body"].read()

    def download_to(self, key: str, path: Path) -> None:
        """Unduh objek ke berkas secara streaming (tidak memuat seluruhnya ke memori)."""
        self._wrap(self._client.download_file, self.bucket, key, str(path))

    def head(self, key: str) -> dict | None:
        """Metadata objek atau None bila tidak ada."""
        try:
            return self._client.head_object(Bucket=self.bucket, Key=key)
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "response", {}).get("Error", {}).get("Code")
            if code in ("404", "NoSuchKey", "NotFound"):
                return None
            raise RuntimeError(config.redact(f"Storage head {key}: {type(e).__name__}: {e}")) from None

    def size(self, key: str) -> int | None:
        h = self.head(key)
        return None if h is None else int(h["ContentLength"])

    def list_keys(self, prefix: str) -> list[str]:
        keys, token = [], None
        while True:
            kw = {"Bucket": self.bucket, "Prefix": prefix}
            if token:
                kw["ContinuationToken"] = token
            page = self._wrap(self._client.list_objects_v2, **kw)
            keys += [o["Key"] for o in page.get("Contents", [])]
            if not page.get("IsTruncated"):
                return keys
            token = page.get("NextContinuationToken")

    def delete(self, key: str) -> None:
        self._wrap(self._client.delete_object, Bucket=self.bucket, Key=key)

    def presign_get(self, key: str, expires: int = 6 * 3600) -> str:
        return self._client.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": key},
                                                   ExpiresIn=expires)

    def presign_put(self, key: str, expires: int = 6 * 3600) -> str:
        return self._client.generate_presigned_url("put_object", Params={"Bucket": self.bucket, "Key": key},
                                                   ExpiresIn=expires)

    def put_files(self, items: Iterable[tuple[str, Path]], workers: int = 8, skip_same_size: bool = True) -> dict:
        """Unggah paralel [(key, path)]. Objek yang sudah ada dengan ukuran sama dilewati (idempoten)."""
        items = list(items)

        def one(item):
            key, path = item
            n = Path(path).stat().st_size
            if skip_same_size and self.size(key) == n:
                return "skipped"
            self.put_file(key, Path(path))
            return "uploaded"

        with ThreadPoolExecutor(workers) as ex:
            res = list(ex.map(one, items))
        return {"uploaded": res.count("uploaded"), "skipped": res.count("skipped")}
