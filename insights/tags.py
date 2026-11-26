"""Managing differentiation tags across the school, from Student support.

Canvas is the only store. A tag is matched across courses by its tag set and
name ("Accommodations" > "Extended time"), so the same tag in six courses is
treated as one school-wide tag. Changes are made in Canvas as the signed-in
person, course by course; Canvas decides whether they may (its "Manage
differentiation tags" permission), and each course reports its own result.
"""

from __future__ import annotations

import re

from .canvas import CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError

MAX_NAME = 255


def _norm(text: str) -> str:
    return " ".join((text or "").split()).lower()


def tag_key(set_name: str, name: str) -> str:
    """The same tag in different courses has the same key. A single tag is
    stored with its own name as the set name, so the set is dropped then."""
    s, n = _norm(set_name), _norm(name)
    return n if not s or s == n else f"{s} › {n}"


def label(set_name: str, name: str) -> str:
    s, n = " ".join((set_name or "").split()), " ".join((name or "").split())
    return n if not s or _norm(s) == _norm(n) else f"{s}: {n}"


def _entries(school, course_id: int) -> list[dict]:
    return school.course_tags.setdefault(course_id, [])


def _find(school, course_id: int, key: str) -> dict | None:
    return next((t for t in _entries(school, course_id) if tag_key(t["set"], t["name"]) == key), None)


def student_labels(school, student_id: int) -> list[str]:
    rec = school.students[student_id]
    labels = {
        t["label"]
        for c in rec["courses"]
        for t in _entries(school, c["course_id"])
        if student_id in t["members"]
    }
    return sorted(labels, key=str.lower)


def refresh_student(school, student_id: int) -> None:
    school.students[student_id]["tags"] = set(student_labels(school, student_id))


def needs_tags(school, settings) -> set[int]:
    """The courses where a student's tags are expected: active ones (if the
    school says so) that aren't on the skip list."""
    try:
        skip = re.compile(settings.diff_tags_skip_pattern, re.I) if settings.diff_tags_skip_pattern else None
    except re.error:
        skip = None
    out = set()
    for c in school.courses:
        if settings.diff_tags_active_only and not c.get("active", True):
            continue
        if skip and (skip.search(c.get("name") or "") or skip.search(c.get("code") or "")):
            continue
        out.add(c["id"])
    return out


def why_not_needed(school, settings, course_id: int) -> str:
    c = next((c for c in school.courses if c["id"] == course_id), None)
    if not c or course_id in needs_tags(school, settings):
        return ""
    if settings.diff_tags_active_only and not c.get("active", True):
        return c.get("dates_note") or "Not active"
    return "Doesn't need tags"


def catalog(school, need: set[int] | None = None) -> list[dict]:
    """Every tag in the school: which courses have it and, for each student
    who has it anywhere, which of their courses they have it in. A student
    is only "missing" a tag in courses in ``need`` (every course if None)."""
    names = {c["id"]: c["name"] for c in school.courses}
    tags: dict[str, dict] = {}
    for course_id, entries in school.course_tags.items():
        for t in entries:
            key = tag_key(t["set"], t["name"])
            tag = tags.setdefault(key, {"key": key, "label": t["label"], "set": t["set"], "name": t["name"],
                                        "courses": [], "holders": {}})
            tag["courses"].append(course_id)
            for sid in t["members"]:
                if sid in school.students:
                    tag["holders"].setdefault(sid, []).append(course_id)
    out = []
    for tag in tags.values():
        students = []
        for sid, have in tag["holders"].items():
            rec = school.students[sid]
            theirs = [c["course_id"] for c in rec["courses"] if need is None or c["course_id"] in need]
            students.append({
                "student_id": sid,
                "name": rec["name"],
                "sortable_name": rec["sortable_name"],
                "in": sorted(have, key=lambda c: names.get(c, "").lower()),
                "missing_from": [c for c in theirs if c not in have],
            })
        students.sort(key=lambda s: (-len(s["missing_from"]), s["sortable_name"].lower()))
        out.append({
            "key": tag["key"], "label": tag["label"], "set": tag["set"], "name": tag["name"],
            "course_count": len(tag["courses"]),
            "students": students,
            "gaps": sum(1 for s in students if s["missing_from"]),
        })
    out.sort(key=lambda t: t["label"].lower())
    return out


