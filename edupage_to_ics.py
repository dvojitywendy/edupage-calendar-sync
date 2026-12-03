#!/usr/bin/env python3
"""
Fetches a child's EduPage timetable (via a parent account) and writes it
out as a standard .ics calendar file that Google Calendar (or any other
calendar app) can subscribe to.

Credentials and settings are read from environment variables so nothing
sensitive ever lives in this file or in git history:

    EDUPAGE_SUBDOMAIN   e.g. "myschool"    (from https://myschool.edupage.org)
    EDUPAGE_USERNAME    your EduPage parent login (usually your email)
    EDUPAGE_PASSWORD    your EduPage password
    EDUPAGE_CHILD_ID    (optional) numeric person_id of the child to switch to,
                        e.g. 12345 (from ...view.php?student=-12345 -> 12345).
                        If not set, the script uses the first child on the account.
    DAYS_AHEAD          (optional) how many days forward to export, default 21
    DAYS_BEHIND         (optional) how many days back to export, default 3
    OUTPUT_PATH         (optional) where to write the .ics file, default "timetable.ics"
    SCHOOL_HOLIDAYS_PATH (optional) CSV of school-wide days off (holidays,
                        ředitelské volno, vysvědčení, etc.), default
                        "school_holidays.csv" next to this script. Each row is
                        start,end,name (ISO dates, both inclusive). These are
                        always added as their own all-day events regardless of
                        DAYS_AHEAD/DAYS_BEHIND. No per-lesson events are written
                        on a day that falls inside one of these ranges, since
                        school isn't actually in session that day even if
                        EduPage still lists stale recurring-lesson data for it.
    FILTER_ROUTINE_LESSONS (optional, "true"/"false", default "false") — when
                        true, a lesson that repeats on the same weekday/time
                        with the same subject, teacher and room at least
                        ROUTINE_MIN_OCCURRENCES times across the exported
                        range is treated as ordinary weekly routine and left
                        out, so the calendar only shows deviations: cancelled
                        lessons, substitutions (different teacher/room, which
                        naturally won't repeat often enough to count as
                        routine), one-off events, and holidays.
    ROUTINE_MIN_OCCURRENCES (optional, default 3) — threshold used by
                        FILTER_ROUTINE_LESSONS above.
    NAMED_ACTIVITIES_PATH (optional) CSV of known after-school activities
                        that happen to fall under EduPage's generic
                        "Kroužek" subject (robotics, art club, etc.),
                        default "named_activities.csv" next to this script.
                        Each row is weekday,start,name — weekday is one of
                        Po/Út/St/Čt/Pá/So/Ne and start is HH:MM. A "Kroužek"
                        lesson matching a row's weekday+start time (however
                        often it actually recurs — EduPage already only
                        returns it on the weeks it's really scheduled, e.g.
                        every other "lichý" week) is always shown, never
                        dropped by FILTER_ROUTINE_LESSONS, and its title is
                        replaced with the row's real name instead of the
                        generic label. Any other "Kroužek" slot (not in this
                        list) is relabeled CLUB_FALLBACK_NAME.
    CLUB_FALLBACK_NAME  (optional, default "Družina") — label used for generic
                        "Kroužek" slots that aren't in NAMED_ACTIVITIES_PATH
                        (at many Czech schools that's the after-school club).

    PICKUP_EVENTS       (optional, default "true") — add a daily event from the end
                        of the day's last non-cancelled lesson/club until
                        PICKUP_DAY_END (default "17:00", when Družina closes),
                        titled PICKUP_TITLE (default "Lze vyzvednout dítě").
                        Skipped on holidays, days
                        with no lessons, and days already occupied until
                        closing time.

Lessons marked "Suplováno: ..." are our best inference, not a flag EduPage
hands us directly: whenever a non-cancelled lesson shares the exact same
day/time slot as a cancelled one, we treat it as the cover for that
cancellation rather than an ordinary lesson.

Usage:
    pip install -r requirements.txt
    cp .env.example .env    # then fill in your values
    python3 edupage_to_ics.py
"""

import csv
import os
import sys
import time as time_module
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta, datetime, time, timezone

from edupage_api import Edupage
from icalendar import Calendar, Event

try:
    from dotenv import load_dotenv

    # Loads variables from a local .env file (if present) into the
    # environment, so you don't have to set them by hand every run.
    load_dotenv()
except ImportError:
    pass


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.environ.get(name, default)
    if required and not value:
        print(f"ERROR: missing required environment variable {name}", file=sys.stderr)
        sys.exit(1)
    return value


