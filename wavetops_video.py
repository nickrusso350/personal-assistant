"""The weekly avatar video: one script in, one clip saved, one Pushover
message (ruled 2026-12-15, R1-R8 and the eighteen items ruled after Step 1).

Video side only. Not on the 07:00 path: neither deliver.py nor watchdog.py
imports this module. It is called by the Sunday runner after the script file
is written; no script file means no video.

What make_video() does, in order:
  1. reads the three keys (names only: XAI_API_KEY, PUSHOVER_USER_KEY,
     PUSHOVER_APP_TOKEN). A missing Pushover key raises before anything is
     spent, because no message could be delivered either way;
  2. lists the clip folder. That date's clip already there: WAVETOPS VIDEO
     SKIP, no second clip, no second message (item 3) - a paid clip is never
     overwritten. A folder that cannot be listed is a failure before any
     paid request;
  3. a rerun acts on what the earlier run left, and may send a new paid
     request only when the earlier attempt is known to have produced nothing
     (the rerun rulings A, B, C; the order is in _make's docstring):
     - the downloaded clip still in the logs folder: the move is retried and
       the message sent, with no request to xAI (C);
     - a request id on disk: the wait resumes on it and nothing is sent again
       (item 6). A wait that hit the limit leaves the id there;
     - a closed-date marker, closed_<date>.txt: nothing is sent to xAI and no
       second not-made message goes out (A). The marker is left by a send
       that may have been accepted - a timeout, a connection dropped after
       the request went out, a 5xx, a 200 with no request id. Nick reopens
       the date by deleting the file. A send that never connected, or that
       xAI refused with a 4xx, leaves no marker;
     - a `failed` generation, and a `done` answer with no link, are
       terminal: the id is renamed to request_<date>.failed.txt, so the date
       is open again (B, D);
  4. otherwise the paid request, sent ONCE and never retried (R2). A send
     that times out or errors may still have been accepted and billed, so it
     raises into the failure path - the standing "timeouts on writes raise,
     never retry" ruling applied to a paid request. The request id is
     written to disk before waiting begins;
  5. waits: a status read every POLL_SECONDS up to WAIT_LIMIT_SECONDS. The
     read is idempotent; a failed read is logged and polling continues
     (item 8). Only `done` and `failed` end the wait;
  6. on `done`, downloads the clip at once (the link is temporary; three
     attempts, item 9) into the logs wavetops folder, then renames it into
     the clip folder, so the clip appears there complete (R4, item 4);
  7. waits SYNC_WAIT_SECONDS (ruled 2026-12-16), so iCloud has time to
     carry the clip to the phone. A fixed pause: nothing confirms the
     upload (see Honest limits). Only a run that has just moved a clip
     into the clip folder waits;
  8. one Pushover message (R5): the script, one line per line, with the
     Shortcut link. Its own post, as watchdog.py has its own; send_push.py
     is imported for the 11/07 retry boundary only and is not edited.

Any failure after step 1 (R6) is one line, WAVETOPS VIDEO FAILED <stage>
<cause>, and one message: NOT_MADE, then the script lines, no link. The
cause is xAI's own response text as returned (first CAUSE_LIMIT characters,
line breaks as spaces) or the exception's class name. No cause is matched:
a failure is `status` `failed`, or `done` with no `video.url` (item 10);
`respect_moderation` is logged as returned and decides nothing. Exception
text is never logged, so neither a key nor the clip's link reaches the log.

Clip length (R3): min(15, ceil(words / 2.5 + 1)), words the whitespace-split
count of the whole script. Measured basis: 27 words ended at 9.94 s, 20 at
7.96 s. Above OVER_WORDS the clip is capped and WAVETOPS VIDEO OVER is
logged (item 17).

Log lines, none carrying a key, the script, or the clip's link:
  WAVETOPS VIDEO SKIP already made <path>
  WAVETOPS VIDEO OVER <words> words
  WAVETOPS VIDEO SEND <model> <words> words <seconds>s <resolution>
  WAVETOPS VIDEO REQUEST <id>            the id is on disk
  WAVETOPS VIDEO RESUME <id>             a rerun waiting on an earlier send
  WAVETOPS VIDEO HELD <path>             a rerun moving an earlier download
  WAVETOPS VIDEO CLOSED <path>           the marker was left (CLOSE FAILED
                                         <what> when it could not be)
  WAVETOPS VIDEO BLOCKED <path>          a rerun stopped by the marker
  WAVETOPS VIDEO COST $<cost>            a `failed` body that carries a cost
  WAVETOPS VIDEO REQUEST RETIRED <id>    a failed or linkless request's id
                                         set aside
                                         (REQUEST KEPT <what> when the
                                         rename failed)
  WAVETOPS VIDEO STATUS <status>         on each change
  WAVETOPS VIDEO STATUS pending (HTTP 202)  xAI still working
  WAVETOPS VIDEO READ FAILED <what>      a status read; polling continues
  WAVETOPS VIDEO CLIP <seconds>s $<cost> moderation <as returned>
  WAVETOPS VIDEO DOWNLOAD ATTEMPT <i>/<n> failed: <what>
  WAVETOPS VIDEO SAVED <path> <bytes> bytes
  WAVETOPS VIDEO SYNC WAIT <seconds>s    the pause before the message
  WAVETOPS VIDEO DELIVERED               the good-week message was accepted
  WAVETOPS VIDEO FAILED <stage> <cause>
  WAVETOPS VIDEO NOT MADE delivered      the failed-week message was accepted
  WAVETOPS VIDEO PUSH ATTEMPT <i>/<n> failed: <what>

Honest limits:
- No `failed` body and no moderated result has ever been captured. The
  failure fixtures are unverified shapes; the code reads only `status` and
  `video.url` and logs the body.
- Whether xAI bills a failed generation is not known; a rerun after one,
  or after a `done` answer with no link, sends a new paid request.
- A closed date stays closed until the marker is deleted by hand, and a run
  blocked by it tells nobody but the log.
- If the marker cannot be written the date is not closed (CLOSE FAILED).
- A script over OVER_WORDS words gets a 15-second clip and may be cut off.
- The message waits SYNC_WAIT_SECONDS after the clip lands in the clip
  folder, then sends. Nothing confirms the upload finished: brctl reports no
  per-file state for this folder (BRCloudDocsErrorDomain:30, probed
  2026-12-16) and PyObjC is absent from the production interpreter, so the
  Mac has no readable signal. A slow network or a larger clip can outrun the
  wait, and the first tap then opens the previous clip.
- A Pushover failure raises (item 13): the run ends non-zero with the clip
  saved and nobody told.
"""
import base64
import json
import os
import time
from pathlib import Path

