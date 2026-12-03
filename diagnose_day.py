#!/usr/bin/env python3
"""
Diagnostic: prints every raw lesson field EduPage returns for a single
day, to see why a day (e.g. a school event) shows up wrong in
timetable.ics (generic title, missing periods). Only prints schedule data,
never your password — but it does include teacher names, so don't paste it
publicly without removing them.

Usage:
    python3 diagnose_day.py 2027-01-15
"""

import os
import sys
from datetime import date

from edupage_api import Edupage

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and not value:
        print(f"ERROR: missing required environment variable {name}", file=sys.stderr)
        sys.exit(1)
    return value


def main():
    if len(sys.argv) != 2:
        print("Usage: python3 diagnose_day.py YYYY-MM-DD", file=sys.stderr)
        sys.exit(1)
    target_day = date.fromisoformat(sys.argv[1])

    subdomain = env("EDUPAGE_SUBDOMAIN", required=True)
    username = env("EDUPAGE_USERNAME", required=True)
    password = env("EDUPAGE_PASSWORD", required=True)
    child_id = env("EDUPAGE_CHILD_ID")

    edupage = Edupage()
    result = edupage.login(username, password, subdomain)
    if result is not None:
        print("ERROR: 2FA required, this diagnostic doesn't handle it.", file=sys.stderr)
        sys.exit(1)

    students = edupage.get_students() or []
    target_child = None
    if child_id:
        for student in students:
            if str(getattr(student, "person_id", "")) == str(child_id):
                target_child = student
                break
    if target_child is None and students:
        target_child = students[0]
    if target_child is None:
        print("ERROR: no child found.", file=sys.stderr)
        sys.exit(1)
    edupage.switch_to_child(target_child)

    timetable = edupage.get_timetable(target_child, target_day)
    if not timetable or not timetable.lessons:
        print(f"No lessons returned for {target_day.isoformat()}.")
        return

    print(f"=== {len(timetable.lessons)} lesson(s) on {target_day.isoformat()} ===")
    for i, lesson in enumerate(timetable.lessons, 1):
        print(f"\n--- lesson #{i} ---")
        print("period:", lesson.period)
        print("start_time:", lesson.start_time)
        print("end_time:", lesson.end_time)
        print("duration:", lesson.duration)
        print("subject:", lesson.subject)
        print("subject.name:", getattr(lesson.subject, "name", None))
        print("curriculum:", lesson.curriculum)
        print("is_cancelled:", lesson.is_cancelled)
        print("is_event:", lesson.is_event)
        print("teachers:", [getattr(t, "name", t) for t in (lesson.teachers or [])])
        print("classrooms:", [getattr(r, "name", r) for r in (lesson.classrooms or [])])
        print("classes:", lesson.classes)
        print("groups:", lesson.groups)


if __name__ == "__main__":
    main()