def with_retries(func, *args, attempts: int = 3, delay: float = 5.0, **kwargs):
    """Call func, retrying a few times on errors. EduPage sometimes answers
    slowly and the library gives up after a short timeout; a retry after a
    short pause usually succeeds."""
    for attempt in range(1, attempts + 1):
        try:
            return func(*args, **kwargs)
        except Exception as exc:  # the library wraps timeouts in its own errors
            if attempt == attempts:
                raise
            print(
                f"WARNING: {getattr(func, '__name__', 'call')} failed "
                f"(attempt {attempt}/{attempts}): {exc}; retrying in {delay:.0f} s",
                file=sys.stderr,
            )
            time_module.sleep(delay)
            delay *= 2


@dataclass
class SchoolHoliday:
    start: date
    end: date  # inclusive
    name: str

    def contains(self, day: date) -> bool:
        return self.start <= day <= self.end


def load_school_holidays(path: str) -> list[SchoolHoliday]:
    if not os.path.exists(path):
        print(
            f"NOTE: no school holidays file at {path!r}; skipping holiday events.",
            file=sys.stderr,
        )
        return []

    holidays = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                start = date.fromisoformat(row["start"].strip())
                end = date.fromisoformat(row["end"].strip())
            except (KeyError, ValueError) as exc:
                print(f"WARNING: skipping malformed row {row!r}: {exc}", file=sys.stderr)
                continue
            holidays.append(SchoolHoliday(start=start, end=end, name=row["name"].strip()))
    return holidays


def holiday_on(holidays: list[SchoolHoliday], day: date) -> SchoolHoliday | None:
    for holiday in holidays:
        if holiday.contains(day):
            return holiday
    return None


CZ_WEEKDAYS = {"Po": 0, "Út": 1, "St": 2, "Čt": 3, "Pá": 4, "So": 5, "Ne": 6}


def load_named_activities(path: str) -> dict[tuple[int, time], str]:
    """Maps (weekday, start_time) -> real activity name, for generic
    "Kroužek" lessons that are actually a specific named club/activity."""
    if not os.path.exists(path):
        return {}

    activities = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                weekday = CZ_WEEKDAYS[row["weekday"].strip()]
                hour_str, minute_str = row["start"].strip().split(":")
                start_time = time(int(hour_str), int(minute_str))
            except (KeyError, ValueError) as exc:
                print(f"WARNING: skipping malformed row {row!r}: {exc}", file=sys.stderr)
                continue
            activities[(weekday, start_time)] = row["name"].strip()
    return activities


