"""Fetch a Douyin live room page and extract the FLV/HLS pull URLs.

Douyin has no public API for this; the room page embeds an RSC payload with
``roomStore.roomInfo.room.stream_url``.  We fetch the normal web page with a
desktop UA and parse the escaped JSON.  No browser is needed for the stream
URL itself.

The URL is short-lived, so callers must re-fetch the page after a reconnect
instead of caching the FLV URL.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Optional

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

FLV_QUALITIES = ("FULL_HD1", "HD1", "SD1", "SD2")


@dataclass
class RoomInfo:
    web_rid: str
    live: bool
    title: str
    room_id: str
    status: int
    flv_url: Optional[str] = None
    hls_url: Optional[str] = None
    flv_urls: dict[str, str] = field(default_factory=dict)
    hls_urls: dict[str, str] = field(default_factory=dict)
    error: str = ""

    def best_flv(self, quality: str = "HD1") -> Optional[str]:
        order = [quality] + [q for q in FLV_QUALITIES if q != quality]
        for q in order:
            if q in self.flv_urls:
                return self.flv_urls[q]
        return self.flv_url


def _unescape(s: str) -> str:
    s = s.replace("\\u0026", "&").replace("\\/", "/")
    s = s.replace("\\u003d", "=").replace("\\u0025", "%")
    try:
        return json.loads('"' + s + '"')
    except Exception:
        return s


def _collect_urls(html: str, field_name: str) -> dict[str, str]:
    """Collect ``field_name`` (flv_pull_url / hls_pull_url_map) entries."""
    out: dict[str, str] = {}
    for block_match in re.finditer(field_name + r'\\":\{(.*?)\}', html):
        pairs = re.findall(
            r'\\"([A-Z0-9_]+)\\":\\"(.*?)\\"', block_match.group(1)
        )
        for key, value in pairs:
            url = _unescape(value)
            # The *_hiqu* URLs are a different (often unusable) CDN route.
            if "_hiqu" in url:
                continue
            out.setdefault(key, url)
    return out


def parse_room_html(web_rid: str, html: str) -> RoomInfo:
    room_id = ""
    title = ""
    status = -1
    m = re.search(
        r'roomStore\\":\{\\"roomInfo\\":\{\\"room\\":\{\\"id_str\\":\\"(\d+)\\",'
        r'\\"status\\":(\d+),\\"status_str\\":\\"(\d+)\\",\\"title\\":\\"(.*?)\\"',
        html,
    )
    if m:
        room_id = m.group(1)
        status = int(m.group(2))
        title = _unescape(m.group(4))

    flv_urls = _collect_urls(html, "flv_pull_url")
    hls_urls = _collect_urls(html, "hls_pull_url_map")
    flv_url = flv_urls.get("FULL_HD1") or next(iter(flv_urls.values()), None)
    hls_url = hls_urls.get("FULL_HD1") or next(iter(hls_urls.values()), None)

    return RoomInfo(
        web_rid=web_rid,
        live=bool(flv_urls) and status != 4,
        title=title,
        room_id=room_id,
        status=status,
        flv_url=flv_url,
        hls_url=hls_url,
        flv_urls=flv_urls,
        hls_urls=hls_urls,
    )


def load_cookies(path: str, session: requests.Session) -> int:
    """Load a Playwright cookie JSON into a requests session."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return 0
    count = 0
    for c in data:
        try:
            session.cookies.set(
                c["name"],
                c["value"],
                domain=c.get("domain") or None,
                path=c.get("path") or "/",
            )
            count += 1
        except Exception:
            pass
    return count


def fetch_room(web_rid: str, session: Optional[requests.Session] = None) -> RoomInfo:
    own = session is None
    s = session or requests.Session()
    s.headers.update(
        {
            "User-Agent": UA,
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": "https://live.douyin.com/",
        }
    )
    try:
        r = s.get(f"https://live.douyin.com/{web_rid}", timeout=20)
        r.raise_for_status()
        info = parse_room_html(web_rid, r.text)
        if "验证码中间页" in r.text or "captcha/index.js" in r.text:
            info.error = "captcha required; solve once with scripts/solve_captcha.py"
        elif not info.live:
            info.error = (
                "room ended" if info.status == 4 else "offline or no FLV URL"
            )
        return info
    except Exception as e:  # network/anti-bot
        return RoomInfo(
            web_rid=web_rid,
            live=False,
            title="",
            room_id="",
            status=-1,
            error=f"{type(e).__name__}: {e}",
        )
    finally:
        if own:
            s.close()
