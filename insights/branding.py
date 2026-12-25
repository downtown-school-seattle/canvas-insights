"""The school's look: its name, logo and main color, on every page, printed
document and email.

The logo is uploaded on the Settings page or copied from a web address.
Either way Insights keeps its own copy (in Firestore, `app_meta/logo`) and
serves it from `/school/logo`, so it shows inside Canvas, in emails and in
downloaded documents without depending on another site, and without the
pages' content security policy allowing images from anywhere.

The color replaces Insights' blue (links, buttons, the edge of each page).
It has to be dark enough for white text on it; a lighter one is refused,
with the nearest shade that works suggested.
"""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import re
import socket
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, Response, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError

bp = Blueprint("branding", __name__)

LOGO = ("app_meta", "logo")
MAX_BYTES = 700 * 1024          # Firestore keeps up to 1 MiB a document, base64 adds a third
TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp", "image/svg+xml": "svg"}
DEFAULT_INK = "#1f4e8c"
RETRY_LINK = 600                # a web address that couldn't be read is tried again after this long
_failed: dict[str, float] = {}


class BrandError(ValueError):
    pass


# --- Colors -----------------------------------------------------------------------


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def _luminance(rgb) -> float:
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_with_white(hex_color: str) -> float:
    return 1.05 / (_luminance(_rgb(hex_color)) + 0.05)


def darker_until_readable(hex_color: str) -> str:
    """The same hue, darkened until white text on it reads (4.5:1)."""
    rgb = _rgb(hex_color)
    for i in range(0, 101):
        f = 1 - i / 100
        c = tuple(x * f for x in rgb)
        if contrast_with_white(_hex(c)) >= 4.5:
            return _hex(c)
    return "#000000"


def check_color(v) -> str:
    v = str(v or "").strip().lower()
    if not v:
        return ""
    if re.fullmatch(r"#?[0-9a-f]{3}", v):
        v = "#" + "".join(ch * 2 for ch in v.lstrip("#"))
    if re.fullmatch(r"[0-9a-f]{6}", v):
        v = "#" + v
    if not re.fullmatch(r"#[0-9a-f]{6}", v):
        raise ss.Invalid("should be a color like #1f4e8c")
    ratio = contrast_with_white(v)
    if ratio < 4.5:
        raise ss.Invalid(f"{v} is too light for white text on buttons ({ratio:.1f}:1; it needs 4.5:1). "
                         f"The nearest shade that works is {darker_until_readable(v)}.")
    return v


def check_accent(v) -> str:
    """The second color: any color. It marks things and is never text, so Insights
    shades it as needed (see accent_shades) instead of refusing a light one."""
    v = str(v or "").strip().lower()
    if not v:
        return ""
    if re.fullmatch(r"#?[0-9a-f]{3}", v):
        v = "#" + "".join(ch * 2 for ch in v.lstrip("#"))
    if re.fullmatch(r"[0-9a-f]{6}", v):
        v = "#" + v
    if not re.fullmatch(r"#[0-9a-f]{6}", v):
        raise ss.Invalid("should be a color like #c99700")
    return v