def main() -> None:
    subdomain = env("EDUPAGE_SUBDOMAIN", required=True)
    username = env("EDUPAGE_USERNAME", required=True)
    password = env("EDUPAGE_PASSWORD", required=True)
    child_id = env("EDUPAGE_CHILD_ID")
    days_ahead = int(env("DAYS_AHEAD", "21"))
    days_behind = int(env("DAYS_BEHIND", "3"))
    output_path = env("OUTPUT_PATH", "timetable.ics")
    script_dir = os.path.dirname(os.path.abspath(__file__))
    holidays_path = env(
        "SCHOOL_HOLIDAYS_PATH", os.path.join(script_dir, "school_holidays.csv")
    )
    holidays = load_school_holidays(holidays_path)
    filter_routine = env("FILTER_ROUTINE_LESSONS", "false").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    routine_min_occurrences = int(env("ROUTINE_MIN_OCCURRENCES", "3"))
    named_activities_path = env(
        "NAMED_ACTIVITIES_PATH", os.path.join(script_dir, "named_activities.csv")
    )
    named_activities = load_named_activities(named_activities_path)
    pickup_enabled = env("PICKUP_EVENTS", "true").strip().lower() in ("1", "true", "yes")
    pickup_day_end_str = env("PICKUP_DAY_END", "17:00").strip()
    pickup_hour, pickup_minute = pickup_day_end_str.split(":")
    pickup_day_end = time(int(pickup_hour), int(pickup_minute))
    pickup_title = env("PICKUP_TITLE", "Lze vyzvednout dítě")
    club_fallback_name = env("CLUB_FALLBACK_NAME", "Družina")

    edupage = Edupage()
    result = with_retries(edupage.login, username, password, subdomain)
    if result is not None:
        print(
            "ERROR: this account requires two-factor authentication, which this "
            "script does not currently handle interactively.",
            file=sys.stderr,
        )
        sys.exit(1)

    # If this is a parent account with multiple children, switch to the right one.
    students = edupage.get_students() or []
    target_child = None
    if child_id:
        for student in students:
            if str(getattr(student, "person_id", "")) == str(child_id):
                target_child = student
                break
        if target_child is None:
            print(
                f"WARNING: EDUPAGE_CHILD_ID={child_id} not found among "
                f"{[getattr(s, 'person_id', None) for s in students]}; "
                "falling back to the first child.",
                file=sys.stderr,
            )
    if target_child is None and students:
        target_child = students[0]

    if target_child is not None:
        edupage.switch_to_child(target_child)

    cal = Calendar()
    cal.add("prodid", "-//edupage-to-ics//github.com//")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", "EduPage rozvrh")
    cal.add("x-wr-timezone", "Europe/Prague")
    # Ask calendar clients to re-poll reasonably often; Google Calendar has
    # its own minimum refresh interval (typically several hours) regardless.
    cal.add("x-published-ttl", "PT4H")

    start = date.today() - timedelta(days=days_behind)
    end = date.today() + timedelta(days=days_ahead)

    # --- Pass 1: fetch every day's lessons once and collect them. We skip
    # fetching/collecting on days that fall inside a school holiday — those
    # days aren't real school days, so any lesson EduPage still lists for
    # them (stale recurring data) is ignored rather than shown or counted
    # toward "this is a routine weekly lesson".
    raw_lessons = []  # list of dicts, one per lesson occurrence
    day = start
    while day <= end:
        if holiday_on(holidays, day) is None:
            timetable = with_retries(edupage.get_timetable, target_child, day)
            if timetable:
                for lesson in timetable.lessons:
                    if lesson.start_time is None or lesson.end_time is None:
                        continue
                    if lesson.start_time == lesson.end_time:
                        # Zero-duration placeholder entries (seen as
                        # midnight-to-midnight "Vyučovací hodina" with no
                        # real subject) — not an actual scheduled lesson.
                        continue
                    if lesson.subject:
                        subject_name = lesson.subject.name
                    elif lesson.is_event:
                        # EduPage often reports a school-wide event (a trip,
                        # a performance, ...) as a single lesson with no
                        # subject at all — the human-readable event name
                        # isn't exposed by the library at this level, so we
                        # can only label it generically, but "school event"
                        # is far less misleading than calling it a lesson.
                        subject_name = "Školní akce"
                    else:
                        subject_name = "Vyučovací hodina"
                    teacher_names = ", ".join(
                        t.name
                        for t in (lesson.teachers or [])
                        if getattr(t, "name", None)
                    )
                    room_names = ", ".join(
                        r.name
                        for r in (lesson.classrooms or [])
                        if getattr(r, "name", None)
                    )
                    # Some "Kroužek" slots are actually a specific, known
                    # after-school activity (robotics, art club, ...) that
                    # just happens to share EduPage's generic club subject.
                    # If this slot's weekday+start time matches a configured
                    # named activity, remember the real name so later passes
                    # can show it instead of the generic label and never
                    # filter it out as "routine".
                    named_activity = None
                    if subject_name == "Kroužek":
                        named_activity = named_activities.get(
                            (day.weekday(), lesson.start_time)
                        )
                        # Any other generic club slot gets the configured
                        # fallback label (by default "Družina", the
                        # after-school program at many Czech schools).
                        if named_activity is None:
                            subject_name = club_fallback_name
                    raw_lessons.append(
                        {
                            "day": day,
                            "lesson": lesson,
                            "subject_name": subject_name,
                            "teacher_names": teacher_names,
                            "room_names": room_names,
                            "named_activity": named_activity,
                        }
                    )
        day += timedelta(days=1)

    # --- Pass 2: figure out which lessons are "routine" — same weekday,
    # time, subject, teacher and room repeating often enough across the
    # whole export window that they're just the normal schedule rather than
    # something worth seeing on the calendar. A substitution (different
    # teacher/room than usual) naturally gets its own, rarer signature, so
    # it falls below the threshold and is kept automatically.
    def signature(item):
        lesson = item["lesson"]
        return (
            item["day"].weekday(),
            lesson.start_time,
            lesson.end_time,
            item["subject_name"],
            item["teacher_names"],
            item["room_names"],
        )

    signature_counts = Counter(signature(item) for item in raw_lessons)

    # EduPage represents a covered ("suplování") lesson as two separate
    # records starting at the same day/time: the original marked cancelled
    # ("Odpadlo") plus a second, non-cancelled record for whatever actually
    # happened instead — even when it's nominally "the same" subject, and
    # not necessarily running for the same duration (a club covering a
    # cancelled slot may run shorter than what it replaced). We can't get
    # an explicit "this was a substitution" flag from the library, but
    # sharing a start time with a cancellation is a reliable enough sign of
    # one, so any non-cancelled lesson starting at the same day/time as a
    # cancelled one gets called out as covered rather than shown as an
    # ordinary lesson. Matched on start time only (not end time), since the
    # replacement's duration can differ from what it replaced.
    cancelled_start_slots = {
        (item["day"], item["lesson"].start_time)
        for item in raw_lessons
        if item["lesson"].is_cancelled
    }

    # Subject names too generic to tell occurrences apart at a glance in a
    # normal calendar view (month/week grid, a phone's glance view) — the
    # description with "Učitel: ..." only shows once you open the event.
    GENERIC_SUBJECT_NAMES = {club_fallback_name, "Vyučovací hodina", "Školní akce"}

    # --- Pass 3: emit events for whatever survives the filter.
    event_count = 0
    for item in raw_lessons:
        day = item["day"]
        lesson = item["lesson"]
        subject_name = item["subject_name"]
        teacher_names = item["teacher_names"]
        room_names = item["room_names"]
        named_activity = item["named_activity"]

        is_routine = (
            filter_routine
            and not lesson.is_cancelled
            and not lesson.is_event
            and named_activity is None
            and signature_counts[signature(item)] >= routine_min_occurrences
        )
        if is_routine:
            continue

        if named_activity:
            # Known, named after-school activity hiding behind the generic
            # "Kroužek" subject — show its real name instead.
            display_name = named_activity
        else:
            # Fold the teacher into the title for generic subject names, e.g.
            # "Družina (Jana Nováková)", so different clubs/activities under
            # the same generic label are visibly distinct without having to
            # tap into each event to read its description.
            display_name = subject_name
            if subject_name in GENERIC_SUBJECT_NAMES and teacher_names:
                display_name = f"{subject_name} ({teacher_names})"

        title = display_name
        start_slot = (day, lesson.start_time)
        if lesson.is_cancelled:
            title = f"ZRUŠENO: {display_name}"
        elif start_slot in cancelled_start_slots:
            title = f"Suplováno: {display_name}"

        event = Event()
        event.add("summary", title)
        event.add("dtstart", datetime.combine(day, lesson.start_time))
        event.add("dtend", datetime.combine(day, lesson.end_time))
        event.add("dtstamp", datetime.now(timezone.utc))
        if teacher_names:
            event.add("description", f"Učitel: {teacher_names}")
        if room_names:
            event.add("location", room_names)

        # Stable UID so repeated runs update the same event instead of
        # duplicating it, and so cancellations/time changes are picked up
        # as edits.
        uid_source = f"{day.isoformat()}-{lesson.period}-{subject_name}"
        event.add("uid", f"{uid_source}@edupage-to-ics")

        cal.add_component(event)
        event_count += 1

    # --- Pickup window: Družina runs until PICKUP_DAY_END every school day,
    # so once the last (non-cancelled) thing of the day finishes, the child
    # can be collected any time until then. Computed from ALL collected
    # lessons — including ones the routine filter hid from the calendar —
    # since a hidden routine lesson still occupies the child.
    if pickup_enabled:
        last_end_by_day = {}
        for item in raw_lessons:
            lesson = item["lesson"]
            if lesson.is_cancelled:
                continue
            if lesson.end_time >= pickup_day_end:
                # EduPage lists the Družina itself as a "Kroužek" running
                # until closing time; it isn't a scheduled activity that
                # keeps the child from being collected, so ignore anything
                # that spans to the end of the day.
                continue
            current = last_end_by_day.get(item["day"])
            if current is None or lesson.end_time > current:
                last_end_by_day[item["day"]] = lesson.end_time

        for day, last_end in sorted(last_end_by_day.items()):
            if last_end >= pickup_day_end:
                continue  # already occupied until closing time
            event = Event()
            event.add("summary", pickup_title)
            event.add("dtstart", datetime.combine(day, last_end))
            event.add("dtend", datetime.combine(day, pickup_day_end))
            event.add("dtstamp", datetime.now(timezone.utc))
            event.add("uid", f"pickup-{day.isoformat()}@edupage-to-ics")
            cal.add_component(event)
            event_count += 1

    # Add the school-wide days off (holidays, ředitelské volno, vysvědčení,
    # summer break, ...) as their own all-day events, independent of the
    # DAYS_AHEAD/DAYS_BEHIND lesson window — these are useful to see on the
    # calendar however far out they are.
    for holiday in holidays:
        event = Event()
        event.add("summary", holiday.name)
        event.add("dtstart", holiday.start)
        # iCalendar all-day DTEND is exclusive, so it's the day *after* the
        # last day of the holiday.
        event.add("dtend", holiday.end + timedelta(days=1))
        event.add("dtstamp", datetime.now(timezone.utc))
        event.add(
            "uid",
            f"holiday-{holiday.start.isoformat()}-{holiday.name}@edupage-to-ics",
        )
        cal.add_component(event)
        event_count += 1

    with open(output_path, "wb") as f:
        f.write(cal.to_ical())

    print(f"Wrote {event_count} events to {output_path}")


if __name__ == "__main__":
    main()
