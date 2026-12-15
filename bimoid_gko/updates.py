"""Проверка версии по странице релизов GitHub."""

from __future__ import annotations

import json
import re
import urllib.request

PAGE = "https://github.com/SlayerSS/bimoid-gko/releases"
_API = "https://api.github.com/repos/SlayerSS/bimoid-gko/releases/latest"


def version_key(text: str) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", text or ""))


def newer(remote: str, local: str) -> bool:
    found = version_key(remote)
    have = version_key(local)
    if not found:
        return False
    return found > have


def latest() -> dict:
    request = urllib.request.Request(
        _API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "bimoid-gko",
        },
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        data = json.loads(response.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        raise RuntimeError("нет номера версии")
    return {"tag": tag, "url": PAGE, "error": ""}
