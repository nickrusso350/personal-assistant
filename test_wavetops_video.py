#!/usr/bin/env python3
"""wavetops_video.py: the weekly avatar video and its message (ruled
2026-12-15, R1-R8 and the eighteen items ruled after Step 1).

Offline and self-authored. Nothing leaves the machine and nothing is paid:
requests.post and requests.get are replaced by scripted stubs that answer
four addresses only - xAI's send, xAI's status read for the fixture request
id, the fixture clip link, and Pushover - and record any other address as a
violation, which fails the run. time.sleep is a recorder that advances a
fake clock, so nothing waits; wavetops_video.load_env_file is a no-op, so
~/.personal_assistant.env is never read; the three keys are fake values in
os.environ, restored after. The picture is a few invented bytes and every
folder is a temporary one. wavetops_video.CLIPS_DIR and AVATAR_IMAGE are
pointed at paths that do not exist for the whole run, so a slip to a default
cannot reach the iCloud folder or the real picture; the live logs wavetops
folder's listing is compared before and after.

Bodies come from fixtures/wavetops_video_fixtures.json. Only the `done` body
is a captured shape; the file marks every other one, the `failed` body
included, as unverified.

The rerun rulings (2026-12-15, after Step 2) each have their scenarios: A,
which failed sends close the date with a marker and which leave it open, and
a rerun stopped by the marker; B, a failed generation's id set aside and the
date open again; D, the same for a `done` answer with no link; C, a downloaded clip found in the work folder moved and
delivered with no request to xAI.

Each scenario pins: the result, the calls made to each address, the waits,
the files left in the work and clip folders, the message and whether it
carries the link, and every log line. Expected values are typed here from
the rulings before the run. Stamps do not occur; the temporary folders are
masked, so the closing md5 is the same on every run.

Usage: python3 test_wavetops_video.py
"""
import contextlib
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

import requests                                                 # noqa: E402
from urllib3 import exceptions as u3                            # noqa: E402

import wavetops                                                 # noqa: E402
import wavetops_video as wv                                     # noqa: E402

FIXTURE = json.loads(Path(REPO, "fixtures",
                          "wavetops_video_fixtures.json").read_text("utf-8"))
RUN_DATE = date.fromisoformat(FIXTURE["run_date"])
REQUEST_ID = FIXTURE["request_id"]
CLIP_URL = FIXTURE["clip_url"]
SCRIPTS = FIXTURE["scripts"]
BODY = {name: entry["body"] for name, entry in FIXTURE["bodies"].items()}

SEND_URL = "https://api.x.ai/v1/videos/generations"
STATUS_URL = "https://api.x.ai/v1/videos/fixture-request-0001"
PUSH_URL = "https://api.pushover.net/1/messages.json"
ENV = {"XAI_API_KEY": "fixture-xai-key-value",
       "PUSHOVER_USER_KEY": "fixture-pushover-user-value",
       "PUSHOVER_APP_TOKEN": "fixture-pushover-token-value"}
PICTURE = b"FIXTURE-PICTURE-BYTES"
CLIP = b"FIXTURE-CLIP-BYTES-0001"                # 23 bytes
EARLIER = b"EARLIER-FIXTURE-CLIP"

CLIP_NAME = "wavetop_2026-12-20.mp4"
REQUEST_NAME = "request_2026-12-20.txt"
RETIRED_NAME = "request_2026-12-20.failed.txt"
MARKER_NAME = "closed_2026-12-20.txt"
V = "WAVETOPS VIDEO "
SEND21 = V + "SEND grok-imagine-video-1.5 21 words 10s 720p"
REQ = V + "REQUEST fixture-request-0001"
RESUME = V + "RESUME fixture-request-0001"
PENDING = V + "STATUS pending"
DONE = V + "STATUS done"
CLIPLINE = V + "CLIP 9s $1.2700 moderation true"
SAVED = V + "SAVED <clips>/wavetop_2026-12-20.mp4 23 bytes"
SYNC_WAIT = V + "SYNC WAIT 150s"
DELIVERED = V + "DELIVERED"
NOT_MADE_LINE = V + "NOT MADE delivered"
CLOSED = V + "CLOSED <work>/closed_2026-12-20.txt"
BLOCKED = V + "BLOCKED <work>/closed_2026-12-20.txt"
RETIRED = V + "REQUEST RETIRED fixture-request-0001"
HELD = V + "HELD <work>/wavetop_2026-12-20.mp4"
NOT_MADE = "This week's video was not made."
THREE = SCRIPTS["three_lines"]
MSG = "\n".join(THREE)
MSG_NOT_MADE = NOT_MADE + "\n" + MSG
FAILED_TEXT = json.dumps(BODY["failed"])

