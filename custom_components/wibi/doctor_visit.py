"""Pupil and teacher selection for parent notices."""


def current_pupils(inventory, application_type):
    """Select named pupils from the parent's active WiBi inventory."""
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "first_name": (item.get("firstName") or "").strip()
            or item["name"].split()[0],
            "class_id": item["schoolClassId"],
            "class_name": item.get("schoolClassName", ""),
            "school_id": item["schoolId"],
        }
        for item in inventory
        if item.get("itemType") == "Pupil"
        and item.get("applicationType") in (None, application_type)
        and item.get("isActive") is True
        and all(item.get(key) for key in ("id", "name", "schoolClassId", "schoolId"))
        and item["name"].strip()
    ]


def select_pupil(pupils, pupil_id=None, class_id=None):
    """Only default the pupil when the selection is unambiguous."""
    matches = [
        pupil
        for pupil in pupils
        if (pupil_id is None or pupil["id"] == pupil_id)
        and (class_id is None or pupil["class_id"] == class_id)
    ]
    if len(matches) != 1 or (len(pupils) > 1 and pupil_id is None):
        raise ValueError("Select a child and current class from the WiBi roster.")
    return matches[0]


def active_teachers(roster):
    """Use the class teacher IDs, distinct from login user IDs."""
    teachers = {}
    for teacher in roster:
        if (
            teacher.get("isActive") is False
            or teacher.get("deleted")
            or teacher.get("teacherRole") == "CoTeacherHidden"
        ):
            continue
        teacher_id = teacher.get("teacherId")
        name = " ".join(
            filter(None, (teacher.get("firstName"), teacher.get("lastName")))
        )
        if not teacher_id or not name.strip():
            raise ValueError("WiBi returned a class teacher without an ID or name.")
        teachers[teacher_id] = {"id": teacher_id, "name": name}
    return sorted(teachers.values(), key=lambda t: t["name"].casefold())


def selected_teachers(teachers, selection):
    available = [t["id"] for t in teachers]
    ids = available if selection is None else list(dict.fromkeys(selection))
    if not ids or not set(ids).issubset(available):
        raise ValueError(
            "Select at least one current teacher. Reload the class roster."
        )
    return ids
