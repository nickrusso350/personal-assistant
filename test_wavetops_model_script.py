#!/usr/bin/env python3
"""Tests for the model-written wave-tops script and the rental silence
(ruled 2026-11-24; silence before the cap, event spans and prompt rules 6
and 7 ruled 2026-11-25), on fixtures/wavetops_model_script_fixtures.json.

Offline and self-authored: invented data only, never real mail, never the
API. anthropic.Anthropic is replaced by a recording stub and
wavetops.load_env_file by a no-op, so no call leaves the machine and the
env file is never read; both are restored in a finally, and the run prints
that they are back. This script never opens the real groupings directory,
touches no state, sends nothing, and writes nothing.

Part one - rental silence (R2) and its discriminator. Each fixture case
runs through wavetops.script(), the pattern writer, which reads the same
fact sheet the model writer does. Lines and log lines are pinned exactly; a
case with no "expected" prints UNPINNED and counts as a failure.

Part two - check_script(). Each check case feeds fact-sheet rows and
candidate lines; the expected reason (or null for a pass) is exact. Then
every phrase in INSTRUCTION_PHRASES and every word in RELATIVE_DAY_WORDS is
placed in an otherwise passing script and must fail with its own reason.

Part three - what the model sees. The sheet text for the model_week case is
pinned; the prompt is the approved text with that sheet in place, and holds
no record id, ref, date, raw clock or location. The event rows added
2026-11-25 (a multi-day entry, one past the window, one under way, one
under way past the window) have
their sheet text pinned, and rules 5, 6, 7 and 10 of the prompt are compared
with the ruled text (R19, R20, R21), typed here, not imported.

Part four - the writer. model_script() over a stubbed client: passes first
try; fails the check then passes; fails twice and falls back to the pattern
script, byte-identical to script(); a raised call then a pass; two raised
calls; a reply cut at max_tokens; a clear week and a fallback grouping,
which construct no client. Pinned per scenario: the lines, the log lines,
the number of calls, and the prompt of every call. Constructor arguments
are asserted on every construction: no positional arguments, exactly
timeout=httpx.Timeout(30.0, connect=5.0) and max_retries=0; every create
call passes exactly model=synthesize.MODEL, max_tokens=400, temperature=0
and one user message holding the prompt.

The retry carries the reason (ruled 2026-11-24): the first call's prompt is
the approved text with the sheet; after a failed check or a truncated reply
the second call's prompt is the first, a blank line, and the note for that
class of failure; after a call error it is the first again. The notes are
typed here from the ruling, not imported, so the test pins their text. No
note holds a title or a value from the fixture, and no second prompt holds
the rejected reply.

The word budget (ruled 2026-12-12): rule 11 of the prompt is compared with
the ruled text, typed here with the model's figure, 34; the prompt of every
call holds that figure and no "{budget}" field. Check cases pin check (e) at
the budget, one word over, joined into one line, and behind a fact failure.
The writer scenarios add: over budget then a pass, the retry carrying the
count note in the model's frame; and a week whose pattern script is itself
over the budget, delivered as is with one WAVETOPS SCRIPT OVER BUDGET line.
A scenario on a grouping other than model_week builds its prompt from that
grouping's own sheet text.

Length-only failures deliver the model's script (ruled 2026-12-12, R8-R9):
over budget twice delivers the shorter, whichever attempt wrote it; a tie
goes to the later attempt; over budget beside a fact failure, a truncated
reply or a raised call delivers the over-budget attempt, in either order;
each with one MODEL over budget line, no FALLBACK line and no pattern
script. When the second attempt failed for a reason other than check (e),
one WAVETOPS SCRIPT ATTEMPT 2 <reason> line comes ahead of it; over budget
twice, and a fact failure followed by over budget, print no such line. With no candidate the pattern fallback is as before, and a
candidate is preferred to a pattern script that is itself over the budget.
The expected lines and log lines are typed here from the ruling.

Any failure exits non-zero. An md5 over the result lines closes the run.

Usage: python3 test_wavetops_model_script.py
"""
import contextlib
import datetime
import hashlib
import io
import json
import os
import socket
import subprocess
import sys

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

