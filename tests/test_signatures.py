"""Email signatures: the allowlist every template passes, who gets which template, campaigns on dates, people's
own fields, public images, the sandboxed preview, and Account changes setting them on every address."""

import base64
from datetime import date

from insights import lifecycle as lc
from insights import signatures as sg

from .fake_canvas import TEACHER_ID
from .fake_directory import FakeWorkspace
from .test_blackbaud import admin, bbapp  # noqa: F401
from .test_curriculum import INSTRUCTOR_ROLE
from .test_desk import Person
from .test_lifecycle import person
from .test_workspace import _setup, google  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_pasted_html_keeps_formatting_and_loses_anything_that_could_run():
    raw = ('<table onclick="x()"><tr><td style="color:#123456;background:url(javascript:alert(1));font-size:12px">'
           '<b>{name}</b> <script>alert(1)</script><a href="javascript:alert(1)">bad</a> <a href="https://dts.org" target="_top">ok</a>'
           '<img src="http://plain.test/x.png"><img src="https://cdn.test/logo.png" onerror="x()"><style>body{}</style></td></tr>'
           '<!-- note --><iframe src="https://evil"></iframe></table>')
    out = sg.sanitize(raw)
    assert "<script" not in out and "alert" not in out and "onclick" not in out and "onerror" not in out
    assert "<iframe" not in out and "<style" not in out and "note" not in out and "url(" not in out
    assert 'style="color:#123456;font-size:12px"' in out and '<a href="https://dts.org">ok</a>' in out
    assert 'src="http://plain.test' not in out and 'src="https://cdn.test/logo.png"' in out
    assert "{name}" in out                                     # kept for later
    filled = sg.sanitize(out, {"name": 'Ana <img src=x onerror=1> "A"'})
    assert "&lt;img" in filled and "<img src=x" not in filled


def _cfg():
    return {**sg.DEFAULTS, "templates": [
        {"id": "fac", "name": "Faculty", "audience": {"kinds": ["staff"], "units": ["/Staff/Faculty"], "departments": []},
         "blocks": [{"type": "text", "text": "{name} ({pronouns})", "style": "name", "color": ""},
                    {"type": "text", "text": "{title}", "style": "title", "color": ""},
                    {"type": "image", "asset": "a1", "width": 120, "link": "https://dts.org", "alt": "DTS"},
                    {"type": "links", "items": [{"label": "Call", "url": "tel:{phone}", "asset": ""}], "size": 20},
                    {"type": "campaign"}]},
        {"id": "staff", "name": "Staff", "audience": {"kinds": ["staff"], "units": [], "departments": []},
         "blocks": [{"type": "text", "text": "{name}", "style": "name", "color": ""}]}],
        "campaigns": [{"id": "c1", "name": "Open house", "asset": "a2", "link": "https://dts.org/open", "alt": "Open house",
                       "start": "2027-10-01", "end": "2027-10-31", "templates": ["fac"]}]}


def test_the_first_template_that_fits_with_its_campaign_on_its_dates():
    cfg = _cfg()
    assert sg.template_for(cfg, "staff", "/Staff/Faculty/Math", "")["id"] == "fac"
    assert sg.template_for(cfg, "staff", "/Staff/Office", "")["id"] == "staff"
    assert sg.template_for(cfg, "student", "/Students", "") is None
    urls = {"a1": "https://i.test/a1.png", "a2": "https://i.test/a2.png"}
    p = {"name": "Tara Teacher", "email": "tara@school.test", "kind": "staff"}
    g = {"unit": "/Staff/Faculty", "title": "", "phone": "555 0100"}
    out = sg.for_person(p, g, cfg, date(2027, 10, 5), "DTS", mine={"pronouns": "she/her"}, urls=urls)
    assert "Tara Teacher (she/her)" in out and "a2.png" in out and 'href="tel:5550100"' in out
    assert out.count("<div style=") == 5                         # the empty {title} line is left out
    later = sg.for_person(p, g, cfg, date(2027, 11, 5), "DTS", mine={}, urls=urls)
    assert "a2.png" not in later and ">Tara Teacher</div>" in later      # campaign over; no empty brackets
    assert sg._tidy("Teacher, , · DTS") == "Teacher, DTS" and sg._tidy("· Math ·") == "Math"