def student_grid(school, student_id: int, settings=None) -> dict:
    """One student's tags, course by course. Courses that don't need tags
    (ended, not started, or skipped) say why."""
    rec = school.students[student_id]
    courses = [{"course_id": c["course_id"], "name": c["name"],
                "not_needed": why_not_needed(school, settings, c["course_id"]) if settings else ""}
               for c in rec["courses"]]
    courses.sort(key=lambda c: c["name"].lower())
    rows: dict[str, dict] = {}
    for c in courses:
        for t in _entries(school, c["course_id"]):
            if student_id not in t["members"]:
                continue
            key = tag_key(t["set"], t["name"])
            row = rows.setdefault(key, {"key": key, "label": t["label"], "set": t["set"], "name": t["name"], "in": []})
            row["in"].append(c["course_id"])
    return {"courses": courses, "tags": sorted(rows.values(), key=lambda r: r["label"].lower())}


# --- Changing tags in Canvas ------------------------------------------------


def _tag_in_course(client: CanvasClient, school, course_id: int, set_name: str, name: str) -> tuple[dict, bool]:
    """The course's copy of this tag, creating it (and its set) if needed."""
    key = tag_key(set_name, name)
    found = _find(school, course_id, key)
    if found:
        return found, False
    single = not set_name.strip() or _norm(set_name) == _norm(name)
    set_title = name if single else set_name
    # A tag set may exist with no tags yet, so ask Canvas rather than guess.
    sets = client.get_all(f"/courses/{course_id}/group_categories", {"collaboration_state": "non_collaborative"})
    match = next((s for s in sets if _norm(s.get("name", "")) == _norm(set_title) and s.get("non_collaborative") is not False), None)
    if match:
        set_id = match["id"]
    else:
        set_id = client.post(f"/courses/{course_id}/group_categories", {"name": set_title, "non_collaborative": "true"})["id"]
    group = client.post(f"/group_categories/{set_id}/groups", {"name": name})
    entry = {"group_id": group["id"], "set_id": set_id, "set": set_title, "name": name,
             "label": label(set_title, name), "members": set()}
    _entries(school, course_id).append(entry)
    return entry, True


def change(client: CanvasClient, school, student_id: int, set_name: str, name: str,
           add: list[int], remove: list[int]) -> list[dict]:
    """Give the student this tag in ``add`` courses and take it away in
    ``remove`` courses. Returns one result per course; one course failing
    doesn't stop the others. Updates the in-memory copy to match Canvas."""
    rec = school.students[student_id]
    names = {c["course_id"]: c["name"] for c in rec["courses"]}
    results = []
    for course_id, adding in [(c, True) for c in add] + [(c, False) for c in remove]:
        result = {"course_id": course_id, "course": names[course_id], "action": "add" if adding else "remove"}
        try:
            if adding:
                entry, created = _tag_in_course(client, school, course_id, set_name, name)
                client.post(f"/groups/{entry['group_id']}/memberships", {"user_id": student_id})
                entry["members"].add(student_id)
                result.update(ok=True, created=created)
            else:
                entry = _find(school, course_id, tag_key(set_name, name))
                if entry and student_id in entry["members"]:
                    client.delete(f"/groups/{entry['group_id']}/users/{student_id}")
                    entry["members"].discard(student_id)
                result.update(ok=True)
        except CanvasAuthError:
            raise
        except CanvasPermissionError as e:
            result.update(ok=False, message="Canvas didn't allow this. Changing tags needs permission to manage "
                          f"differentiation tags in this course. ({e})")
        except CanvasError as e:
            result.update(ok=False, message=str(e))
        results.append(result)
    refresh_student(school, student_id)
    return results


# --- Changing a tag everywhere ------------------------------------------------


def _where(school, key: str) -> list[tuple[int, dict]]:
    return [(cid, t) for cid, entries in school.course_tags.items() for t in entries if tag_key(t["set"], t["name"]) == key]


def _names(school) -> dict[int, str]:
    return {c["id"]: c["name"] for c in school.courses}