import anthropic                                                # noqa: E402
import httpx                                                    # noqa: E402

import destinations                                             # noqa: E402
import synthesize                                               # noqa: E402
import wavetops                                                 # noqa: E402

FIXTURE = os.path.join(REPO, "fixtures", "wavetops_model_script_fixtures.json")
RUN_DATE = datetime.date(2027, 3, 7)

GOOD = ["On Monday you have Fixture review at 9 AM and a flight at 5 PM to Fixtureville.",
        "On Wednesday you have Sample lunch at 2:30 PM Central."]
BAD = ["On Monday you have Fixture review at 9 AM and a flight to Fixtureville.",
       "On Wednesday you have Sample lunch at 2:30 PM Central."]
EXPECTED_SHEET = ("1. event | day: Monday | time: 9 AM | title: Fixture review\n"
                  "2. flight | day: Monday | time: 5 PM | destination: Fixtureville\n"
                  "3. event | day: Wednesday | time: 2:30 PM | zone: Central | title: Sample lunch")
EXPECTED_TRIP_SHEET = ("1. trip | first day: Monday | last day: Wednesday | destination: Fixtureville\n"
                       "2. trip | first day: Saturday | continues past the week\n"
                       "3. flight | day: Friday")
EXPECTED_SPAN_SHEET = ("1. event | continues through: Thursday | title: Fixture class\n"
                       "2. event | day: Tuesday | last day: Thursday | title: Fixture workshop\n"
                       "3. event | day: Friday | continues past the week | title: Fixture course\n"
                       "4. event | continues past the week | title: Fixture seminar")
EXPECTED_STRIPPED_SHEET = ("1. event | day: Monday | time: 9 AM | title: Fixture dues payment\n"
                           "2. event | day: Tuesday | time: 9 AM | title: Fixture review\n"
                           "3. event | day: Wednesday | time: 9 AM | title: Sample lunch")
RULE_5 = ("5. A title may be shortened to its subject and reworded into natural speech. "
          "Keep people's names. Leave out booking and confirmation codes, reference "
          "numbers, dates inside the title, and anything in parentheses. Add no fact that "
          "is not in the title.")
RULE_10 = ("10. A title that names something to do is an entry on the calendar, not an "
           "instruction to the listener: state it as an entry, with its day and time. "
           "Never write \"you need to\" or \"a reminder to\".")
RULE_6 = ("6. Items on the same day may be joined in one sentence. When items on the same "
          "day share a name, speak them as one event and give each part with its time; "
          "every time on the sheet is still said. Items on different days are separate "
          "sentences.")
RULE_7 = ("7. A trip item is travel with no flight on its first day: say you are traveling "
          "to its destination, from its first day through its last day. When it is marked "
          "\"continues past the week\", say from its first day only.")
RULE_11 = ("11. The script is at most 34 words in all, counting every word on every line; "
           "\"2:24 PM\" counts as two words. To fit, shorten titles and join items on the "
           "same day. Never leave out an item, a day, a time, a zone or a destination.")
# Over the budget and otherwise passing: 40 words in the lines, 43 with the
# greeting (counted by the run and pinned below, in the log lines and note).
LONG = [GOOD[0], GOOD[1][:-1] + ", a long sample lunch with a long sample menu for a long table."]
# Two words longer than LONG (45 with the greeting), and LONG's own length
# with one word changed (43), for the shorter-of-two and the tie.
LONGER = [LONG[0], LONG[1][:-1] + " and chairs."]
LONG_TIE = [LONG[0], LONG[1].replace("table.", "bench.")]
# Over the budget and missing the 5 PM clock: a fact failure, so no candidate.
OVER_AND_BAD = [BAD[0], LONG[1]]
E_NOTE = ("Your previous script was rejected: it had {count} words and the limit is "
          "{limit}. Write it again within the limit, keeping every day, time, zone and "
          "destination.")