def test_designing_uploading_previewing_and_people_filling_in_their_own(bbapp, fake, admin):  # noqa: F811
    r = admin.post("/api/signatures/assets", {"name": "Logo", "data": "data:image/png;base64," + base64.b64encode(PNG).decode()})
    aid = r.get_json()["assets"][0]["id"]
    assert admin.post("/api/signatures/assets", {"name": "x", "data": base64.b64encode(b"<svg/>").decode()}).status_code == 400
    served = admin.get(f"/signature-assets/{aid}.png")
    assert served.status_code == 200 and served.data == PNG and "public" in served.headers["Cache-Control"]
    cfg = _cfg()
    cfg["templates"][0]["blocks"][2]["asset"] = aid
    cfg["templates"].append({"id": "x", "name": "Pasted", "audience": {"kinds": ["student"]},
                             "blocks": [{"type": "html", "html": "<b>{name}</b><script>x</script>"}]})
    d = admin.post("/api/signatures", {"templates": cfg["templates"], "campaigns": cfg["campaigns"],
                                       "fields": [{"label": "Pronouns", "hint": "after your name"}, {"label": "name"}]}).get_json()
    assert d["config"]["templates"][2]["blocks"][0]["html"] == "<b>{name}</b>"            # cleaned when saved
    assert [f["key"] for f in d["config"]["fields"]] == ["pronouns"]                       # {name} is the directory's
    assert admin.post("/api/signatures", {"campaigns": [{"name": "x", "start": "soon"}]}).status_code == 400
    # A person fills in their own fields and sees their own signature; only managers see anyone's.
    assert admin.post("/api/signatures/me", {"values": {"pronouns": "they/them", "salary": "x"}}).get_json()["values"] == {"pronouns": "they/them"}
    pv = admin.get("/api/signatures/preview?template=fac")
    assert pv.status_code == 200 and "sandbox" in pv.headers["Content-Security-Policy"] and "script" not in pv.headers["Content-Security-Policy"]
    teacher = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert teacher.get("/api/signatures").status_code == 403
    assert teacher.get("/api/signatures/preview?email=head@school.test").status_code == 403
    assert teacher.get("/api/signatures/me").status_code == 200


def test_a_preview_reads_only_that_persons_google_record(bbapp, fake, admin, google, monkeypatch):  # noqa: F811
    fg, ws = google
    _setup(admin, monkeypatch, [person("Old", "Hand", kind="staff", email="old@school.test")], signatures_on=True)
    fg.users["old@school.test"].setdefault("organizations", [{"title": "Science teacher", "primary": True}])
    admin.post("/api/signatures", {"templates": _cfg()["templates"]})
    out = admin.get("/api/signatures/preview?template=staff&email=old@school.test")
    assert out.status_code == 200 and "Old Hand" in out.get_data(as_text=True)
    assert admin.get("/api/signatures/preview?template=staff&email=nobody@school.test").status_code == 200


def test_account_changes_sets_designed_signatures_on_every_address(bbapp, fake, admin, google, monkeypatch):  # noqa: F811
    fg, ws = google
    ws.aliases["old@school.test"] = ["principal@school.test"]
    fg.users["old@school.test"]["orgUnitPath"] = "/Staff/Faculty"
    admin.post("/api/signatures", {"templates": _cfg()["templates"]})
    _setup(admin, monkeypatch, [person("Old", "Hand", kind="staff", email="old@school.test")], signatures_on=True)
    plan = admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]
    sig = next(a for a in plan["actions"] if a["verb"] == "signature")
    assert "Old Hand" in sig["html"]
    assert admin.post("/api/lifecycle/apply", {"ids": [sig["id"]]}).get_json()["done"] == 1
    assert set(ws.signatures) == {"old@school.test", "principal@school.test"}
    assert not [a for a in admin.post("/api/lifecycle", {"check": True}).get_json()["plan"]["actions"] if a["verb"] == "signature"]


def _dts_template():
    """The Downtown School's Signature Satori layout: photo and logo on the left, a line, then name, title, labelled
    links, the school's address and social icons on the right."""
    return {"id": "dts", "name": "Faculty", "layout": "columns", "divider": "#d0d0d0", "link_color": "#1a73e8",
            "audience": {"kinds": ["staff"]},
            "blocks": [{"type": "photo", "column": "left", "width": 120, "shape": "round"},
                       {"type": "image", "column": "left", "asset": "logo", "width": 140, "alt": "The Downtown School"},
                       {"type": "text", "text": "{name} ({pronouns})", "style": "name", "color": "#f59e0b"},
                       {"type": "text", "text": "{title}", "style": "title"},
                       {"type": "space", "height": 8},
                       {"type": "text", "label": "Email:", "text": "{email}", "link": "mailto:{email}", "style": "normal"},
                       {"type": "text", "label": "Phone:", "text": "{phone}", "link": "tel:{phone}", "style": "normal"},
                       {"type": "text", "label": "Mobile:", "text": "{mobile}", "link": "tel:{mobile}", "style": "normal"},
                       {"type": "space", "height": 24},
                       {"type": "text", "text": "The Downtown School", "style": "bold"},
                       {"type": "text", "text": "downtownschoolseattle.org", "link": "https://downtownschoolseattle.org"},
                       {"type": "links", "size": 24, "items": [{"label": "Facebook", "url": "https://facebook.com/x", "asset": "fb"}]},
                       {"type": "text", "label": "Bad:", "text": "x", "link": "javascript:{email}"}]}