def _ratio(a: str, b: str) -> float:
    la, lb = _luminance(_rgb(a)), _luminance(_rgb(b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


LIGHT_SHEET, DARK_SHEET = "#ffffff", "#252d32"


def accent_shades(c: str) -> tuple[str, str]:
    """(for light pages, for dark pages): the same hue, moved just far enough to
    stand out 3:1 from the page, the contrast marks and outlines need."""
    day = c
    for i in range(1, 21):
        if _ratio(day, LIGHT_SHEET) >= 3:
            break
        day = deepen(c, i * 0.05)
    night = c
    for i in range(1, 21):
        if _ratio(night, DARK_SHEET) >= 3:
            break
        night = lighten(c, i * 0.05)
    return day, night


def wash(hex_color: str, amount: float = 0.1) -> str:
    """A pale tint of the color, for backgrounds behind its text."""
    r, g, b = _rgb(hex_color)
    return _hex((255 - (255 - r) * amount, 255 - (255 - g) * amount, 255 - (255 - b) * amount))


def lighten(hex_color: str, amount: float) -> str:
    """Towards white, for the school colour on a dark page."""
    r, g, b = _rgb(hex_color)
    return _hex((r + (255 - r) * amount, g + (255 - g) * amount, b + (255 - b) * amount))


def darken(hex_color: str, amount: float) -> str:
    """Towards the dark page, for a wash behind the light colour."""
    r, g, b = _rgb(hex_color)
    base = (37, 45, 50)  # the dark sheet, #252d32
    return _hex((r + (base[0] - r) * amount, g + (base[1] - g) * amount, b + (base[2] - b) * amount))


def deepen(hex_color: str, amount: float) -> str:
    """Towards black, for headings and text on the colour's own wash."""
    r, g, b = _rgb(hex_color)
    return _hex((r * (1 - amount), g * (1 - amount), b * (1 - amount)))


# --- A school colour that clashes with what colours mean --------------------------
# Insights keeps red for problems, amber for waiting and green for done. A school whose colour sits
# on one of those hues (a maroon, an orange, a gold, a green) would otherwise make ordinary things,
# such as what's waiting for you, the year strip and "asked of you" edges, look like warnings. For
# those schools the school colour stays on the frame and the main buttons, and the rest of the ink
# becomes a quiet version of the same hue: the school's colour, nearly grey, so nothing reads as an
# alarm. Hues are compared in OKLCH, where hue is what people actually see.

STATUS_HUES = {"red": 29.0, "amber": 72.0, "green": 145.0}  # Insights' --red, --amber and --green
CLASH_WITHIN = 22.0   # degrees of hue
CLASH_CHROMA = 0.07   # greyer colours don't read as a status


def _oklch(hex_color: str) -> tuple[float, float, float]:
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in _rgb(hex_color))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    bb = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    import math
    return L, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def _from_oklch(L: float, C: float, h: float) -> str:
    import math
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
           -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
           -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_)

    def enc(c):
        c = max(0.0, min(1.0, c))
        return 255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)
    return _hex(tuple(enc(c) for c in rgb))


def clashes(hex_color: str) -> str:
    """Which status colour a school colour would be mistaken for ("red", "amber", "green"), if any."""
    if not hex_color:
        return ""
    _, C, h = _oklch(hex_color)
    if C < CLASH_CHROMA:
        return ""
    for name, at in STATUS_HUES.items():
        if min(abs(h - at), 360 - abs(h - at)) < CLASH_WITHIN:
            return name
    return ""


def quiet_ink(hex_color: str, page: str = LIGHT_SHEET, ratio: float = 4.6) -> str:
    """The school's hue, nearly grey, as light as it can be while text in it still reads on the page."""
    _, _, h = _oklch(hex_color)
    dark_page = _luminance(_rgb(page)) < 0.2
    steps = [0.30 + i * 0.01 for i in range(60)]
    for L in (reversed(steps) if not dark_page else steps):
        c = _from_oklch(L, 0.035, h)
        if _ratio(c, page) >= ratio:
            return c
    return "#45494f" if not dark_page else "#c7cbd1"


def color() -> str:
    try:
        return ss.school().brand_color or ""
    except Exception:  # noqa: BLE001 - the look must never take a page down
        return ""


def accent() -> str:
    try:
        return getattr(ss.school(), "accent_color", "") or ""
    except Exception:  # noqa: BLE001
        return ""


# --- The logo -------------------------------------------------------------------


def _store():
    return current_app.extensions["request_store"]


