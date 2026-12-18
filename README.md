# Personal Assistant

**A daily-digest system that reports obligations which already exist — and never generates its own.**

Every morning at 7:00, it reads Gmail and Google Calendar, extracts commitments with the Claude API, reconciles them against what's already been resolved, and delivers a three-section digest as a Pushover notification:

- **NEEDS ATTENTION** — dated tasks now overdue
- **TO DO** — dateless tasks (shown daily until resolved) and dated tasks within 7 days
- **COMING UP** — calendar events and extracted appointments, merged chronologically, 7-day horizon

Open action items are also written to a dedicated Apple Reminders list. Ticking an item on the phone resolves it — the next morning's run reads the completion and the item vanishes from the digest. No terminal, no laptop, no app beyond what's already on the phone.

It runs unattended in production via launchd on macOS. Typical run: fires at 7:00 (launchd's start delay varies by host — seconds to tens of minutes observed) and reaches the send 16–109 seconds after it starts (17 runs measured, 2026-08-30 to 2026-09-14).

<!-- screenshot slot: scrubbed Pushover digest goes here -->

*Known limitations are documented [below](#known-limitations) — including the ones found on real mornings.*

---

## Design decisions

### The product had to be discovered, not specified

The original design generated proposals: it drafted calendar events from extracted commitments and asked for approval each morning. Every layer worked. The output was unusable — the user had become the assistant's clerk, approving work the assistant had invented. One screenshot ended it: a Delta flight the assistant proposed writing was already in the calendar, written by Google's travel parser, with an end time (`7:40 PM`) that existed nowhere in the assistant's pipeline — Google had parsed the full flight range while the assistant defaulted to start + 1 hour. For the highest-volume mail category, the system was paying to extract, proposing a duplicate, and demanding approval for something already handled better.

The write path was mothballed the same week, and the product statement was rewritten to what the system actually is: **it reports obligations that already exist; it never generates its own.** A corollary that shapes every rendered line: no imperatives in the deliverable. The digest states what exists; it never instructs.

### Read-only, with one sanctioned exception

The assistant reads Gmail and Calendar and writes to neither — the OAuth grants are read-only scopes, so the boundary is enforced by the token, not just by discipline. The single write surface is a dedicated Apple Reminders list — and *dedicated* is load-bearing. Writing an extracted commitment there is rendering an existing obligation to a second surface, not creating one; and a contained namespace's worst failure is a junk list you delete, unlike schedule data the assistant doesn't own.

Since 2026-12-15 there is a second write surface, for the weekly video only: one iCloud Drive folder, `Wavetops`, where each Sunday's clip is saved. The same reasoning holds — a dedicated folder whose worst failure is a file you delete — and it is that folder only. See [The weekly video](#the-weekly-video).

### Identity is exact, and fuzzy matching is banned

A commitment's identity is `(gmail message id, array position)`. Resolution happens only when `completed = true` appears on the exact stored reminder id — titles are display-only, deletion means nothing, and no similarity judgment ever resolves, deletes, or merges a record. The reasoning: over-matching silently deletes real commitments; under-matching makes noise. Noise is survivable; silent data loss is not. The ban was stress-tested when a title collision put a completion on the wrong item — id-based resolution absorbed it.

The ban has been widened exactly once, deliberately, and only into reminder minting (2026-09-03). When the synthesis stage (below) groups two commitments as one obligation, the second reuses the first's reminder instead of minting a duplicate. The guardrails are structural: code validates the grouping as a strict partition before anything consumes it, every grouping is logged, and members are add-only — an existing reminder is never rewritten or moved. Sharing writes a reminder id, never a commitment id, so identity is untouched; and when synthesis fails, write-back degrades to one reminder per commitment, never to silence.

### Completeness beats brevity

The digest never suppresses an obligation because another system also tracks it. When Google's travel parser and the assistant's extraction both saw one hotel booking, both records survived; only the display collapsed them, into one line built from one record's real fields. Where the sources disagree on the time, the line says so instead of picking a winner. Deduplication collapses the display; it never drops data.

Completeness decides *whether* an obligation appears. It does not decide how finely an obligation is sliced — that is granularity, a separate axis with its own ruling, below. Folding a connecting flight's legs into one journey line is not a retreat from completeness: no record is discarded, the obligation still appears, and the folding happens only at render.

### Granularity is its own axis

Ruled 2026-09-13, in the owner's words: *"The purpose of the digest isn't to map out every second of my day, but to give me the information I need for the day and the next seven days, based on all of my extracted sources."*

The working test is one question: **does this line change what the user would do at 7 AM?** A connection doesn't; the journey does. So a trip booked under one confirmation code is one obligation whatever its flight numbers, airports, or times — rendered as its two endpoints, a Departure line and an Arrival line, never one line per leg. A same-day out-and-back under one booking is still one journey, so it reads as one departure and one arrival rather than four legs — a cost accepted deliberately at the ruling, not discovered later.

Granularity is easy to confuse with two other rules, and it is neither. The source rule asks whether an obligation exists in a system the assistant reads. Deduplication asks whether two records are the same obligation. Granularity asks what grain earns a line. Each has its own ruling, and none can be satisfied by bending another. The principle is written into the synthesis prompt above the rules, so the model reads the purpose before the keys.

### The identity contract lives in the prompt

Since 2026-09-04, a synthesis stage sits between extraction and rendering. One Claude API call per morning receives the day's records and returns structure plus one label: which records are one obligation, which member it proposes as primary (code selects; see Primary selection), and an optional trip label with its phase (depart or return). Every rendered line is built from the members' real fields, and which member supplies which line is the renderer's rule rather than the model's: a journey's Arrival comes from the member whose end instant is latest (2026-09-16), which need not be the member the model marked primary. The model never emits a time, a code, or a flight number, so a hallucinated fact is impossible by construction; the trip label is the only model-authored text that reaches the page. The prompt forbids inventing it — the destination must be a city named in the records — but code checks only that it is a non-empty string, so a wrong label would render as written. Code validates the grouping — a strict partition, one date per group, no task grouped with an event — and any failure renders a deterministic fallback with a note; synthesis never costs the morning. The rules the model groups by are the identity contract, rules 1–10 in `synthesize._prompt`.

The first contract failed in a way that looked like bad model judgment. Three of its rules contradicted each other: a shared flight number was sufficient to merge (rule 2a); an itinerary merged with its first leg only when they shared a departure time (rule 5); and two legs of one journey were two groups (rule 3). Handed a real connecting itinerary, the model complied with all three at once, and the output was an arbitration — which clause won depended on what else was on that morning's list. The same journey regrouped differently on 9/11 and 9/12, at temperature 0. Not sampling, not capability: a specification defect, diagnosed 2026-09-13. When output is an arbitration, look for the contradiction before concluding the model judges badly.

The rewrite (`7228e20`) replaces competing heuristics with decisive keys. Records on one date that share a confirmation code, reservation number, or flight number are one obligation (rules 2–3); a different date always splits. The uncertainty brake survives, scoped: "when uncertain, do not merge" no longer applies once a decisive key is met (rule 8). The model proposes a primary (rule 9); code selects it (below).

**Primary selection (ruled 2026-10-02, built 2026-10-03).** The model proposes, code selects by an exact ordered rule. After `validate()` returns, `synthesize._select_primaries` re-picks the primary of every group with two or more members; the first term that separates two members wins, with byte comparisons throughout:

0. journey groups only (two or more distinct flight numbers, or since 2026-11-09 a route chain of `CODE to CODE` legs, decided by code): earliest start instant, compared in UTC; a member with no instant — a bare gmail clock, an all-day record — sorts after every member with one
1. a stored start zone over none
2. a timed start over an all-day record
3. a calendar record over a gmail one
4. a non-empty location over an empty one
5. the shortest summary, by UTF-8 byte length
6. the lowest record id, as a string

When code's pick differs from the model's, the group's primary is rewritten and one `SYNTHESIS PRIMARY` line logs the members, both picks, and the deciding term. The reason it moved: the model's primary drifted across replays of the same morning at temperature 0, and when two copies of one obligation store different clocks — a calendar copy at 04:00 Pacific, a gmail copy at a bare 07:00 — a flip onto the gmail copy put a wrong time on the page. Conflicts are computed from instants and could not catch it, because which copy *renders* is not a conflict. Display-only: identity, state, conflicts, and Reminders never read the primary.

Rule 5 names what never separates records: time, zone, wording, phrasing, and source. That list is as load-bearing as the keys. A contract that names only the keys leaves everything else to judgment, and a capable model will treat whatever differs between two records — a clock time, a zone label, a turn of phrase — as evidence they are different things. Silence is not neutrality.

Conflicts left the model entirely (2026-09-04). Across live runs at a fixed prompt, membership, primary, and container held steady, while the reported conflicts moved on all three prompt versions tried. It was the one field that asked for a judgment ("do these disagree materially?") rather than a structure — exactly where temperature 0 stops buying determinism. Code now derives conflicts from the members' real values, with time the only field reported. Since 2026-09-14 (`1cc90a4`) it compares instants, not clock strings, so one flight stored as 19:30 Eastern by one writer and 18:30 Central by another no longer reads as a disagreement. Time disagreement is reported; it never separates records. The stability evidence for the rewrite — ten recorded mornings replayed through the new contract — is under [Verification approach](#verification-approach).

---

## Architecture

One linear pass, once per morning:

```
fetch (Gmail + Calendar) → extract (Claude API) → save
    → reconcile (read Reminders completions, resolve by exact id)
    → partition (classify each open commitment — called exactly once)
    → synthesize (Claude API, one call: group records into obligations)
    → write-back (create reminders for new open action items; group members share one)
    → render → split (deliver.py) → deliver (Pushover)
```

Three structural guarantees fall out of the shape. Classification lives in a single function called exactly once per run, and both the render and write-back consume its output — so the digest and the Reminders list cannot disagree, by construction. Reconciliation runs before partition in the same pass, so a ticked item can never render as open. And synthesis runs once, over that same partition, so the grouping the page shows is the grouping write-back uses when group members share a reminder.

Synthesis sits after the partition rather than straight after extraction, and the slot is deliberate: its input is exactly the items the partition will render, plus the calendar's events. Each record carries a per-run id (`r1`, `r2`, …) and a `ref`, the stable key back to the underlying calendar event or commitment, which the renderer and write-back use to find the item again. `ref` is computed before the call and withheld from the model, which sees only the per-run id. It is retained in the logged input, where it is the stable cross-day key `replay_mornings.py` compares groupings on. When synthesis fails — network exhausted after a bounded retry, or a reply that does not validate — the timeline renders ungrouped through the exact-anchor `collapse_display` path under a one-line note, write-back mints one reminder per commitment, and the morning still sends.

Calendar data is display-only: it flows to the synthesis call and the renderer, and never enters state. Extracted appointments auto-drop once their date passes — the date passing *is* the resolution — while dated tasks go overdue and persist. Deletion of a reminder means nothing; only completion on the exact stored id resolves.

The production run has no compact render. A digest too long for one Pushover message is split across several by `deliver.py`, never shortened by collapsing a section — two messages beat one with a section deleted. (`build_digest` keeps a `compact_calendar` flag; only `preview_digest.py` exercises it.)

### File map

| Tier | Files | |
|---|---|---|
| **Repo** | `CLAUDE.md` | the standing design rulings and working rules, written for Claude Code sessions in this repo — the reasoning is the portfolio piece |
| **Pipeline** | `deliver.py` | entry point; launchd runs this. Brackets the run with `RUN START` / `PRE-SEND`, splits an oversized digest into parts (`plan_parts`), sends them |
| | `digest.py` | orchestration, partition, render, and the `collapse_display` fallback |
| | `fetch_gmail.py` / `fetch_calendar.py` | source reads |
| | `fetch_imessage.py` | text source read: copies `chat.db` with its `-wal` and `-shm` sidecars to a temp folder and opens the copy read-only; the allowlist gate runs in SQL before any body is decoded; 48-hour window, six earlier messages as context |
| | `extract.py` | Claude API extraction, one call per new message |
| | `extract_imessage.py` | Claude API extraction for one text message, output schema byte-identical to `extract.py`'s; the what-gate and then the window guard run on its output |
| | `attributed_body.py` | stdlib decoder for `message.attributedBody`, where most bodies live: the whole body or `None`, never partial |
| | `synthesize.py` | the synthesis stage: builds records, carries the identity contract (`_prompt`), validates the grouping, derives conflicts in code |
| | `state.py` | persistence, nothing else |
| | `resolve.py` | resolution + manual-resolution fallback picker; `resolve_one` is the single delete site |
| | `reminders_write.py` | the one sanctioned write surface: reconcile, write-back, one shared reminder per grouped obligation |
| | `send_push.py` | Pushover delivery |
| | `watchdog.py` | the second LaunchAgent: at 07:30 reads `digest.out` for today's `RUN START` → `PRE-SEND` → `Sent via Pushover` and pages on absence; weekly heartbeat on Sundays. No Google, no Reminders, no state |
| | `env_loader.py` | credential self-provisioning (launchd inherits almost no environment) |
| **Weekly script** | `wavetops.py` | the weekly reader of the persisted grouping, not on the 07:00 path: `select()` ranks the week's items in two tiers and keeps three (ranking ruled 2026-11-25, the cap of three 2026-12-12) — tier 1 is flights, every calendar entry that is not a hotel stay, and text appointments; tier 2 is car rentals and hotel stays, each silent when a flight falls on its day; email appointments and to-dos are out, and location decides nothing. The order the cap cuts by (ruled 2026-12-17): travel legs, then timed calendar meetings, then all-day events, and within each, duration descending with calendar order as the tiebreak — `fact_sheet()` turns the chosen items into one row of facts each (a stay becomes one trip row, a multi-day entry one row with its span; a title loses its parenthesis pairs and dollar amounts on the way), `model_script()` has the model write the script from that sheet and checks every day, clock, zone word, destination and number against it and then counts its words against a 37-word budget (`check_script`), and `script()` is the fixed-pattern writer it falls back to when neither attempt gets the facts right. A script whose only fault is its length is delivered as the model wrote it. The week is the day after the run through seven days on (2026-12-13). `handoff()` writes the finished script, one line per returned string, to `script_YYYY-MM-DD.txt` in a `wavetops` folder beside the logs |
| | `run_wavetops.py` | the weekly run (2026-12-13), the program of the third LaunchAgent: reads that day's `grouping_YYYY-MM-DD.json`, calls `wavetops.model_script` and `wavetops.handoff`, then `wavetops_video.make_video` (2026-12-15) once the script file is in place, and prints `WAVETOPS RUN START` and `WAVETOPS RUN END` with the outcome. A missing grouping file or a failed morning writes no script, makes no video, sends no message and still exits 0; it never falls back to an earlier day's file. `--date` is for hand runs; `--script-only` writes the script and stops, with no video and no message. Fetches no mail and no calendar |
| | `wavetops_video.py` | the weekly video (2026-12-15), not on the 07:00 path: one paid xAI request for a clip of the avatar speaking the script — sent once, never retried — the wait, the download, the save into the iCloud `Wavetops` folder, and one Pushover message with a link that plays it. Every failure after the script exists sends a message saying the video was not made, with the script. A rerun pays again only when the earlier attempt is known to have produced nothing. See [The weekly video](#the-weekly-video) |
| | `com.nickrusso.dailydigest.wavetops.plist` | the third LaunchAgent's template: `run_wavetops.py` on Sundays at 19:00, logs to `wavetops.out` / `wavetops.err`. Tracked; installed by the same substitution as the other two |
| | `destinations.py` | spoken destinations for the weekly script: an airport code to the city to say (`destinations_overrides.json`, then the fixed `destinations_airports.csv` snapshot) and the city at the tail of a location string. Exact lookups, no network, no model call; separate from `airports.py` by ruling |
| **Test / fixture** | `preview_digest.py` | the primary test harness: renders the fixture corpus and replays a recorded synthesis grouping for $0. `--live` is its only networked path — one synthesis call that re-records the grouping |
| | `test_plan_parts.py` | part-splitting cases |
| | `test_reminders_pipeline.py` | reconcile and write-back against fakes; no osascript runs, and the real state file is read before and after to prove it is never written |
| | `test_distinct_times.py` | the four cases behind the instants-not-clock-strings ruling, asserted through `_distinct_times` and both of its consumers |
| | `test_render_zone.py` | eleven rendered lines behind the 2026-09-27 render-zone rulings — convert, label, tiebreak (b) and its negative, the fallbacks, the midnight wart — pinned from a captured run |
| | `test_fetch_imessage.py` | `fetch_imessage` against a self-authored `chat.db` built in a temp folder with fictional handles and a pinned clock: the allowlist gate, the 48-hour boundary, six-message context, decode-failure skips, reactions, attachment-only rows, rows still in the `-wal` sidecar, and temp-folder cleanup. The real `chat.db` is never read |
| | `test_extract_guard.py` | the extraction parse guard (2026-11-01): a reply that is not a list of objects raises, and one failed message leaves the rest of the batch extracted; stub client, in-memory state |
| | `test_send_push_retry.py` | fourteen cases behind the send-retry boundary (2026-11-07): retry only when the connection never opened or on 5xx; failures built the way `requests` builds them, no waiting, nothing sent |
| | `test_conflict_text.py` | `digest._conflict_text` on self-authored fixtures (2026-10-18): the "sources disagree on time" note lists dissenters only, a zoned member's clock converted to process-local, with the zone pinned for the run |
| | `test_fetch_skip.py` | the promotions boundary at the fetch stage (2026-10-20): `is_promotion` on single messages and a mixed list through `fetch_recent_messages` with a stub service; no network |
| | `test_journey_chain.py` | the journey route-chain clause (2026-11-09): legs named "XXX to YYY" that connect in start order are a journey with no flight number, through both journey tests and the rendered Departure / Arrival lines |
| | `primary_fixtures.py` | the primary-selector harness (2026-10-03) on self-authored twin shapes in `fixtures/primary_fixtures.json`: offline by default, feeding scripted proposals through the real post-parse path and checking the `SYNTHESIS PRIMARY` line or its silence; `--live` makes one billable synthesis call per pass |
| | `test_destinations.py` | `destinations.city_from_location` and `spoken_destination` on pinned fixtures: the location-tail shapes, an override, a snapshot row with no city, an unknown code and its log line |
| | `test_wavetops.py` | `wavetops.select` on pinned fixtures (`fixtures/wavetops_fixtures.json`, 71 invented cases): the 2026-11-25 ranking under the 2026-12-12 cap of three and the 2026-12-17 ordering (timed before all-day, duration inside each) — tiers, stays by title, the calendar member that speaks, multi-day entries and entries under way, the `Task: ` prefix and its near misses, silences before the cap — over the 11/07 ordering and cap cases and the 2026-12-13 week window (run date + 1 through run date + 7: the run day out, day seven in, a run-day start spoken as under way); every rule has a case that fires and one that does not |
| | `test_wavetops_script.py` | `wavetops.script` on pinned fixtures (2026-11-23): every sentence pattern, the page-mirrored clock and zone word, the destination rule, title cleaning and swaps, the title strip (parenthesis pairs and dollar amounts, with the titles it must leave alone), calendar order, the trip item and its cut by the cap, multi-day and under-way entries, the unspoken `[text] ` tag, clear week, fallback. Invented airport codes resolve through an in-memory table the test restores; offline, writes nothing |
| | `fixtures/wavetops_script_fixtures.json` | the script cases: 51 invented groupings with pinned lines and log lines, 9 single-row cases for sentences the groupings do not reach, and 28 single-title cases for the strip |
| | `test_run_wavetops.py` | the script file and the weekly run (2026-12-13), offline over the same stub client, writing only to a temporary folder: the file equals the returned lines, a rerun replaces it, a fallback morning and a missing grouping file write nothing and say why, exit values, the `--date` option, the folder constants, and the tracked plist's fields. The video step is a recording stand-in throughout: called once after the script file is in place and before `RUN END`, never without a script, never under `--script-only` |
| | `test_wavetops_video.py` | the weekly video (2026-12-15), offline: `requests.post`, `requests.get`, the clock and `time.sleep` are scripted stubs answering four addresses only (the send, the status read, the clip link, Pushover), and a request to any other fails the run. Each scenario pins the calls made, the waits, the files left behind, the message and every log line: the send made exactly once after a timeout and after a 5xx, each failure path, and the four rerun cases |
| | `fixtures/wavetops_video_fixtures.json` | its invented scripts and response bodies. Only the `done` body is a captured shape; every other, the `failed` body included, is marked unverified in the file |
| | `fixtures/run_wavetops_fixtures.json` | its three invented groupings: a week with two entries, a clear week, a fallback morning |
| | `wavetops_swaps.json` | data, not a test: the spoken-title swaps `wavetops.script` applies (`w/` → "with", `re:` → "regarding"), exact whole tokens only |
| | `test_wavetops_model_script.py` | the model-written script and the rental silence (2026-11-24, amended 2026-11-25 and 2026-12-12), offline over a recording stub client: the rental discriminator and same-day rule through `script()`; `check_script` on good and bad scripts, every instruction phrase and relative day word; the fact sheet as the model sees it, with no pipeline key in the prompt; prompt rules 5, 6, 7, 10 and 11 held to their ruled text; the word budget at, over and behind a fact failure; the stripped fact sheet; first-try pass, retry with the note for each failure class, a length-only script delivered over the budget (the shorter of two, a tie, either order beside a fact failure), fallback to the pattern script when no attempt got the facts right, a clear week making no call; constructor and call arguments asserted |
| | `fixtures/wavetops_model_script_fixtures.json` | its cases: 12 invented groupings with pinned lines and log lines, and 49 check cases (fact-sheet rows, candidate lines, the expected reason) |
| | `test_api_timeouts.py` | the API timeouts (2026-11-21): constructor arguments at all three client sites, a timed-out call leaving its item unprocessed while the loop continues, and one real timeout against a silent socket on 127.0.0.1. Offline |
| | `imessage_fixtures.py` | the text-extraction harness on self-authored cases in `fixtures/imessage_fixtures.json`, with invented handles: offline by default ($0, prompt build, the window guard, the what-gate); `--live` runs one billable extraction per target, then the gate and the guard, and grades both |
| | `attributed_body_fixtures.py` | `attributed_body.decode` on self-authored blobs ($0, both length forms' edges, both introducers, multibyte, three negatives); `--ground-truth` walks a read-only copy of `chat.db` and prints matched, mismatched and skipped counts, never row content |
| | `fixtures/` | captured duplication cluster + rendered cross-source lines; `grouping_fixture1.json`, the recorded grouping `preview_digest.py` replays; `zone_fixtures.json` (synthesis zones) and `render_zone_fixtures.json` (rendered zones) |
| **Diagnostic** | `synth_dump.py` | prints one recorded morning's synthesis input and result, read-only and $0: identifiers masked to stable tokens (`ID-A`, `FLIGHT-B`) by first appearance, `description_snippet` dropped, emails, phone numbers, and long numbers scrubbed by pattern (names are not). Identity diagnosis needs to know which records share an identifier, never what it says. `end_time` and `end_zone` print unmasked (2026-09-17): a clock and a zone name carry nothing to mask. Opens with a provenance header |
| | `replay_mornings.py` | re-runs recorded mornings through the current contract and compares membership as `ref`-sets; one API call per morning, touches no state. Opens with a provenance header. The first draft of the backlogged `SYNTHESIS DRIFT` tripwire |
| | `probe_calendar.py` | calendar data-surface probe; retained because the timezone work (below) starts with it. Carries its own `SCOPES` and rewrites `token.json`, so it is never run casually |
| | `probe_chatdb.py` | Full Disk Access proof under the scheduled path, plus a `chat.db` schema read on a scratch copy outside the repo. Proves anything only as a one-shot LaunchAgent; a Terminal pass inherits Terminal's grants |

The mothballed write path was kept in the tree through 2026-10-12 as evidence of the design turn, and removed that day: a working calendar write sitting in a read-only codebase is a standing temptation to a future reader. History keeps the files; the reasoning that killed them is under *Read-only, with one sanctioned exception* above. One trace outlives the writer: `digest.py` still skips an appointment whose record carries `calendar.status == "approved"`, leaving it to the calendar fetch to surface, because records `approve.py` wrote into `state.json` before the write path was killed may still be there. That branch reads data, not the deleted module, and stays.

---

## Setup

Documented from the running install, and verified twice: the production host was migrated to a clean machine using this section as the runbook, and on 2026-09-28 a fresh clone on a second machine installed and passed the checks under Verify the install. Eight pieces:

**Prerequisites.** Python 3.14 from python.org — the framework build (see Interpreter and dependencies) — plus git, and the repository itself:

```
git clone https://github.com/nickrusso350/personal-assistant.git
```

On a fresh machine, set `git config user.name` / `user.email` before the first commit.

**Interpreter and dependencies.** Production runs on the python.org framework build (`/Library/Frameworks/Python.framework/Versions/3.14/bin/python3`), deliberately not a package-manager Python. The reason is below in Permissions: macOS Automation grants attach to the *specific interpreter binary*, and a package-manager upgrade replaces that binary — silently invalidating the grant, surfacing only as a missed morning. Dependencies are pinned; install with the production interpreter: `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m pip install -r requirements.txt`. For running the tests without touching the system interpreter, create a venv from the framework build and install the pins there:

```
/Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m venv .venv
.venv/bin/python3 -m pip install -r requirements.txt
```

Production does not use a venv, because the Automation grant attaches to the interpreter binary. Verified 2026-09-28 on a second machine from a fresh clone.

**Credentials.** Three variables in `~/.personal_assistant.env` (chmod 600, never committed): `ANTHROPIC_API_KEY`, `PUSHOVER_USER_KEY`, `PUSHOVER_APP_TOKEN`. Every script self-provisions through `env_loader.py` — necessary because launchd's inherited environment is nearly empty; a script that works from a shell and assumes its environment will silently fail at 7am. Google OAuth needs an app of your own: a Google Cloud project with the Gmail API and the Google Calendar API enabled, and an OAuth client of type Desktop app, whose downloaded JSON is the `client_secret_*.json` below. The scopes requested are the `SCOPES` list in `fetch_gmail.py` — `https://www.googleapis.com/auth/gmail.readonly` and `https://www.googleapis.com/auth/calendar.readonly`. The calendar fetch reuses the Gmail credentials (`fetch_calendar.py` calls `fetch_gmail.get_credentials`), so consent happens once, for both scopes, into one `token.json`. Both files live in the repo directory as `client_secret_*.json` + `token.json`, both gitignored; keep exactly one `client_secret_*.json` there, because `get_credentials` takes the first match. The OAuth app must be published to Production in Google Cloud Console, or refresh tokens expire weekly. One Google Calendar setting is a prerequisite, not a preference: **Show events from Gmail must be off.** Google's parser is a redundant writer — it adds its own copies of bookings the pipeline already reads from the booking mail itself, and it has written wrong instants for flights.

**Schedule.** The LaunchAgent is tracked as a template — `com.nickrusso.dailydigest.plist` at repo root, with `__USER__` standing in for the home-directory component. Install by substitution:

```
sed "s/__USER__/$(whoami)/g" com.nickrusso.dailydigest.plist > ~/Library/LaunchAgents/com.nickrusso.dailydigest.plist
```

The template is *verifiable*: re-run the substitution and `diff` it against the installed file — the tracked config and the config that runs are provably the same bytes, a check a literal copy cannot offer. The agent fires `deliver.py` at 07:00 with stdout/stderr appended to `~/Library/Logs/personal_assistant/`. The watchdog's plist, `com.nickrusso.dailydigest.watchdog.plist`, is the same template and installs by the same substitution; it needs the second Pushover token in the env file and nothing else — no OAuth, no Automation grant. A third template, `com.nickrusso.dailydigest.wavetops.plist`, fires `run_wavetops.py` on Sundays at 19:00 with its own `wavetops.out` / `wavetops.err`; it needs `ANTHROPIC_API_KEY` and nothing else. The host does not sleep (`pmset sleep 0`), with a repeating `pmset` wake at 6:55 kept for the power-cut case.

**Permissions — the part that bites.** macOS Automation grants are per-app, per-machine, and per-binary: the Python that launchd runs is not the Python your terminal runs. A grant to Terminal proves nothing about the scheduled path. The framework interpreter needs its own Reminders grant, and the only honest proof is firing the real scheduled path on demand:

```
launchctl kickstart -p gui/$UID/com.nickrusso.dailydigest
```

— watched live with `tail -f` on the log. Green in a shell is not green at 7am.

**Consent sequencing.** Any OAuth scope change, and any new machine, requires interactive re-consent *before* the next scheduled run — otherwise the 7am job blocks on a consent prompt nobody is watching. Delete `token.json` first: a valid stale token silently bypasses the consent flow that carries the change. After consent, read the granted scopes back from the new token.

**Moving hosts.** `state.json` and the Reminders list are a matched pair, joined by reminder ids held in state. Fresh state against an intact list mints duplicate reminders — and ticks on the old copies resolve nothing. A host migration moves state in a single motion at the instant the old scheduler stops, and exactly one machine fires on any given morning; `token.json` never moves (see consent sequencing).

**Verify the install.** Five scripts run from a fresh clone with no credential file, no `token.json`, and no `state.json`: `test_render_zone.py`, `test_distinct_times.py`, `test_plan_parts.py`, `test_reminders_pipeline.py`, and `preview_digest.py`. Run each with the interpreter you installed the pins into. The four `test_` scripts end in `All checks passed` and exit 0; `test_reminders_pipeline.py` passes with no `state.json` present. `preview_digest.py` prints the fixture digests and exits 0 — it has no checks line.

## Operations

The morning health check is a glance, not a ritual — three instruments, each read for what it can actually prove.

**Pairing in `digest.out`.** Each run brackets itself with `RUN START` and `PRE-SEND` timestamps. No `RUN START` for the morning means one of two things: launchd never spawned the run, or the run died on import — `deliver.py` imports the pipeline before it prints `RUN START`, so that traceback lands in `digest.err`. A `RUN START` with no `PRE-SEND` means the run crashed mid-run. A pair means it reached the send. On this host, all 17 runs logged since 2026-08-30 are paired.

**The watchdog reads the pairing so a missed morning is not a silent one.** A second LaunchAgent, `com.nickrusso.dailydigest.watchdog`, fires at 07:30 and reads the last run in `digest.out`: it must carry today's date and be followed by `PRE-SEND` and then `Sent via Pushover`, the line `deliver.py` prints only after every part was accepted. A full pair is silent; anything less — no run, a crash before send, a send not confirmed, or an unreadable log — is a page under its own sender name and priority, three attempts a minute apart before it gives up and exits nonzero. A monitor that only speaks on failure is indistinguishable from a dead one, so on Sundays it sends a heartbeat carrying the week's paired count: if the Sunday page stops, the watchdog is what's down. It writes `WATCHDOG START` / `OK` / `PAGED` / `FAILED` to its own log and is read with the same `launchctl print` grep on its label.

**`launchctl print`, read at the top level only.** Nested keys sit at two tabs, so the grep anchors on exactly one:

```
launchctl print gui/$(id -u)/com.nickrusso.dailydigest | grep -E $'^\t(state|program|runs|last exit code) = '
```

`program` should name the framework interpreter; `state = not running` is the resting state between mornings; `last exit code = 0` means the last run exited cleanly.

**`digest.err` is a watermark, not a health check.** Its line count is currently 0. It grows on any write to stderr, including degradations the run survives by design — a synthesis attempt that gets retried, a reminder read or create that fails and is skipped, a reminder delete that fails after the resolution is already recorded. Growth means something is worth reading, not that the morning failed.

Delay and duration fall out of the pairing by subtraction. Measured on this host, 2026-08-30 to 2026-09-14: launchd's start delay was 2–6 s on the 15 scheduled runs (it varies by host; tens of minutes have been observed), and `RUN START` to `PRE-SEND` took 16–109 s across all 17 runs. Each reminder create adds 17–45 s — external-service latency is a distribution, not a number, and the timeouts are budgeted against measured bands, not guesses.

Synthesis writes its own lines to `digest.out`: `SYNTHESIS INPUT`, then `PREAMBLE`, `RAW`, and `RESULT` — or `FALLBACK` with a cause of `network` (every attempt failed to reach the API) or `validation` (the reply did not parse or did not pass `validate()`). `SYNTHESIS INPUT` logs the built records, including fields withheld from the model (`ref`, `end_time`, `end_zone`); it is not evidence of what the model saw. `capture_prompt.py` is. Since `073a076` the line carries those records minus `description_snippet` (the field stays in the record and in `PROMPT_FIELDS`, so the prompt is unchanged); mornings logged before that commit still carry it. The label is kept as it stands (ruled 2026-09-17) — a rename would break the readers silently against every morning already recorded, so the record is corrected in words instead. `PREAMBLE` is expected, not an alarm: the model writes reasoning ahead of its JSON, and the line records how many characters the parser discarded. Across the 11 synthesized runs through 2026-09-14: 11 `RESULT`, 0 `FALLBACK`.

Multi-part digests send in reverse, two seconds apart. Pushover's message list sorts newest-first, so sending the last part first makes the digest read 1, 2, 3 top-down — and the spacing forces distinct timestamps, without which arrival order is a coin flip. This deliberately encodes the client's display convention into the sender; the parts are numbered in-text, so a different display convention degrades to readable, not wrong.

The host is reachable from the road: Remote Login plus Tailscale, key auth supplied by the client's keychain. The pairing check compresses to one line from anywhere:

```
ssh <host> "grep -E '^(RUN START|PRE-SEND)' ~/Library/Logs/personal_assistant/digest.out | tail -2"
```

**Failure behavior is scoped.** Fetch and state stop loud: a failed fetch raises and kills the run before anything is saved, and a state file that won't parse is a hard stop, never a reset. Everything after the fetch degrades with a trace: a message whose extraction fails is skipped, listed in the run summary, and retried next run; synthesis falls back to an ungrouped page with a note (S6); a reminder create that fails is logged to `digest.err` and retried next run. API calls carry explicit timeouts (2026-11-21): an extraction call is cut at 30 s of silence, with the SDK's two retries left on; synthesis has no SDK retries — three attempts at 90 s each, then the fallback page. The read timeout is a wait between bytes, not a total, so a reply that trickles is not capped. Each extraction call logs one `EXTRACT CALL` line to `digest.out` with its position, duration, and outcome, and no message content. The dominant failure class on record: the network is unavailable at run time and the run dies at OAuth token refresh — seven documented instances, the first four from captive-portal wifi leases expiring overnight in a hotel. Diagnosed from the logs alone, state verified untouched by mtime, no code change required. The failure class has never occurred on a home network.

## The weekly video

On Sunday at 19:00 the third LaunchAgent writes the week's spoken script (two to four lines, built from that morning's grouping) and then turns it into a short clip: an avatar, generated by xAI's video model from one still picture, speaking the script to camera. The clip is saved to an iCloud Drive folder and one Pushover message arrives carrying the script's words and a link; tapping the link runs a Shortcut on the phone that plays the newest clip. The message states what the week holds and carries no instruction — the product statement applies to the video as it does to the page.

**What one run does** (`run_wavetops.py`, then `wavetops_video.py`):

1. Writes `script_YYYY-MM-DD.txt`. No script — the morning's grouping failed or is missing — means no video and no message, only a log line.
2. Lists the clip folder. That date's clip already there: nothing more happens. One paid clip per date; a paid clip is never overwritten.
3. Sends one request to xAI: the picture as the opening frame, a fixed prompt with the script inside it, a length computed from the word count (`min(15, ceil(words / 2.5 + 1))` seconds), 720p. **The request is sent once and never retried.** A send that times out may still have been accepted and billed; this is the project's "timeouts on writes raise, never retry" rule applied where it costs money.
4. Writes the request id to disk, then polls the status every 10 seconds for up to 15 minutes. Polling is a read and survives network hiccups.
5. Downloads the clip (three attempts) beside the logs, then renames it into the iCloud folder, so the phone never sees a half-written file. It then waits 150 seconds (`SYNC_WAIT_SECONDS`, since 2026-12-16) before the message, to give iCloud time to carry the clip to the phone.
6. Sends the message.

**When it fails.** Any failure after the script exists — the send refused, the generation failed, no link in the answer, the wait limit, the download, the save — produces one message: *This week's video was not made.*, then the script, with no link. The week's content still arrives; only the clip is missing. The cause goes to `wavetops.out` as the service's own words. Nothing tries to classify a failure that has never been seen.

**Reruns never pay twice by accident.** A rerun may send a new paid request only when the earlier attempt is *known* to have produced nothing:

| What the earlier run left | What a rerun does |
|---|---|
| the clip in the iCloud folder | nothing: no clip, no message |
| the downloaded clip beside the logs (the move failed) | moves it and sends the message; no request to xAI |
| a request id (the wait ran out) | resumes waiting on it; sends nothing new |
| a `closed_<date>.txt` marker (the send may have been accepted: a timeout, a dropped connection, a 5xx) | nothing at all, until the marker is deleted by hand |
| a retired request id (the generation failed, or finished with no link) | the date is open: sends a new request |
| nothing (the send never connected, or was refused with a 4xx) | the date is open: sends a new request |

**What a new machine needs**, beyond the Setup section:

- `XAI_API_KEY` in `~/.personal_assistant.env`, beside the Pushover keys the digest already uses. The name is all the code knows; no balance is read and no management key exists.
- The avatar's picture, outside the repo and never committed, at the path `AVATAR_IMAGE` names in `wavetops_video.py`.
- An iCloud Drive folder named `Wavetops` (`CLIPS_DIR`). The job does not create it: a folder it cannot list is a failure before anything is paid for.
- A Shortcut named `Wavetop`, built by hand on the phone, that plays the most recently modified file in that folder. The message's link is `shortcuts://run-shortcut?name=Wavetop`.
- The third LaunchAgent installed from its tracked template like the other two, and one watched `launchctl kickstart` of it: that run, under launchd's own permissions, is the only proof the scheduled job can write into the iCloud folder.

**What it costs.** Measured by hand on 2026-12-14 and 12-15: a 15-second clip at 720p cost $2.11 and a 9-second clip $1.27. A script at the 37-word budget asks for the 15-second ceiling, so a week costs at most about $2.11 and a 20-word week about $1.27 — on the order of $5 to $10 a month. The account tops itself up below $5, by $5, to a $15 monthly maximum.

**Reading the log.** A good week in `wavetops.out`, between `WAVETOPS RUN START` and `WAVETOPS RUN END`:

```
WAVETOPS VIDEO SEND grok-imagine-video-1.5 20 words 9s 720p
WAVETOPS VIDEO REQUEST <id>
WAVETOPS VIDEO STATUS pending
WAVETOPS VIDEO STATUS done
WAVETOPS VIDEO CLIP 9s $1.2700 moderation true
WAVETOPS VIDEO SAVED <path> <bytes> bytes
WAVETOPS VIDEO DELIVERED
```

A failed week ends `WAVETOPS VIDEO FAILED <stage> <cause>` and `WAVETOPS VIDEO NOT MADE delivered`. No line carries a key, the script, or the clip's link.

**Reading a week's script without making a video:** `run_wavetops.py --date YYYY-MM-DD --script-only`. It still makes up to two model calls for the script and replaces that date's script file.

**Honest limitations of the video:**

- **The message waits a fixed 150 seconds for iCloud, and nothing confirms the upload.** On the first watched run (2026-12-15) the message beat the clip: the first tap played the previous clip. Since 2026-12-16 the job pauses `SYNC_WAIT_SECONDS` between saving the clip and sending the message. The number is a judgment, not a measurement. The mini cannot see when the upload finishes: `brctl status` returns no per-file state for the folder on this macOS, and PyObjC is not installed on the production interpreter. A slow network or a larger clip can still outrun the wait, and the first tap then plays the previous clip.
- **A script over 35 words can be cut off.** The clip's ceiling is 15 seconds, which the length rule reaches at 35 words. The budget is 37, and a script that is only too long is delivered anyway (38 to 42 words in the measured weeks). `WAVETOPS VIDEO OVER <words> words` marks those weeks. The remedy, when it happens, is fewer words, not a faster voice.
- **No failed or moderated response has ever been captured.** The only response body on record is a successful one. The fixtures for a failed generation are invented shapes, marked so in the fixture file; the code reads only the status and the link and logs the rest untouched.
- **Whether a failed generation is billed is unknown.** A rerun after one sends a new paid request.
- **Writing into the iCloud folder from the scheduled job is unproven until the first watched run.** (Corrected 2026-12-16: proven on 2026-12-15. The watched kickstart saved a clip into the folder under launchd and exited 0.) A probe under launchd showed the scheduled interpreter can list and read the folder; writing is the kickstart's to prove. A terminal run proves nothing about it either way.
- **The Sunday job is not watched.** The watchdog reads the morning's log only. A Sunday where the job never starts is silent.
- **A Sunday with no script produces no message.** When the morning's grouping failed or is missing there is no script, so no video and nothing sent; the watchdog has already reported the failed morning.
- **A message that cannot be sent is not retried later.** If Pushover refuses the message after the clip is saved, the run ends non-zero; a rerun finds the clip and does nothing, so that week's message never arrives.
- **A closed date stays closed.** After an ambiguous send, nothing is tried again that day until the marker file is deleted by hand, and the blocked rerun says so only in the log.
- **Timed events on the following Sunday after about 7 AM are not visible to the script** (2026-12-13): the morning fetch stops seven days from its own clock.
- **The avatar's voice is described, not selected.** No named voice is used; her voice comes from the prompt's description and can differ from week to week.

## Verification approach

- **Fixtures over chance mail.** Tests run against self-authored fixture data through `preview_digest.py` — repeatable, free, and never dependent on what happened to arrive in the inbox. Its default path makes no network or API call: it renders the fixture corpus through the fallback, then replays a recorded synthesis grouping (`fixtures/grouping_fixture1.json`) at $0. `--live` is the only path that pays — one synthesis call that re-records the grouping. Tests never write live state; `test_reminders_pipeline.py` reads the real state file before and after to prove it.
- **A ruling ships with the cases that pin it.** `test_distinct_times.py` asserts the four cases behind the 2026-09-14 instants ruling — one flight stored in two zones plus a matching bare clock, a real disagreement in one zone, a bare clock matching nothing, and all-day only — through `_distinct_times` and both of its consumers, so the two cannot drift apart. It passes at `1cc90a4` and fails when the helper is reverted to counting clock strings. `test_render_zone.py` does the same for the 2026-09-27 render-zone rulings: eleven cases whose day header and line were pinned by script from a captured run, never typed in advance, so the renderer is the specification and a predicted string can't pass for a tested one. Changing one pinned header fails exactly that case.
- **Every delete claims proof.** A deletion isn't done until a read-back confirms the end state — a void call's success and its swallowed error are indistinguishable without one.
- **Tripwires where nothing should write.** Where a code path must not write, tests monkeypatch the writers to raise — absence of evidence is not evidence of absence.
- **The scheduled path is proven as itself.** `launchctl kickstart` fires the identical launchd-context run on demand; a passing shell run proves only the shell.

**Synthesis stability is measured across real mornings.** `replay_mornings.py` re-runs each recorded morning's synthesis input from `digest.out` through the current contract and compares group membership as `ref`-sets, so groupings are comparable across days however each morning numbered its records. Condensed from its output — the grouping recorded that morning against the grouping the current contract produces from the same input:

| Morning | Records | Recorded groups | Replayed groups | |
|---|---|---|---|---|
| 2026-09-04 | 17 | 7 | 6 | changed |
| 2026-09-05 | 25 | 8 | 6 | changed |
| 2026-09-06 | 16 | 5 | 4 | changed |
| 2026-09-07 | 15 | 7 | 5 | changed |
| 2026-09-08 | 15 | 7 | 5 | changed |
| 2026-09-09 | 15 | 7 | 5 | changed |
| 2026-09-10 | 17 | 10 | 6 | changed |
| 2026-09-11 | 24 | 10 | 9 | changed |
| 2026-09-12 | 27 | 13 | 9 | changed |
| 2026-09-13 | 18 | 10 | 10 | unchanged |
| 2026-09-14 | 19 | 9 | 9 | unchanged |

Mornings through 2026-09-13 were recorded under the first contract — the 2026-09-04 input is that day's 14:39 run, the first with synthesis — and 2026-09-14 was the first live morning under the rewrite. Every changed row is a journey collapsing, a stay's last day pairing with its check-out, or one drop-off reported by three sources — no merge crossed vendors, dates, or kinds. The Seattle return journey came back as the same `ref`-set on six consecutive mornings while the surrounding record count ranged from 15 to 24; on those same inputs the first contract had split it 4+2, 5+3, and 2+2+1+2. The 2026-09-13 row is the regression check: the rewrite left an already-correct morning alone. 2026-09-14 rendered as the replay predicted, and its replay after `1cc90a4` is unchanged — that commit touched conflicts, not membership.

Each morning was replayed once, except 2026-09-13, which was replayed twice and reproduced. The stability evidence is therefore cross-morning: the same `ref`-set for the same obligation under differing inputs, not repetition of one input.

**S4 reminder sharing is not yet exercised — by a test or by production.** `test_reminders_pipeline.py` covers reconcile and write-back without a grouping, one reminder per commitment. Production hasn't reached the path because reminders are minted only for NEEDS ATTENTION and TO DO, and every multi-member grouping to date has been COMING UP: 0 of 54 across the 11 synthesized runs had a todo or attention member.

## Known limitations

Found on real mornings, documented plainly.

**A correction made out of band never reaches the digest.** A change agreed by phone with a vendor lives in no system the assistant reads, so the digest keeps rendering what the sources still say — two real instances so far. This is the product statement working as specified: an obligation, or a correction to one, that exists in no read surface is never surfaced. It becomes visible when the vendor's email or a calendar edit lands.

**Calendar-written to-dos get no reminder, so there is nothing to tick.** Personal Organization — a separate planning project that writes deliberate obligations to Google Calendar; Calendar is the interface between the two — writes to-dos onto the calendar, and they arrive here as calendar events (`kind: event`). Reminders are minted only for commitments extracted from Gmail into NEEDS ATTENTION and TO DO (S3), and calendar data never enters state, so these render under COMING UP with no reminder attached.

**A genuine disagreement about a journey's departure time is no longer displayed.** Since 2026-09-16 a journey renders as two endpoint lines, and the "(sources disagree on time: …)" text is suppressed on those groups — a journey's legs carrying different clocks is the grouping working, not two sources contradicting each other. The cost is real and accepted: if two sources genuinely disagreed about when a journey departs, the page would show the primary's time and say nothing about the other. Every non-journey group still reports its disagreement.

**Journey detection depends on what extraction found.** A group renders as endpoints only when its members carry two or more distinct `FLIGHT ` identifiers, which `_FLIGHT_RE` pulls out of summaries and descriptions, or — since 2026-11-09 — when they form a route chain: every member's summary names exactly one `CODE to CODE` pair, and, ordered by start instant, each leg's destination code is the next leg's origin (`synthesize.route_chain`, called by both journey tests). The chain clause exists because phone-side calendar entries name legs "Flight: TPA to DTW" with an airport street address and no flight number. A journey that meets neither test — a carrier the pattern doesn't name, legs named in words, a leg with only a bare gmail clock — keeps the single range line it had before. It fails safe to the previous behavior rather than to a wrong line.

**Time-unknown obligations render with a placeholder time.** Same-day bookings carry a placeholder clock time, and the digest renders it as though it were known. There is no convention yet for an obligation whose time is genuinely unknown; it is on the design table.

**A trip label covers the whole day.** The container label renders as a day header — `DDD, Mon D — <name>: depart|return` — so every line on a trip's departure or return day sits under it, unrelated events included. The model assigns the label to groups; the renderer displays it by date.

**Near-duplicates can still render separately.** Message-level ingestion turns a thread of near-identical emails (booking, confirmation, reminder) into near-identical extractions. Synthesis folds them into one line when the contract's keys match and declines when they don't — an unmerged duplicate costs one line; a wrong merge hides an obligation. On the fallback path the collapse is narrower: two items fold only when they share a date and start time and a contiguous run of three normalized words (`collapse_display`, 2026-09-02) — byte comparison on normalized tokens, no similarity score. State keeps every record either way.

**Upstream writers are uncontrolled, and their data defects are not this system's to fix.** Google's travel parser has written instants an hour off three times on record. It was turned off on 2026-09-02, but the events it had already written remain. The renderer labels timed events with their zone when it differs from home, which closed the rendering side; a wrong instant rendered faithfully is still wrong on the phone, and the fix is upstream, in the calendar. The discipline this encodes: separate "is the code right" from "is the data right," then check the data.

**The timeline sorts by clock face, not by instant.** Every timed line is keyed on its naive local date and clock, in whatever zone the endpoint carries — `merge_coming_up` has keyed items that way since the day-block register — so two lines on one day in different zones can print out of true order: an event at 9:00 PM EDT happens two hours before one at 8:00 PM PDT, yet prints after it. Pre-existing and unchanged by the endpoint renderer, which keys its Arrival line the same way deliberately rather than introducing a second convention. Backlogged with the UTC/timezone work, where the instant-versus-clock question gets ruled once for the whole timeline.

**A gmail-sourced departure renders without a zone.** Gmail commitments carry no zone at all, so when a journey's primary is a gmail member (since 2026-10-03, only when no leg carries a stored zone: selection term 0 sorts a bare clock after every instant), the Departure line prints a bare clock — which implicitly claims the home zone, right or wrong. The Arrival is unaffected: it labels from its own zone whenever that isn't home. Since 2026-09-27 an ordinary (non-journey) gmail line is labeled in the zone synthesis names for its group, so this remains true for journey Departures, and for any gmail line whose group got a null render zone.

**Journeys and conflict text still render in the zone stored on the record, right or wrong.** Since 2026-09-27 an ordinary timeline line renders in its group's `render_zone` / `end_render_zone` — the zones synthesis reads off the places the records name, admitted through `ZoneInfo` — so the shape of the 2026-09-18 outbound, stored as New York at both ends for a Dallas arrival, renders `2:24 PM EDT–4:13 PM CDT` in its fixture twin. Journey groups (two or more flight numbers, or a route chain) are outside that path: their Departure and Arrival lines still read record zones, as does the "(sources disagree on time: …)" text. A group with a null render zone renders from the stored zone as before. Proven on the scheduled path by the 2026-09-27 17:32 kickstart (runs 32, exit 0, `digest.err` 0), where the first live `render_zone` rendered on a home-zone group; the non-home branches — convert, label, the cross-zone range — remain proven by fixture only until a non-home morning. Calendar events written through the Personal Organization connector carry a `UTC` zone label on a correct instant. Time comparisons already convert, but the conflict text prints each member's stored clock and label as-is. An explicit-zone write on 2026-10-12 stored the correct label, so `UTC` is a default on the writing side, not a connector defect; the source fix is upstream, a zone stated on every write. Next on the timezone backlog: the conflict text names only the dissenting members, with zoned members converted to local time.

**A converted line crossing local midnight stays under its stored day.** Converting a zoned event into its render zone can move it past midnight — 11:30 PM Pacific is 2:30 AM Eastern the next day — but the line keeps its stored date and sort key, so it prints under the earlier day's header. Accepted (ruled 2026-09-27) and pinned as-is by `test_render_zone.py`; re-dating converted items is backlogged beside UTC/timezone.

**A gmail clock written in the sender's home zone is labeled as the venue's.** A gmail appointment carries a bare clock and no zone, and the renderer treats it as the venue's wall clock, labeling it with the render zone. If the sender wrote the time in their own zone instead, the label is wrong. The data cannot tell the two apart; converting instead would fail the same case the other way. Accepted (ruled 2026-09-27), no heuristic.

**A range with a partial zone answer is not converted at all.** A zoned event with an end converts only when both of its render zones resolve; if the end's is null or invalid, the whole line keeps its stored zones. The line may be less local than it could be, but it never mixes a model zone and a stored zone on one line (ruled 2026-09-27).

**The "gmail with a captured zone → convert" branch is unreachable today.** The label-or-convert discriminator is on the data — a stored zone or none — not on the source, but `build_records` passes no zone for any gmail commitment, so every gmail line takes the label branch. A future extractor change that captures zones lands in convert by design, untested until then.

**Airport-code endpoints are table-backed; the correction has not yet been seen live.** On the 2026-09-11 morning a gmail-only flight named only by two airport codes (TPA to DFW, no location) drew a start zone of New York or null from the model on an unchanged request — null on 10 of 16 short replies on 2026-09-26. Three input variables were varied and none moved it, so the fix left the prompt alone: since 2026-09-27 a group whose every member names its endpoints only as `CODE to CODE` (exact token test, empty location) takes both zones from `airports.py`, a hand-checked IATA → IANA table, after the reply parses and before validation. The correction of a null or wrong model zone is proven only against a canned reply: across 69 live calls that day (fixtures 7/7 on three byte-identical passes, 22 mornings × 3) the table backed 15 groups — r24 and the 09-13 return flight on each corpus pass, fixtures (b), (f1), (f2) on each fixture pass — and the model had already written the table's zones on all 15, so the override replaced each value with the same value. A code the table lacks keeps the model's zone and logs `SYNTHESIS ZONE` naming it — the table can be incomplete, but not silently. Known gap, accepted: "Tampa TPA to DFW" also matches, since telling a city from a code would take a list of cities; the table and the city agree unless the record contradicts itself. Endpoints named in words (cities, hotels, addresses) are still the model's to name.

**The synthesis reply has two length modes, and the long one can hit the token cap.** On a byte-identical request the reply is usually short, but on 2026-09-26 one burst of eleven calls came back 1722–4000 output tokens; three hit `MAX_TOKENS = 4000`, their JSON was cut, and they fell back to the ungrouped page. It did not recur in the next nine calls or in the 69 on 2026-09-27 (highest 1998). The cap stays at 4000: what fills a long reply has never been captured, and raising the cap before that is known would be tuning without attribution. The tripwire is `stop_reason` on the `SYNTHESIS FALLBACK` line — a truncated morning degrades to a fallback page that says why in the log; it does not fail silently.

**Calls and virtual meetings render in the zone stored on the record.** The 2026-09-13 exception — a call renders in Nick's zone for that day, not the organizer's — is out of scope for "finished" and documented here instead. `location_on_day`, which it depends on, is not built. Reopen trigger: the first real call or virtual meeting on the page.

**Two primary-selection rules coexist.** On a synthesized morning code selects the primary by the ordered rule above; on an S6 fallback morning there are no groups, and `collapse_display` keeps its 9/2 survivor rule, the longest summary — so a fallback morning can still lead a line with a gmail copy's bare clock. The model's own proposal still drifts across runs; it no longer reaches the page, and `SYNTHESIS PRIMARY` records every time it is overruled. Unifying the two rules, and then retiring rule 9 from the prompt, is one backlog item.

**The watchdog cannot catch a shared-cause failure.** It covers the no-spawn and crash classes when the mini is up and the network is back by 07:30. Three shapes stay silent: the watchdog itself not spawned (whatever refused the digest's agent likely refused this one), the network down at 07:30 as at 07:00 (it detects correctly and cannot page), and the mini off. The Sunday heartbeat turns the first into a weekly human check; the only design that catches the third inverts the signal — the digest pings an external dead-man's switch that pages on absence — and that adds a third-party dependency and a credential, so it is backlogged as its own design question rather than bolted on.

**State grows without bound.** Resolved and auto-dropped records persist forever. Harmless at current volume, unaddressed by design priority, not by oversight.

**iMessage source.** Wired 2026-10-10. The six limits below belong to the text source.

**Message bodies come from a hand-written decoder.** Most bodies are not in `message.text`; they are decoded from `message.attributedBody` by `attributed_body.py`, a minimal stdlib typedstream decoder. It returns `None` on any structural doubt, never partial text, and the message is skipped with its guid logged while the morning delivers. Across 152,030 historical rows, 12 from 2019–2020 decode to text that differs from the `text` column; each blob is internally consistent, so this is recorded as a data-side limit of those rows, not a decoder defect. Within the 30-day proving window: 0 mismatches.

**A text commitment with no fixed date never renders.** The window guard drops a null, past, or unparseable date, and one beyond the guard window, with an `IMESSAGE GUARD` line.

**The what-gate can cut a name.** The gate strips every whole word that carries a digit or a date or time token from a title, together with the joiner before it, so "Lunch at 3 Oaks" renders as "Lunch Oaks"; "Lunch at Three Oaks" passes untouched. Lowercase model titles ("dinner") are an open wart under observation.

**Full Disk Access is granted to the resolved interpreter.** `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3` is a symlink to `bin/python3.14`, and macOS matches the grant against the executable that actually opens the file, so a TCC row keyed to the symlink never matches the running process. The grant is on `bin/python3.14`; the LaunchAgent still runs `bin/python3`. A Python upgrade is a new executable and reopens the grant question. See `probe_chatdb.py`.

**Only allowlisted chats are read.** A chat is in scope when every participant is in `IMESSAGE_ALLOWLIST`, compared byte-exact against the stored handle, so one unlisted participant takes a whole group chat out of scope. Reactions and attachment-only messages are skipped.

**A failed text read has one signal.** If `chat.db` cannot be read, the digest still sends, with "Text source unavailable this morning." as its first body line. The watchdog stays silent, because the morning delivered, so that line is the only signal on the phone; `digest.out` carries `IMESSAGE FETCH FAILED`.

**The home zone is fixed.** Home is `America/New_York` in two places: `HOME_TZ` in `digest.py` (from `fetch_calendar.DEFAULT_TZ`) for the page, and `EASTERN` in `wavetops.py` for the weekly script. What is fixed is which zone counts as home, not the zone things are shown in: on the page an event renders in its own zone and carries that zone's abbreviation whenever it is not home, and in the weekly script a clock keeps its own zone, spoken as a word ("Central") whenever it is not Eastern. Only a zone the script has no word for is converted into Eastern. Home decides which clocks go unlabeled, and it follows neither the machine nor the traveler: during a week spent in another zone, a bare time on the page or in the script is still an Eastern time.

**The weekly script's wording is the model's, and it varies.** Since 2026-11-24 `wavetops.model_script` has the model write the script from a fact sheet that code builds, and code checks the result: every day, clock, zone word and destination on the sheet must appear exactly, and no day, number, clock, instruction phrase or relative day word may appear that the sheet does not carry. The sentences themselves are not fixed. Two weeks with the same shape can be worded differently, and same-day items may be joined into one sentence. A script that fails a fact, phrase or format check twice is replaced by the fixed-pattern script. Measured 2026-12-12 over 72 saved groupings, 68 of them with something to say, with the cap at three: 58 scripts passed every check on the first try, 2 on the retry, 7 were delivered over the word budget, and 1 fell back.

**A shortened or reworded title is not checked for meaning.** The model may shorten a calendar title to its subject and turn it into natural speech, and is told to leave out booking codes, reference numbers, dates and anything in parentheses. The check holds the script's digits and clocks to the sheet and refuses instruction phrases, but nothing verifies that the shortened title still says what the original said, and nothing verifies that a code was left out: a code a title carries outside parentheses is on the fact sheet, so the check passes it. Since 2026-12-12 code removes parenthesis pairs and dollar amounts from a title before the model sees it, so those cannot be spoken at all. In the 2026-12-12 reads no model-written script carried a code, a dollar sign or a parenthesis.

**The fallback pattern speaks a booking code that sits outside parentheses.** Since 2026-12-12 every spoken title loses its matched parenthesis pairs, with their contents, and its dollar amounts (`$5`, `$1,200`, `$45.00`) before either writer sees it; an unmatched parenthesis is left as typed, and a title emptied this way is spoken as "untitled event". Beyond that the fixed-pattern script cleans whitespace and closing punctuation and nothing else, so a week that falls back says a code written outside parentheses exactly as the calendar holds it. The strip is exact and narrow: "50 dollars" and "USD 50" are not amounts to it, `$50k` loses `$50` and keeps the `k`, and a comma straight after an amount goes with it. The digest page, the saved groupings and state never see the strip.

**The check does not tie a clock to its day.** It confirms that each day and each clock on the fact sheet appears in the script, not that they appear together, so two items with their times swapped would pass; the same holds for a destination and its flight. A number written as a word ("two") is not seen by the digit check, and an instruction that uses none of the listed phrases is not seen by the phrase check.

**A title's own clock must be repeated as typed.** A title that carries a time ("3pm sync") puts that exact string on the fact sheet. If the model tidies it to "3 PM" the script fails the check, and a second such reply falls back to the pattern script, where the title is spoken as typed and so with two clocks, one from the pattern and one from the title.

**The check does not test order.** It confirms what is said, not the sequence. The fact sheet is in calendar order and the model is told to keep it, but a script that moves an item passes; in the first 2026-11-25 read the model put an entry starting the following Monday ahead of that week's Tuesday item.

**A car rental is silent only on a flight's day.** A rental pick-up or drop-off is left out of the weekly script when the script has a flight on the same spoken day, and spoken otherwise, so a rental and its flight on different days, an overnight flight included, speaks the rental. A rental is recognized by its title alone: it begins "Car rental" and holds the whole token `pick-up:` or `drop-off:`. Since 2026-11-25 the silence applies before the cap, so a silenced rental holds no slot; `WAVETOPS RENTAL SILENCED <k>` and `WAVETOPS STAY SILENCED <k>` report the silences and `WAVETOPS CAP CUT <k>` reports a real cut.

**A to-do on the calendar is spoken unless it is marked.** A calendar entry whose title begins with the bytes `Task: ` is treated as a to-do and left out. That prefix is proven by fixture only: no real entry carries it yet. An unmarked calendar to-do ("Verify the payment arrived") is a calendar entry like any other and is spoken; the prompt has the model state it as an entry with its day and time, never as "you need to". Nothing in the saved records tells a meeting from a personal entry or a to-do — there is no attendee, organizer or event-type field — which is why every calendar entry is in and the title prefix is the only way out.

**An unmarked to-do can take a slot from a real event.** An unmarked calendar to-do is an ordinary calendar entry to `select()`, so it takes one of the three slots and can cut a real event. The `Task: ` marker is the remedy, and no real entry carries it yet. Observation, not a rule: in 21 of the 72 saved weeks (15 backfill, 6 live) the selection holds a title beginning "Verify", "Check for", "Pay", "Ask" or "Place" — 22 items, 5 distinct titles — and 2 of those weeks are among the 22 the cap cuts.

**A hotel is known only by its calendar entry.** A stay is an all-day calendar event titled `Stay: ` or `Stay at `. It is spoken once, as a trip — the city from its location, first day through last — when its check-in day is in the week and no flight falls on that day. A hotel with no such calendar entry is silent: a booking email alone never speaks, so a drive trip whose hotel was never put on the calendar is missing from the script. A stay written under any other title is spoken as an ordinary calendar entry. Mid-stay, with only the check-out day left in the week, the stay is silent. Reopen trigger: a drive trip missing from a script.

**One stay held as two unrelated calendar entries could be spoken twice.** Two calendar copies of one stay that synthesis puts in one group are one trip item. Two copies in separate groups would be two: nothing exact joins them, because they are different calendar events. No instance in 72 saved groupings.

**The week starts the day after the run.** Since 2026-12-13 the week is the run date + 1 through the run date + 7: a Sunday-evening run covers Monday through the following Sunday, and nothing dated the run day is spoken. A multi-day entry that starts on the run day is spoken once as "continues through" its last day; one whose last day is the run day is out; a hotel check-in on the run day is silent, like any stay already begun. Until this ruling the week began on the run day itself.

**A spoken "Sunday" is the following Sunday.** The script names weekdays, never dates. On a Sunday run the last day of the week carries the run day's own name, a week on.

**The last day of the week is only partly visible.** The script is built from the file the 07:00 run saved, and that run's calendar fetch stops seven days from its own clock. All-day events on the following Sunday are in the file, and so are text and email appointments; a timed calendar event on that Sunday starting after about 07:00 is not yet. Over 43 consecutive saved mornings the files held 3 timed calendar events seven days out against 9 for the same days one morning later. Closing the gap means a longer fetch on the 07:00 path; not built.

**The script is twelve hours behind the calendar.** It reads the grouping the 07:00 run wrote that morning and fetches nothing itself, so an entry added to the calendar during Sunday is not in that evening's script.

**Nothing watches the Sunday job.** The watchdog reads `digest.out` only. A Sunday with no script file — the mini off, the job not spawned, a crash — pages nobody, and since 2026-12-15 it also means no video and no message. `wavetops.out` separates the cases afterwards: `WAVETOPS RUN START` with no `WAVETOPS RUN END` is a crash, `RUN END … no script <reason>` is a ruled outcome, and no `RUN START` is a job that never ran.

**The script file is two to four lines.** The greeting, then at most three lines — fewer when the model joins same-day items. The 2026-11-23 interface said "two to six lines", written under a cap of five. The file says nothing about which path wrote it; the log lines do.

**Separate one-day entries with the same title are separate items.** A class entered as one three-day entry is spoken once with its span; the same class entered as three one-day entries is spoken three times. Reopen trigger: the same title spoken on back-to-back days.

**The script is capped at three items and budgeted at 37 words, and the budget is an estimate.** Ruled 2026-12-12: at a cap of five, 29 of 68 scripts ran over 37 words and every script of four or five items did, because the length follows the number of items. The cap is now three, which cuts items in 22 of 72 saved weeks (31 items, none a flight), so `WAVETOPS CAP CUT` is an ordinary line and no longer a trigger. The whole script, greeting included, is budgeted at 37 words: the model is told its share, 34, and code counts the result. 37 words is an estimate of 15 seconds of speech, unverified against a real clip. Reopen trigger for the cap: the owner reports that a week's script left out an item he wanted spoken.

**The three are chosen by kind first, then by length, and length is a stand-in.** Ruled 2026-12-17: the items that survive the cap are ordered travel legs, then timed calendar meetings, then all-day events; within each tier, duration descending, with calendar order as the tiebreak. The reason for the tiers is that a short meeting is easier to forget than a long all-day event, so an all-day entry never outranks a timed one. Until then everything after the flights ranked by duration alone, and a multi-day entry outranked any meeting. Duration is kept inside each tier because it is the only rough stand-in for importance the code can see; it is not a measure of it, and a long routine entry still outranks a short important one among timed meetings. Calendar order inside the tiers was read against the saved weeks first and withdrawn: it kept the earliest items and cut a five-hour entry for a fifteen-minute one. Two things fall out of the rule and are left as they fall, with no clause: a multi-day entry already under way ranks as all-day, and so does a meeting written on the calendar with no clock time, so either can be cut behind three timed entries. A calendar to-do with no `Task: ` marker is timed and usually short, so it now outranks every all-day event. The same order applies one tier down, where a timed rental outranks an all-day hotel stay; no saved week holds both, so that is proven by fixture only. Measured over 106 saved weeks: the chosen three change in 7 of 48 live weeks and none of the 58 older ones. Reopen trigger: the owner hears a Sunday script and finds something missing.

**A script that is only too long is delivered anyway.** A model script that gets every fact right and fails only the word count is retried once with its count. If no attempt passes outright, the shorter of the over-budget attempts is delivered, with `WAVETOPS SCRIPT MODEL over budget <count> attempt <n>` in the log; the fixed-pattern script is kept for weeks where neither attempt got the facts right. The reason is the owner's: the script should sound like a person every week, and if scripts keep running long the remedy is to reassess what counts as a wave-top, not to fall back to the machine voice. In the saved weeks this happens 7 times in 68, at 38 to 42 words, and the retry never brought one within the budget. So a script can run past the clip until a real clip measures what 15 seconds holds. That measurement is the reopen trigger for the budget.

**The check does not test order.** It confirms what is said, not the sequence. A replay run mid-week has spoken an item from the following Monday ahead of that week's later days.

**One event held as two groups is spoken as two.** When the same event arrives from two sources and synthesis leaves the copies in separate groups, both are chosen and both are named, in one sentence under one clock. One instance in the saved weeks (a backfilled 09-29 file). Reopen trigger: a live Sunday script doing it.

**Retired 2026-09-14: time conflicts compared clock strings.** One flight stored as 19:30 America/New_York by one writer and 18:30 America/Chicago by another rendered as "sources disagree on time" — one instant under two labels. Fixed in `1cc90a4`: conflicts compare instants, and `test_distinct_times.py` pins the cases. Listed so the record of what was wrong survives the fix.

## Roadmap

Sequenced by reasoning, each behind its gate:

1. **Log hygiene** — `description_snippet` out of the `SYNTHESIS INPUT` log line shipped 2026-09-21 in `073a076`: `_log_records` drops the key on the way to the log, and the field stays in the record and in `PROMPT_FIELDS`, so the prompt is unchanged. The cost is a fact now rather than a trade — a replay of a morning logged after that commit reproduces less than the live run saw. Still open is the measurement that replay was going to feed: whether the snippet belongs in the model's input at all. It is runnable without waiting on anything, by stripping at read time against the corpus logged through the 2026-09-21 07:00 run — the last mornings whose `SYNTHESIS INPUT` lines carry the snippet
2. **A watchdog agent** — the one failure class no in-run notifier can see is the run that never spawns or dies on import: no `RUN START`, no alert. A monitoring channel cannot monitor itself. An independent agent fires after the window, reads the log for a today-stamped `RUN START`, and alerts on absence

Ruled, not built:

- **S4 reminder-sharing test** — sharing in write-back and the one-read-per-id reconcile are exercised by neither a test nor production yet (see [Verification approach](#verification-approach))

Built 2026-09-27 and proven on the scheduled path by that day's 17:32 kickstart (runs 32, exit 0, `digest.err` 0; first live `render_zone` on a home-zone group). The non-home branches are proven by fixture only until a non-home morning:

- **Zone-of-render** (requirement ruled 2026-09-22, mechanism 2026-09-24, synthesis side built 2026-09-26, renderer built 2026-09-27) — every ordinary timeline line shows local time where the event takes place. The stored zone can be wrong (the 2026-09-18 outbound carried New York at both ends for a Dallas arrival), so synthesis supplies the zone: rule 11 asks for IANA keys read off the places the records name, airport-code endpoints take theirs from `airports.py`, and code nulls and logs (`SYNTHESIS ZONE`) any key `ZoneInfo` rejects. The renderer converts a zoned calendar line into those zones (all or nothing on a range) and labels a gmail clock with them; a null zone renders from the stored zone as before. Display-only — conflicts, identity, state, and Reminders still compute from stored zones. Journeys are outside it (see Known limitations)
- **Zoned-member tiebreak** (ruled 2026-09-22, built 2026-09-27) — inside a synthesized, non-journey group whose primary has no stored zone, the one member with a zoned start at the same instant (compared in the render zone) supplies the line. Display-only: the group's recorded primary is never rewritten. Unreachable on synthesized groupings since primary selection moved into code (2026-10-03): an unzoned primary now means no member is zoned

On the design table, each needing a ruling before build:

- **Duplication display-collapse** (backlog #1) — the fallback collapse shipped 2026-09-02, and negative fixture 4 and the case-sensitivity ruling on the containment discriminator closed with it the same day; the item itself closed 2026-09-22 on the Fort Worth evidence — 42 obligations on 42 lines across seven mornings on the current contract (`7228e20`), against Seattle's 59 lines for 49 obligations on the old one. Reopen trigger: any morning on the current contract where one obligation — one booking, one event — renders on two lines. Two confirmations for the same trip leg are two obligations and do not trigger it
- **Flight-number exact-key pre-join** — parked 2026-09-22: whether an exact-key pre-join (flight number + date, byte-equal) belongs ahead of synthesis is not built while the current contract holds. If a morning on the current contract shows one flight split across two groups, this is the first candidate fix, and that same morning reopens backlog #1
- **Implausibility detection** — the synthesizer is the only stage that sees a whole day at once and could notice a car pickup that precedes the flight that gets you there — but that asks for a judgment, and judgments are where conflicts left the model on 2026-09-04. A real tension, not an obvious win
- **Time-unknown convention** — for obligations whose time is genuinely unknown (see Known limitations)
- **Cancellation entry** — a cancellation is obligation-shaped and needs a read surface; Gmail can't carry it (confirmations are permanent), Calendar can. One shape: a Calendar record the synthesizer treats as negating the thing it names. Which record it negates is an identity question and gets ruled, not defaulted
- **iMessage as a source** — shipped 2026-10-10: allowlisted chats only, read from a read-only copy of `chat.db`; what-gate ruled 2026-10-09 (see Known limitations)
- **Cloud hosting** — hard blocker: Reminders (osascript) and iMessage both require local macOS
- **UTC/timezone** — the instant-versus-clock question, ruled once for the whole timeline
- **Re-date converted items** — a line converted across local midnight keeps its stored date (see Known limitations); moving it touches `sort_key`, the day headers, and the window edge, so it belongs with UTC/timezone
- **S6 zoned-survivor tiebreak** — on a fallback morning there are no groups, and `collapse_display` keeps the longest summary (9/2). The candidate fix is a byte-exact "item carries a zoned start" test inside `collapse_display`, cheap now that items carry their source data
- **One selection rule** — unify `_select_primaries`, `collapse_display`'s survivor rule, and the S6 zoned-survivor line into one exact rule; rule 9 then becomes removable from the prompt, and the zoned-member tiebreak, unreachable on synthesized groupings since 2026-10-03, can go
- **Air-removal ruling** — the decommissioned MacBook Air keeps an installed-but-unloaded plist as rollback; whether to remove it entirely is unruled
- **Additional sources** (Google Tasks, manual entry) — blocked on a source-labeling convention for multi-source item lines
- **Operational hardening** — state retention, log rotation
