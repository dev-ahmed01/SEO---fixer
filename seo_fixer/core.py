"""URL canonicalization, safe target validation, result models, and HTML extraction."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
from ipaddress import ip_address
import re
import socket
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

TRACKING_KEYS = {"gclid", "fbclid", "msclkid", "yclid", "_ga", "_gl"}
SKIP_PATHS = re.compile(r"^/(?:wp-admin|admin|login|logout|sign-in|signin|cart|checkout)(?:/|$)", re.I)
SKIP_EXTENSIONS = re.compile(
    r"\.(?:jpe?g|png|gif|webp|svg|ico|css|js|map|woff2?|ttf|otf|pdf|zip|mp[34]|mov|avi)(?:$|\?)", re.I
)


def normalize_url(value: str, base: str | None = None) -> str:
    """Keep meaningful query parameters while removing fragments and known trackers."""
    absolute = urljoin(base, value.strip()) if base else value.strip()
    p = urlsplit(absolute)
    scheme = p.scheme.lower()
    if scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Only absolute HTTP(S) URLs without credentials are supported")
    try:
        port = p.port
    except ValueError as exc:
        raise ValueError("Invalid URL port") from exc
    host = p.hostname.lower().rstrip(".")
    if not host:
        raise ValueError("Missing hostname")
    if ":" in host:
        host = "[" + host + "]"
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    authority = host + (":" + str(port) if port and not default_port else "")
    query = urlencode(
        sorted(
            (k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
            if k.lower() not in TRACKING_KEYS and not k.lower().startswith("utm_")
        ),
        doseq=True,
    )
    return urlunsplit((scheme, authority, p.path or "/", query, ""))


def same_host(url: str, root: str) -> bool:
    return urlsplit(url).hostname == urlsplit(root).hostname


def crawlable_path(url: str) -> bool:
    p = urlsplit(url)
    return not SKIP_PATHS.search(p.path) and not SKIP_EXTENSIONS.search(p.path)


@lru_cache(maxsize=512)
def _addresses(host: str) -> tuple[str, ...]:
    try:
        return tuple({entry[4][0] for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
    except socket.gaierror as exc:
        raise ValueError("Hostname cannot be resolved") from exc


def validate_target(url: str, allow_private: bool = False) -> None:
    """Prevent obvious SSRF targets. Enforce network egress policy in production too."""
    p = urlsplit(normalize_url(url))
    if allow_private:
        return
    if p.hostname in {"localhost", "localhost.localdomain"} or p.hostname.endswith(".localhost"):
        raise ValueError("Local targets are blocked")
    try:
        addresses = (str(ip_address(p.hostname)),)
    except ValueError:
        addresses = _addresses(p.hostname)
    if not addresses or any(not ip_address(a).is_global for a in addresses):
        raise ValueError("Private, reserved or unresolved target blocked")


ROBOTS_DIRECTIVE_KEYS = (
    "noindex", "nofollow", "noarchive", "nosnippet", "noimageindex",
    "notranslate", "none", "unavailable_after", "max-snippet",
    "max-image-preview", "max-video-preview",
)


@dataclass
class Link:
    url: str
    text: str = ""
    rel: list[str] = field(default_factory=list)
    target: str = ""
    nofollow: bool = False


@dataclass
class Image:
    src: str = ""
    alt: str | None = None
    title: str = ""
    width: str = ""
    height: str = ""
    loading: str = ""


@dataclass
class Page:
    url: str
    status: int = 0
    final_url: str = ""
    content_type: str = ""
    title: str = ""
    description: str = ""
    h1: list[str] = field(default_factory=list)
    canonicals: list[str] = field(default_factory=list)
    hreflang: list[dict[str, str]] = field(default_factory=list)
    robots: str = ""
    robots_directives: dict[str, object] = field(default_factory=dict)
    language: str = ""
    viewport: str = ""
    word_count: int = 0
    images_count: int = 0
    images_without_alt: list[str] = field(default_factory=list)
    image_details: list[Image] = field(default_factory=list)
    empty_anchor_urls: list[str] = field(default_factory=list)
    mixed_content_urls: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    redirects: int = 0
    redirect_chain: list[dict[str, object]] = field(default_factory=list)
    elapsed_ms: int = 0
    error: str = ""
    render_error: str = ""
    body_text: str = ""
    paragraphs: list[str] = field(default_factory=list)
    headings: list[dict[str, object]] = field(default_factory=list)
    elements: dict[str, int] = field(default_factory=dict)
    text_html_ratio: float = 0.0
    content_hash: str = ""
    inline_css_bytes: int = 0
    inline_js_bytes: int = 0
    pagination: dict[str, str] = field(default_factory=dict)
    microdata_types: list[str] = field(default_factory=list)
    content: dict = field(default_factory=dict)
    structured_data: dict = field(default_factory=dict)


@dataclass
class Issue:
    code: str
    severity: str
    url: str
    message: str
    recommendation: str
    evidence: str = ""


@dataclass
class CrawlStats:
    """Lightweight counters captured during a crawl.

    All fields are safe to serialize and are kept intentionally small so they
    can be emitted in dashboards or logs without a dependency on a metrics
    system. ``duration_ms`` only reflects wall-clock fetch time, not queue wait.
    """
    requested: int = 0
    fetched: int = 0
    successful: int = 0
    failed: int = 0
    blocked_by_robots: int = 0
    redirects: int = 0
    bytes_total: int = 0
    duration_ms: int = 0
    status_counts: dict[int, int] = field(default_factory=dict)
    error_counts: dict[str, int] = field(default_factory=dict)

    def record_response(self, status: int, elapsed_ms: int, redirects: int = 0,
                        size: int = 0) -> None:
        self.fetched += 1
        self.duration_ms += max(0, elapsed_ms)
        self.redirects += max(0, redirects)
        self.bytes_total += max(0, size)
        self.status_counts[status] = self.status_counts.get(status, 0) + 1
        if 200 <= status < 400:
            self.successful += 1
        else:
            self.failed += 1

    def record_error(self, label: str) -> None:
        self.failed += 1
        label = label[:80] if label else "unknown"
        self.error_counts[label] = self.error_counts.get(label, 0) + 1
        if label == "blocked_by_robots":
            self.blocked_by_robots += 1

    def summary(self) -> dict[str, object]:
        avg = round(self.duration_ms / self.fetched, 1) if self.fetched else 0.0
        return {
            "requested": self.requested,
            "fetched": self.fetched,
            "successful": self.successful,
            "failed": self.failed,
            "blocked_by_robots": self.blocked_by_robots,
            "redirects": self.redirects,
            "bytes_total": self.bytes_total,
            "avg_fetch_ms": avg,
            "status_counts": dict(sorted(self.status_counts.items())),
            "error_counts": dict(sorted(self.error_counts.items())),
        }


@dataclass
class Audit:
    start_url: str
    pages: list[Page] = field(default_factory=list)
    external_status: dict[str, int] = field(default_factory=dict)
    stats: CrawlStats = field(default_factory=CrawlStats)


def _parse_robots_directives(value: str) -> dict[str, object]:
    """Return a structured view of a comma-separated robots/X-Robots-Tag string."""
    present: dict[str, object] = {}
    for token in (value or "").split(","):
        token = token.strip().lower()
        if not token:
            continue
        key, _, argument = token.partition(":")
        key = key.strip()
        argument = argument.strip()
        if key == "none":
            # Per the spec, "none" implies both noindex and nofollow.
            present["noindex"] = True
            present["nofollow"] = True
            present["none"] = True
        elif key in {"max-snippet", "max-image-preview", "max-video-preview",
                     "unavailable_after"}:
            present[key] = argument or True
        elif key in ROBOTS_DIRECTIVE_KEYS:
            present[key] = True
    return present


def _microdata_types(soup: BeautifulSoup) -> list[str]:
    """Return unique itemtype URIs without fetching any vocabulary."""
    found: list[str] = []
    for node in soup.find_all(attrs={"itemtype": True}):
        itemtype = (node.get("itemtype") or "").strip()
        if not itemtype:
            continue
        for token in itemtype.split():
            if token and token not in found:
                found.append(token)
            if len(found) >= 50:
                return found
    return found


_JS_INLINE_TYPES = {"", "text/javascript", "application/javascript",
                    "application/ecmascript", "text/ecmascript", "module"}


def _inline_asset_bytes(soup: BeautifulSoup) -> tuple[int, int]:
    """Estimate inline executable CSS and JavaScript size (bytes, UTF-8)."""
    css = sum(
        len((style.string or style.get_text() or "").encode("utf-8", "replace"))
        for style in soup.find_all("style")
    )
    js = 0
    for script in soup.find_all("script"):
        if script.get("src"):
            continue
        kind = (script.get("type") or "").strip().lower()
        if kind not in _JS_INLINE_TYPES:
            # Skip JSON-LD, application/json, template types, etc.
            continue
        js += len((script.string or script.get_text() or "").encode("utf-8", "replace"))
    return css, js


def _pagination(soup: BeautifulSoup, base: str) -> dict[str, str]:
    output: dict[str, str] = {}
    for link in soup.find_all("link"):
        rels = [token.lower() for token in link.get("rel", [])]
        href = link.get("href")
        if not href:
            continue
        for key in ("next", "prev"):
            if key in rels and key not in output:
                try:
                    output[key] = normalize_url(href, base)
                except ValueError:
                    continue
    return output


def extract_html(url: str, html: str, status: int = 200,
                 headers: dict[str, str] | None = None, redirects: int = 0,
                 elapsed_ms: int = 0, redirect_chain: list[dict[str, object]] | None = None) -> Page:
    from .structured_data import extract_jsonld
    schema_data = extract_jsonld(html)
    soup = BeautifulSoup(html, "html.parser")
    inline_css, inline_js = _inline_asset_bytes(soup)
    microdata_types = _microdata_types(soup)
    pagination = _pagination(soup, url)
    head_title = soup.find("title")
    meta_desc = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    robots_meta = [
        m.get("content", "") for m in soup.find_all("meta")
        if (m.get("name") or "").lower() in {"robots", "googlebot", "bingbot"}
    ]
    canonical_tags = [
        a for a in soup.find_all("link")
        if "canonical" in [token.lower() for token in a.get("rel", [])]
    ]
    lang_tags = []
    for a in soup.find_all("link"):
        if "alternate" in [token.lower() for token in a.get("rel", [])] and a.get("hreflang"):
            lang_tags.append({"lang": a.get("hreflang", ""), "href": a.get("href", "")})
    heading_texts = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
    structure = [
        {"level": int(tag.name[1]), "text": tag.get_text(" ", strip=True)[:200]}
        for tag in soup.find_all(re.compile(r"^h[1-6]$"))
    ]
    images = soup.find_all("img")
    image_details = [
        Image(
            src=(img.get("src") or "").strip()[:2048],
            alt=(img.get("alt") if img.has_attr("alt") else None),
            title=(img.get("title") or "").strip()[:500],
            width=(img.get("width") or "").strip()[:12],
            height=(img.get("height") or "").strip()[:12],
            loading=(img.get("loading") or "").strip().lower()[:12],
        )
        for img in images[:500]
    ]
    links: list[Link] = []
    empty_anchors: list[str] = []
    for a in soup.find_all("a", href=True):
        try:
            href = normalize_url(a["href"], url)
        except ValueError:
            continue
        text = a.get_text(" ", strip=True) or (a.get("aria-label") or "").strip()
        if not text:
            text = " ".join((i.get("alt") or "") for i in a.find_all("img")).strip()
        rel_tokens = [token.lower() for token in (a.get("rel") or [])]
        target = (a.get("target") or "").strip()[:32]
        links.append(Link(
            url=href, text=text,
            rel=rel_tokens, target=target,
            nofollow="nofollow" in rel_tokens,
        ))
        if not text:
            empty_anchors.append(href)
    missing_alt = [img.get("src", "") for img in images if not img.has_attr("alt")]
    mixed = []
    if urlsplit(url).scheme == "https":
        for tag in soup.find_all(src=True):
            if tag.get("src", "").lower().startswith("http://"):
                mixed.append(tag["src"])
    for tag in soup(["script", "style", "noscript", "footer", "nav", "aside", "form"]):
        tag.decompose()
    content_root = soup.find("main") or soup.find("article") or soup.body or soup
    paragraphs = [tag.get_text(" ", strip=True) for tag in content_root.find_all("p")]
    body_text = content_root.get_text(" ", strip=True)[:100_000]
    elements = {
        "paragraphs": len(paragraphs),
        "images": len(content_root.find_all("img")),
        "videos": len(content_root.find_all(["video", "iframe"])),
        "lists": len(content_root.find_all(["ul", "ol"])),
        "tables": len(content_root.find_all("table")),
    }
    ratio = len(body_text.encode("utf-8")) / max(1, len(html.encode("utf-8")))
    viewport = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    header_robots = (headers or {}).get("x-robots-tag", "")
    robots_combined = ",".join([*robots_meta, header_robots]).lower()
    content_hash = hashlib.sha256(html.encode("utf-8", "replace")).hexdigest()
    return Page(
        url=url,
        status=status,
        final_url=url,
        content_type=(headers or {}).get("content-type", "text/html"),
        title=head_title.get_text(" ", strip=True) if head_title else "",
        description=(meta_desc.get("content", "") if meta_desc else "").strip(),
        h1=heading_texts,
        canonicals=[
            normalize_url(a["href"], url)
            for a in canonical_tags if a.get("href") and _valid_link(a["href"], url)
        ],
        hreflang=lang_tags,
        robots=robots_combined,
        robots_directives=_parse_robots_directives(robots_combined),
        language=(soup.html.get("lang", "") if soup.html else "").strip(),
        viewport=viewport.get("content", "") if viewport else "",
        word_count=len(body_text.split()),
        images_count=len(images),
        images_without_alt=missing_alt,
        image_details=image_details,
        empty_anchor_urls=empty_anchors,
        mixed_content_urls=mixed,
        links=links,
        redirects=redirects,
        redirect_chain=list(redirect_chain or []),
        elapsed_ms=elapsed_ms,
        body_text=body_text,
        paragraphs=paragraphs[:400],
        headings=structure,
        elements=elements,
        text_html_ratio=ratio,
        content_hash=content_hash,
        inline_css_bytes=inline_css,
        inline_js_bytes=inline_js,
        pagination=pagination,
        microdata_types=microdata_types,
        structured_data=schema_data,
    )


def _valid_link(value: str, base: str) -> bool:
    try:
        normalize_url(value, base)
        return True
    except ValueError:
        return False
