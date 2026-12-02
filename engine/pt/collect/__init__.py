"""Pengambil gambar chapter dari situs baca komik (Playwright + adapter per situs)."""

from .adapters import adapter_for  # noqa: F401
from .browser import ChallengeError, CollectResult, collect  # noqa: F401
from .urls import ChapterRef, parse_chapter_url, slugify  # noqa: F401