def _refused(e: CanvasPermissionError) -> str:
    return f"Canvas didn't allow this. It needs permission to manage differentiation tags in this course. ({e})"


def _run(school, course_ids, fn) -> list[dict]:
    names = _names(school)
    results = []
    for cid in course_ids:
        result = {"course_id": cid, "course": names.get(cid, str(cid))}
        try:
            result.update(ok=True, **(fn(cid) or {}))
        except CanvasAuthError:
            raise
        except CanvasPermissionError as e:
            result.update(ok=False, message=_refused(e))
        except CanvasError as e:
            result.update(ok=False, message=str(e))
        results.append(result)
    for sid in school.students:
        refresh_student(school, sid)
    return results


def _single(t: dict) -> bool:
    return not t["set"].strip() or _norm(t["set"]) == _norm(t["name"])


def _set_has_others(school, course_id: int, t: dict) -> bool:
    return any(o is not t and o["set_id"] == t["set_id"] for o in _entries(school, course_id))


def rename(client: CanvasClient, school, key: str, new_name: str) -> list[dict]:
    """Rename a tag in every course that has it. A tag that's on its own
    keeps its set named after it. Where a course already has a tag with the
    new name, the students move into that one and the old tag is deleted
    (a merge). Renaming a tag in a set renames only the tag, not the set."""
    where = _where(school, key)

    def one(cid):
        t = next(e for c, e in where if c == cid)
        target_key = tag_key(new_name, new_name) if _single(t) else tag_key(t["set"], new_name)
        target = _find(school, cid, target_key)
        if target is not None and target is not t:
            for sid in sorted(t["members"] - target["members"]):
                client.post(f"/groups/{target['group_id']}/memberships", {"user_id": sid})
                target["members"].add(sid)
            _delete_entry(client, school, cid, t)
            return {"merged": True, "moved": len(t["members"])}
        client.put(f"/groups/{t['group_id']}", {"name": new_name})
        if _single(t) and not _set_has_others(school, cid, t):
            client.put(f"/group_categories/{t['set_id']}", {"name": new_name})
            t["set"] = new_name
        t["name"] = new_name
        t["label"] = label(t["set"], new_name)
        return {"merged": False}

    return _run(school, [c for c, _ in where], one)


def rename_set(client: CanvasClient, school, set_name: str, new_set: str) -> list[dict]:
    """Rename a tag set in every course that has it."""
    norm = _norm(set_name)
    course_sets: dict[int, int] = {}
    for cid, entries in school.course_tags.items():
        for t in entries:
            if not _single(t) and _norm(t["set"]) == norm:
                course_sets[cid] = t["set_id"]

    def one(cid):
        client.put(f"/group_categories/{course_sets[cid]}", {"name": new_set})
        for t in _entries(school, cid):
            if t["set_id"] == course_sets[cid]:
                t["set"] = new_set
                t["label"] = label(new_set, t["name"])

    return _run(school, sorted(course_sets), one)


def _delete_entry(client: CanvasClient, school, cid: int, t: dict) -> None:
    client.delete(f"/groups/{t['group_id']}")
    others = _set_has_others(school, cid, t)
    _entries(school, cid).remove(t)
    if not others:
        # A tag on its own has a set of its own; don't leave it empty.
        try:
            client.delete(f"/group_categories/{t['set_id']}")
        except CanvasPermissionError:
            pass


def delete(client: CanvasClient, school, key: str) -> list[dict]:
    """Delete a tag from every course that has it."""
    where = _where(school, key)

    def one(cid):
        t = next(e for c, e in where if c == cid)
        n = len(t["members"])
        _delete_entry(client, school, cid, t)
        return {"removed_from": n}

    return _run(school, [c for c, _ in where], one)


def create(client: CanvasClient, school, set_name: str, name: str, course_ids) -> list[dict]:
    """Make a tag (and its set) in each of these courses that doesn't have it."""
    def one(cid):
        _, created = _tag_in_course(client, school, cid, set_name, name)
        return {"created": created}

    return _run(school, list(course_ids), one)


def clean_name(text) -> str:
    text = " ".join(str(text or "").split())
    return text[:MAX_NAME]