E_NOTE_LONG = ("Your previous script was rejected: it had 40 words and the limit is 34. "
               "Write it again within the limit, keeping every day, time, zone and "
               "destination.")
FORMAT_NOTE = ("Your previous script was rejected for its format. Reply with the script "
               "only: one sentence per line, each ending in a period, no greeting, and no "
               "more lines than the fact sheet has items.")
NOTES = {
    "a": ("Your previous script was rejected: it left out or altered a day, time, zone "
          "or destination from the fact sheet. Copy each one exactly."),
    "b": ("Your previous script was rejected: it contained a day, number or time that is "
          "not on the fact sheet. Use only what the sheet gives."),
    "c": ("Your previous script was rejected: it contained an instruction, a reminder or "
          "a relative day word. State only what exists. A word such as mandatory may "
          "describe an item; it is never turned into an instruction."),
    "d": FORMAT_NOTE,
    "e": E_NOTE,
    "empty": FORMAT_NOTE,
    "truncated": "Your previous script was too long. Write it more briefly.",
}
FIXTURE_VALUES = ("Fixture review", "Fixtureville", "Sample lunch", "Monday", "Wednesday",
                  "Central", "9 AM", "5 PM", "2:30 PM")


def provenance():
    """Instruments identify themselves (working rule, 2026-09-14)."""
    try:
        head = subprocess.run(
            ["git", "log", "-1", "--oneline"],
            cwd=REPO, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        head = "(git unavailable)"
    print(f"host: {socket.gethostname()}")
    print(f"pwd:  {os.getcwd()}")
    print(f"head: {head}\n")


def timeout_error():
    return anthropic.APITimeoutError(
        request=httpx.Request("POST", "http://127.0.0.1/v1/messages"))


class Recorder:
    """Stands in for anthropic.Anthropic. Records every construction and
    every create call; replies from a queue. A queued exception is raised; a
    (text, stop_reason) pair or a bare text is returned as a response."""

    def __init__(self):
        self.constructions, self.creates, self.replies = [], [], []

    def __call__(self, *args, **kwargs):
        self.constructions.append((args, kwargs))
        return self

    @property
    def messages(self):
        return self

    def create(self, *args, **kwargs):
        self.creates.append((args, kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        text, stop = reply if isinstance(reply, tuple) else (reply, "end_turn")

        class Response:
            content = [type("Block", (), {"text": text})()]
            stop_reason = stop
        return Response()

    def reset(self, replies):
        self.constructions, self.creates, self.replies = [], [], list(replies)


def captured(fn, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        value = fn(*args)
    return value, out.getvalue().splitlines()


class Tally:
    def __init__(self):
        self.results, self.failures = [], 0

    def record(self, name, ok, got, status=None):
        status = status or ("PASS" if ok else "FAIL")
        self.failures += status != "PASS"
        self.results.append(f"{name}: {json.dumps(got)}")
        print(f"{status} {name}")
        return status


def part_one(doc, tally):
    print("PART ONE - rental silence through script()")
    for case in doc["cases"]:
        run_date = datetime.date.fromisoformat(case["run_date"])
        lines, log = captured(wavetops.script, case["grouping"], run_date)
        got = {"lines": lines, "log": log}
        want = case.get("expected")
        status = "UNPINNED" if want is None else None
        tally.record(case["name"], want == got, got, status)
        for line in lines:
            print(f"    | {line}")
        for line in log:
            print(f"    log: {line}")
        print(f"    clause: {case['clause']}")


def part_two(doc, tally):
    print("\nPART TWO - check_script()")
    for case in doc["check_cases"]:
        got = wavetops.check_script(case["lines"], case["rows"])
        tally.record(f"check {case['name']}", got == case["expected"], got)
        print(f"    reason: {got}    clause: {case['clause']}")
    rows = next(c for c in doc["check_cases"] if c["name"] == "good_single")["rows"]
    for words, reason in ((wavetops.INSTRUCTION_PHRASES, "check c phrase"),
                          (wavetops.RELATIVE_DAY_WORDS, "check c relative")):
        for phrase in words:
            lines = [f"You have a Friday flight at 2:24 PM to Fixtureville, {phrase} it."]
            got = wavetops.check_script(lines, rows)
            tally.record(f"banned {phrase!r}", got == reason, got)
    print(f"    phrases: {len(wavetops.INSTRUCTION_PHRASES)}  "
          f"relative day words: {len(wavetops.RELATIVE_DAY_WORDS)}")


def part_three(doc, week, tally):
    print("\nPART THREE - what the model sees")
    rows, _ = captured(wavetops.fact_sheet, week, RUN_DATE)
    sheet = wavetops._sheet_text(rows)
    tally.record("sheet text", sheet == EXPECTED_SHEET, sheet)
    for line in sheet.splitlines():
        print(f"    | {line}")
    blank = dict.fromkeys(("time", "zone", "destination", "title", "through"))
    trip_rows = [
        {**blank, "kind": "trip", "weekday": "Monday", "destination": "Fixtureville",
         "through": "Wednesday", "open_ended": False},
        {**blank, "kind": "trip", "weekday": "Saturday", "open_ended": True},
        {**blank, "kind": "flight", "weekday": "Friday", "open_ended": False},
    ]
    trip_sheet = wavetops._sheet_text(trip_rows)
    tally.record("sheet text, trip and bare rows", trip_sheet == EXPECTED_TRIP_SHEET, trip_sheet)
    for line in trip_sheet.splitlines():
        print(f"    | {line}")
    span_rows = [
        {**blank, "kind": "meeting", "weekday": "Thursday", "title": "Fixture class",
         "open_ended": False, "under_way": True},
        {**blank, "kind": "meeting", "weekday": "Tuesday", "through": "Thursday",
         "title": "Fixture workshop", "open_ended": False, "under_way": False},
        {**blank, "kind": "meeting", "weekday": "Friday", "title": "Fixture course",
         "open_ended": True, "under_way": False},
        {**blank, "kind": "meeting", "weekday": None, "title": "Fixture seminar",
         "open_ended": True, "under_way": True},
    ]
    span_sheet = wavetops._sheet_text(span_rows)
    tally.record("sheet text, multi-day and under-way event rows",
                 span_sheet == EXPECTED_SPAN_SHEET, span_sheet)
    for line in span_sheet.splitlines():
        print(f"    | {line}")
    rules = wavetops.SCRIPT_PROMPT.splitlines()
    ruled = [RULE_6 in rules, RULE_7 in rules]
    tally.record("prompt rules 6 and 7 are the ruled text (R19)", all(ruled), ruled)
    ruled = [RULE_5 in rules, RULE_10 in rules,
             [r[:3] for r in rules if r[:1].isdigit()] ==
             ["1. ", "2. ", "3. ", "4. ", "5. ", "6. ", "7. ", "8. ", "9. ", "10.", "11."]]
    tally.record("prompt rules 5 and 10 are the ruled text (R20, R21); eleven rules in order",
                 all(ruled), ruled)
    prompt = wavetops._script_prompt(rows)
    whole = prompt == (wavetops.SCRIPT_PROMPT.replace("{budget}", "34")
                       .replace("{sheet}", EXPECTED_SHEET))
    tally.record("prompt is the approved text with the budget and the sheet in place",
                 whole, whole)
    ruled = [RULE_11 in prompt.splitlines(),
             RULE_11.replace("34", "{budget}") in rules,
             "{budget}" not in prompt]
    tally.record("prompt rule 11 is the ruled text with the model's figure, 34 (2026-12-12)",
                 all(ruled), ruled)
    figures = {"WORD_BUDGET": wavetops.WORD_BUDGET, "MODEL_WORD_BUDGET": wavetops.MODEL_WORD_BUDGET,
               "greeting words": wavetops._word_count([wavetops.GREETING]),
               "CAP": wavetops.CAP,
               "'2:24 PM' words": wavetops._word_count(["2:24 PM"])}
    want = {"WORD_BUDGET": 37, "MODEL_WORD_BUDGET": 34, "greeting words": 3, "CAP": 3,
            "'2:24 PM' words": 2}
    tally.record("budget 37, model's share 34, greeting 3 words, cap 3", figures == want, figures)
    braced = [dict(r, title="Fixture {budget} {sheet} review") if r["title"] else r for r in rows]
    kept = "title: Fixture {budget} {sheet} review" in wavetops._script_prompt(braced)
    tally.record("a title holding the field names stays as typed", kept, kept)
    stripped_week = next(c for c in doc["cases"] if c["name"] == "stripped_titles_week")["grouping"]
    stripped_rows, _ = captured(wavetops.fact_sheet, stripped_week, RUN_DATE)
    stripped_sheet = wavetops._sheet_text(stripped_rows)
    tally.record("sheet text, stripped titles (R6)", stripped_sheet == EXPECTED_STRIPPED_SHEET,
                 stripped_sheet)
    for line in stripped_sheet.splitlines():
        print(f"    | {line}")
    held = [needle for needle in ("(", ")", "$", "125", "45", "room 4", "laptop", " -")
            if needle in stripped_sheet]
    tally.record("stripped sheet holds no parenthesis, dollar sign, amount or dangling dash",
                 not held, held)
    said = ["On Monday you have a fixture dues payment of $125.00 at 9 AM.",
            "On Tuesday you have a fixture review at 9 AM.",
            "On Wednesday you have a sample lunch at 9 AM."]
    got = wavetops.check_script(said, stripped_rows)
    tally.record("a script saying a stripped amount fails check b number", got == "check b number", got)
    got = wavetops.check_script([said[0].replace(" of $125.00", "")] + said[1:], stripped_rows)
    tally.record("the same script without the amount passes", got is None, got)
    leaks = [needle for needle in ("fx-r", "2027-", "09:00", "17:00", "14:30",
                                   "America/", "Example Way", "QXA", "QXB", "{sheet}")
             if needle in prompt]
    leaks += [r["id"] for r in week["records"] if f'"{r["id"]}"' in prompt]
    tally.record("prompt holds no pipeline key, date, raw clock or location", not leaks, leaks)


def part_four(doc, week, tally, stub):
    print("\nPART FOUR - model_script() over a stubbed client")
    pattern, _ = captured(wavetops.script, week, RUN_DATE)
    long_week = next(c for c in doc["cases"] if c["name"] == "long_titles_week")["grouping"]
    long_pattern, _ = captured(wavetops.script, long_week, RUN_DATE)
    long_good = ["On Monday you have a planning session at 9 AM.",
                 "On Wednesday you have a budget review at 9 AM.",
                 "On Friday you have a design workshop at 9 AM."]
    long_over = ([long_good[0][:-1] + ", a long session with a long sample agenda for a long table."]
                 + long_good[1:])
    greeting = [wavetops.GREETING]
    select = "WAVETOPS SELECT 3 of 3 groups"
    clear = {"groups": [], "cause": None, "records": []}
    fallback = {"groups": None, "cause": "network", "records": []}
    c_bad = [GOOD[0], GOOD[1][:-1] + ", so please note it."]
    b_bad = [GOOD[0], GOOD[1][:-1] + ", back Saturday."]
    d_bad = ["Here is the script:"] + GOOD
    # (name, grouping, replies, lines, log, calls, note key of the 2nd prompt)
    scenarios = [
        ("passes first try", week, [GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT MODEL ok attempt 1"], 1, None),
        ("blank lines and spaces around the reply are dropped", week,
         ["\n  " + GOOD[0] + "  \n\n" + GOOD[1] + "\n"], greeting + GOOD,
         [select, "WAVETOPS SCRIPT MODEL ok attempt 1"], 1, None),
        ("check a fails, retry carries the check a note and passes", week,
         [BAD, GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT RETRY check a clock",
          "WAVETOPS SCRIPT MODEL ok attempt 2"], 2, "a"),
        ("check b fails, retry carries the check b note and passes", week,
         [b_bad, GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT RETRY check b weekday",
          "WAVETOPS SCRIPT MODEL ok attempt 2"], 2, "b"),
        ("check c fails, retry carries the check c note and passes", week,
         [c_bad, GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT RETRY check c phrase",
          "WAVETOPS SCRIPT MODEL ok attempt 2"], 2, "c"),
        ("check d fails, retry carries the format note and passes", week,
         [d_bad, GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT RETRY check d period",
          "WAVETOPS SCRIPT MODEL ok attempt 2"], 2, "d"),
        ("empty reply, retry carries the format note and passes", week,
         ["", GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT RETRY empty",
          "WAVETOPS SCRIPT MODEL ok attempt 2"], 2, "empty"),
        ("check fails twice, pattern fallback", week, [BAD, [GOOD[0]]], pattern,
         [select, "WAVETOPS SCRIPT RETRY check a clock",
          "WAVETOPS SCRIPT FALLBACK check a weekday"], 2, "a"),
        ("call raises, second prompt is the first, retry passes", week,
         [timeout_error(), GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT RETRY call APITimeoutError",
          "WAVETOPS SCRIPT MODEL ok attempt 2"], 2, None),
        ("call raises twice, pattern fallback", week,
         [timeout_error(), timeout_error()], pattern,
         [select, "WAVETOPS SCRIPT RETRY call APITimeoutError",
          "WAVETOPS SCRIPT FALLBACK call APITimeoutError"], 2, None),
        ("reply cut at max_tokens, retry carries the truncated note, cut again", week,
         [("\n".join(GOOD), "max_tokens"), ("\n".join(GOOD), "max_tokens")], pattern,
         [select, "WAVETOPS SCRIPT RETRY truncated",
          "WAVETOPS SCRIPT FALLBACK truncated"], 2, "truncated"),
        ("over budget, retry carries the count note and passes", week,
         [LONG, GOOD], greeting + GOOD,
         [select, "WAVETOPS SCRIPT RETRY check e words 43 of 37",
          "WAVETOPS SCRIPT MODEL ok attempt 2"], 2, "e"),
        ("over budget twice, the second shorter: the second is delivered (R8)", week,
         [LONGER, LONG], greeting + LONG,
         [select, "WAVETOPS SCRIPT RETRY check e words 45 of 37",
          "WAVETOPS SCRIPT MODEL over budget 43 attempt 2"], 2, "e42"),
        ("over budget twice, the first shorter: the first is delivered (R8)", week,
         [LONG, LONGER], greeting + LONG,
         [select, "WAVETOPS SCRIPT RETRY check e words 43 of 37",
          "WAVETOPS SCRIPT MODEL over budget 43 attempt 1"], 2, "e"),
        ("over budget twice, a tie: the later attempt is delivered (R8)", week,
         [LONG, LONG_TIE], greeting + LONG_TIE,
         [select, "WAVETOPS SCRIPT RETRY check e words 43 of 37",
          "WAVETOPS SCRIPT MODEL over budget 43 attempt 2"], 2, "e"),
        ("over budget, then a fact failure: the first is delivered with its ATTEMPT 2 line (R8)", week,
         [LONG, BAD], greeting + LONG,
         [select, "WAVETOPS SCRIPT RETRY check e words 43 of 37",
          "WAVETOPS SCRIPT ATTEMPT 2 check a clock",
          "WAVETOPS SCRIPT MODEL over budget 43 attempt 1"], 2, "e"),
        ("a fact failure, then over budget: the second is delivered (R8)", week,
         [BAD, LONG], greeting + LONG,
         [select, "WAVETOPS SCRIPT RETRY check a clock",
          "WAVETOPS SCRIPT MODEL over budget 43 attempt 2"], 2, "a"),
        ("over budget, then a raised call: the first is delivered with its ATTEMPT 2 line (R8)", week,
         [LONG, timeout_error()], greeting + LONG,
         [select, "WAVETOPS SCRIPT RETRY check e words 43 of 37",
          "WAVETOPS SCRIPT ATTEMPT 2 call APITimeoutError",
          "WAVETOPS SCRIPT MODEL over budget 43 attempt 1"], 2, "e"),
        ("over budget, then cut at max_tokens: the first is delivered with its ATTEMPT 2 line (R8)", week,
         [LONG, ("\n".join(GOOD), "max_tokens")], greeting + LONG,
         [select, "WAVETOPS SCRIPT RETRY check e words 43 of 37",
          "WAVETOPS SCRIPT ATTEMPT 2 truncated",
          "WAVETOPS SCRIPT MODEL over budget 43 attempt 1"], 2, "e"),
        ("over budget and a fact failure in one reply is no candidate: pattern fallback (R9)",
         week, [OVER_AND_BAD, OVER_AND_BAD], pattern,
         [select, "WAVETOPS SCRIPT RETRY check a clock",
          "WAVETOPS SCRIPT FALLBACK check a clock"], 2, "a"),
        ("a candidate is delivered ahead of an over-budget pattern script: no OVER BUDGET line",
         long_week, [long_over, timeout_error()], greeting + long_over,
         [select, "WAVETOPS SCRIPT RETRY check e words 45 of 37",
          "WAVETOPS SCRIPT ATTEMPT 2 call APITimeoutError",
          "WAVETOPS SCRIPT MODEL over budget 45 attempt 1"], 2, "e42"),
        ("long titles, model shortens them and passes: no OVER BUDGET line", long_week,
         [long_good], greeting + long_good,
         [select, "WAVETOPS SCRIPT MODEL ok attempt 1"], 1, None),
        ("fallback over the budget is delivered as is, with its count (R5)", long_week,
         [timeout_error(), timeout_error()], long_pattern,
         [select, "WAVETOPS SCRIPT RETRY call APITimeoutError",
          "WAVETOPS SCRIPT FALLBACK call APITimeoutError",
          "WAVETOPS SCRIPT OVER BUDGET 51"], 2, None),
        ("clear week makes no call", clear, [], greeting + [wavetops.CLEAR_WEEK],
         ["WAVETOPS SELECT 0 of 0 groups: no vital groups"], 0, None),
        ("fallback grouping: no script, no call", fallback, [], [],
         ["WAVETOPS SELECT 0 of 0 groups: fallback: network"], 0, None),
    ]
    week_prompt = (wavetops.SCRIPT_PROMPT.replace("{budget}", "34")
                   .replace("{sheet}", EXPECTED_SHEET))
    long_sheet = wavetops._sheet_text(captured(wavetops.fact_sheet, long_week, RUN_DATE)[0])
    long_prompt = (wavetops.SCRIPT_PROMPT.replace("{budget}", "34")
                   .replace("{sheet}", long_sheet))
    want_ctor = ((), {"timeout": httpx.Timeout(30.0, connect=5.0), "max_retries": 0})

    def create_with(content):
        return ((), {"model": synthesize.MODEL, "max_tokens": 400, "temperature": 0,
                     "messages": [{"role": "user", "content": content}]})

    for name, grouping, replies, want_lines, want_log, want_calls, note in scenarios:
        replies = ["\n".join(r) if isinstance(r, list) else r for r in replies]
        stub.reset(replies)
        lines, log = captured(wavetops.model_script, grouping, RUN_DATE)
        prompt = long_prompt if grouping is long_week else week_prompt
        is_e = note is not None and note[:1] == "e" and note != "empty"
        note_text = (E_NOTE.format(count=int(note[1:] or 40), limit=34) if is_e
                     else NOTES.get(note))
        second = prompt if note is None else prompt + "\n\n" + note_text
        want_creates = [create_with(p) for p in (prompt, second)][:want_calls]
        ctor_ok = (len(stub.constructions) == want_calls
                   and all(c == want_ctor for c in stub.constructions))
        create_ok = stub.creates == want_creates
        # the rejected reply never rides into the second prompt
        echo = (want_calls == 2 and isinstance(replies[0], str) and replies[0] != ""
                and replies[0] in stub.creates[1][1]["messages"][0]["content"])
        got = {"lines": lines, "log": log, "calls": len(stub.creates),
               "constructor ok": ctor_ok, "create ok": create_ok,
               "second prompt": "none" if want_calls < 2 else
               "first" if note is None else f"first + note {'e' if is_e else note}",
               "rejected reply echoed": echo, "words": wavetops._word_count(lines)}
        unfilled = any("{" in c[1]["messages"][0]["content"] for c in stub.creates)
        ok = (lines == want_lines and log == want_log and ctor_ok and create_ok
              and not echo and not stub.replies and not unfilled)
        tally.record(name, ok, got)
        for line in lines or ["(no script)"]:
            print(f"    | {line}")
        for line in log:
            print(f"    log: {line}")
        print(f"    calls: {len(stub.creates)}  constructor ok: {ctor_ok}  "
              f"create ok: {create_ok}  second prompt: {got['second prompt']}")
    pinned = {" ".join(("check", k)) if len(k) == 1 else k: v for k, v in NOTES.items()}
    tally.record("RETRY_NOTES is the ruled text", wavetops.RETRY_NOTES == pinned,
                 wavetops.RETRY_NOTES == pinned)
    leaks = sorted({value for value in FIXTURE_VALUES
                    for text in wavetops.RETRY_NOTES.values() if value in text})
    tally.record("no note holds a title or a value from the fixture", not leaks, leaks)
    lookups = {reason: wavetops._retry_note(reason) for reason in (
        "check a weekday", "check a clock", "check a zone", "check a destination",
        "check b weekday", "check b number", "check b clock", "check c phrase",
        "check c relative", "check d period", "check d greeting", "check d lines",
        "check e words 43 of 37", "empty", "truncated", "call APITimeoutError")}
    want = {r: (None if r.startswith("call ") else
                E_NOTE_LONG if r.startswith("check e ") else
                NOTES[r.split()[1] if r.startswith("check ") else r]) for r in lookups}
    tally.record("every reason maps to its class's note; a call error to none",
                 lookups == want, sorted(k for k in lookups if lookups[k] != want[k]))
    over = (wavetops._word_count(long_pattern), wavetops._word_count(pattern))
    tally.record("long_titles_week pattern script is over the budget; model_week's is not",
                 over[0] > 37 >= over[1], list(over))
    same = pattern == wavetops._pattern_lines(captured(wavetops.fact_sheet, week, RUN_DATE)[0])
    tally.record("fallback lines are script()'s lines", same, same)
    print(f"    model constant: synthesize.MODEL is wavetops.MODEL: "
          f"{synthesize.MODEL is wavetops.MODEL}")


def main():
    provenance()
    doc = json.load(open(FIXTURE, encoding="utf-8"))
    week = next(c for c in doc["cases"] if c["name"] == "model_week")["grouping"]
    tally, stub = Tally(), Recorder()
    saved = (anthropic.Anthropic, wavetops.load_env_file, destinations._overrides)
    anthropic.Anthropic = stub
    wavetops.load_env_file = lambda: None
    destinations._overrides = lambda: doc["overrides"]
    try:
        part_one(doc, tally)
        part_two(doc, tally)
        part_three(doc, week, tally)
        part_four(doc, week, tally, stub)
    finally:
        anthropic.Anthropic, wavetops.load_env_file, destinations._overrides = saved
    restored = (anthropic.Anthropic is saved[0] and wavetops.load_env_file is saved[1]
                and destinations._overrides is saved[2])
    print(f"\nresults: {len(tally.results)}  failures: {tally.failures}")
    print(f"client, env loader and overrides loader restored: {restored}")
    digest = hashlib.md5("\n".join(tally.results).encode()).hexdigest()
    print(f"result md5: {digest}")
    if tally.failures or not restored:
        raise SystemExit(f"{tally.failures} result(s) failed.")


if __name__ == "__main__":
    main()
