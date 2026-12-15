#!/usr/bin/env python3
"""The weekly wave-tops run: one date's grouping file in, one script file
out, then the week's video and its message (ruled 2026-12-13, R6-R8; the
video step ruled 2026-12-15). The program of the third LaunchAgent,
com.nickrusso.dailydigest.wavetops, Sunday 19:00. Not on the 07:00 path:
neither deliver.py nor watchdog.py imports this module, wavetops or
wavetops_video.

What one run does:
  1. prints WAVETOPS RUN START <ISO stamp> <run date>;
  2. reads <groupings>/grouping_<run date>.json, read-only - the file the
     07:00 run wrote that morning (digest.write_grouping). It fetches
     nothing: no mail, no calendar (the one-pipe ruling, 2026-11-10);
  3. calls wavetops.model_script(), which may make up to two model calls
     and prints its own WAVETOPS lines;
  4. calls wavetops.handoff(), which writes <scripts>/script_<run date>.txt;
  5. when a script file was written, and not under --script-only, calls
     wavetops_video.make_video(): one paid clip, saved to the iCloud folder,
     and one Pushover message. It prints its own WAVETOPS VIDEO lines. No
     script file means no video and no message;
  6. prints WAVETOPS RUN END <ISO stamp> <outcome>.

The run date is today's local date; --date YYYY-MM-DD is for hand runs. The
week spoken is run date + 1 through run date + 7 (wavetops._window).

Outcomes, each exit 0 (R7, R8):
  written <path>                    the script file is in place
  no script grouping file missing   no grouping_<run date>.json: the 07:00
                                    run did not run, died before the write,
                                    or the write failed. One line,
                                    WAVETOPS NO SCRIPT <date> grouping file
                                    missing. No falling back to an earlier
                                    day's file.
  no script grouping failed         the file is a fallback morning (groups
                                    null), so model_script() returned [];
                                    handoff() prints the WAVETOPS NO SCRIPT
                                    line.
The video step runs before RUN END and does not change the outcome named
on that line: the WAVETOPS VIDEO lines carry the video's own result. A video
that was not made, with its not-made message delivered, is still exit 0.

Anything else is an exception - a grouping file that is not JSON, a failed
write, a Pushover message that could not be delivered - and ends the run
non-zero with its traceback on stderr and no RUN END line: a RUN START with
no RUN END is a crashed run, as RUN START with no PRE-SEND is for the digest.

--script-only writes the script and stops there: no video, no message, one
line, WAVETOPS VIDEO SKIPPED script only. With --date it is the way to read
a week's script by hand; it still makes up to two model calls and replaces
that date's script file.

Honest limits: the script is built from the 07:00 file, so a calendar change
made during the day is not in it; the 07:00 fetch stops seven days from its
own clock, so a timed event on run date + 7 after about 07:00 is not in the
file; and the watchdog does not watch this job - a Sunday with no script
pages nobody.

Usage: python3 run_wavetops.py [--date YYYY-MM-DD] [--script-only]
"""
import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

import wavetops
import wavetops_video


def _stamp():
    """RUN START's expression in deliver.py: local time, to the second."""
    return datetime.now().isoformat(timespec="seconds")


def run(run_date, groupings_dir=None, scripts_dir=None, video=None,
        script_only=False):
    """One weekly run for run_date. Returns the script file's path, or None
    when no script was written (both ruled outcomes; see the module
    docstring). The two folder arguments default to wavetops.GROUPINGS_DIR
    and wavetops.SCRIPTS_DIR; the tests pass temporary folders.

    video is the video step, called as video(lines, run_date, scripts_dir)
    once the script file is in place; it defaults to
    wavetops_video.make_video, looked up at call time. The tests pass or
    install a stand-in, so no test reaches the network. script_only skips
    it."""
    groupings_dir = (wavetops.GROUPINGS_DIR if groupings_dir is None
                     else Path(groupings_dir))
    print(f"WAVETOPS RUN START {_stamp()} {run_date.isoformat()}", flush=True)
    source = groupings_dir / f"grouping_{run_date.isoformat()}.json"
    if not source.is_file():
        reason = "grouping file missing"
        print(f"WAVETOPS NO SCRIPT {run_date.isoformat()} {reason}")
        written = None
    else:
        grouping = json.loads(source.read_text(encoding="utf-8"))
        lines = wavetops.model_script(grouping, run_date)
        written = wavetops.handoff(lines, run_date, scripts_dir)
        reason = "grouping failed"
        if written is not None:
            if script_only:
                print("WAVETOPS VIDEO SKIPPED script only", flush=True)
            else:
                if video is None:
                    video = wavetops_video.make_video
                video(lines, run_date, scripts_dir)
    outcome = f"no script {reason}" if written is None else f"written {written}"
    print(f"WAVETOPS RUN END {_stamp()} {outcome}", flush=True)
    return written


def main(argv=None, groupings_dir=None, scripts_dir=None, video=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--date", type=date.fromisoformat, default=None,
                        metavar="YYYY-MM-DD",
                        help="run date for a hand run (default: today)")
    parser.add_argument("--script-only", action="store_true",
                        help="write the script; make no video, send no message")
    args = parser.parse_args(argv)
    run(args.date or date.today(), groupings_dir, scripts_dir, video,
        args.script_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
