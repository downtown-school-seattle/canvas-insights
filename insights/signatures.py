"""Email signatures, designed and kept here (in place of Signature Satori): templates for each kind of person,
filled in from Google's directory and fields people fill in themselves, with campaign banners on dates, and set
in Gmail (every address a person sends as) by Account changes, as each person.

* **Templates** are blocks: lines of text with placeholders, images (logo, banner, social icons uploaded here),
  rows of links, dividers, the campaign's banner, and pasted HTML (a signature designed elsewhere, such as Signature
  Satori's, pasted in and cleaned). Each template is for an audience: staff or students, Google units (prefixes)
  and departments; a person gets the first template that fits.
* **Fields** are {name}, {first}, {last}, {email}, {title}, {department}, {phone}, {mobile}, {school} from Google's
  directory and the school, and the school's own personal fields (pronouns, office hours, a mobile to show...),
  which each person fills in on Your settings. A line whose fields are all empty is left out.
* **Campaigns** put a banner (an image and a link) in templates' campaign block between two dates.
* **Images** are uploaded here and served from a public address, since email clients load them without signing in.

Everything that becomes HTML is either escaped or passes an allowlist (sanitize()): only plain formatting tags and
attributes, https links (and mailto/tel), https images, and inline styles without URLs or expressions. Nothing a
template author or a person types can add a script.

For Insights admins and the people named for email signatures.
"""

from __future__ import annotations

import base64
import hashlib
import html
import re
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, jsonify, request, session

from . import settings_store as ss
from .store import StoreError, new_id

bp = Blueprint("signatures", __name__)

CONFIG = ("app_meta", "signatures")
ASSETS = "signature_assets"
MINE = "signature_fields"          # each person's own fields, by email
LIST = "signatures"
DIRECTORY_FIELDS = ("name", "first", "last", "email", "title", "department", "phone", "mobile", "school")
MAX_ASSET = 300_000
FONTS = {"sans": "Arial, Helvetica, sans-serif", "serif": "Georgia, 'Times New Roman', serif",
         "verdana": "Verdana, Geneva, sans-serif", "trebuchet": "'Trebuchet MS', Helvetica, sans-serif"}
STYLES = {"name": "font-size:17px;font-weight:bold", "title": "font-size:14px;color:#5f6368", "normal": "font-size:13px",
          "bold": "font-size:13px;font-weight:bold", "small": "font-size:11px;color:#6b6b6b"}
BLOCKS = ("text", "image", "photo", "links", "divider", "space", "campaign", "html")
PHOTO_FIELDS = ("photo", "photo_square")   # each person's headshot, round or square: {photo} in pasted HTML
LAYOUTS = ("stacked", "columns")


