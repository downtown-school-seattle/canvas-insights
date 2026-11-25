"""Managing differentiation tags across the school, from Student support.

Canvas is the only store. A tag is matched across courses by its tag set and
name ("Accommodations" > "Extended time"), so the same tag in six courses is
treated as one school-wide tag. Changes are made in Canvas as the signed-in
person, course by course; Canvas decides whether they may (its "Manage
differentiation tags" permission), and each course reports its own result.
"""

from __future__ import annotations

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


def catalog(school) -> list[dict]:
    """Every tag in the school: which courses have it and, for each student
    who has it anywhere, which of their courses they have it in."""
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
            theirs = [c["course_id"] for c in rec["courses"]]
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


def student_grid(school, student_id: int) -> dict:
    """One student's tags, course by course."""
    rec = school.students[student_id]
    courses = [{"course_id": c["course_id"], "name": c["name"]} for c in rec["courses"]]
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


def clean_name(text) -> str:
    text = " ".join(str(text or "").split())
    return text[:MAX_NAME]
