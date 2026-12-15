#!/usr/bin/env python3
"""run_wavetops.py and wavetops.handoff(): the script file and the weekly run
(ruled 2026-12-13, R6-R9).

Offline and self-authored. The model call is stubbed the way
test_wavetops_model_script.py does it: anthropic.Anthropic is replaced by a
recording stub and wavetops.load_env_file by a no-op, so no call leaves the
machine and the env file is never read; both are restored in a finally.
Every grouping file is written by this test into a temporary folder from
fixtures/run_wavetops_fixtures.json, and every script file lands in a
temporary folder beside it. The live groupings and wavetops folders under
the log directory are never opened; the last check compares the live
wavetops folder's listing before and after the run.

The video step (ruled 2026-12-15) is replaced for the whole run:
run_wavetops.wavetops_video.make_video is a recording stand-in, restored in
the same finally, so no run here reaches xAI, Pushover or the iCloud folder.
wavetops_video.py's own behaviour is test_wavetops_video.py's.

Covered, with the expected values typed here from the rulings before the run:
- R6: the file is script_<run date>.txt, one returned string per line and
  nothing else, UTF-8; a same-day rerun replaces it and leaves no temporary
  file; a pattern-fallback and a clear-week script are written like any
  other; the two folder constants derive from paths.LOG_PATH, and the
  groupings one is byte-for-byte digest.py's own expression (digest.py is
  read as text, never imported).
- R7: an empty script (a fallback morning) and a missing grouping file each
  write nothing and print one WAVETOPS NO SCRIPT <date> <reason> line; the
  missing-file run has earlier days' grouping files beside it and reads
  none of them.
- R8: RUN START and RUN END lines with ISO stamps and the outcome; exit 0
  for every ruled outcome; a grouping file that is not JSON raises, with a
  RUN START and no RUN END; --date and the default of today's date; the
  grouping file is read and left byte-identical; wavetops.py has no
  __main__.
- R9: the tracked plist - label, program, arguments, working directory,
  Sunday 19:00, RunAtLoad false, the two log files - and the same key set
  as the two plists already tracked.

- The video step: called once, after the script file is in place and
  before RUN END, with the script's lines, the run date and the scripts
  folder; for a clear-week and a pattern-fallback script like any other;
  never when no script was written; never under --script-only, which prints
  WAVETOPS VIDEO SKIPPED script only; a video not made (None) is exit 0 with
  RUN END unchanged; a step that raises ends the run with a RUN START and
  no RUN END, the script file already written; an explicit video argument
  is used in place of the default.

Stamps, the temporary folder and today's date are masked in the result
lines, so the closing md5 is the same on every run. Any failure exits
non-zero.

Usage: python3 test_run_wavetops.py
"""
import contextlib
import datetime
import hashlib
import io
import json
import os
import plistlib
import re
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

import anthropic                                                # noqa: E402
import httpx                                                    # noqa: E402

import paths                                                    # noqa: E402
import run_wavetops                                             # noqa: E402
import wavetops                                                 # noqa: E402

FIXTURE = os.path.join(REPO, "fixtures", "run_wavetops_fixtures.json")
GREETING = "Good Evening Nick."
GOOD = ["On Monday you have Fixture café review at 9 AM.",
        "On Wednesday you have Sample lunch at 2:30 PM."]
GOOD_AGAIN = ["You have Fixture café review on Monday at 9 AM.",
              "You have Sample lunch on Wednesday at 2:30 PM."]
PATTERN = ["Monday at 9 AM, Fixture café review.",
           "Wednesday at 2:30 PM, Sample lunch."]
CLEAR = "The week ahead is clear."
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
PLISTS = ("com.nickrusso.dailydigest.plist",
          "com.nickrusso.dailydigest.watchdog.plist")
NEW_PLIST = "com.nickrusso.dailydigest.wavetops.plist"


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


class Recorder:
    """Stands in for anthropic.Anthropic: records every create call and
    replies from a queue. A queued exception is raised."""

    def __init__(self):
        self.creates, self.replies = [], []

    def __call__(self, *args, **kwargs):
        return self

    @property
    def messages(self):
        return self

    def create(self, *args, **kwargs):
        self.creates.append(kwargs)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply

        class Response:
            content = [type("Block", (), {"text": reply})()]
            stop_reason = "end_turn"
        return Response()

    def reset(self, replies):
        self.creates, self.replies = [], list(replies)


