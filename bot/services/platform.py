from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional
from urllib.parse import urlparse


class Platform(str, Enum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    THREADS = "threads"
    TIKTOK = "tiktok"
    SNAPCHAT = "snapchat"

    @property
    def display_name(self) -> str:
        return {
            Platform.YOUTUBE: "YouTube",
            Platform.INSTAGRAM: "Instagram",
            Platform.THREADS: "Threads",
            Platform.TIKTOK: "TikTok",
            Platform.SNAPCHAT: "Snapchat",
        }[self]


URL_REGEX = re.compile(r"https?://[^\s<>\"'()]+", re.IGNORECASE)

PLATFORM_HOSTS: dict[Platform, tuple[str, ...]] = {
    Platform.YOUTUBE: (
        "youtube.com",
        "youtu.be",
        "youtube-nocookie.com",
    ),
    Platform.INSTAGRAM: (
        "instagram.com",
        "instagr.am",
    ),
    Platform.THREADS: (
        "threads.net",
        "threads.com",
    ),
    Platform.TIKTOK: (
        "tiktok.com",
        "tiktokv.com",
    ),
    Platform.SNAPCHAT: (
        "snapchat.com",
    ),
}


@dataclass(frozen=True)
class DetectedLink:
    platform: Platform
    url: str


def _host_matches(host: str, domains: tuple[str, ...]) -> bool:
    host = host.lower().strip(".")
    for domain in domains:
        if host == domain or host.endswith(f".{domain}"):
            return True
    return False


def detect_platform_from_url(url: str) -> Optional[Platform]:
    try:
        parsed = urlparse(url)
    except Exception:
        return None
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None

    host = parsed.hostname or ""
    for platform, domains in PLATFORM_HOSTS.items():
        if _host_matches(host, domains):
            return platform
    return None


def extract_supported_link(text: str) -> Optional[DetectedLink]:
    """Extract the first supported platform URL from arbitrary user text."""
    if not text:
        return None
    for match in URL_REGEX.finditer(text):
        raw_url = match.group(0).rstrip(".,!?;:)]}>\"'")
        platform = detect_platform_from_url(raw_url)
        if platform is not None:
            return DetectedLink(platform=platform, url=raw_url)
    return None