import requests

import wavetops
from env_loader import load_env_file
from send_push import _never_connected

# --- settings -------------------------------------------------------------
# R1. The opening frame. Outside the repo, never committed.
AVATAR_IMAGE = (Path.home() / "Documents" / "Claude"
                / "personal_assistant_avatar" / "IMG_3363.JPG")
# R4. The second sanctioned write surface, and that folder only.
CLIPS_DIR = (Path.home() / "Library" / "Mobile Documents"
             / "com~apple~CloudDocs" / "Wavetops")

API = "https://api.x.ai/v1/videos"
SEND_URL = API + "/generations"
MODEL = "grok-imagine-video-1.5"
RESOLUTION = "720p"

MAX_SECONDS = 15
OVER_WORDS = 35              # the most words MAX_SECONDS holds under R3

POLL_SECONDS = 10            # item 7
WAIT_LIMIT_SECONDS = 15 * 60
SEND_TIMEOUT = 120
STATUS_TIMEOUT = 60
DOWNLOAD_TIMEOUT = 300
DOWNLOAD_ATTEMPTS = 3        # item 9
TICKS_PER_DOLLAR = 10_000_000_000
CAUSE_LIMIT = 600

PUSHOVER_URL = "https://api.pushover.net/1/messages.json"
PUSH_TIMEOUT = 15
PUSH_ATTEMPTS = 3            # send_push.py's values, restated, not imported
PUSH_WAIT_SECONDS = 60
# The pause after the clip lands in the clip folder, so the message does not
# beat iCloud's upload to the phone. Fixed, never confirmed: see Honest
# limits.
SYNC_WAIT_SECONDS = 150
TITLE = "This week's wave-tops"
LINK_URL = "shortcuts://run-shortcut?name=Wavetop"
LINK_TITLE = "This week's video"
NOT_MADE = "This week's video was not made."