class VideoStep:
    """Stands in for wavetops_video.make_video: records each call, with the
    script file's text as it was at that moment, then returns `result` or
    raises it. Silent unless `say` is set."""

    def __init__(self):
        self.reset()

    def reset(self, result="made", say=False):
        self.calls, self.result, self.say = [], result, say

    def __call__(self, lines, run_date, work_dir=None):
        path = Path(work_dir) / f"script_{run_date.isoformat()}.txt"
        seen = path.read_text(encoding="utf-8") if path.is_file() else None
        self.calls.append((list(lines), run_date.isoformat(), str(work_dir), seen))
        if self.say:
            print("FIXTURE VIDEO STEP")
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def timeout_error():
    return anthropic.APITimeoutError(
        request=httpx.Request("POST", "http://127.0.0.1/v1/messages"))


class Tally:
    def __init__(self, mask):
        self.results, self.failures, self.mask = [], 0, mask

    def record(self, name, got, want):
        ok = got == want
        self.failures += not ok
        self.results.append(f"{name}: {self.mask(json.dumps(got, ensure_ascii=False))}")
        print(f"{'PASS' if ok else 'FAIL'} {name}")
        if not ok:
            print(f"    got:  {self.mask(json.dumps(got, ensure_ascii=False))}")
            print(f"    want: {self.mask(json.dumps(want, ensure_ascii=False))}")