def test_side_by_side_with_a_photo_labels_and_links():
    saved_blocks = [sg._clean_block(b) for b in _dts_template()["blocks"]]
    assert saved_blocks[-1]["link"] == ""                                  # only https, mailto and tel links
    t = {**_dts_template(), "blocks": saved_blocks}
    cfg = {**sg.DEFAULTS, "templates": [t]}
    urls = {"logo": "https://i.test/logo.png", "fb": "https://i.test/fb.png", "p1": "https://i.test/round.png"}
    p = {"name": "Hudson Harper", "email": "hudson.harper@school.test", "kind": "staff"}
    g = {"title": "Assistant Head of School", "phone": "(206)-717-2854", "mobile": ""}
    out = sg.render(t, sg.values_for(p, g, {"pronouns": "he/him", "_photo": {"round": "p1"}}, "DTS", urls), cfg, urls, None)
    left, right = out.split("</td>", 1)
    assert "round.png" in left and "logo.png" in left and "(he/him)" not in left
    assert "border-left:2px solid #d0d0d0" in right
    assert 'color:#f59e0b">Hudson Harper (he/him)' in right
    assert '<b>Email:</b> <a href="mailto:hudson.harper@school.test" style="color:#1a73e8' in right
    assert 'href="tel:2067172854"' in right and "Mobile:" not in right     # no mobile: the line goes
    assert "height:24px" in right and "fb.png" in right
    # No photo: the left column keeps the logo; stacked when one side is empty.
    nophoto = sg.render(t, sg.values_for(p, g, {}, "DTS", urls), cfg, urls, None)
    assert "round.png" not in nophoto and "logo.png" in nophoto


def test_pasted_html_keeps_field_links_and_drops_missing_photos():
    raw = '<img src="{photo}" width="120"><a href="mailto:{email}">{email}</a><a href="java{x}script:1">x</a>'
    kept = sg.sanitize(raw)
    assert 'src="{photo}"' in kept and 'href="mailto:{email}"' in kept and "script" not in kept
    filled = sg.sanitize(kept, {"photo": "https://i.test/p.png", "email": "a@school.test"})
    assert 'src="https://i.test/p.png"' in filled and 'href="mailto:a@school.test"' in filled
    assert "<img" not in sg.sanitize(kept, {"photo": "", "email": "a@school.test"})


ROUND = PNG + b"r"


def test_people_set_their_own_photo_and_managers_set_anyones(bbapp, fake, admin):  # noqa: F811
    b64 = lambda b: "data:image/png;base64," + base64.b64encode(b).decode()  # noqa: E731
    admin.post("/api/signatures", {"templates": [_dts_template()]})
    r = admin.post("/api/signatures/photo", {"square": b64(PNG), "round": b64(ROUND)}).get_json()
    assert r["photo"].startswith("/signature-assets/") and r["uses_photo"]
    assert admin.get("/api/signatures").get_json()["assets"] == []        # photos aren't among the school's images
    assert admin.get(r["photo"]).data == ROUND
    pv = admin.get("/api/signatures/preview?template=dts").get_data(as_text=True)
    assert r["photo"] in pv
    # Fields saved later keep the photo; a new photo replaces the old one's images.
    admin.post("/api/signatures/me", {"values": {"pronouns": "he/him"}})
    assert admin.get("/api/signatures/me").get_json()["photo"] == r["photo"]
    r2 = admin.post("/api/signatures/photo", {"square": b64(PNG + b"2"), "round": b64(ROUND + b"2")}).get_json()
    assert admin.get(r["photo"]).status_code == 404 and admin.get(r2["photo"]).status_code == 200
    assert admin.post("/api/signatures/photo", {"email": "dean@school.test", "square": b64(PNG), "round": b64(ROUND)}).status_code == 200
    teacher = Person(bbapp, fake, 2003, INSTRUCTOR_ROLE, "dean@school.test", "Dana Dean")
    assert teacher.get("/api/signatures/me").get_json()["photo"]
    assert teacher.post("/api/signatures/photo", {"email": "head@school.test", "remove": True}).status_code == 403
    assert teacher.post("/api/signatures/photo", {"remove": True}).get_json()["photo"] == ""
    assert admin.post("/api/signatures/photo", {"square": "nope!", "round": "x"}).status_code == 400