OK_SEND = (200, BODY["send_ok"])
OK_DONE = (200, BODY["done"])
OK_PENDING = (200, BODY["pending"])
OK_CLIP = (200, CLIP)
OK_PUSH = (200, {"status": 1})


def name_resolution():
    """requests' shape for a connection never established (adapters.py's
    MaxRetryError branch), as test_send_push_retry.py builds it."""
    reason = u3.NameResolutionError(
        "fixture.invalid", None, socket.gaierror(8, "fixture: not known"))
    return requests.ConnectionError(u3.MaxRetryError(None, "/", reason=reason))


def dropped_after_send():
    return requests.ConnectionError(u3.ProtocolError(
        "Connection aborted.", ConnectionResetError(54, "fixture reset")))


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


def response(http_status, body):
    """A real requests.Response. body: bytes as they are, anything else as
    JSON text."""
    r = requests.Response()
    r.status_code = http_status
    r.reason = "fixture"
    r._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return r


class Net:
    """The scripted network. Each address has a queue of outcomes: an
    exception instance to raise, or (http status, body). `forever` repeats
    one outcome for the status read."""

    def __init__(self, send, status, clip, push, forever=None):
        self.queues = {"send": list(send), "status": list(status),
                       "clip": list(clip), "push": list(push)}
        self.forever = forever
        self.calls = {"send": [], "status": [], "clip": [], "push": []}
        self.violations = []
        self.sleeps = []
        self.clock = 0.0

    def _answer(self, which, kwargs):
        self.calls[which].append(kwargs)
        if which == "status" and self.forever is not None:
            step = self.forever
        elif not self.queues[which]:
            raise AssertionError(f"unscripted call to {which}")
        else:
            step = self.queues[which].pop(0)
        if isinstance(step, Exception):
            raise step
        return response(*step)

    def post(self, url, **kwargs):
        if url == SEND_URL:
            return self._answer("send", kwargs)
        if url == PUSH_URL:
            return self._answer("push", kwargs)
        self.violations.append(("POST", url))
        raise AssertionError(f"unexpected POST {url}")

    def get(self, url, **kwargs):
        if url == STATUS_URL:
            return self._answer("status", kwargs)
        if url == CLIP_URL:
            return self._answer("clip", kwargs)
        self.violations.append(("GET", url))
        raise AssertionError(f"unexpected GET {url}")

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.clock += seconds

    def now(self):
        return self.clock