def sniff(data: bytes) -> str:
    """The image type from the file's first bytes (never from its name)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    head = data[:1024].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in data[:4096].lower()):
        return "image/svg+xml"
    return ""


def _clean_svg(data: bytes) -> bytes:
    """Refuse SVGs that could run anything. (They're also served with a
    policy that blocks scripts, but a logo has no reason to carry any.)"""
    text = data.decode("utf-8", "replace").lower()
    if re.search(r"<script|javascript:|\son[a-z]+\s*=|<foreignobject|<iframe|<embed|<object", text):
        raise BrandError("That SVG has scripts or embedded content in it. Export it again as a plain SVG, or use a PNG.")
    return data


def _keep(data: bytes, source: str) -> dict:
    if not data:
        raise BrandError("That file is empty.")
    if len(data) > MAX_BYTES:
        raise BrandError(f"That logo is {len(data) // 1024} KB; keep it under {MAX_BYTES // 1024} KB (a PNG about 400 pixels wide is plenty).")
    kind = sniff(data)
    if kind not in TYPES:
        raise BrandError("That isn't a PNG, JPEG, GIF, WebP or SVG image.")
    if kind == "image/svg+xml":
        data = _clean_svg(data)
    doc = {"data": base64.b64encode(data).decode(), "type": kind, "etag": hashlib.sha256(data).hexdigest()[:16],
           "source": source, "size": len(data),
           "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
           "by": (session.get("user") or {}).get("name", "") if _in_request() else ""}
    _store().put(*LOGO, doc)
    return doc


def _in_request() -> bool:
    try:
        return bool(request)
    except RuntimeError:
        return False


def _public_host(host: str) -> None:
    """Only addresses on the public internet: never Google Cloud's metadata
    server or anything else on a private network."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except OSError:
        raise BrandError(f"Couldn't find {host}. Check the address.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise BrandError("That address isn't on the public internet.")


def check_link(v) -> str:
    v = str(v or "").strip()[:500]
    if not v:
        return ""
    p = urlparse(v)
    if p.scheme != "https" or not p.hostname:
        raise ss.Invalid("should be a web address starting with https://")
    return v


def fetch_link(url: str) -> dict:
    """Copy the logo at a web address (https, public, an image, not too big)."""
    url = check_link(url)
    if not url:
        raise BrandError("Give the logo's web address.")
    http = current_app.extensions["http"]
    for _ in range(4):  # follow a few redirects, checking each address
        host = urlparse(url).hostname or ""
        if urlparse(url).scheme != "https":
            raise BrandError("The logo's address moved somewhere that isn't https.")
        _public_host(host)
        try:
            resp = http.get(url, timeout=10, allow_redirects=False, stream=True,
                            headers={"Accept": "image/*"})
        except Exception as e:  # noqa: BLE001
            raise BrandError(f"Couldn't read {host} ({type(e).__name__}).")
        if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("Location"):
            from urllib.parse import urljoin

            url = urljoin(url, resp.headers["Location"])
            continue
        if resp.status_code != 200:
            raise BrandError(f"{host} answered HTTP {resp.status_code}. Check that the address opens the image itself.")
        data = b""
        for chunk in resp.iter_content(64 * 1024):
            data += chunk
            if len(data) > MAX_BYTES:
                raise BrandError(f"The logo at that address is over {MAX_BYTES // 1024} KB.")
        return _keep(data, url)
    raise BrandError("That address redirects too many times.")


def logo_doc() -> dict | None:
    """The kept logo, if the school uses one. A logo set by web address in
    the school settings file is copied the first time it's needed."""
    s = ss.school()
    if s.logo_source not in ("upload", "link"):
        return None
    try:
        doc = _store().get(*LOGO)
    except StoreError:
        return None
    if s.logo_source == "link" and s.logo_link and (not doc or doc.get("source") != s.logo_link):
        if time.time() - _failed.get(s.logo_link, 0) > RETRY_LINK:
            try:
                doc = fetch_link(s.logo_link)
            except (BrandError, ss.Invalid, StoreError) as e:
                _failed[s.logo_link] = time.time()
                current_app.logger.warning("couldn't copy the logo from %s: %s", s.logo_link, e)
    if s.logo_source == "upload" and doc and doc.get("source") != "upload":
        return None
    return doc if doc and doc.get("data") else None


CACHE_SECONDS = 30


def _cached_etag() -> str:
    """The kept logo's version, read at most every half minute: every page
    shows the logo, so it shouldn't cost a database read each time."""
    cache = current_app.extensions.setdefault("logo_cache", {"at": 0.0, "etag": ""})
    if time.time() - cache["at"] > CACHE_SECONDS:
        doc = logo_doc()
        cache.update(at=time.time(), etag=doc["etag"] if doc else "")
    return cache["etag"]


def forget() -> None:
    current_app.extensions["logo_cache"] = {"at": 0.0, "etag": ""}


def logo_path() -> str:
    """The logo's address on this site (with a version, so browsers and
    email clients pick up a new one), or "" when there's none."""
    try:
        etag = _cached_etag()
    except Exception:  # noqa: BLE001
        return ""
    return f"/school/logo?v={etag}" if etag else ""


def logo_absolute() -> str:
    """The logo's full address, for emails."""
    path = logo_path()
    base = current_app.config["SETTINGS"].tool_base_url
    return f"{base}{path}" if path and base else ""


def logo_data_uri() -> str:
    """The logo inline, for downloaded documents that are opened from a file."""
    doc = logo_doc()
    return f"data:{doc['type']};base64,{doc['data']}" if doc else ""


def context() -> dict:
    """What every page template gets as `brand`."""
    c, a = color(), accent()
    key = f"{c}|{a}"
    return {"logo": logo_path(), "color": c,
            "theme": "/school/theme.css?v=" + hashlib.sha256(key.encode()).hexdigest()[:10] if (c or a) else ""}


# --- Emails -----------------------------------------------------------------------


def email_html(body: str) -> str:
    """An email's text as simple HTML with the school's logo, color and
    name, for mail clients that show HTML (the plain text goes too)."""
    import html as _html

    s = ss.school()
    c = s.brand_color or DEFAULT_INK
    logo = logo_absolute()
    paras = []
    for block in (body or "").strip().split("\n\n"):
        lines = []
        for line in block.split("\n"):
            esc = _html.escape(line)
            esc = re.sub(r"(https://[^\s<]+)", r'<a href="\1" style="color:%s">\1</a>' % c, esc)
            lines.append(esc)
        paras.append('<p style="margin:0 0 12px">' + "<br>".join(lines) + "</p>")
    head = (f'<img src="{_html.escape(logo)}" alt="{_html.escape(s.name)}" height="40" style="display:block;height:40px;width:auto;border:0">'
            if logo else f'<strong style="font-size:16px">{_html.escape(s.name)}</strong>')
    return (
        '<!doctype html><html><body style="margin:0;padding:0;background:#f4f4f1">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f1"><tr><td align="center" style="padding:20px 10px">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff;border-top:4px solid {c};border-radius:6px">'
        f'<tr><td style="padding:18px 22px 6px">{head}</td></tr>'
        '<tr><td style="padding:8px 22px 14px;font:15px/1.5 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#24272b">'
        + "".join(paras) +
        '</td></tr>'
        f'<tr><td style="padding:10px 22px 16px;border-top:1px solid #e3e3de;font:12px/1.4 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#61676f">'
        f'{_html.escape(s.name)} · {_html.escape(s.menu_label)} in Canvas</td></tr>'
        '</table></td></tr></table></body></html>'
    )


# --- Routes -------------------------------------------------------------------------


@bp.route("/school/logo")
def logo():
    doc = logo_doc()
    if not doc:
        return Response("No logo", status=404, mimetype="text/plain")
    if request.if_none_match and doc["etag"] in request.if_none_match:
        return Response(status=304)
    resp = Response(base64.b64decode(doc["data"]), mimetype=doc["type"])
    resp.set_etag(doc["etag"])
    # Public: it's the school's logo, and emails load it without signing in.
    resp.headers["Cache-Control"] = "public, max-age=86400"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    resp.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
    return resp


@bp.route("/school/theme.css")
def theme():
    c = color()
    css = "/* No school color set: Insights' own colors. */\n"
    if c and clashes(c):
        css = _clashing_theme(c)
    elif c:
        light = lighten(c, 0.55)
        # Every shade of the ink, so nothing stays Insights blue beside the school's colour.
        dark = (f"--ink: {light}; --ink-strong: {lighten(c, 0.7)}; --ink-wash: {darken(c, 0.68)}; "
                f"--ink-line: {darken(light, 0.62)}; --brand: {light};")
        css = (f":root, .app, .cmap {{ --ink: {c}; --ink-strong: {deepen(c, 0.3)}; --ink-wash: {wash(c)}; "
               f"--ink-line: {wash(c, 0.28)}; --brand: {c}; --brand-day: {c}; --brand-night: {light}; }}\n"
               ".app { border-top: 4px solid var(--brand); }\n"
               f"html[data-theme=\"dark\"], html[data-theme=\"dark\"] .app, html[data-theme=\"dark\"] .cmap {{ {dark} }}\n"
               f"@media (prefers-color-scheme: dark) {{ html[data-theme=\"system\"], html[data-theme=\"system\"] .app,"
               f" html[data-theme=\"system\"] .cmap {{ {dark} }} }}\n")
    a = accent()
    if a:
        day, night = accent_shades(a)
        css += (f":root {{ --accent: {day}; --accent-day: {day}; --accent-night: {night}; "
                "--accent-wash: color-mix(in srgb, var(--accent) 26%, var(--sheet)); }\n"
                f"html[data-theme=\"dark\"] {{ --accent: {night}; }}\n"
                f"@media (prefers-color-scheme: dark) {{ html[data-theme=\"system\"] {{ --accent: {night}; }} }}\n")
    resp = Response(css, mimetype="text/css")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


def _clashing_theme(c: str) -> str:
    """For a school colour that sits on a status hue: the colour on the frame and the main buttons
    (--brand, --brand-btn), and a quiet ink of the same hue for links, tags, washes, the year strip
    and the "asked of you" edges (--ink, --heat, --mark)."""
    ink, night = quiet_ink(c), quiet_ink(c, DARK_SHEET)
    light = lighten(c, 0.55)
    day = (f"--ink: {ink}; --ink-strong: {deepen(ink, 0.3)}; --ink-wash: {wash(ink, 0.09)}; --ink-line: {wash(ink, 0.26)}; "
           f"--brand: {c}; --brand-btn: {c}; --brand-btn-strong: {deepen(c, 0.25)}; --brand-day: {c}; --brand-night: {light}; "
           f"--heat: {ink}; --mark: {ink};")
    dark = (f"--ink: {night}; --ink-strong: {lighten(night, 0.3)}; --ink-wash: {darken(night, 0.82)}; --ink-line: {darken(night, 0.6)}; "
            f"--brand: {light}; --brand-btn: {light}; --brand-btn-strong: {lighten(c, 0.7)}; --heat: {night}; --mark: {night};")
    return (f"/* The school colour, {c}, looks like Insights' {clashes(c)} (what that colour means here), so it stays on the\n"
            "   frame and main buttons and the rest uses a quiet ink of the same hue. */\n"
            f":root, .app, .cmap {{ {day} }}\n.app {{ border-top: 4px solid var(--brand); }}\n"
            f"html[data-theme=\"dark\"], html[data-theme=\"dark\"] .app, html[data-theme=\"dark\"] .cmap {{ {dark} }}\n"
            f"@media (prefers-color-scheme: dark) {{ html[data-theme=\"system\"], html[data-theme=\"system\"] .app,"
            f" html[data-theme=\"system\"] .cmap {{ {dark} }} }}\n")


def _error(status: int, message: str):
    return jsonify({"error": "logo", "message": message}), status


@bp.route("/api/settings/logo", methods=["POST"])
def save_logo():
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")):
        return _error(403, "Open Insights from Canvas first.")
    if not _csrf_ok():
        return _error(400, "Reload the page and try again.")
    if not ss.can_edit("admins"):
        return _error(403, "Only Insights admins can change the logo.")
    body = request.get_json(silent=True) or {}
    who = (session.get("user") or {}).get("name") or "Someone"
    try:
        if body.get("remove"):
            ss.save("admins", {"logo_source": ""}, who)
        elif body.get("link") is not None:
            link = check_link(body.get("link"))
            fetch_link(link)
            ss.save("admins", {"logo_source": "link", "logo_link": link}, who)
        else:
            raw = str(body.get("data") or "")
            raw = raw.split(",", 1)[1] if raw.startswith("data:") else raw
            try:
                data = base64.b64decode(raw, validate=True)
            except (ValueError, TypeError):
                return _error(400, "That file didn't arrive whole. Try again.")
            _keep(data, "upload")
            ss.save("admins", {"logo_source": "upload"}, who)
    except (BrandError, ss.Invalid) as e:
        return _error(400, str(e))
    except StoreError as e:
        current_app.logger.error("logo: %s", e)
        return _error(503, "Couldn't save the logo just now. Try again in a minute.")
    ss.forget()
    forget()
    return jsonify({"logo": logo_path(), "source": ss.school().logo_source, "link": ss.school().logo_link})