class SignatureError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _store():
    return current_app.extensions["request_store"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> date:
    return datetime.now(ZoneInfo(ss.school().timezone)).date()


# --- Cleaning HTML ------------------------------------------------------------------------------------

TAGS = {"table", "tbody", "thead", "tr", "td", "th", "div", "span", "p", "br", "b", "strong", "i", "em", "u", "a",
        "img", "font", "hr", "small", "sup", "sub", "center"}
VOID = {"br", "img", "hr"}
DROP_WITH_CONTENT = {"script", "style", "head", "title", "iframe", "object", "embed", "noscript", "template", "svg",
                     "math", "form", "textarea", "select", "button"}
ATTRS = {"style", "align", "valign", "width", "height", "cellpadding", "cellspacing", "border", "bgcolor", "colspan",
         "rowspan", "role", "color", "face", "size", "href", "src", "alt", "title", "target"}
STYLE_PROPS = {"color", "background-color", "background", "font-family", "font-size", "font-weight", "font-style",
               "text-decoration", "line-height", "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
               "padding", "padding-top", "padding-right", "padding-bottom", "padding-left", "border", "border-top",
               "border-right", "border-bottom", "border-left", "border-color", "border-width", "border-style",
               "border-collapse", "border-spacing", "border-radius", "width", "height", "max-width", "min-width",
               "text-align", "vertical-align", "display", "letter-spacing", "white-space", "text-transform"}
BAD_VALUE = re.compile(r"url\s*\(|expression|javascript|vbscript|[<>\\@]|/\*", re.I)
PLACEHOLDER = re.compile(r"\{([a-z_][a-z0-9_]{0,30})\}")


def _style(v: str) -> str:
    out = []
    for part in v.split(";"):
        if ":" not in part:
            continue
        k, val = (x.strip() for x in part.split(":", 1))
        if k.lower() in STYLE_PROPS and val and not BAD_VALUE.search(val) and len(val) < 120:
            out.append(f"{k.lower()}:{val}")
    return ";".join(out)


def _url(v: str, image: bool = False) -> str:
    v = v.strip()
    low = v.lower()
    if image:
        return v if low.startswith("https://") else ""
    if low.startswith("tel:"):
        return "tel:" + re.sub(r"[^0-9+]", "", v[4:]) if re.search(r"\d", v) else ""
    if low.startswith(("https://", "http://", "mailto:")):
        return v
    return ""


class _Cleaner(HTMLParser):
    def __init__(self, fill, keep: bool = False):
        super().__init__(convert_charrefs=True)
        self.fill, self.keep, self.out, self.stack, self.drop = fill, keep, [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in DROP_WITH_CONTENT:
            self.drop += 1
            return
        if self.drop or tag not in TAGS:
            return
        kept = []
        for k, v in attrs:
            k = (k or "").lower()
            if k not in ATTRS or v is None or k.startswith("on"):
                continue
            v = self.fill(v, attr=True)
            if k == "style":
                v = _style(v)
            elif k in ("href", "src"):
                if self.keep and PLACEHOLDER.search(v):
                    # Kept for later, when the person's values fill it in and it's checked again: "{photo}",
                    # "mailto:{email}", "tel:{phone}".
                    probe = "https://placeholder.test/" if v.strip().startswith("{") else PLACEHOLDER.sub("1", v)
                    v = v.strip() if _url(probe, image=k == "src") else ""
                else:
                    v = _url(v, image=k == "src")
            elif k == "target":
                v = "_blank" if v == "_blank" else ""
            elif BAD_VALUE.search(v):
                v = ""
            if v:
                kept.append(f'{k}="{html.escape(v, quote=True)}"')
        if tag == "img" and not any(a.startswith("src=") for a in kept):
            return                     # an image with no address (a person with no photo, say) isn't shown at all
        self.out.append(f"<{tag}{(' ' + ' '.join(kept)) if kept else ''}>")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT:
            self.drop = max(0, self.drop - 1)
            return
        if self.drop or tag not in TAGS or tag in VOID or tag not in self.stack:
            return
        while self.stack:
            t = self.stack.pop()
            self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, data):
        if not self.drop:
            self.out.append(html.escape(self.fill(data), quote=False))

    def result(self) -> str:
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")
        return "".join(self.out)


def sanitize(raw: str, values: dict | None = None) -> str:
    """HTML through the allowlist, with {placeholders} filled in from `values` (escaped like everything else);
    without values, placeholders are kept for later."""
    def fill(text: str, attr: bool = False) -> str:
        if values is None:
            return text
        return PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")) if m.group(1) in values else m.group(0), text)

    c = _Cleaner(fill, keep=values is None)
    c.feed(raw or "")
    c.close()
    return c.result()


# --- Settings ------------------------------------------------------------------------------------------

DEFAULTS = {"font": "sans", "color": "#24272b", "templates": [], "campaigns": [], "fields": [
    {"key": "pronouns", "label": "Pronouns", "hint": "Shown after your name if you fill it in."}]}


def config() -> dict:
    return {**DEFAULTS, **(_store().get(*CONFIG) or {})}


def _hex(v, default="") -> str:
    v = str(v or "").strip()
    return v if re.fullmatch(r"#[0-9a-fA-F]{6}", v) else default


def _clean_block(b: dict) -> dict | None:
    t = b.get("type")
    if t not in BLOCKS:
        return None
    col = {"column": "left" if b.get("column") == "left" else "right"}
    if t == "text":
        return {"type": t, "text": str(b.get("text") or "")[:300], "style": b.get("style") if b.get("style") in STYLES else "normal",
                "color": _hex(b.get("color")), "label": str(b.get("label") or "")[:40], "link": _link_pattern(b.get("link")), **col}
    if t == "photo":
        return {"type": t, "width": max(40, min(300, int(b.get("width") or 120))), "shape": "square" if b.get("shape") == "square" else "round", **col}
    if t == "space":
        return {"type": t, "height": max(2, min(60, int(b.get("height") or 12))), **col}
    if t == "image":
        return {"type": t, "asset": str(b.get("asset") or "")[:40], "width": max(16, min(600, int(b.get("width") or 120))),
                "link": _link_pattern(b.get("link")), "alt": str(b.get("alt") or "")[:120], **col}
    if t == "links":
        items = []
        for it in (b.get("items") or [])[:12]:
            label, url = str(it.get("label") or "")[:60], str(it.get("url") or "")[:300]
            if label or url:
                items.append({"label": label, "url": url, "asset": str(it.get("asset") or "")[:40]})
        return {"type": t, "items": items, "size": max(12, min(48, int(b.get("size") or 20))), **col}
    if t == "html":
        return {"type": t, "html": sanitize(str(b.get("html") or "")[:20000]), **col}
    return {"type": t, **col}


def _link_pattern(v) -> str:
    """A link that may use fields ("mailto:{email}", "tel:{phone}", "https://..."), checked again once filled in."""
    v = str(v or "").strip()[:300]
    if not v:
        return ""
    return v if _url(PLACEHOLDER.sub("1", v)) else ""


def save(body: dict, by: str) -> dict:
    cfg = config()
    if "font" in body and body["font"] in FONTS:
        cfg["font"] = body["font"]
    if "color" in body:
        cfg["color"] = _hex(body["color"], cfg["color"])
    if "templates" in body:
        out = []
        for t in (body.get("templates") or [])[:20]:
            aud = t.get("audience") or {}
            out.append({"id": str(t.get("id") or new_id()[:12])[:40], "name": str(t.get("name") or "Template")[:80],
                        "audience": {"kinds": [k for k in aud.get("kinds") or [] if k in ("staff", "student")],
                                     "units": [u.strip()[:120] for u in aud.get("units") or [] if str(u).strip().startswith("/")][:10],
                                     "departments": [d.strip()[:80] for d in aud.get("departments") or [] if str(d).strip()][:20]},
                        "layout": t.get("layout") if t.get("layout") in LAYOUTS else "stacked",
                        "divider": _hex(t.get("divider")), "link_color": _hex(t.get("link_color"), "#1155cc"),
                        "blocks": [x for x in (_clean_block(b) for b in (t.get("blocks") or [])[:40]) if x]})
        cfg["templates"] = out
    if "campaigns" in body:
        out = []
        for c in (body.get("campaigns") or [])[:20]:
            start, end = str(c.get("start") or "")[:10], str(c.get("end") or "")[:10]
            for d in (start, end):
                if d:
                    try:
                        date.fromisoformat(d)
                    except ValueError:
                        raise SignatureError("Give campaign dates like 2027-09-01.") from None
            out.append({"id": str(c.get("id") or new_id()[:12])[:40], "name": str(c.get("name") or "Campaign")[:80],
                        "asset": str(c.get("asset") or "")[:40], "link": _url(str(c.get("link") or "")),
                        "alt": str(c.get("alt") or "")[:120], "start": start, "end": end,
                        "templates": [str(x)[:40] for x in c.get("templates") or []][:20]})
        cfg["campaigns"] = out
    if "fields" in body:
        out, seen = [], set(DIRECTORY_FIELDS) | set(PHOTO_FIELDS)
        for f in (body.get("fields") or [])[:12]:
            key = re.sub(r"[^a-z0-9_]", "", str(f.get("key") or f.get("label") or "").lower().replace(" ", "_"))[:30]
            if key and key not in seen and re.fullmatch(r"[a-z_][a-z0-9_]*", key):
                seen.add(key)
                out.append({"key": key, "label": str(f.get("label") or key)[:60], "hint": str(f.get("hint") or "")[:160]})
        cfg["fields"] = out
    _store().put(*CONFIG, cfg)
    ss.record("signatures", "Email signatures: templates, campaigns or fields changed")
    return cfg


# --- Images -------------------------------------------------------------------------------------------


def save_asset(name: str, data: bytes, by: str, person: str = "") -> dict:
    from .branding import sniff

    kind = sniff(data)
    if kind not in ("image/png", "image/jpeg", "image/gif"):
        raise SignatureError("Use a PNG, JPEG or GIF: email clients don't show other kinds in signatures.")
    if len(data) > MAX_ASSET:
        raise SignatureError(f"That image is {len(data) // 1000} KB; keep signature images under {MAX_ASSET // 1000} KB.")
    aid = hashlib.sha256(data).hexdigest()[:16]
    _store().put(ASSETS, aid, {"name": str(name or "image")[:80], "type": kind, "data": base64.b64encode(data).decode(),
                               "at": _now(), "by": by, **({"person": person} if person else {})})
    return {"id": aid, "name": name, "url": asset_url(aid, kind)}


def asset_url(aid: str, kind: str = "image/png") -> str:
    ext = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif"}.get(kind, "png")
    return f"{current_app.config['SETTINGS'].public_url}/signature-assets/{aid}.{ext}"


def assets(people: bool = False) -> list[dict]:
    """The school's signature images (people's photos too, with people=True, for turning ids into addresses)."""
    return sorted(({"id": d["id"], "name": d.get("name", ""), "url": asset_url(d["id"], d.get("type", "image/png")),
                    "path": asset_url(d["id"], d.get("type", "image/png")).split("/signature-assets/", 1)[1]}
                   for d in _store().all(ASSETS) if people or not d.get("person")), key=lambda a: a["name"].lower())


def urls(local: bool = False) -> dict:
    """Every image's address by id: the public one for Gmail, or this app's own (local) for previews."""
    return {a["id"]: ("/signature-assets/" + a["path"]) if local else a["url"] for a in assets(people=True)}


def own(email: str) -> dict:
    """A person's own fields, with their photo's ids under "_photo", as values_for takes them."""
    doc = _store().get(MINE, email) or {}
    return {**(doc.get("values") or {}), "_photo": doc.get("photo") or {}}


def save_photo(email: str, square: bytes, round_: bytes, by: str) -> dict:
    """A person's headshot, cropped in the browser: a square JPEG or PNG and a round PNG with clear corners (so it's
    round in every email client, Outlook included). Replaces their last one."""
    if not square or not round_:
        raise SignatureError("Choose a photo.")
    old = (_store().get(MINE, email) or {}).get("photo") or {}
    sq = save_asset(f"Photo: {email}", square, by, person=email)
    rd = save_asset(f"Photo (round): {email}", round_, by, person=email)
    _set_photo(email, {"square": sq["id"], "round": rd["id"]}, old)
    return {"square": sq["id"], "round": rd["id"]}


def remove_photo(email: str) -> None:
    _set_photo(email, {}, (_store().get(MINE, email) or {}).get("photo") or {})


def _set_photo(email: str, new: dict, old: dict) -> None:
    doc = dict(_store().get(MINE, email) or {})
    doc.pop("id", None)
    _store().put(MINE, email, {**doc, "photo": new, "at": _now()})
    for aid in set(old.values()) - set(new.values()):
        a = _store().get(ASSETS, aid)
        if a and a.get("person") == email:
            _store().delete(ASSETS, aid)


# --- Who gets which, and what it says --------------------------------------------------------------------


def template_for(cfg: dict, kind: str, unit: str, department: str) -> dict | None:
    for t in cfg.get("templates") or []:
        a = t.get("audience") or {}
        if a.get("kinds") and kind not in a["kinds"]:
            continue
        if a.get("units") and not any(unit == u or unit.startswith(u.rstrip("/") + "/") for u in a["units"]):
            continue
        if a.get("departments") and department.lower() not in {d.lower() for d in a["departments"]}:
            continue
        return t
    return None


def campaign_for(cfg: dict, template_id: str, today: date) -> dict | None:
    t = today.isoformat()
    for c in cfg.get("campaigns") or []:
        if (not c["start"] or c["start"] <= t) and (not c["end"] or t <= c["end"]) and (not c["templates"] or template_id in c["templates"]):
            if c.get("asset"):
                return c
    return None


def values_for(person: dict, g: dict, mine: dict, school: str, urls: dict | None = None) -> dict:
    v = {"name": person.get("name", ""), "first": person.get("first", ""), "last": person.get("last", ""),
         "email": person.get("email", ""), "title": g.get("title", ""), "department": g.get("department", ""),
         "phone": g.get("phone", ""), "mobile": g.get("mobile", ""), "school": school}
    v.update({k: str(x)[:200] for k, x in (mine or {}).items() if k not in DIRECTORY_FIELDS and k not in PHOTO_FIELDS and k != "_photo"})
    photo = (mine or {}).get("_photo") or {}
    v["photo"] = (urls or {}).get(photo.get("round", ""), "")
    v["photo_square"] = (urls or {}).get(photo.get("square", ""), "")
    return v


def _linked(inner: str, link: str) -> str:
    return f'<a href="{html.escape(link)}">{inner}</a>' if link else inner


def _asset_src(aid: str, urls: dict) -> str:
    return urls.get(aid, "")


SEPARATORS = r"[,|·•/–—-]"


def _tidy(text: str) -> str:
    """A filled-in line without what an empty field left behind: "Ana ()" → "Ana", "Teacher, · DTS" → "Teacher, DTS"."""
    text = re.sub(r"\(\s*\)|\[\s*\]", "", text)
    text = re.sub(rf"\s*({SEPARATORS})(\s*{SEPARATORS})+", r"\1", text)
    text = re.sub(rf"^\s*{SEPARATORS}\s*|\s*{SEPARATORS}\s*$", "", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def render(t: dict, values: dict, cfg: dict, urls: dict, campaign: dict | None) -> str:
    """A template, filled in, as the HTML Gmail keeps. Blocks whose fields are all empty are left out. Side by side,
    the left column's blocks sit beside the right's, with an optional line between, in a table (what email keeps)."""
    font, color = FONTS.get(cfg.get("font"), FONTS["sans"]), _hex(cfg.get("color"), "#24272b")
    link_color = _hex(t.get("link_color"), "#1155cc")
    columns = t.get("layout") == "columns"
    cols: dict[str, list[str]] = {"left": [], "right": []}

    def sub(text: str) -> str:
        return PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")), text or "")

    def empty(text: str) -> bool:
        used = PLACEHOLDER.findall(text)
        return bool(used) and not any(values.get(k) for k in used)

    def fill(text: str) -> str:
        return html.escape(_tidy(sub(text)))

    for b in t.get("blocks") or []:
        kind, out = b["type"], ""
        if kind == "text":
            value = fill(b["text"])
            if empty(b["text"]) or not value:
                continue
            link = _url(sub(b.get("link") or "")) if b.get("link") and not empty(b["link"]) else ""
            if link:
                value = f'<a href="{html.escape(link)}" style="color:{link_color};text-decoration:none">{value}</a>'
            label = f'<b>{html.escape(b["label"])}</b> ' if b.get("label") else ""
            style = STYLES[b["style"]] + (f";color:{b['color']}" if b.get("color") else "")
            out = f'<div style="{style}">{label}{value}</div>'
        elif kind == "image":
            src = _asset_src(b["asset"], urls)
            if not src:
                continue
            img = f'<img src="{html.escape(src)}" alt="{html.escape(b.get("alt") or "")}" width="{b["width"]}" style="display:block;border:0;width:{b["width"]}px;height:auto">'
            out = f'<div style="padding:4px 0">{_linked(img, _url(sub(b.get("link") or "")))}</div>'
        elif kind == "photo":
            src = values.get("photo_square" if b.get("shape") == "square" else "photo") or ""
            if not src:
                continue
            out = (f'<div style="padding:4px 0"><img src="{html.escape(src)}" alt="{html.escape(values.get("name", ""))}" '
                   f'width="{b["width"]}" height="{b["width"]}" style="display:block;border:0;width:{b["width"]}px;height:{b["width"]}px"></div>')
        elif kind == "links":
            parts = []
            for it in b["items"]:
                url = _url(sub(it["url"]))
                if not url or empty(it["url"]):
                    continue
                src = _asset_src(it.get("asset", ""), urls)
                inner = (f'<img src="{html.escape(src)}" alt="{html.escape(it["label"])}" width="{b["size"]}" height="{b["size"]}" style="border:0;vertical-align:middle">'
                         if src else html.escape(it["label"]))
                parts.append(f'<a href="{html.escape(url)}" style="color:{link_color};text-decoration:none">{inner}</a>')
            if parts:
                out = f'<div style="padding:4px 0">{"&nbsp;".join(parts)}</div>'
        elif kind == "divider":
            out = '<div style="border-top:1px solid #d9d9d4;margin:6px 0;width:320px"></div>'
        elif kind == "space":
            out = f'<div style="height:{b["height"]}px;line-height:{b["height"]}px;font-size:1px">&nbsp;</div>'
        elif kind == "campaign" and campaign:
            src = _asset_src(campaign["asset"], urls)
            if src:
                img = f'<img src="{html.escape(src)}" alt="{html.escape(campaign.get("alt") or campaign["name"])}" style="display:block;border:0;max-width:480px;height:auto">'
                out = f'<div style="padding:6px 0">{_linked(img, campaign.get("link") or "")}</div>'
        elif kind == "html":
            out = sanitize(b["html"], values)
        if out:
            cols[b.get("column") if columns and b.get("column") == "left" else "right"].append(out)
    left, right = "".join(cols["left"]), "".join(cols["right"])
    if not (left or right):
        return ""
    wrap = f'font-family:{font};color:{color};line-height:1.4'
    if not (columns and left and right):
        return f'<div style="{wrap}">' + left + right + "</div>"
    line = f"border-left:2px solid {t['divider']};" if t.get("divider") else ""
    return (f'<table cellpadding="0" cellspacing="0" border="0" style="border-collapse:collapse;{wrap}"><tr>'
            f'<td valign="middle" align="center" style="padding:0 18px 0 0;vertical-align:middle;text-align:center">{left}</td>'
            f'<td valign="top" style="{line}padding:0 0 0 18px;vertical-align:top">{right}</td></tr></table>')


def for_person(person: dict, g: dict, cfg: dict | None = None, today: date | None = None, school: str = "",
               mine: dict | None = None, urls: dict | None = None) -> str:
    """The signature a person should have now, or "" when no template fits them."""
    cfg = cfg or config()
    t = template_for(cfg, person.get("kind", ""), g.get("unit", ""), g.get("department", ""))
    if not t:
        return ""
    if mine is None:
        mine = own(person.get("email", ""))
    if urls is None:
        urls = globals()["urls"]()
    return render(t, values_for(person, g, mine, school, urls), cfg, urls, campaign_for(cfg, t["id"], today or _today()))


def designed() -> bool:
    try:
        return bool(config().get("templates"))
    except StoreError:
        return False


# --- Access and routes ----------------------------------------------------------------------------------


def can_manage() -> bool:
    return bool(session.get("user") and session.get("desk") and not session.get("student")
                and (ss.is_admin() or ss.my_id() in ss.editor_ids(LIST)))


def _my_email() -> str:
    return str((session.get("user") or {}).get("email") or "").lower()


def _guard(write=False, manage=True):
    from .desk import _csrf_ok

    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return jsonify({"error": "forbidden", "message": "Open Insights from Canvas first."}), 403
    if manage and not can_manage():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for email signatures."}), 403
    if write and not _csrf_ok():
        return jsonify({"error": "csrf", "message": "Reload the page and try again."}), 400
    return None


def _people() -> list[dict]:
    """People to preview as: Account changes' people with an email (staff first)."""
    from . import lifecycle

    try:
        rows = [{"email": d["id"], "name": d.get("name", ""), "kind": d.get("kind", "")} for d in _store().all(lifecycle.PEOPLE)
                if d.get("first_seen") and not d.get("missing_since")]
    except StoreError:
        rows = []
    return sorted(rows, key=lambda p: (p["kind"] != "staff", p["name"].lower()))[:400]


def _view() -> dict:
    cfg = config()
    return {"config": cfg, "assets": assets(), "people": _people(), "fonts": list(FONTS), "styles": list(STYLES),
            "directory_fields": list(DIRECTORY_FIELDS), "admin": ss.is_admin()}


@bp.route("/signatures")
def page():
    from . import spa

    if not can_manage():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for email signatures."}), 403
    return spa.page("signatures", "Email signatures") or ("", 404)


@bp.route("/api/signatures", methods=["GET", "POST"])
def api():
    refused = _guard(write=request.method == "POST")
    if refused:
        return refused
    if request.method == "GET":
        return jsonify(_view())
    try:
        save(request.get_json(silent=True) or {}, (session.get("user") or {}).get("name", ""))
    except SignatureError as e:
        return jsonify({"error": "signatures", "message": e.message}), e.status
    return jsonify(_view())


@bp.route("/api/signatures/assets", methods=["POST"])
def upload():
    refused = _guard(write=True)
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    if body.get("remove"):
        doc = _store().get(ASSETS, str(body["remove"])[:40])
        if doc and not doc.get("person"):          # people's photos go with their photo, not from here
            _store().delete(ASSETS, doc["id"])
        return jsonify(_view())
    try:
        data = _data(body.get("data"))
        save_asset(str(body.get("name") or "image"), data, (session.get("user") or {}).get("name", ""))
    except (ValueError, TypeError):
        return jsonify({"error": "signatures", "message": "That file didn't arrive whole. Try again."}), 400
    except SignatureError as e:
        return jsonify({"error": "signatures", "message": e.message}), e.status
    return jsonify(_view())


def _data(v) -> bytes:
    raw = str(v or "")
    raw = raw.split(",", 1)[1] if raw.startswith("data:") else raw
    return base64.b64decode(raw, validate=True)


@bp.route("/signature-assets/<aid>.<ext>")
def asset(aid, ext):
    """Signature images: public, because email clients load them without signing in."""
    doc = _store().get(ASSETS, re.sub(r"[^a-f0-9]", "", aid)[:16]) if re.fullmatch(r"[a-f0-9]{16}", aid) else None
    if not doc:
        return Response("Not found", status=404, mimetype="text/plain")
    resp = Response(base64.b64decode(doc["data"]), mimetype=doc["type"])
    resp.headers["Cache-Control"] = "public, max-age=604800, immutable"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    resp.headers["Cross-Origin-Resource-Policy"] = "cross-origin"
    return resp


def _directory_person(email: str) -> tuple[dict, dict]:
    """A person and their Google directory record, for a preview (the record is read now, or left empty)."""
    from . import lifecycle

    d = _store().get(lifecycle.PEOPLE, email) or {}
    name = d.get("name") or ((session.get("user") or {}).get("name", "") if email == _my_email() else "")
    person = {"email": email, "name": name, "first": name.split(" ")[0] if name else "",
              "last": " ".join(name.split(" ")[1:]), "kind": d.get("kind") or "staff"}
    g = {}
    cfg = lifecycle.config()
    if cfg.get("google_on") and cfg.get("google_admin"):
        try:
            from .directory import Google

            g = Google(cfg["google_admin"]).user(email)
        except Exception as e:  # noqa: BLE001 - the preview still shows, without directory details
            current_app.logger.info("signatures: no directory record for preview: %s", e)
    if not person["name"] and g.get("name"):
        parts = g["name"].split(" ")
        person.update(name=g["name"], first=parts[0], last=" ".join(parts[1:]))
    return person, g


@bp.route("/api/signatures/preview")
def preview():
    """A template (or the person's own signature) as a sandboxed page: inline styles for the email look, nothing
    else; shown in an iframe."""
    if not (session.get("user") and session.get("desk")) or session.get("student"):
        return Response("Open Insights from Canvas first.", status=403, mimetype="text/plain")
    email = str(request.args.get("email") or _my_email()).lower()[:200]
    if email != _my_email() and not can_manage():
        return Response("For Insights admins and the people named for email signatures.", status=403, mimetype="text/plain")
    cfg = config()
    person, g = _directory_person(email)
    tid = request.args.get("template")
    t = next((x for x in cfg["templates"] if x["id"] == tid), None) if tid else template_for(cfg, person["kind"], g.get("unit", ""), g.get("department", ""))
    # Images from this address here (Gmail gets the public one), so the preview shows whatever address it's opened at.
    here = urls(local=True)
    body = render(t, values_for(person, g, own(email), ss.school().name, here), cfg, here, campaign_for(cfg, t["id"], _today())) if t else ""
    doc = ("<!doctype html><html><head><meta charset='utf-8'></head><body style='margin:12px;background:#fff'>"
           + (body or f"<p style='font:13px Arial;color:#777'>{'Nothing to show: every field this template uses is empty for this person.' if t else 'No template fits this person.'}</p>")
           + "</body></html>")
    resp = Response(doc, mimetype="text/html")
    resp.headers["Content-Security-Policy"] = "default-src 'none'; img-src https: 'self'; style-src 'unsafe-inline'; sandbox"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.route("/api/signatures/me", methods=["GET", "POST"])
def me():
    """A person's own fields (pronouns, office hours...), for their signature."""
    refused = _guard(write=request.method == "POST", manage=False)
    if refused:
        return refused
    email = _my_email()
    if not email:
        return jsonify({"error": "signatures", "message": "Insights doesn't know your email."}), 409
    cfg = config()
    keys = {f["key"] for f in cfg["fields"]}
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        values = {k: str(v or "").strip()[:200] for k, v in (body.get("values") or {}).items() if k in keys}
        doc = dict(_store().get(MINE, email) or {})
        doc.pop("id", None)
        _store().put(MINE, email, {**doc, "values": values, "at": _now()})
    return jsonify(_mine_view(email, cfg))


def _mine_view(email: str, cfg: dict) -> dict:
    doc = _store().get(MINE, email) or {}
    here = urls(local=True)
    photo = doc.get("photo") or {}
    return {"fields": cfg["fields"], "values": doc.get("values") or {}, "designed": bool(cfg["templates"]),
            "photo": here.get(photo.get("round", ""), ""), "uses_photo": _uses_photo(cfg)}


def _uses_photo(cfg: dict) -> bool:
    return any(b["type"] == "photo" or (b["type"] == "html" and "{photo" in b.get("html", ""))
               for t in cfg.get("templates") or [] for b in t.get("blocks") or [])


@bp.route("/api/signatures/photo", methods=["GET", "POST"])
def photo():
    """A headshot for a person's signature: their own, or anyone's for those who manage signatures. The browser
    sends it already cropped: {"square": data URL, "round": data URL} or {"remove": true}; "email" for someone else."""
    refused = _guard(write=request.method == "POST", manage=False)
    if refused:
        return refused
    body = (request.get_json(silent=True) or {}) if request.method == "POST" else {"email": request.args.get("email")}
    me = _my_email()
    email = str(body.get("email") or me).strip().lower()[:200]
    if email != me and not can_manage():
        return jsonify({"error": "forbidden", "message": "For Insights admins and the people named for email signatures."}), 403
    if not email or "@" not in email:
        return jsonify({"error": "signatures", "message": "Say whose photo this is."}), 400
    if request.method == "GET":
        return jsonify({**_mine_view(email, config()), "email": email})
    try:
        if body.get("remove"):
            remove_photo(email)
            if email != me:
                ss.record("signatures", f"Email signatures: took out {email}'s photo")
        else:
            save_photo(email, _data(body.get("square")), _data(body.get("round")), me)
            if email != me:
                ss.record("signatures", f"Email signatures: set {email}'s photo")
    except (ValueError, TypeError):
        return jsonify({"error": "signatures", "message": "That photo didn't arrive whole. Try again."}), 400
    except SignatureError as e:
        return jsonify({"error": "signatures", "message": e.message}), e.status
    view = _mine_view(email, config())
    return jsonify({**view, "email": email})