def listing(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else None


def run_scenario(spec, root):
    """Run make_video once under the scripted network. Returns
    (observations, net, work folder, clips folder, raw output)."""
    work, clips, image = root / "work", root / "clips", root / "picture.jpg"
    if spec.get("clips_exist", True):
        clips.mkdir()
    if spec.get("image_exists", True):
        image.write_bytes(PICTURE)
    for name, data in spec.get("work_files", {}).items():
        work.mkdir(exist_ok=True)
        (work / name).write_bytes(data)
    for name, data in spec.get("clip_files", {}).items():
        (clips / name).write_bytes(data)
    net = Net(spec.get("send", []), spec.get("status", []),
              spec.get("clip", []), spec.get("push", [OK_PUSH]),
              spec.get("forever"))
    real_replace = os.replace

    def replace(src, dst):
        if spec.get("break_move") and Path(dst).parent == clips:
            raise PermissionError(1, "fixture: operation not permitted")
        return real_replace(src, dst)

    saved = (requests.post, requests.get, wv.time.sleep, wv._now,
             wv.load_env_file, wv.os.replace)
    saved_env = {k: os.environ.get(k) for k in ENV}
    requests.post, requests.get = net.post, net.get
    wv.time.sleep, wv._now = net.sleep, net.now
    wv.load_env_file = lambda: None
    wv.os.replace = replace
    for k, v in ENV.items():
        if k in spec.get("drop_env", ()):
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            try:
                got = wv.make_video(SCRIPTS[spec.get("script", "three_lines")],
                                    RUN_DATE, work, clips, image)
                result = None if got is None else got.name
            except RuntimeError:
                result = "RuntimeError"
    finally:
        (requests.post, requests.get, wv.time.sleep, wv._now,
         wv.load_env_file, wv.os.replace) = saved
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    raw = out.getvalue()
    log = raw.replace(str(clips), "<clips>").replace(str(work), "<work>")
    pushes = net.calls["push"]
    sleeps = net.sleeps
    observed = {
        "result": result,
        "calls": [len(net.calls[k]) for k in ("send", "status", "clip", "push")],
        "sleeps": (sleeps if len(sleeps) <= 6
                   else f"{len(sleeps)}x{sorted(set(sleeps))}"),
        "work": listing(work),
        "clips": listing(clips),
        "message": pushes[-1]["data"]["message"] if pushes else None,
        "link": bool(pushes) and "url" in pushes[-1]["data"],
        "log": log.splitlines(),
    }
    return observed, net, work, clips, raw


def want(result, calls, log, *, sleeps=(), work=None, clips=(), message=None,
         link=False):
    return {"result": result, "calls": calls,
            "sleeps": sleeps if isinstance(sleeps, str) else list(sleeps),
            "work": work, "clips": None if clips is None else list(clips),
            "message": message, "link": link, "log": log}


def failed(stage_and_cause):
    return V + "FAILED " + stage_and_cause


# (name, scenario, expected observations). Expected values typed from the
# rulings before the run.
SCENARIOS = [
    # --- the good week ---------------------------------------------------
    ("good week: send once, wait, download, save, message with the link",
     {"send": [OK_SEND], "status": [OK_PENDING, OK_PENDING, OK_DONE],
      "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 3, 1, 1],
          [SEND21, REQ, PENDING, DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[10, 10, 150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("item 15: a clear-week script gets a video like any other",
     {"script": "clear_week", "send": [OK_SEND], "status": [OK_DONE],
      "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 1, 1, 1],
          [V + "SEND grok-imagine-video-1.5 8 words 5s 720p", REQ, DONE,
           CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message="Good Evening Nick.\nThe week ahead is clear.", link=True)),
    ("item 17: over 35 words is capped at 15 s and logged",
     {"script": "over_35_words", "send": [OK_SEND], "status": [OK_DONE],
      "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 1, 1, 1],
          [V + "OVER 38 words",
           V + "SEND grok-imagine-video-1.5 38 words 15s 720p", REQ, DONE,
           CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message="\n".join(SCRIPTS["over_35_words"]), link=True)),
    # --- R2: the send is never retried ------------------------------------
    ("A: send times out - sent once, not retried; ambiguous, so the date is "
     "closed",
     {"send": [requests.ReadTimeout("fixture read timeout")]},
     want(None, [1, 0, 0, 1],
          [SEND21, CLOSED, failed("send ReadTimeout"), NOT_MADE_LINE],
          work=[MARKER_NAME], message=MSG_NOT_MADE)),
    ("A: send dropped after the request went out - not retried; the date is "
     "closed",
     {"send": [dropped_after_send()]},
     want(None, [1, 0, 0, 1],
          [SEND21, CLOSED, failed("send ConnectionError"), NOT_MADE_LINE],
          work=[MARKER_NAME], message=MSG_NOT_MADE)),
    ("A: send answered 500 - sent once, not retried; the date is closed",
     {"send": [(500, b"fixture server text")]},
     want(None, [1, 0, 0, 1],
          [SEND21, CLOSED, failed("send HTTP 500 fixture server text"),
           NOT_MADE_LINE],
          work=[MARKER_NAME], message=MSG_NOT_MADE)),
    ("A: send answered 200 with no request_id - the date is closed",
     {"send": [(200, BODY["send_no_id"])]},
     want(None, [1, 0, 0, 1],
          [SEND21, CLOSED,
           failed('send no request_id '
                  '{"note": "fixture answer with no request id"}'),
           NOT_MADE_LINE],
          work=[MARKER_NAME], message=MSG_NOT_MADE)),
    ("A: send never connected - not retried in the run; known to have "
     "produced nothing, so no marker",
     {"send": [name_resolution()]},
     want(None, [1, 0, 0, 1],
          [SEND21, failed("send ConnectionError"), NOT_MADE_LINE],
          message=MSG_NOT_MADE)),
    ("A: send refused with a 4xx - xAI's text is the cause; no marker",
     {"send": [(400, BODY["send_refused"])]},
     want(None, [1, 0, 0, 1],
          [SEND21, failed('send HTTP 400 {"error": "fixture refusal text"}'),
           NOT_MADE_LINE],
          message=MSG_NOT_MADE)),
    ("A: a rerun that finds the marker sends nothing to xAI and no second "
     "message",
     {"work_files": {MARKER_NAME: b"send ReadTimeout\n"}, "push": []},
     want(None, [0, 0, 0, 0], [BLOCKED], work=[MARKER_NAME])),
    ("A: the marker deleted by hand - the date is open and the rerun sends",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("A: a request id on disk beside a marker - the wait resumes (free)",
     {"work_files": {MARKER_NAME: b"x\n",
                     REQUEST_NAME: b"fixture-request-0001\n"},
      "status": [OK_DONE], "clip": [OK_CLIP]},
     want(CLIP_NAME, [0, 1, 1, 1],
          [RESUME, DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[MARKER_NAME, REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    # --- the wait ----------------------------------------------------------
    ("B: generation failed (unverified shape) - body logged, the request id "
     "set aside",
     {"send": [OK_SEND], "status": [OK_PENDING, (200, BODY["failed"])]},
     want(None, [1, 2, 0, 1],
          [SEND21, REQ, PENDING, V + "STATUS failed", RETIRED,
           failed("generation " + FAILED_TEXT), NOT_MADE_LINE],
          sleeps=[10], work=[RETIRED_NAME], message=MSG_NOT_MADE)),
    ("B: a failed body that carries a cost - the cost is logged",
     {"send": [OK_SEND], "status": [(200, BODY["failed_with_cost"])]},
     want(None, [1, 1, 0, 1],
          [SEND21, REQ, V + "STATUS failed", V + "COST $0.5000", RETIRED,
           failed("generation " + json.dumps(BODY["failed_with_cost"])),
           NOT_MADE_LINE],
          work=[RETIRED_NAME], message=MSG_NOT_MADE)),
    ("B, D: a rerun after a retired request - the date is open, a new "
     "request is sent",
     {"work_files": {RETIRED_NAME: b"fixture-request-0000\n"},
      "send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[RETIRED_NAME, REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("the wait limit leaves the request id: a rerun resumes, never sends",
     {"work_files": {REQUEST_NAME: b"fixture-request-0001\n"},
      "status": [OK_PENDING, OK_DONE], "clip": [OK_CLIP]},
     want(CLIP_NAME, [0, 2, 1, 1],
          [RESUME, PENDING, DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[10, 150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("item 10, D: done with no link is a failure; cost and moderation "
     "logged as returned; the request id set aside",
     {"send": [OK_SEND], "status": [(200, BODY["done_no_url"])]},
     want(None, [1, 1, 0, 1],
          [SEND21, REQ, DONE, V + "CLIP 9s $1.2700 moderation false", RETIRED,
           failed("link " + json.dumps(BODY["done_no_url"])), NOT_MADE_LINE],
          work=[RETIRED_NAME], message=MSG_NOT_MADE)),
    ("D: a resumed wait that ends done with no link - the id set aside, so "
     "the next rerun is open",
     {"work_files": {REQUEST_NAME: b"fixture-request-0001\n"},
      "status": [(200, BODY["done_no_url"])]},
     want(None, [0, 1, 0, 1],
          [RESUME, DONE, V + "CLIP 9s $1.2700 moderation false", RETIRED,
           failed("link " + json.dumps(BODY["done_no_url"])), NOT_MADE_LINE],
          work=[RETIRED_NAME], message=MSG_NOT_MADE)),
    ("wait limit: 90 reads 10 s apart, then the failure path",
     {"send": [OK_SEND], "forever": OK_PENDING},
     want(None, [1, 90, 0, 1],
          [SEND21, REQ, PENDING, failed("wait limit 900s"), NOT_MADE_LINE],
          sleeps="90x[10]", work=[REQUEST_NAME], message=MSG_NOT_MADE)),
    ("HTTP 202 is xAI still working: pending, logged once, not a failure",
     {"send": [OK_SEND],
      "status": [(202, b""), (202, b""), (202, b""), OK_DONE],
      "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 4, 1, 1],
          [SEND21, REQ, V + "STATUS pending (HTTP 202)", DONE, CLIPLINE, SAVED,
           SYNC_WAIT, DELIVERED],
          sleeps=[10, 10, 10, 150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("item 8: failed reads are logged and polling continues; an unknown "
     "status keeps waiting",
     {"send": [OK_SEND],
      "status": [requests.ConnectionError("fixture hiccup"), (500, b"x"),
                 (200, b"not json"), (200, BODY["queued"]), OK_DONE],
      "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 5, 1, 1],
          [SEND21, REQ, V + "READ FAILED ConnectionError",
           V + "READ FAILED HTTP 500", V + "READ FAILED not JSON",
           V + "STATUS queued", DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[10, 10, 10, 10, 150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    # --- download and save -------------------------------------------------
    ("item 9: download fails twice, third attempt saves the clip",
     {"send": [OK_SEND], "status": [OK_DONE],
      "clip": [requests.ReadTimeout("fixture"), (403, b""), OK_CLIP]},
     want(CLIP_NAME, [1, 1, 3, 1],
          [SEND21, REQ, DONE, CLIPLINE,
           V + "DOWNLOAD ATTEMPT 1/3 failed: ReadTimeout",
           V + "DOWNLOAD ATTEMPT 2/3 failed: HTTP 403", SAVED,
           SYNC_WAIT, DELIVERED],
          sleeps=[10, 10, 150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("download fails three times: the failure path",
     {"send": [OK_SEND], "status": [OK_DONE],
      "clip": [(200, b""), (500, b"x"),
               requests.ConnectionError("fixture")]},
     want(None, [1, 1, 3, 1],
          [SEND21, REQ, DONE, CLIPLINE,
           V + "DOWNLOAD ATTEMPT 1/3 failed: empty",
           V + "DOWNLOAD ATTEMPT 2/3 failed: HTTP 500",
           V + "DOWNLOAD ATTEMPT 3/3 failed: ConnectionError",
           failed("download ConnectionError"), NOT_MADE_LINE],
          sleeps=[10, 10], work=[REQUEST_NAME], message=MSG_NOT_MADE)),
    ("item 5: the move into the clip folder fails; the clip stays in the "
     "work folder",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP],
      "break_move": True},
     want(None, [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, failed("save PermissionError"),
           NOT_MADE_LINE],
          work=[REQUEST_NAME, CLIP_NAME], message=MSG_NOT_MADE)),
    ("C: a rerun that finds the downloaded clip moves it and delivers - no "
     "request to xAI",
     {"work_files": {REQUEST_NAME: b"fixture-request-0001\n",
                     CLIP_NAME: CLIP}},
     want(CLIP_NAME, [0, 0, 0, 1], [HELD, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("C: the held clip needs no xAI key",
     {"work_files": {CLIP_NAME: CLIP}, "drop_env": ("XAI_API_KEY",)},
     want(CLIP_NAME, [0, 0, 0, 1], [HELD, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[], clips=[CLIP_NAME], message=MSG, link=True)),
    ("C: the move fails again - the clip stays, the failure path",
     {"work_files": {REQUEST_NAME: b"fixture-request-0001\n",
                     CLIP_NAME: CLIP}, "break_move": True},
     want(None, [0, 0, 0, 1],
          [HELD, failed("save PermissionError"), NOT_MADE_LINE],
          work=[REQUEST_NAME, CLIP_NAME], message=MSG_NOT_MADE)),
    ("C: a held clip wins over a marker",
     {"work_files": {MARKER_NAME: b"x\n", CLIP_NAME: CLIP}},
     want(CLIP_NAME, [0, 0, 0, 1], [HELD, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[MARKER_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    # --- item 3 and item 6: reruns ------------------------------------------
    ("item 3: that date's clip is already saved - no clip, no message",
     {"clip_files": {CLIP_NAME: EARLIER}, "push": []},
     want(CLIP_NAME, [0, 0, 0, 0],
          [V + "SKIP already made <clips>/wavetop_2026-12-20.mp4"],
          clips=[CLIP_NAME])),
    ("item 3: an evicted clip's placeholder counts as already saved",
     {"clip_files": {".wavetop_2026-12-20.mp4.icloud": b""}, "push": []},
     want(CLIP_NAME, [0, 0, 0, 0],
          [V + "SKIP already made <clips>/wavetop_2026-12-20.mp4"],
          clips=[".wavetop_2026-12-20.mp4.icloud"])),
    ("another date's clip in the folder does not skip this date",
     {"clip_files": {"wavetop_2026-12-13.mp4": EARLIER},
      "send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP]},
     want(CLIP_NAME, [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[REQUEST_NAME],
          clips=["wavetop_2026-12-13.mp4", CLIP_NAME],
          message=MSG, link=True)),
    ("item 6: a request id on disk and no clip - resume, never send",
     {"work_files": {REQUEST_NAME: b"fixture-request-0001\n"},
      "status": [OK_DONE], "clip": [OK_CLIP]},
     want(CLIP_NAME, [0, 1, 1, 1],
          [RESUME, DONE, CLIPLINE, SAVED, SYNC_WAIT, DELIVERED],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("item 6: a resumed wait that ends in failure is the failure path",
     {"work_files": {REQUEST_NAME: b"fixture-request-0001\n"},
      "status": [(200, BODY["failed"])]},
     want(None, [0, 1, 0, 1],
          [RESUME, V + "STATUS failed", RETIRED,
           failed("generation " + FAILED_TEXT), NOT_MADE_LINE],
          work=[RETIRED_NAME], message=MSG_NOT_MADE)),
    ("an empty request file: nothing is sent",
     {"work_files": {REQUEST_NAME: b"\n"}},
     want(None, [0, 0, 0, 1],
          [failed("request empty file"), NOT_MADE_LINE],
          work=[REQUEST_NAME], message=MSG_NOT_MADE)),
    # --- failures before anything is paid ----------------------------------
    ("the clip folder cannot be listed: failure before any paid request",
     {"clips_exist": False},
     want(None, [0, 0, 0, 1],
          [failed("folder FileNotFoundError"), NOT_MADE_LINE],
          clips=None, message=MSG_NOT_MADE)),
    ("XAI_API_KEY missing: failure before any paid request",
     {"drop_env": ("XAI_API_KEY",)},
     want(None, [0, 0, 0, 1],
          [failed("key Missing environment variable: XAI_API_KEY"),
           NOT_MADE_LINE],
          message=MSG_NOT_MADE)),
    ("the picture is missing: failure before any paid request",
     {"image_exists": False},
     want(None, [0, 0, 0, 1],
          [failed("image FileNotFoundError"), NOT_MADE_LINE],
          message=MSG_NOT_MADE)),
    ("a Pushover key missing: raises before anything is spent",
     {"drop_env": ("PUSHOVER_APP_TOKEN",), "push": []},
     want("RuntimeError", [0, 0, 0, 0], [])),
    # --- item 13: the message --------------------------------------------
    ("message: connection never established is sent again (11/07 boundary)",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP],
      "push": [name_resolution(), OK_PUSH]},
     want(CLIP_NAME, [1, 1, 1, 2],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT,
           V + "PUSH ATTEMPT 1/3 failed: ConnectionError", DELIVERED],
          sleeps=[150, 60], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("message: a read timeout raises at once; the clip is saved",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP],
      "push": [requests.ReadTimeout("fixture")]},
     want("RuntimeError", [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("message: dropped after send raises at once",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP],
      "push": [dropped_after_send()]},
     want("RuntimeError", [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("message: a 4xx raises at once",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP],
      "push": [(400, {"status": 0})]},
     want("RuntimeError", [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("message: a 200 Pushover did not accept raises at once",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP],
      "push": [(200, {"status": 0})]},
     want("RuntimeError", [1, 1, 1, 1],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT],
          sleeps=[150], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("message: three 5xx answers, then it raises",
     {"send": [OK_SEND], "status": [OK_DONE], "clip": [OK_CLIP],
      "push": [(503, b"x")] * 3},
     want("RuntimeError", [1, 1, 1, 3],
          [SEND21, REQ, DONE, CLIPLINE, SAVED, SYNC_WAIT,
           V + "PUSH ATTEMPT 1/3 failed: HTTP 503",
           V + "PUSH ATTEMPT 2/3 failed: HTTP 503",
           V + "PUSH ATTEMPT 3/3 failed: HTTP 503"],
          sleeps=[150, 60, 60], work=[REQUEST_NAME], clips=[CLIP_NAME],
          message=MSG, link=True)),
    ("the not-made message itself fails: raises",
     {"send": [requests.ReadTimeout("fixture")],
      "push": [(400, {"status": 0})]},
     want("RuntimeError", [1, 0, 0, 1],
          [SEND21, CLOSED, failed("send ReadTimeout")],
          work=[MARKER_NAME], message=MSG_NOT_MADE)),
]

PROMPT_WANT = (
    "The woman in the image is Angelica, a British novelist, standing in her "
    "study. She looks into the camera and speaks warmly, at a calm "
    "conversational pace, in a refined English accent. She says: "
    "\"Good Evening Nick. On Monday you have Fixture review at 9 AM. On "
    "Wednesday you have Sample lunch at 2:30 PM.\" She finishes with a small "
    "smile. The camera stays still. No music, no captions, no on-screen text."
)
# R3: min(15, ceil(words / 2.5 + 1)). 27 and 20 are the measured scripts.
SECONDS_WANT = {1: 2, 2: 2, 3: 3, 5: 3, 8: 5, 20: 9, 21: 10, 27: 12, 34: 15,
                35: 15, 36: 15, 42: 15}


class Results:
    def __init__(self):
        self.lines = []
        self.failures = 0

    def record(self, name, got, expected):
        if got == expected:
            line = f"{name}. OK"
        else:
            line = f"{name}. FAIL\n     got  {got!r}\n     want {expected!r}"
            self.failures += 1
        self.lines.append(line)
        print(line)


def main():
    provenance()
    results = Results()
    live_before = listing(wavetops.SCRIPTS_DIR)
    saved_settings = (wv.CLIPS_DIR, wv.AVATAR_IMAGE)
    real = (requests.post, requests.get, wv.time.sleep, wv._now,
            wv.load_env_file, os.replace)
    everything = []
    violations = []
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        wv.CLIPS_DIR = temp / "no-such-clip-folder"
        wv.AVATAR_IMAGE = temp / "no-such-picture.jpg"
        try:
            # --- pure rules -------------------------------------------------
            results.record(
                "R3: clip seconds for each word count",
                {w: wv.clip_seconds(w) for w in SECONDS_WANT}, SECONDS_WANT)
            results.record("R1: the prompt, the script joined by single spaces",
                           wv.video_prompt(THREE), PROMPT_WANT)
            results.record(
                "R1: a script holding braces and quotation marks goes in "
                "verbatim",
                wv.video_prompt(['A {budget} "quoted" line.']),
                PROMPT_WANT.replace(
                    "Good Evening Nick. On Monday you have Fixture review at "
                    "9 AM. On Wednesday you have Sample lunch at 2:30 PM.",
                    'A {budget} "quoted" line.'))
            results.record("item 2: the clip's file name",
                           wv.clip_name(RUN_DATE), CLIP_NAME)

            # --- scenarios ----------------------------------------------------
            for index, (name, spec, expected) in enumerate(SCENARIOS):
                root = temp / f"s{index:02d}"
                root.mkdir()
                got, net, work, clips, raw = run_scenario(spec, root)
                results.record(name, got, expected)
                everything.append(raw)
                violations.extend(net.violations)
                if index == 0:
                    good = (net, work, clips)

            # --- the good week, in detail ----------------------------------
            net, work, clips = good
            sent = net.calls["send"][0]
            results.record(
                "R2: the request body is the five ruled fields",
                sent["json"],
                {"model": "grok-imagine-video-1.5", "prompt": PROMPT_WANT,
                 "image": {"url": "data:image/jpeg;base64,"
                                  "RklYVFVSRS1QSUNUVVJFLUJZVEVT"},
                 "duration": 10, "resolution": "720p"})
            results.record(
                "R1: no named voice is sent",
                "reference_audios" in sent["json"], False)
            results.record(
                "R2: bearer key on the send and on every status read",
                [sent["headers"]] + [c["headers"] for c in net.calls["status"]],
                [{"Authorization": "Bearer fixture-xai-key-value"}] * 4)
            results.record(
                "the clip link is fetched with no key",
                [sorted(c) for c in net.calls["clip"]], [["timeout"]])
            results.record(
                "item 7: timeouts - send, status, download, message",
                [sent["timeout"], net.calls["status"][0]["timeout"],
                 net.calls["clip"][0]["timeout"],
                 net.calls["push"][0]["timeout"]],
                [120, 60, 300, 15])
            results.record(
                "R5: the message's fields",
                net.calls["push"][0]["data"],
                {"token": "fixture-pushover-token-value",
                 "user": "fixture-pushover-user-value",
                 "title": "This week's wave-tops", "message": MSG,
                 "url": "shortcuts://run-shortcut?name=Wavetop",
                 "url_title": "This week's video"})
            results.record(
                "item 6: the request id file's bytes",
                (work / REQUEST_NAME).read_bytes(), b"fixture-request-0001\n")
            results.record("R4: the saved clip's bytes",
                           (clips / CLIP_NAME).read_bytes(), CLIP)

            # --- across every scenario -------------------------------------
            skip = next(i for i, s in enumerate(SCENARIOS)
                        if s[0].startswith("item 3: that date's clip"))
            results.record(
                "item 3: a clip already saved is left byte-identical",
                (temp / f"s{skip:02d}" / "clips" / CLIP_NAME).read_bytes(),
                EARLIER)
            failed_messages = [
                s[2]["message"] for s in SCENARIOS
                if s[2]["message"] is not None and not s[2]["link"]]
            results.record(
                "R6: every not-made message begins with the fixed sentence "
                "and carries no link",
                (len(failed_messages),
                 all(m == MSG_NOT_MADE for m in failed_messages)), (20, True))
            closing = next(i for i, s in enumerate(SCENARIOS)
                           if s[0].startswith("A: send times out"))
            results.record(
                "A: the marker's bytes are the stage and the cause",
                (temp / f"s{closing:02d}" / "work" / MARKER_NAME).read_bytes(),
                b"send ReadTimeout\n")
            output = "".join(everything)
            leaked = [what for what, text in (
                ("xAI key", ENV["XAI_API_KEY"]),
                ("Pushover user key", ENV["PUSHOVER_USER_KEY"]),
                ("Pushover token", ENV["PUSHOVER_APP_TOKEN"]),
                ("clip link", CLIP_URL), ("script text", "Fixture review"),
                ("script text", "Sample lunch"),
                ("greeting", "Good Evening")) if text in output]
            results.record(
                "R8: no key, no clip link and no script text in any log line",
                leaked, [])
            results.record("no request to any address beyond the four scripted",
                           violations, [])
            results.record(
                "the default folders were never used",
                (wv.CLIPS_DIR.exists(), wv.AVATAR_IMAGE.exists()),
                (False, False))
        finally:
            wv.CLIPS_DIR, wv.AVATAR_IMAGE = saved_settings
    results.record(
        "stubs restored",
        (requests.post, requests.get, wv.time.sleep, wv._now,
         wv.load_env_file, os.replace) == real, True)
    results.record("the live logs wavetops folder's listing is unchanged",
                   listing(wavetops.SCRIPTS_DIR), live_before)
    results.record(
        "the fixture file marks the failed body as an unverified shape",
        FIXTURE["bodies"]["failed"]["_shape"].startswith("UNVERIFIED SHAPE"),
        True)

    digest = hashlib.md5("\n".join(results.lines).encode("utf-8")).hexdigest()
    print(f"\n{len(results.lines)} results, {results.failures} failed. "
          f"md5 {digest}")
    if results.failures:
        raise SystemExit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()
