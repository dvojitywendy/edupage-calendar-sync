#!/usr/bin/env python3
"""
Diagnostic script — not part of normal operation. Logs in the same way as
edupage_to_ics.py, switches to the child, and then manually (with verbose
output) repeats the steps edupage_api performs inside get_my_timetable(),
to show exactly where and why fetching the timetable fails (e.g. an
IndexError inside the library).

Note: the output includes your children's names and EduPage IDs — don't
paste it publicly (e.g. into a GitHub issue) without removing them.

Usage:
    python3 diagnose_timetable.py
"""

import os
import sys
from datetime import date

from edupage_api import Edupage
from edupage_api.login import Login
from edupage_api.utils import RequestUtil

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
    subdomain = env("EDUPAGE_SUBDOMAIN", required=True)
    username = env("EDUPAGE_USERNAME", required=True)
    password = env("EDUPAGE_PASSWORD", required=True)
    child_id = env("EDUPAGE_CHILD_ID")

    edupage = Edupage()
    result = edupage.login(username, password, subdomain)
    if result is not None:
        print("ERROR: 2FA required, this diagnostic doesn't handle it.", file=sys.stderr)
        sys.exit(1)

    print("=== after login ===")
    print("get_user_id():", repr(edupage.get_user_id()))
    print("data keys:", list((edupage.data or {}).keys()))

    students = edupage.get_students() or []
    print("=== students found ===")
    for s in students:
        print(" -", getattr(s, "person_id", None), getattr(s, "name", None))

    target_child = None
    if child_id:
        for student in students:
            if str(getattr(student, "person_id", "")) == str(child_id):
                target_child = student
                break
    if target_child is None and students:
        target_child = students[0]

    if target_child is None:
        print("ERROR: no child found at all.", file=sys.stderr)
        sys.exit(1)

    print("=== switching to child ===", getattr(target_child, "person_id", None))
    edupage.switch_to_child(target_child)

    print("=== all cookies (no domain filter) ===")
    all_cookies = edupage.session.cookies.get_dict()
    print(list(all_cookies.keys()))

    session_id = all_cookies.get("PHPSESSID")
    print("=== session_id found:", bool(session_id), "===")

    if session_id:
        Login(edupage).reload_data(subdomain, session_id, username)

    print("=== after switch_to_child + reload_data ===")
    print("get_user_id():", repr(edupage.get_user_id()))
    print("data keys:", list((edupage.data or {}).keys()))

    # Now manually reproduce Timetables.__get_date_plan for today.
    today = date.today()
    csrf_request_url = f"https://{subdomain}.edupage.org/dashboard/eb.php?mode=ttday"
    csrf_response = edupage.session.get(csrf_request_url)
    print("=== csrf page status:", csrf_response.status_code, "len:", len(csrf_response.text), "===")

    try:
        gpid = csrf_response.text.split("gpid=")[1].split("&")[0]
        gsh = csrf_response.text.split("gsh=")[1].split('"')[0]
        print("gpid:", gpid, "gsh found:", bool(gsh))
    except IndexError:
        print("!!! could not find gpid/gsh in csrf page. First 500 chars:")
        print(csrf_response.text[:500])
        sys.exit(1)

    next_gpid = int(gpid) + 1
    url = f"https://{subdomain}.edupage.org/gcall"
    curriculum_response = edupage.session.post(
        url,
        data=RequestUtil.encode_form_data(
            {
                "gpid": str(next_gpid),
                "gsh": gsh,
                "action": "loadData",
                "user": edupage.get_user_id(),
                "changes": "{}",
                "date": today.strftime("%Y-%m-%d"),
                "dateto": today.strftime("%Y-%m-%d"),
                "_LJSL": "4096",
            }
        ),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    print("=== gcall status:", curriculum_response.status_code, "len:", len(curriculum_response.text), "===")

    marker = edupage.get_user_id() + '",'
    found = marker in curriculum_response.text
    print(f"=== marker {marker!r} found in response: {found} ===")

    if not found:
        print("First 800 chars of gcall response:")
        print(curriculum_response.text[:800])
        # Try to spot any "userid"-like quoted tokens near the start of the JSON blob
        import re

        candidates = re.findall(r'"([a-zA-Z0-9_]{3,20})",\[', curriculum_response.text)
        print("Candidate ids that DO appear before ',[' pattern:", candidates[:10])
    else:
        print("Marker found — get_my_timetable should work now.")


if __name__ == "__main__":
    main()