def listing(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else None


def main():
    provenance()
    doc = json.load(open(FIXTURE, encoding="utf-8"))
    weeks = {w["name"]: w for w in doc["weeks"]}
    today = datetime.date.today().isoformat()
    live_before = listing(wavetops.SCRIPTS_DIR)
    stub = Recorder()
    video = VideoStep()
    saved = (anthropic.Anthropic, wavetops.load_env_file,
             run_wavetops.wavetops_video.make_video)
    anthropic.Anthropic = stub
    wavetops.load_env_file = lambda: None
    run_wavetops.wavetops_video.make_video = video
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            groupings, scripts = tmp / "groupings", tmp / "wavetops"
            groupings.mkdir()

            def mask(text):
                text = STAMP.sub("<stamp>", text.replace(str(tmp), "<tmp>"))
                return text.replace(today, "<today>")

            tally = Tally(mask)
            for week in doc["weeks"]:
                (groupings / f"grouping_{week['run_date']}.json").write_text(
                    json.dumps(week["grouping"], indent=2, ensure_ascii=False),
                    encoding="utf-8")
            (groupings / f"grouping_{doc['not_json_run_date']}.json").write_text(
                "not json", encoding="utf-8")
            assert str(tmp) not in (str(wavetops.SCRIPTS_DIR), str(wavetops.GROUPINGS_DIR))

            def go(run_date, replies, argv=None, **more):
                """Run main() for one date over the temporary folders.
                Returns (exit value or exception class name, masked log)."""
                stub.reset(replies)
                out = io.StringIO()
                argv = ["--date", run_date] if argv is None else argv
                with contextlib.redirect_stdout(out):
                    try:
                        code = run_wavetops.main(argv, groupings, scripts, **more)
                    except Exception as error:
                        code = type(error).__name__
                return code, [mask(line) for line in out.getvalue().splitlines()]

            def script_file(run_date):
                path = scripts / f"script_{run_date}.txt"
                return path.read_bytes().decode("utf-8") if path.is_file() else None

            def text_of(lines):
                return "".join(f"{line}\n" for line in lines)

            # --- R6: handoff() alone -------------------------------------
            print("PART ONE - handoff()")
            week, day = weeks["week"], datetime.date(2027, 3, 7)
            stub.reset([GOOD[0] + "\n" + GOOD[1]])
            with contextlib.redirect_stdout(io.StringIO()):
                lines = wavetops.model_script(week["grouping"], day)
            side = tmp / "handoff_only"
            with contextlib.redirect_stdout(io.StringIO()):
                path = wavetops.handoff(lines, day, side)
            tally.record("handoff returns the path of script_<run date>.txt",
                         str(path), str(side / "script_2027-03-07.txt"))
            tally.record("file content equals the returned lines, one per line",
                         path.read_bytes().decode("utf-8"), text_of(lines))
            tally.record("returned lines are the greeting plus the model's",
                         lines, [GREETING] + GOOD)
            tally.record("file splits back into exactly the returned lines",
                         path.read_text(encoding="utf-8").splitlines(), lines)
            tally.record("no temporary file is left", listing(side),
                         ["script_2027-03-07.txt"])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                nothing = wavetops.handoff([], day, side)
            tally.record("handoff([]) returns None, prints one line, keeps the file",
                         [nothing, out.getvalue().splitlines(), listing(side),
                          path.read_text(encoding="utf-8")],
                         [None, ["WAVETOPS NO SCRIPT 2027-03-07 grouping failed"],
                          ["script_2027-03-07.txt"], text_of(lines)])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                nothing = wavetops.handoff([], day, tmp / "never_made")
            tally.record("handoff([]) does not create the folder",
                         [nothing, (tmp / "never_made").exists()], [None, False])

            # --- R6, R8: the runner, a model-written week ------------------
            print("\nPART TWO - run_wavetops, weeks that write a file")
            source = groupings / "grouping_2027-03-07.json"
            before = source.read_bytes()
            code, log = go("2027-03-07", [GOOD[0] + "\n" + GOOD[1]])
            tally.record("model week: exit value and log lines", [code, log], [0, [
                "WAVETOPS RUN START <stamp> 2027-03-07",
                "WAVETOPS SELECT 2 of 2 groups",
                "WAVETOPS SCRIPT MODEL ok attempt 1",
                "WAVETOPS RUN END <stamp> written <tmp>/wavetops/script_2027-03-07.txt"]])
            tally.record("model week: the file", script_file("2027-03-07"),
                         text_of([GREETING] + GOOD))
            tally.record("model week: one model call", len(stub.creates), 1)
            tally.record("the grouping file is left byte-identical",
                         source.read_bytes() == before, True)

            code, log = go("2027-03-07", [GOOD_AGAIN[0] + "\n" + GOOD_AGAIN[1]])
            tally.record("rerun: exit value and closing line", [code, log[-1]], [
                0, "WAVETOPS RUN END <stamp> written <tmp>/wavetops/script_2027-03-07.txt"])
            tally.record("rerun replaces the file", script_file("2027-03-07"),
                         text_of([GREETING] + GOOD_AGAIN))
            tally.record("rerun leaves one file and no temporary file",
                         listing(scripts), ["script_2027-03-07.txt"])

            code, log = go("2027-03-07", [timeout_error(), timeout_error()])
            tally.record("pattern fallback: exit value and log lines", [code, log], [0, [
                "WAVETOPS RUN START <stamp> 2027-03-07",
                "WAVETOPS SELECT 2 of 2 groups",
                "WAVETOPS SCRIPT RETRY call APITimeoutError",
                "WAVETOPS SCRIPT FALLBACK call APITimeoutError",
                "WAVETOPS RUN END <stamp> written <tmp>/wavetops/script_2027-03-07.txt"]])
            tally.record("pattern fallback is written like any other",
                         script_file("2027-03-07"), text_of([GREETING] + PATTERN))

            code, log = go("2027-03-14", [])
            tally.record("clear week: exit value and log lines", [code, log], [0, [
                "WAVETOPS RUN START <stamp> 2027-03-14",
                "WAVETOPS SELECT 0 of 1 groups: no vital groups",
                "WAVETOPS RUN END <stamp> written <tmp>/wavetops/script_2027-03-14.txt"]])
            tally.record("clear week is written like any other",
                         script_file("2027-03-14"), text_of([GREETING, CLEAR]))
            tally.record("clear week: no model call", len(stub.creates), 0)

            # --- R7: no script ---------------------------------------------
            print("\nPART THREE - run_wavetops, no script")
            held = listing(scripts)
            code, log = go("2027-03-21", [])
            tally.record("fallback morning: exit value and log lines", [code, log], [0, [
                "WAVETOPS RUN START <stamp> 2027-03-21",
                "WAVETOPS SELECT 0 of 0 groups: fallback: network",
                "WAVETOPS NO SCRIPT 2027-03-21 grouping failed",
                "WAVETOPS RUN END <stamp> no script grouping failed"]])
            tally.record("fallback morning: nothing written, no call",
                         [script_file("2027-03-21"), listing(scripts) == held,
                          len(stub.creates)], [None, True, 0])

            missing = doc["missing_run_date"]
            code, log = go(missing, [])
            tally.record("missing grouping file: exit value and log lines", [code, log], [0, [
                f"WAVETOPS RUN START <stamp> {missing}",
                f"WAVETOPS NO SCRIPT {missing} grouping file missing",
                "WAVETOPS RUN END <stamp> no script grouping file missing"]])
            tally.record("missing grouping file: nothing written, no call, no "
                         "earlier day's file used",
                         [script_file(missing), listing(scripts) == held,
                          len(stub.creates),
                          sum(1 for name in listing(groupings) if name < f"grouping_{missing}.json")],
                         [None, True, 0, 3])

            # --- R8: the rest of the runner --------------------------------
            print("\nPART FOUR - run_wavetops, exits, dates, stamps")
            bad = doc["not_json_run_date"]
            code, log = go(bad, [])
            tally.record("a grouping file that is not JSON raises: RUN START, no RUN END",
                         [code, log], ["JSONDecodeError",
                                       [f"WAVETOPS RUN START <stamp> {bad}"]])
            tally.record("... and writes nothing", script_file(bad), None)

            code, log = go(None, [], argv=[])
            tally.record("no --date: the run date is today's local date", [code, log], [0, [
                "WAVETOPS RUN START <stamp> <today>",
                "WAVETOPS NO SCRIPT <today> grouping file missing",
                "WAVETOPS RUN END <stamp> no script grouping file missing"]])

            with contextlib.redirect_stderr(io.StringIO()):
                try:
                    run_wavetops.main(["--date", "next sunday"], groupings, scripts)
                    refused = None
                except SystemExit as error:
                    refused = error.code
            tally.record("--date that is not a date is refused by the parser", refused, 2)

            stub.reset([])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                run_wavetops.main(["--date", missing], groupings, scripts)
            raw = out.getvalue().splitlines()
            tally.record("RUN START and RUN END carry ISO stamps",
                         [bool(re.fullmatch(r"WAVETOPS RUN START " + STAMP.pattern + r" \S+", raw[0])),
                          bool(re.fullmatch(r"WAVETOPS RUN END " + STAMP.pattern + r" .+", raw[-1]))],
                         [True, True])

            # --- the video step (ruled 2026-12-15) -------------------------
            print("\nPART FIVE - run_wavetops, the video step")
            good = GOOD[0] + "\n" + GOOD[1]
            written = "WAVETOPS RUN END <stamp> written <tmp>/wavetops/script_2027-03-07.txt"
            head = ["WAVETOPS RUN START <stamp> 2027-03-07",
                    "WAVETOPS SELECT 2 of 2 groups",
                    "WAVETOPS SCRIPT MODEL ok attempt 1"]
            video.reset(say=True)
            code, log = go("2027-03-07", [good])
            tally.record("video step: called once, after the script lines and before RUN END",
                         [code, log], [0, head + ["FIXTURE VIDEO STEP", written]])
            tally.record("video step: given the script's lines, the run date and the scripts folder",
                         [len(video.calls), video.calls[0][:3]],
                         [1, ([GREETING] + GOOD, "2027-03-07", str(scripts))])
            tally.record("video step: the script file is in place when it is called",
                         video.calls[0][3], text_of([GREETING] + GOOD))

            video.reset()
            go("2027-03-07", [timeout_error(), timeout_error()])
            tally.record("video step: a pattern-fallback script gets one like any other",
                         [len(video.calls), video.calls[0][0]], [1, [GREETING] + PATTERN])
            video.reset()
            go("2027-03-14", [])
            tally.record("video step: a clear-week script gets one like any other",
                         [len(video.calls), video.calls[0][0]], [1, [GREETING, CLEAR]])

            video.reset()
            go("2027-03-21", [])
            go(missing, [])
            tally.record("video step: never called when no script was written "
                         "(fallback morning, missing grouping file)",
                         len(video.calls), 0)

            video.reset(say=True)
            code, log = go(None, [good],
                           argv=["--date", "2027-03-07", "--script-only"])
            tally.record("--script-only: script written, one SKIPPED line, RUN END unchanged",
                         [code, log],
                         [0, head + ["WAVETOPS VIDEO SKIPPED script only", written]])
            tally.record("--script-only: the video step is not called; the file is written",
                         [len(video.calls), script_file("2027-03-07")],
                         [0, text_of([GREETING] + GOOD)])

            video.reset(result=None)
            code, log = go("2027-03-07", [good])
            tally.record("a video not made (None): exit 0, RUN END keeps its outcome",
                         [code, len(video.calls), log[-1]], [0, 1, written])

            video.reset(result=RuntimeError("fixture: message not delivered"))
            code, log = go("2027-03-07", [GOOD_AGAIN[0] + "\n" + GOOD_AGAIN[1]])
            tally.record("a video step that raises: RUN START and no RUN END",
                         [code, log], ["RuntimeError", head])
            tally.record("... and the script file was already written",
                         script_file("2027-03-07"), text_of([GREETING] + GOOD_AGAIN))

            video.reset()
            other = VideoStep()
            code, log = go("2027-03-07", [good], video=other)
            tally.record("an explicit video argument is used in place of the default",
                         [code, len(other.calls), len(video.calls)], [0, 1, 0])
            tally.record("the runner imports wavetops_video and neither digest nor deliver",
                         [bool(re.search(r"^import wavetops_video$", Path(REPO, "run_wavetops.py").read_text(encoding="utf-8"), re.M))],
                         [True])

            # --- the constants, the module shape, the plist ----------------
            print("\nPART SIX - folders, module shape, plist")
            log_dir = paths.LOG_PATH.parent
            tally.record("SCRIPTS_DIR and GROUPINGS_DIR derive from paths.LOG_PATH",
                         [wavetops.SCRIPTS_DIR == log_dir / "wavetops",
                          wavetops.GROUPINGS_DIR == log_dir / "groupings"], [True, True])
            expression = 'GROUPINGS_DIR = LOG_PATH.parent / "groupings"\n'
            tally.record("digest.py and wavetops.py hold the same groupings expression",
                         [Path(REPO, "digest.py").read_text(encoding="utf-8").count(expression),
                          Path(REPO, "wavetops.py").read_text(encoding="utf-8").count(expression)],
                         [1, 1])
            runner = Path(REPO, "run_wavetops.py").read_text(encoding="utf-8")
            tally.record("wavetops.py has no __main__; the runner has one and "
                         "imports neither digest nor deliver",
                         ["if __name__" in Path(REPO, "wavetops.py").read_text(encoding="utf-8"),
                          'if __name__ == "__main__":' in runner,
                          bool(re.search(r"^\s*(import|from)\s+(digest|deliver)\b", runner, re.M))],
                         [False, True, False])

            def plist(name):
                return plistlib.loads(Path(REPO, name).read_bytes())
            new = plist(NEW_PLIST)
            home = "/Users/__USER__"
            tally.record("plist: label, program, arguments, working directory", [
                new["Label"], new["ProgramArguments"], new["WorkingDirectory"]], [
                "com.nickrusso.dailydigest.wavetops",
                ["/Library/Frameworks/Python.framework/Versions/3.14/bin/python3",
                 f"{home}/Documents/Claude/personal_assistant/run_wavetops.py"],
                f"{home}/Documents/Claude/personal_assistant"])
            tally.record("plist: Sunday 19:00, RunAtLoad false",
                         [new["StartCalendarInterval"], new["RunAtLoad"]],
                         [{"Weekday": 0, "Hour": 19, "Minute": 0}, False])
            tally.record("plist: wavetops.out and wavetops.err beside digest.out", [
                new["StandardOutPath"], new["StandardErrorPath"],
                plist(PLISTS[0])["StandardOutPath"]], [
                f"{home}/Library/Logs/personal_assistant/wavetops.out",
                f"{home}/Library/Logs/personal_assistant/wavetops.err",
                f"{home}/Library/Logs/personal_assistant/digest.out"])
            tally.record("plist: the same keys as the two tracked plists",
                         [sorted(new) == sorted(plist(name)) for name in PLISTS],
                         [True, True])
            tally.record("plist: the program it names exists in the repo",
                         Path(REPO, Path(new["ProgramArguments"][1]).name).is_file(), True)
    finally:
        (anthropic.Anthropic, wavetops.load_env_file,
         run_wavetops.wavetops_video.make_video) = saved
    restored = anthropic.Anthropic is saved[0] and wavetops.load_env_file is saved[1]
    tally.record("client and env loader restored", restored, True)
    tally.record("video step restored",
                 run_wavetops.wavetops_video.make_video is saved[2], True)
    tally.record("the live wavetops folder's listing is unchanged by this run",
                 listing(wavetops.SCRIPTS_DIR) == live_before, True)

    print(f"\nresults: {len(tally.results)}  failures: {tally.failures}")
    digest = hashlib.md5("\n".join(tally.results).encode()).hexdigest()
    print(f"result md5: {digest}")
    if tally.failures:
        raise SystemExit(f"{tally.failures} check(s) failed.")


if __name__ == "__main__":
    main()