# R1. Fixed text; the script goes in verbatim by str.replace, so a brace or a
# quotation mark in it is never read as a field.
PROMPT = (
    "The woman in the image is Angelica, a British novelist, standing in her "
    "study. She looks into the camera and speaks warmly, at a calm "
    "conversational pace, in a refined English accent. She says: "
    "\"<script>\" She finishes with a small smile. The camera stays still. "
    "No music, no captions, no on-screen text."
)

_now = time.monotonic        # the wait's clock; the tests replace it


class VideoFailed(Exception):
    """A ruled failure after the script exists (R6): stage and cause, both
    safe to log."""

    def __init__(self, stage, cause, closes_date=False):
        super().__init__(f"{stage} {cause}")
        self.stage = stage
        self.cause = cause
        self.closes_date = closes_date


def clip_seconds(words):
    """R3: min(15, ceil(words / 2.5 + 1)), in whole-number arithmetic."""
    return min(MAX_SECONDS, -(-2 * words // 5) + 1)


def video_prompt(lines):
    """R1: the fixed prompt with the script's lines joined by single spaces."""
    return PROMPT.replace("<script>", " ".join(lines))


def clip_name(run_date):
    return f"wavetop_{run_date.isoformat()}.mp4"


def _as_returned(text):
    return (text[:CAUSE_LIMIT].replace("\r", " ").replace("\n", " ")
            or "(empty body)")


def _write(path, data):
    """Bytes under a temporary name beside path, then renamed over it."""
    temp = path.with_name(f".{path.name}.tmp")
    temp.write_bytes(data)
    os.replace(temp, path)


def read_picture(image):
    """The opening frame as base64 text. Read before anything is sent."""
    try:
        return base64.b64encode(Path(image).read_bytes()).decode("ascii")
    except OSError as error:
        raise VideoFailed("image", type(error).__name__)


def _cost(answer):
    """usage.cost_in_usd_ticks as dollars, or None when the answer carries
    no such number."""
    usage = answer.get("usage")
    ticks = usage.get("cost_in_usd_ticks") if isinstance(usage, dict) else None
    if isinstance(ticks, bool) or not isinstance(ticks, (int, float)):
        return None
    return f"${ticks / TICKS_PER_DOLLAR:.4f}"


def _move(held, clip):
    """Rename the downloaded clip into the clip folder, so it appears there
    complete (R4). On failure the clip stays where it is (item 5)."""
    try:
        os.replace(held, clip)
        size = os.stat(clip).st_size
    except OSError as error:
        raise VideoFailed("save", type(error).__name__)
    print(f"WAVETOPS VIDEO SAVED {clip} {size} bytes")
    return clip


def send(prompt, seconds, picture, key):
    """The paid request, once. Returns the request id. Never retried: any
    exception, any status but 200, or an answer with no request_id raises
    VideoFailed.

    Rerun ruling A: the failure is known to have produced nothing only when
    the connection was never established (send_push._never_connected, the
    11/07 boundary) or xAI answered 4xx. Every other failure - a timeout, a
    connection dropped after the request went out, a 5xx, any other status,
    a 200 with no request_id - may have been accepted and billed, and is
    raised with closes_date set."""
    body = {
        "model": MODEL,
        "prompt": prompt,
        "image": {"url": "data:image/jpeg;base64," + picture},
        "duration": seconds,
        "resolution": RESOLUTION,
    }
    try:
        response = requests.post(
            SEND_URL, headers={"Authorization": "Bearer " + key}, json=body,
            timeout=SEND_TIMEOUT)
    except Exception as error:
        nothing_sent = (isinstance(error, requests.ConnectionError)
                        and _never_connected(error))
        raise VideoFailed("send", type(error).__name__,
                          closes_date=not nothing_sent)
    if response.status_code != 200:
        raise VideoFailed(
            "send", f"HTTP {response.status_code} {_as_returned(response.text)}",
            closes_date=not 400 <= response.status_code < 500)
    try:
        request_id = response.json().get("request_id")
    except (ValueError, AttributeError):
        request_id = None
    if not isinstance(request_id, str) or not request_id:
        raise VideoFailed("send", f"no request_id {_as_returned(response.text)}",
                          closes_date=True)
    return request_id


def wait(request_id, key):
    """Poll until `done` or `failed`. Returns the `done` answer as a dict.
    HTTP 202 is xAI still working (ruled 2026-12-16): STATUS pending, once,
    and polling continues. A failed read - an exception, any other status
    but 200, a body that is not a JSON object - is logged and polling
    continues to the limit."""
    started = _now()
    shown = None
    while _now() - started < WAIT_LIMIT_SECONDS:
        problem = answer = None
        try:
            response = requests.get(
                f"{API}/{request_id}",
                headers={"Authorization": "Bearer " + key},
                timeout=STATUS_TIMEOUT)
        except Exception as error:
            problem = type(error).__name__
        else:
            if response.status_code == 202:
                # xAI's "still working" answer (seen 2026-12-15).
                # Read by its code alone; the body is not read.
                if shown != "pending":
                    print("WAVETOPS VIDEO STATUS pending (HTTP 202)")
                    shown = "pending"
                time.sleep(POLL_SECONDS)
                continue
            if response.status_code != 200:
                problem = f"HTTP {response.status_code}"
            else:
                try:
                    answer = response.json()
                except ValueError:
                    answer = None
                if not isinstance(answer, dict):
                    problem = "not JSON"
        if problem is not None:
            print(f"WAVETOPS VIDEO READ FAILED {problem}")
        else:
            status = answer.get("status")
            if status != shown:
                print(f"WAVETOPS VIDEO STATUS {status}")
                shown = status
            if status == "done":
                return answer
            if status == "failed":
                cost = _cost(answer)
                if cost is not None:
                    print(f"WAVETOPS VIDEO COST {cost}")
                raise VideoFailed("generation", _as_returned(response.text))
        time.sleep(POLL_SECONDS)
    raise VideoFailed("wait", f"limit {WAIT_LIMIT_SECONDS}s")


def download(url):
    """The clip's bytes. A read, so retried: DOWNLOAD_ATTEMPTS tries,
    POLL_SECONDS apart. The link is never logged."""
    problem = None
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            response = requests.get(url, timeout=DOWNLOAD_TIMEOUT)
        except Exception as error:
            problem = type(error).__name__
        else:
            if response.status_code != 200:
                problem = f"HTTP {response.status_code}"
            elif not response.content:
                problem = "empty"
            else:
                return response.content
        print(f"WAVETOPS VIDEO DOWNLOAD ATTEMPT {attempt}/{DOWNLOAD_ATTEMPTS} "
              f"failed: {problem}")
        if attempt < DOWNLOAD_ATTEMPTS:
            time.sleep(POLL_SECONDS)
    raise VideoFailed("download", problem)


def notify(lines, made, user, token):
    """The week's one Pushover message (R5, R6). made: the script, one line
    per line, with the Shortcut link. Not made: NOT_MADE, then the script,
    no link. The retry boundary is send_push.py's (ruled 2026-11-07): only a
    connection never established, and a 5xx, are sent again. Everything
    else raises RuntimeError at once, as does the last failed attempt."""
    data = {"token": token, "user": user, "title": TITLE,
            "message": "\n".join(lines if made else [NOT_MADE] + list(lines))}
    if made:
        data["url"] = LINK_URL
        data["url_title"] = LINK_TITLE
    problem = None
    for attempt in range(1, PUSH_ATTEMPTS + 1):
        try:
            response = requests.post(PUSHOVER_URL, data=data,
                                     timeout=PUSH_TIMEOUT)
        except requests.ConnectionError as error:
            if not _never_connected(error):
                raise RuntimeError(
                    f"Pushover request failed: {type(error).__name__}")
            problem = type(error).__name__
        except Exception as error:
            raise RuntimeError(
                f"Pushover request failed: {type(error).__name__}")
        else:
            if response.status_code >= 500:
                problem = f"HTTP {response.status_code}"
            elif response.status_code != 200:
                raise RuntimeError(
                    f"Pushover request failed: HTTP {response.status_code}")
            else:
                try:
                    accepted = response.json().get("status") == 1
                except (ValueError, AttributeError):
                    accepted = False
                if not accepted:
                    raise RuntimeError(f"Pushover rejected: {response.text}")
                return
        print(f"WAVETOPS VIDEO PUSH ATTEMPT {attempt}/{PUSH_ATTEMPTS} "
              f"failed: {problem}")
        if attempt < PUSH_ATTEMPTS:
            time.sleep(PUSH_WAIT_SECONDS)
    raise RuntimeError(
        f"Pushover request failed after {PUSH_ATTEMPTS} attempts: {problem}")


def _make(lines, run_date, work_dir, clips_dir, image, key):
    """Steps 2-6 of the module docstring. Returns (clip path, made now):
    made now is False for a clip already there, and the path is None for a
    date closed by a marker. Raises VideoFailed.

    What a rerun finds decides what it does, in this order:
      the clip in the clip folder           skip (item 3)
      the downloaded clip in work_dir       move it and deliver; no request
                                            to xAI (rerun ruling C)
      a request id file                     resume the wait (item 6); a wait
                                            that hit the limit leaves it
      a closed-date marker                  nothing sent, no message (A)
      none of these, or only a retired id   the date is open: send
    """
    day = run_date.isoformat()
    name = clip_name(run_date)
    clip = clips_dir / name
    try:
        present = os.listdir(clips_dir)
    except OSError as error:
        raise VideoFailed("folder", type(error).__name__)
    # The second name is the placeholder older macOS leaves for a clip
    # iCloud has evicted from this Mac.
    if name in present or f".{name}.icloud" in present:
        print(f"WAVETOPS VIDEO SKIP already made {clip}")
        return clip, False

    held = work_dir / name
    if held.is_file():
        print(f"WAVETOPS VIDEO HELD {held}")
        return _move(held, clip), True

    request_file = work_dir / f"request_{day}.txt"
    marker = work_dir / f"closed_{day}.txt"
    resuming = request_file.is_file()
    if not resuming and marker.is_file():
        print(f"WAVETOPS VIDEO BLOCKED {marker}")
        return None, False
    if not key:
        raise VideoFailed("key", "Missing environment variable: XAI_API_KEY")

    if resuming:
        request_id = request_file.read_text(encoding="utf-8").strip()
        if not request_id:
            raise VideoFailed("request", "empty file")
        print(f"WAVETOPS VIDEO RESUME {request_id}")
    else:
        picture = read_picture(image)
        words = wavetops._word_count(lines)
        seconds = clip_seconds(words)
        if words > OVER_WORDS:
            print(f"WAVETOPS VIDEO OVER {words} words")
        print(f"WAVETOPS VIDEO SEND {MODEL} {words} words {seconds}s "
              f"{RESOLUTION}", flush=True)
        try:
            request_id = send(video_prompt(lines), seconds, picture, key)
        except VideoFailed as failure:
            if failure.closes_date:
                _close(marker, work_dir, f"{failure.stage} {failure.cause}")
            raise
        try:
            work_dir.mkdir(parents=True, exist_ok=True)
            _write(request_file, (request_id + "\n").encode("utf-8"))
        except OSError as error:
            # Accepted and paid, and the id is not on disk: close the date.
            _close(marker, work_dir, f"request id not written {request_id}")
            raise VideoFailed("request", type(error).__name__)
        print(f"WAVETOPS VIDEO REQUEST {request_id}", flush=True)

    try:
        answer = wait(request_id, key)
    except VideoFailed as failure:
        if failure.stage == "generation":
            # Rerun ruling B: `failed` is terminal and known.
            _retire(request_file, request_id)
        raise
    video = answer.get("video")
    video = video if isinstance(video, dict) else {}
    print(f"WAVETOPS VIDEO CLIP {json.dumps(video.get('duration'))}s "
          f"{_cost(answer) or 'not reported'} "
          f"moderation {json.dumps(video.get('respect_moderation'))}")
    url = video.get("url")
    if not isinstance(url, str) or not url:
        # Rerun ruling D: `done` with no link is terminal and known, like B.
        # Its cost, when the body carries one, is on the CLIP line above.
        _retire(request_file, request_id)
        raise VideoFailed("link", _as_returned(json.dumps(answer)))

    data = download(url)
    try:
        _write(held, data)
    except OSError as error:
        raise VideoFailed("save", type(error).__name__)
    return _move(held, clip), True


def _retire(request_file, request_id):
    """Rerun rulings B and D: this request will never produce a clip. Its id
    file is renamed to request_<date>.failed.txt, so it is not resumed and
    the date is open again; a second one that day overwrites the first."""
    try:
        os.replace(request_file,
                   request_file.with_name(request_file.stem + ".failed.txt"))
        print(f"WAVETOPS VIDEO REQUEST RETIRED {request_id}")
    except OSError as error:
        print(f"WAVETOPS VIDEO REQUEST KEPT {type(error).__name__}")


def _close(marker, work_dir, cause):
    """Rerun ruling A: leave the closed-date marker. A rerun that finds it
    sends nothing; the date is reopened by deleting the file by hand."""
    try:
        work_dir.mkdir(parents=True, exist_ok=True)
        _write(marker, (cause + "\n").encode("utf-8"))
        print(f"WAVETOPS VIDEO CLOSED {marker}")
    except OSError as error:
        print(f"WAVETOPS VIDEO CLOSE FAILED {type(error).__name__}")


def make_video(lines, run_date, work_dir=None, clips_dir=None, image=None):
    """One week's video and its message. Returns the clip's path, or None
    when the video was not made: the not-made message was delivered, or the
    date is closed by a marker and nothing was sent anywhere.
    Raises RuntimeError when a Pushover key is missing or the message could
    not be delivered; the runner lets that end the run non-zero.

    lines is the script, as handoff() wrote it. The three folder and file
    arguments default to wavetops.SCRIPTS_DIR, CLIPS_DIR and AVATAR_IMAGE;
    the tests pass temporary ones and never the live ones."""
    work_dir = wavetops.SCRIPTS_DIR if work_dir is None else Path(work_dir)
    clips_dir = CLIPS_DIR if clips_dir is None else Path(clips_dir)
    image = AVATAR_IMAGE if image is None else Path(image)
    load_env_file()
    user = os.environ.get("PUSHOVER_USER_KEY")
    if not user:
        raise RuntimeError("Missing environment variable: PUSHOVER_USER_KEY")
    token = os.environ.get("PUSHOVER_APP_TOKEN")
    if not token:
        raise RuntimeError("Missing environment variable: PUSHOVER_APP_TOKEN")
    key = os.environ.get("XAI_API_KEY")
    try:
        clip, made_now = _make(lines, run_date, work_dir, clips_dir, image, key)
    except VideoFailed as failure:
        print(f"WAVETOPS VIDEO FAILED {failure.stage} {failure.cause}",
              flush=True)
        notify(lines, False, user, token)
        print("WAVETOPS VIDEO NOT MADE delivered")
        return None
    if made_now:
        print(f"WAVETOPS VIDEO SYNC WAIT {SYNC_WAIT_SECONDS}s", flush=True)
        time.sleep(SYNC_WAIT_SECONDS)
        notify(lines, True, user, token)
        print("WAVETOPS VIDEO DELIVERED")
    return clip
