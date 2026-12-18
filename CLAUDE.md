# CLAUDE.md — Personal Assistant

*Written 2026-09-04 when build sessions moved from claude.ai Chat to Claude Code. Derived from the Personal Assistant project instructions (revised 2026-08-31). The project's session summaries and design records live in `../personal_assistant_docs/` and are not tracked; read the newest summary first, and when it points backward, read the earlier ones before reconstructing.*

## What this is

A production system that reads Gmail and Google Calendar, extracts commitments via the Claude API, tracks open/resolved state across days, and delivers a digest at 7:00 AM via Pushover, with resolution from the phone via a dedicated Apple Reminders list. It runs unattended, daily, on this Mac mini via a LaunchAgent labeled `com.nickrusso.dailydigest`. **This repo is live production.** Nick rules design questions explicitly; Claude does not rule by default. Rulings are recorded in the session summaries and carry forward.

## Product statement (constitution — do not dilute)

The assistant reports obligations that already exist; it never generates its own. No imperatives anywhere in the deliverable: the digest states what exists, it never instructs. An obligation that lives in no system the assistant reads is never surfaced.

**Granularity principle (2026-09-13):** "The purpose of the digest isn't to map out every second of my day, but to give me the information I need for the day and the next seven days, based on all of my extracted sources." Working test: does this line change what Nick would do at 7 AM? Granularity is a separate axis from the source rule ("report only what exists") and from dedup.

## Hard rules for Claude Code in this repo

- **Never run `digest.py`.** It is the production run: it writes `state.json`, creates Reminders, and sends Pushover. Production runs only via the LaunchAgent, or via a `launchctl kickstart` that Nick performs while watching.
- **`preview_digest.py` is the sanctioned test surface.** It is $0 and network-free by default. Do not add network or API calls to its default path.
- **Never read, edit, copy, or regenerate `state.json`.** It is a matched pair with the Reminders list via iCloud reminder ids. Fresh state against an intact list mints duplicates. It is gitignored and must stay so.
- **Never touch `token.json`, `~/.personal_assistant.env` (or any `.env`), or the client secret.** Never print their contents. Never run `probe_calendar.py` (it carries its own `SCOPES` list and overwrites `token.json`).
- **Never write to Google Calendar.** OAuth scope is `calendar.readonly`. Any scope widening reopens a design question and requires interactive re-consent before the next scheduled run.
- **Never create synthetic events or reminders in production.** Tests use self-authored fixtures in `preview_digest.py`, never chance mail.
- **Never `git commit` or `git push` unless Nick says to, in that session.** Git runs in a standalone Terminal by convention; if Nick asks Claude Code to commit, verification lands before the commit or the commit message says `provisional`.
- **Never modify the LaunchAgent plist or run `launchctl` mutations** (`bootstrap`, `bootout`, `enable`, `disable`, `kickstart`). Reading with `launchctl print gui/$(id -u)/com.nickrusso.dailydigest` is fine — always the exact label, never a discovering grep.
- **Production interpreter is `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3`** (python.org framework build), never Homebrew. Run everything with it. Automation/TCC grants attach per binary; a Terminal pass proves nothing about the scheduled path.
- **Credentials and PII never appear in output.** If a fixture or log carries a confirmation code, reservation number, name, or phone number, say so and do not repeat it.

## Standing design rulings (binding; reasoning in the summaries)

- **Read-only boundary:** Gmail read, Calendar read. The one sanctioned write surface is the dedicated `Daily Digest` Reminders list. Since 2026-12-15 there is a second, for the weekly video only: the iCloud Drive folder `~/Library/Mobile Documents/com~apple~CloudDocs/Wavetops/`, that folder only (see Rulings 2026-12-15).
- **Identity is `(gmail message id, array position)`**, stored as `"<id>:<position>"`. Changing the ingestion unit changes the identity scheme — that is a project, not a fix.
- **Fuzzy matching is banned on identity** — anything that resolves, deletes, or merges records. Deliberately widened once (S4, 2026-09-03) to the reminder-minting path, with guardrails: partition check, grouping log, members add-only. Display-layer collapse is a separate, bounded question.
- **"One stop shop":** never suppress an obligation because another system tracks it. Dedup collapses display, never data.
- **Reminders:** deletion means nothing; only `completed = true` on the exact stored id resolves. Title is display-only, id is identity. The single delete site is `resolve_one` in `resolve.py`.
- **Timeouts on writes raise, never retry.** Fetches and the synthesis call are pure reads; bounded retry there does not reopen this.
- **Synthesis (2026-09-03, S1–S6):** one Claude API call per run over the day's records returns a *grouping* — structure plus one label. The trip container name is the only model-authored text that reaches the page; the prompt forbids inventing it, and code checks only that it is a non-empty string. Code validates (partition, schema, one date per group, no do/happen mixing). The renderer builds every line from the primary record's real fields. When uncertain, do not merge — except when rule 2 or rule 3 of the contract is met (same date plus a shared confirmation code, reservation number, or flight number, or plainly the same vendor and the same thing): those keys are decisive, not judgment calls (rule 8 in `synthesize._prompt`). Synthesis never costs the morning: on failure, render the `collapse_display` fallback with a note. S2: multi-day spans render endpoints only. S3: Reminders for TO DO / ATTENTION only. S4: one reminder per obligation across sources (members share a `reminder_id`). S5: day-block register, `DDD, Mon D — <name>: depart|return`.
- **Times:** an event renders in its own stored zone with the abbreviation when not `HOME_TZ`. The Calendar API formats `dateTime` in the calendar's zone on read; the writer's digits do not survive storage, so the reader cannot recover a wrong instant — upstream data errors are fixed upstream. Physical events display in the zone stored on the record; calls and virtual meetings currently do too, because nothing distinguishes them. What remains open is under Zone-of-render below: the requirement is ruled, the mechanism is not — a stored zone can be wrong — and `location_on_day` is a dependency of the calls/virtual-meetings exception only.
- **One journey, one obligation (2026-09-13).** Records sharing a confirmation code on one date are one obligation, regardless of differing flight numbers, airports, or times. Supersedes the 2026-09-04 rule that two legs are two groups. A same-day out-and-back under one booking code collapsing to one entry is accepted deliberately. It rendered as one line until 2026-09-16, when endpoints replaced the single line — see Journeys render as endpoints; one obligation is unchanged, only how many lines it earns.
- **Time never splits (2026-09-13).** Time, zone, wording, phrasing, and source are never identity discriminators. Time disagreement is reported by code (`derive_conflicts`), never used to separate records.
- **Different date always splits (2026-09-13).**
- **Time conflicts compare instants, not clock strings (2026-09-14, shipped in `1cc90a4`).** Zoned members compare as UTC; a zone-null (gmail) member agrees when its clock matches any zoned member's clock, otherwise it counts as distinct. `_distinct_times` in `synthesize.py` is the single helper behind both `derive_conflicts` and `filter_time_conflict`.
- **`(×N)` marker retired (ruled 2026-09-14, removed 2026-09-15).** The page reports; membership correctness is the synthesis contract's job, verified by `replay_mornings.py` and `synth_dump.py`, never by a counter on the consumer surface. If something is swallowed, the fix is a contract change. Gone from both render paths in `digest.py`: `_mark` is deleted and `collapse_display` appends its survivor unchanged.
- **Identity is code's domain (2026-09-14).** The model sees the record fields `_prompt` sends and groups on obligation-level evidence; which of those fields are decisive is the contract's job (rules 2–3), and which never discriminate is rule 5's. The model never sees a pipeline key — anything the pipeline mints or stores to find a record again: `ref`, gmail message ids, reminder ids. The per-run id (`r1`…) is a per-call handle, not a key. `PROMPT_FIELDS` in `synthesize.py` is the allowlist (built 2026-09-15, `0018b87`): withhold-by-default is live, and `end_time`/`end_zone` are the first fields it holds back (`c313594`).
- **Journeys render as endpoints (2026-09-16).** A journey group — two or more distinct `FLIGHT ` identifiers among its members, exact string comparison — renders two lines: Departure from the primary's start, Arrival from the member whose end instant is latest (tie: the primary if it is among them, else first in member order). Both endpoints carry zone labels when the departure and arrival zones differ. No member carrying an end: Departure only. The Arrival is its own timeline item, dated and sorted by the arrival, and `(sources disagree on time: …)` is suppressed on journey groups — legs carrying different clocks is the grouping working, not two sources contradicting each other. Display-only: built in `render_coming_up`, reaching neither state, identity, nor Reminders.
- **The frame rule (2026-09-16).** In the renderer a record may supply a clock, a zone, and a day *difference* — never an absolute date. Absolute dates come from merged items only. A recorded grouping replays against items rebuilt today, so record dates sit in the frame they were recorded in; reading one put an Arrival line three days behind its own trip, under a day header of its own.
- **The `SYNTHESIS INPUT` label stays (2026-09-17).** No relabel. The label is misleading — the line logs the *built records*, including `ref`, `end_time`, and `end_zone`, none of which reach the model — but a rename breaks both readers silently against every morning already recorded: `replay_mornings.py` compares the kind token by equality (line 26) and `synth_dump.py` keys on it (lines 47, 106, 126), and a missed match renders as "NO INPUT" or a zero-record dump, which is exactly what a genuine absence looks like. The record is corrected in words instead: README and this file now say what the line is, and name `capture_prompt.py` as the evidence of what the model actually saw. The matching sentence landed in `synthesize._log`'s docstring on 2026-09-21, in `073a076`, with the rest of R3's deferred batch.
- **`_log` is conditional — ruled 2026-09-17, BUILT 2026-09-21.** Logging stays ON by default; quiet callers pass `log=False`, which silences all six kinds (`INPUT`, `PREAMBLE`, `RAW`, `RESULT`, `FALLBACK`, and since 2026-09-25 `ZONE`) at all nine call sites. `synthesize` and `_call_model` both take `log=True`; `digest.py:746` was not edited, so the scheduled path keeps logging by omission rather than by argument. `preview_digest.py`'s `--live` path now passes `log=False`: it had no wrapper and printed an unmasked `SYNTHESIS INPUT` to the terminal. `replay_mornings.py` keeps its `contextlib.redirect_stdout` wrapper, unedited (ruled 2026-09-21) — the switch does not oblige a working harness to change.
- **The hygiene batch splits by file (2026-09-17) — both halves LANDED.** Commit one touched nothing the 7:00 run executes (`replay_mornings.py`, `synth_dump.py`, `README.md`, `CLAUDE.md`) and landed 2026-09-17 in `dbba771`. Everything inside `synthesize.py` waited until after 2026-09-20 and landed 2026-09-21: the `description_snippet` out of the log line, the `log=` switch (R2), the stale module docstring, and the `_log` docstring sentence (R1). Reason for the split: Nick was away three mornings and no build work happens over SSH. A change to the module the scheduled run imports lands when someone is at the keyboard the next morning.
- **`end_time`/`end_zone` show unmasked in `synth_dump.py` (2026-09-17).** They joined `KEEP`, positioned after `zone`, and are not scrubbed or truncated: a clock string and an IANA zone name carry nothing to mask, and they are what a conflict diagnosis reads. Until this they fell through to the unexpected-keys NOTE, which is the tripwire working as designed — a field added to a record gets classified deliberately, in `KEEP` or in `DROP`, never by silence.

## Working rules

- **Read before patch.** Read the target file as it is on disk before proposing or applying a change. Read a diagnostic script before running it.
- **Every change gets a read-back** before it is called done. Every delete claim gets a read-back.
- **Matchers are built against captured stderr, never predicted.** Instruments carry literal identifiers, never discover them.
- **Measured once is not measured.** Stability of anything model-dependent means three identical results.
- **Separate "is the code right" from "is the data right," then check the data.** An upstream writer's wrong instant is not a renderer defect. A plausible story fitted to anomalous data is not a diagnosis.
- **Verification lands before the commit, or the commit is provisional.**
- **Where nothing should be written, tripwires beat absence of evidence.**
- **When a design question surfaces mid-task, stop and ask Nick.** Do not pick a default and keep going.
- **Instruments identify themselves.** Every diagnostic prints `hostname`, `pwd`, and `git log -1` as a header. Output with no provenance cannot be distinguished from another machine or checkout.
- **A library function must never print unconditionally.** `synthesize._log` leaked an unmasked `SYNTHESIS INPUT` through `replay_mornings.py`. Since 2026-09-21 the switch is in the library: `synthesize(..., log=False)` silences every line, and a caller that must stay quiet asks by argument. `contextlib.redirect_stdout` stays where a ruling keeps it (`replay_mornings.py`), belt and braces, not as the only guard.
- **Long text goes through a file,** never an inline shell argument or a heredoc typed by hand. Commit messages use `-F`.
- **When output is an arbitration, the specification is the defect.** A capable model given contradictory rules picks one, and which one depends on context it was never told to ignore. Look for the contradiction before concluding the model judges badly.
- **Naming the non-discriminators is as load-bearing as naming the decisive keys.** Silence is not neutrality.

## Instruments

- Logs: `/Users/nickrusso_macmini/Library/Logs/personal_assistant/digest.out` and `digest.err`. Pairing `RUN START` with `PRE-SEND` in `digest.out` separates the failure cases from clean. No `RUN START`: never spawned, or died on import (`deliver.py` imports `digest` before it prints `RUN START`; the traceback lands in `digest.err`). `RUN START` with no `PRE-SEND`: crashed mid-run. A pair: clean through the send. `digest.err` is a watermark (currently 0), not a health check. `SYNTHESIS INPUT|PREAMBLE|RAW|RESULT|FALLBACK|ZONE` lines land in `digest.out`. `SYNTHESIS INPUT` logs the built records, including fields withheld from the model (`ref`, `end_time`, `end_zone`); it is not evidence of what the model saw — `capture_prompt.py` is. `PREAMBLE` records the characters of reasoning the parser discarded ahead of the JSON; it is expected, not an alarm (present on every synthesized run through 2026-09-14).
- `launchctl print gui/$(id -u)/com.nickrusso.dailydigest | grep -E $'^\t(state|program|runs|last exit code) = '` — the exact-indent anchor; nested keys sit at two tabs.
- Watchdog (2026-10-01): `com.nickrusso.dailydigest.watchdog` runs `watchdog.py` at 07:30, framework Python, logs to `watchdog.out` / `watchdog.err` beside the digest's. It reads the *last* `RUN START` in `digest.out`, requires today's local date on it, and requires `PRE-SEND` and then `Sent via Pushover` (`deliver.py`, after the send loop) in the same run — so **three lines are byte-for-byte now, not two**. Four page classes: file missing/unreadable, no `RUN START`, no `PRE-SEND`, no `Sent via Pushover`; a full pair is silent. Pages go to a separate Pushover application (`PUSHOVER_WATCHDOG_TOKEN`), priority 1, three attempts a minute apart, then `WATCHDOG FAILED` and exit 1. Sundays send a priority-0 heartbeat with the week's paired count; a Sunday failure folds the count in (one request per run). Own log lines: `WATCHDOG START` / `OK` / `PAGED` / `FAILED`. Open ritual adds `launchctl print gui/$(id -u)/com.nickrusso.dailydigest.watchdog` through the same grep. Not covered, by design: the watchdog itself not spawned (a shared cause refuses both agents), network still down at 07:30, mini off — the heartbeat makes the first visible weekly; mini-off needs an external dead-man's switch (backlog). Test surface: `--log <fixture> --date YYYY-MM-DD --dry-run`; dry-run never reads the env and cannot send; the live `digest.out` is never a fixture.
- Dominant failure class: `NameResolutionError` on `oauth2.googleapis.com` at run time (network unavailable). Signature: `RUN START` with no `PRE-SEND`, exit 1.

## Quality bar

Showcase-grade: the repo should be presentable to potential employers. The reasoning is the portfolio piece, not the line count. Docstrings carry the ruling and its date. Honest limitations sections are themselves showcase material.

## Zone-of-render — ruled 2026-09-24 (Option D: synthesis supplies the zone)

- Mechanism: synthesis returns per-group `render_zone` and `end_render_zone` as IANA keys (e.g. `America/Chicago`), not place names. No repo-kept airport/city table.
- Code validates each against `ZoneInfo`; anything invalid is nulled and logged. The model proposes, code admits.
- Display-only. Never into `_distinct_times`, `derive_conflicts`, identity, state, or the Reminders path. Conflicts stay code-derived from stored zones (9/13 ruling holds).
- Precedence: record text wins over the stored zone for rendering. Stored zone remains what conflicts and instants are computed from.
- Fallback: null or invalid key renders from the stored zone as today, no mark on the page. Tiebreak (b) — the zoned member — is the floor on an S6 fallback morning.
- The model infers from whatever the records say (codes, cities, addresses, hotel names) and writes null when nothing names a place. No manual list.
- Calls/virtual-meetings exception (9/13, second half): out of "finished" scope as a documented limitation. Reopen trigger: the first real call or virtual meeting on the page.
- Build order: (1) synthesis side only — prompt rule after rule 10, parser admits the two fields, `PROMPT_FIELDS` unchanged, self-authored fixtures with expected zones written before the run, three byte-identical replay passes (two of three is a failure), one commit, no renderer change, no kickstart. (2) path (a) injection plus tiebreak (b), with kickstart.
- Documented input class (9/24): self-sent mail as transport between projects. First candidate fix on recurrence: from-self filter at fetch.

### Ruled 2026-09-26 — synthesis side commits; path (a) gated

- **Commit criterion:** zero fallbacks, zones identical across three passes, and membership matching the recorded RESULT on every morning from 09-13 onward. Primary drift is pre-existing and not a commit blocker.
- **`MAX_TOKENS` 2000 → 4000.** The 9/25 replay fallbacks were truncation: on 09-05, 2 of 3 calls stopped at `stop_reason == "max_tokens"` with exactly 2000 output tokens and the JSON cut mid-group, and every fallback in those nine calls was a `max_tokens` stop. A cut reply surfaces as `grouping is not an object with a groups list`, not `not valid JSON`: `_last_json_object` finds the last complete *inner* group and `validate` rejects it.
- **`SYNTHESIS FALLBACK` carries `stop_reason`** alongside `cause` and `error` (`null` on the network fallback, where no reply exists). `_call_model` returns `(text, stop_reason)`.
- **Measured:** old prompt (`7130547`) ceiling 1595/2000 output tokens over 42 calls (14 mornings × 3), zero fallbacks. Current prompt ceiling 2140 on 09-12, over 66 calls at 4000 (22 mornings × 3) — 09-12 also reached 2005, so two of 66 would have truncated at the old limit. Fixtures 5/5 on three byte-identical passes at 4000. Corpus at 4000: 0 fallbacks, membership 39/39 against the recorded RESULT for 09-13 through 09-25, zones identical across passes on 21 of 22 mornings.
- **Primary drift is pre-existing (rule-9 tightening, its own backlog item).** Same 14 mornings, three passes: old prompt 12 mornings / 18 groups flipped primary; current prompt at 2000, 11 / 17 (fallback passes excluded). At 4000 over all 22 mornings: 9 / 13.
- **Known rule-11 defect, verbatim from the ruling:** The 09-11 r24 start-zone wobble (New York 4 / null 4 across nine calls, a gmail-only codes-only flight, fixture case (b)'s live twin) is recorded as a known rule-11 defect, page-invariant on this record only because TPA is HOME_TZ, and it gates path (a): no renderer line is written until r24 is attributed against case (b), fixture (f) exists (TPA shape plus a non-home twin), and rule 11 passes all fixtures and the 22-morning corpus 66/66 with zones identical.

### Ruled 2026-09-26 (second session) — r24 fix is shape (B); 9/24 ruling amended

Ruled (Nick, 2026-09-26, on Claude's recommendation): r24's fix is a code-side IATA → IANA
table (`airports.py`) applied as a post-parse override, replacing the zone field on any
endpoint named only by an airport code, null or not. The override runs after parse and
before `validate()` (ruled 2026-09-27), so a table zone passes the same `ZoneInfo`
admission as a model zone. Discriminator for "codes only" is
exact (byte comparison), ruled at build time against the actual record fields. A
`SYNTHESIS ZONE` tripwire fires on any code not in the table.

Amendment: this amends the 2026-09-24 ruling that zone-of-render is decided on the
synthesis side. Synthesis still decides every endpoint except codes; codes are a table.

Fix (A) — a forced per-group basis field in the reply schema — is parked behind a trigger
(the first live or replayed non-code endpoint whose zone wobbles across passes), not built.

Rule-11 tightening is void: three input variables (snippet, code choice, group size) were
each varied against the 09-11 morning; none moved the null. No prompt change.

MAX_TOKENS stays 4000. A long-mode reply hitting the cap is an accepted wart with
`stop_reason` on the `SYNTHESIS FALLBACK` line as the tripwire; its content is unobserved.

Gate unchanged: path (a) waits on this build — fixtures 7/7 on three byte-identical passes
(f1 TPA → DFW, f2 LAX → DFW added), corpus 66/66 zones identical, 0 short-mode fallbacks.

### Ruled 2026-09-27 (second session) — label vs convert on path (a)

Applies to the path (a) line: a merged primary rendered in the group's `render_zone` / `end_render_zone`.

- **Discriminator is stored-zone presence, byte-level:** `stored zone is None` vs not. No scoring, no inference from summary text.
- **Zone-less record (gmail-only, no zone captured) → label.** The stored clock is the venue's wall-clock; render it unchanged and attach the render zone's abbreviation (`18:30` + `America/Los_Angeles` → `6:30 PM PDT`). Converting would assert the clock meant `HOME_TZ` and invent a full-offset error.
- **Zoned record (Calendar, or gmail with a captured zone) → convert.** The instant is correct; shift it into the render zone. Only the display zone changes. Each endpoint converts into its own render zone (AA 3112: `2:24 PM EDT – 4:13 PM CDT`).
- **Fallback unchanged (9/24 sub-ruling):** null or invalid render zone → today's stored-zone render, no mark.
- **Display-only:** nothing into `_distinct_times`, `derive_conflicts`, identity, state, or Reminders.
- **Accepted wart:** a zone-less clock written in the sender's home zone rather than the venue's is labeled wrongly. Unrecoverable from the data; label-only fails it identically; no heuristic added.
- Decides f2's expected line: r10 stores `08:05`, stored zone null, render zone `America/Los_Angeles` → `8:05 AM PDT` (the `18:30` above is illustration only, not the fixture). Splits the step-3 fixture expectations into the two branches.

### Ruled 2026-09-27 (second session) — seam-report rulings for the path (a) build

Rulings on the four questions and one choice the step-2 seam report surfaced. Build scope for step 3 is exactly this.

- **Data carry is (i):** `merge_coming_up` puts source data on the merged item — zoned `start`/`end` for calendar events, bare `clock` for gmail appointments. Today's frame throughout. Rebuilding from the primary record (ii) is rejected: it reads a recorded frame and gets the stand-in case wrong (item and `group["primary"]` differ when the primary is absent from items).
- **Seam:** inside `render_coming_up`, after journey expansion and before the line is formatted; applies to pairs where the group exists, is not a journey, and `g.get("render_zone")` is non-null. Otherwise the label stays as built (9/24 fallback). `.get` throughout so `preview_digest.py`'s pre-zone fixture stays byte-identical.
- **Q1 — home zone stays bare.** Both branches use `_time_label`'s existing convention: home bare, non-home labeled, cross-zone ranges force both. r24 renders `2:24 PM` bare; AA 3112 renders with `EDT`/`CDT` via the cross-zone rule. The 9/27 plan's "r24 carries `EDT`" was written without checking the convention and is superseded.
- **Q2 — tiebreak (b) applies to synthesized groups only.** On an S6 fallback there is no group; the 9/2 survivor rule in `collapse_display` (longest summary) is unchanged. The 9/24 "floor on an S6 fallback morning" wording is amended out. Backlog line: S6 zoned-survivor tiebreak — fix shape is a byte-exact "item carries a zoned `start`" test inside `collapse_display`, cheap once (i) exists.
- **Q3 — converted items keep their stored date and sort key.** A convert across local midnight can place a line under the wrong day header; accepted wart, recorded in README Known limitations. Backlog line beside UTC/timezone: re-date converted items (touches `sort_key`, day headers, the window edge).
- **Q4 — step 4 proof is `test_render_zone.py`** (amended 2026-09-27: `preview_digest.py` takes no fixture file and is not extended — ruled) on self-authored fixtures in the events-and-state shape, `fixtures/render_zone_fixtures.json`, plus a groups list carrying the zone keys: 11 cases — (a), (b) fires and its negative, (c), f1, f2, the AA 3112 and r24 shapes, null fallback, partial end key, and the Q3 midnight wart pinned as-is. No records→items converter; no replay of 09-18/09-11 at this step. Expected day header and line are pinned by script from the captured run, never typed; the dash convention is whatever `_time_label` emits. Live proof is the step-6 kickstart — proven 2026-09-27 17:32 (runs 32, exit 0, `digest.err` 0, first live `render_zone` observed on a home-zone group); the non-home branches remain proven by fixture only until a non-home morning.
- **Unreachable branch, documented:** "gmail with a captured zone → convert" cannot occur today — `build_records` passes `None` for every gmail zone (`synthesize.py:220`). The rule stands (discriminator is on data, not source); a future extractor change that captures zones lands in convert by design.
- **Loose end closed:** synthesis input is the rendered partition (`digest.py:741–746`); 46 open against an empty input is appointments outside the 7-day window or approved onto the calendar.

### Ruled 2026-09-27 (second session) — path (a) build rulings

- **No renderer-side tripwire.** An unresolvable render zone at the seam falls back to the label as built, silently. `validate()` has already nulled and logged (`SYNTHESIS ZONE`) every key `ZoneInfo` rejects on the scheduled path, so a bad key only reaches the renderer from a grouping that bypassed `validate()`. A log line there would make the renderer print unconditionally and add a second writer to the `ZONE` line `synth_dump.py` reads. Reason recorded at the fallback in `_render_zone_label`.
- **Tiebreak (b) requires the same instant.** Inside a synthesized, non-journey group: the primary is unzoned and has a clock; exactly one member carries a zoned start; that start, converted into `render_zone` when the key admits (else its stored zone), has a clock equal to the primary's, compared as time values. `clock = None` never swaps. `group["primary"]` is never written — `_fold` keeps the swapped item for display only.
- **All or nothing on a converted range.** A zoned item with an end converts only when both `render_zone` and `end_render_zone` admit; otherwise the whole label stays as built. No half-converted line mixing a model zone and a stored zone.
- **Stash at close.** A session that edits a module the 7:00 run imports ends in one of two states only: committed and kickstarted, or `git stash push -u` with the last commit clean on disk for the next scheduled run.

## Rulings 2026-10-02 (primary-drift design table)

Correction to the record (9/30 framing was wrong for one shape): "code-derived from stored
instants" protects the renderer from mislabeling a stored instant; it does nothing when two
copies of one obligation store different clocks (calendar copy 04:00 America/Los_Angeles,
gmail copy 07:00 bare home-zone clock). A primary flip onto the gmail copy puts a wrong time
on the page. Tiebreak (b) cannot rescue it (it swaps only on equal clocks). Primary drift is a
wrong-time defect, not cosmetic. Reproducible figure, current prompt @4000: 9 mornings /
13 groups over 22; old prompt 12 / 18. The 9/26 "11 / 17" figure is not reproducible.

1. Ruled (Nick, 10/02, on recommendation) -- option (b), primary selection moves into code.
   BUILT 2026-10-03: `synthesize._select_primaries` (synthesize.py:664), called from
   `synthesize()` at synthesize.py:842. Journeys for term (0) are code-derived (two or more
   distinct `FLIGHT ` identifiers, `digest._is_journey`'s test restated as
   `synthesize._is_journey`). The log line is `SYNTHESIS PRIMARY` with a JSON payload
   `{members (sorted), model, code, term}`, through `_log`, silent under `log=False`. Proof:
   `primary_fixtures.py` on `fixtures/primary_fixtures.json`; `replay_mornings.py` passes
   `PRIMARY` lines through. The one renderer touch is the comment above `_zoned_tiebreak`.
   The model keeps proposing groups and a primary; after parse, code re-selects the primary
   from the group's members by an exact ordered rule (as amended 10/03, below):
     (0) journey groups only: earliest start instant, among members that have one;
         bare-clock members sort after; ties fall through,
     (1) stored zone present, (2) timed start over all-day, (3) source == "calendar",
     (4) non-empty location, (5) shortest summary by byte length,
     (6) lowest record id as final tie.
   Byte comparisons throughout. Log `SYNTHESIS PRIMARY` (group label, model's pick, code's
   pick) only when the code's pick differs from the model's. Display-only; identity untouched;
   no prompt change; no renderer change. Rule 9 stays in the prompt as the proposal.
   Reminder titles are structurally unaffected (`write_back` titles from the commitment's own
   `what`, never `group["primary"]`).
   Placement ruled 10/03 (Nick, on the seam read): the selector runs after validate()
   returns and before the RESULT log (validate() applies canonical order; the order is
   independent of primary), on every group with two or more members.
   Reason: `validate()` checks the primary only for membership and rewrites nothing, so
   running before it buys nothing and would (a) require the selector to guard malformed
   groups and (b) silently repair a model primary absent from `members`, a failure that
   today reaches the S6 fallback and must keep doing so. The `SYNTHESIS PRIMARY` log line
   is keyed by the sorted member ids, never by group index.
   Amendments ruled 10/03 (Nick, on recommendation), from the seam read's item 7:
   - Journeys: rule 9's "earliest departure" had no term in (1)-(5); a later leg could
     become primary and move the Departure line. Term (0) added, journey groups only.
     Code states at build how a group is identified as a journey.
   - Hotels: prompt rule 7 (timed check-in over all-day stay) was reversed for a gmail
     check-in beside a calendar all-day stay (tie on (1), stay wins on source). Term (2),
     timed over all-day, added; an exact presence check on the start time. No other named
     twin shape is affected (cars, AA, Dollar are timed on both copies).
   - Tiebreak (b) is dead after the selector (an unzoned primary now means no member is
     zoned). Left in place with a comment saying so; removal belongs to backlog line 1.
   Counter on record: two selection rules now coexist (this selector; `collapse_display`'s
   9/2 survivor rule on the fallback path). Accepted for scope -- see backlog line 1.

2. Ruled (Nick, 10/02) -- option (i), confirmation codes stay on the line as rendered.
   Reopen trigger: a confirmation code reaching a reminder title (structurally impossible
   today).

3. Ruled (Nick, 10/02) -- watchdog heartbeat priority stays 0 as built. Absence is the
   signal; 0 for the Sunday "alive", 1 for the failure page keeps them distinguishable.

4. Ruled (Nick, 10/02) -- order: the (b) build is next, before the iMessage design table,
   then the Grok avatar layer (a defect on record carries its fix's place in the order).

Backlog lines added 10/02 (shape only, not ruled):
- Line 1: unify the (b) selector, `collapse_display`'s survivor rule, and the S6
  zoned-survivor line into one exact rule; rule 9 then becomes removable from the prompt.
- Line 2: gmail-captured-zone -- extractor captures a stated zone when the email body states
  one, so `digest.py`'s unreachable "gmail with a captured zone -> convert" branch comes
  alive. Honest residue: emails stating a clock with no zone.

Build proof for (b) (ruled 10/02): fixtures in `fixtures/` for each twin shape -- car pick-up
cal/gm, car drop-off cal/gm with unequal clocks, hotel a/b (confirmation suffix), AA-a/AA-b,
Dollar cal/gm -- plus negatives (single-member group: no override, no log; model's pick already
the rule's pick: no log), byte-identical over three passes; corpus three passes on the current
prompt with primary identical on all 22 mornings, zero fallbacks, membership per the 9/26
criterion; override count reported before commit. One commit, push with `ls-remote`
read-back, no kickstart. Verification is the next live morning holding a twin: one line per
obligation carrying the calendar copy's clock and location.


## Rulings 2026-10-04 (iMessage-as-source design table)

Design only; nothing built. Summary: Session_Summary_2026-10-04.md.

- **Identity (A), namespaced coexistence.** Text commitment keys are `"imsg:<guid>:<position>"`; seen-set entry `"imsg:<guid>"`. Gmail keys and entries byte-untouched; `state.json` not migrated. Native id is `message.guid` (iCloud-stable), never `ROWID` (local to one database file; dies with it and mints duplicates against an intact Reminders list). The stored key stays opaque: nothing parses it, so a second source joins by prefix alone.
- **Unit:** one message, extracted once. The conversation window is context only; an obligation attaches to the message that completes it. "Thursday?" extracts nothing; "Thursday 2 works" extracts, attached to that message. Window bounds K (messages) and T (age) are set at fixture time against real threads, not ruled at the table.
- **Scope:** allowlist of participant handles, byte-exact, in `~/.personal_assistant.env`. Gates *before* extraction — a non-allowlisted text costs zero tokens and cannot produce a line. Both directions are read within allowlisted chats. An obligation from an unlisted sender goes to Calendar via Personal Organization, and the allowlist grows by that same consultation. This is a scope boundary like Calendar-read, not a suppression; one-stop-shop holds inside it.
- **Extraction:** a sibling prompt for texts; output schema byte-identical to the mail prompt's (state, synthesis, render, Reminders consume it — it must not fork). The mail prompt is not edited. What counts: a fixed *when*, Nick a party, *this message* completes it; open questions / "sometime" / "we should" extract nothing. Relative dates resolve at extraction, never synthesis, against the message send timestamp in the prompt, by stated convention: "this X" and bare day-words = nearest upcoming X including today; "next X" = the one after. Post-extraction guard: a resolved date outside a bounded window after the message timestamp is dropped with a log line, never rendered. Zone: machine-local for now.
- **Display:** `[text]` tag on text-sourced lines only, carried in the display-only reminder title; email and calendar lines byte-unchanged.
- **Write surface unchanged.** `reminders_write.py` and `resolve.py` are not edited for texts; any need to edit them means the schema forked and the question returns to the table. Read-only boundary extends to `chat.db` by construction: (1) copy `chat.db` plus `-wal` and `-shm` sidecars to a temp dir, never connect to the live file; (2) open the copy with `mode=ro`. The `-wal` copy is what makes the snapshot complete (newest texts live there until checkpoint).
- **TCC:** Full Disk Access granted to the exact binary launchd runs, `/Library/Frameworks/Python.framework/Versions/3.14/bin/python3` — not Terminal, not a symlink. A framework upgrade (e.g. 3.15) is a new path and the grant is gone; the interpreter path is now load-bearing for two grants. Grant before the next scheduled run; proof is kickstart-while-watching with `IMESSAGE FETCH <n> messages from <k> allowlisted chats` in `digest.out`. A Terminal pass proves nothing.
- **Probe first:** `osascript` against Messages under the existing Automation grant (proven to exist by mothballed `send_imessage.py`) — does the scripting dictionary expose message history? Expected no (unverified); if no, `chat.db` is the only read surface and FDA is required.
- **Degrade loudly:** on any text-read failure, catch, log `IMESSAGE FETCH FAILED <errno>`, run the rest of the morning, and carry one line on the page stating the text source was unavailable. A source's state is a fact, not an instruction — the constitution holds. The watchdog stays silent (the morning delivers and pairs); the loudness is the digest's own line. Backlog, behind a trigger: route through the watchdog if the line clutters the page.
- **Honest limits** text for the README Known-limitations section is ruled as drafted in the 10/04 summary and lands at build.
- **Placement:** iMessage builds next. Two-plus sessions: probe → fixtures → build → grant-and-proof. No production file is edited until the probe has reported.
- **Logged, not ruled:** tree hygiene — `send_imessage.py` (mothballed pre-Pushover delivery) and `calendar_write.py` (Step 5a gated writer, imported only by `approve.py`, dead under `calendar.readonly`) — remove or document.

## Rulings 2026-10-05 (iMessage build, session one)

- Window guard drops past, unparseable, AND null dates: a text commitment with no fixed date never renders.
- Raw handles never reach the prompt. Senders are labeled `me`, `them`, `them-2`… by first appearance in the window; no `is_group` argument.
- `what` names the activity only — never restating the date or time.
- A statement by `me` of what I will do by a day is a complete commitment on its own (a task) and needs no reply.
- A reply that affirms a proposal completes the arrangement, however it is worded — "yes", "sure", "ok", "that works" are illustrations, not a list. An affirmation needs no time of its own; if the proposal carried a date, the affirming reply completes it. (Measured 10/05: the model treated "sure" without a time as not completing; fix is this principle in the prompt, not a word list.)
- Fixture i is graded on the extraction, before the guard (the 10/05 post-guard grading was withdrawn the same evening). It FAILs on record until the affirmation fix passes it; the guard drop is then exercised live.
- Discriminators i2–i5 (3/3 each): i2 day-of-month/no time/"sure" FAIL; i3 day-of-month/7pm/"sure" PASS; i4 day-word/no time/"sure" FAIL; i5 day-of-month/no time/"yes" PASS. Single-variable on i5: "sure" with no time attached is the cause — not the date form, not the distance; "sure" with a time (i3) completes.
- Harness criterion: exact on `type`/`date`/`time`/`action_needed`; `what` non-empty and printed, not graded. Commit criterion: every graded line PASS on three separate `--live` runs.
- `extract_imessage.py` is a sibling module; nothing on the 07:00 path imports it until session two wiring.

## Rulings 2026-10-06 (iMessage build, session two)

- Affirmation principle in the prompt (10/05 ruling) landed: i2 and i4 PASS ×3, no regression. 48 calls.
- i7/i8 discriminators (both PASS ×3): year rollover alone (26 d) and long distance alone (156 d, same year) both extract. i8 gave the first live `IMESSAGE GUARD` drop. What remains on i is next-year-and-far, 157–253 d band — outside the guard either way.
- i9 (next-year edge inside the window, 119 d) PASS ×3. The guard window is covered end to end across a year boundary.
- Ruled: fixture i:1 is a documented-limit probe, not a graded case. New fixture key `"ungraded": [targets]`; live layer prints `UNGRADED`, counts toward neither exit code nor PASS total; offline layer unchanged. Reopen trigger: guard window re-set above ~150 d.
- Recorded, not fixed tonight: d:1's what restated "Thursday at 3" on 3 of 6 runs — a lapse against the ruled "activity only" rule. what titles every reminder (reminders_write.py:303) and leads every digest line (digest.py:248), and the text path inherits both at wiring, so this is graded before the wiring commit, not after. Candidate mechanism (unruled): a negative grade on what — no digits, weekday names, month names, or am/pm tokens — exact and bounded, since free-text exact match is not. First item of session three.
- Commit evidence: three separate `--live` runs, 23/23 graded, 1 ungraded, exit 0, identical PASS line md5. Evidence: `~/Documents/Claude/personal_assistant_scratch/2026-10-06/live7_1–3.txt`.
- i6 ("yes" + day-word + no time) reserved, unruled.

## Rulings 2026-10-08 (iMessage build: decoder, ground truth, what-grade, K/T)

- Ruled: message bodies are decoded from `message.attributedBody` (typedstream) by a minimal hand-written parser in the repo — no third-party dependency, no Swift/ObjC shell-out. The parser must handle the variable-width NSString length prefix. On any decode failure: `body=None`, one `digest.out` line carrying the guid, message skipped, morning delivers. Never a partial string.
- Ruled: decoder ground truth is the set of recent rows holding both `text` and `attributedBody` (~172 on 10/07). The harness prints three counts only — matched / mismatched / skipped — and no bodies. Every skip must be explained by a nameable row type (attachment-only, tapback, empty). Any mismatch on a row with real text is a fail. Passing this gates wiring. Harness fixtures are self-authored blobs, never real ones.
- Ruled: the `what` negative grade is a byte-level token check — `what` fails if it contains any digit, weekday name, month name, or am/pm token. Three runs, all graded `what` fields pass. One tightening sentence allowed, then three more runs; a second failure stops wiring. Runs before the wiring commit.
- Ruled (provisional): K = 6 prior messages of chat context; T = 48-hour fetch window. Re-set after the first live mornings if reply pairs are being cut.
- Schedule: 10/08 what-grade; 10/09 decoder committed proven-but-unwired; 10/10 fetch + wiring + kickstart-while-watching; 10/11 slack. Hard stop 10/13 (trip).

## Rulings 2026-10-09 (what-gate, clock-hour)

- Ruled: `apply_what_gate(parsed)` in `extract_imessage.py`, sibling of `apply_window_guard`, same print-to-stdout style. Any `what` failing `what_clean` has every banned word stripped whole — a whitespace-delimited word holding a digit goes entire (`3pm`, `15:00`, `3rd`), as does one holding a weekday, month or am/pm token — together with the joiner immediately before it (`on`, `at`, `in`, `this`, `next`, `for`); whitespace collapsed, leading/trailing punctuation trimmed, first character capitalized, one `WHAT SANITIZED before=<repr> after=<repr>` line. A title left empty drops its item with `WHAT SANITIZED dropped before=<repr>`. Non-dict items, and dicts whose `what` is not a string, pass through unchanged.
- Ruled: order is gate → guard, in the harness and in production. `imessage_fixtures.py` runs gate, then guard, then grades both the gated list and the after-guard list, so the grade sees the post-gate title.
- Ruled: one token list. `WHAT_BANNED` and `what_clean` live in `extract_imessage.py`; the harness imports `what_clean` and `apply_what_gate` and keeps no copy.
- Accepted wart: "Lunch at 3 Oaks" → "Lunch Oaks" (the digit word and its joiner go; the rest of the name stays). Its record is the two-spelling pair in the harness's offline `GATE_CASES`: "Lunch at 3 Oaks" → "Lunch Oaks" with a sanitized line, "Lunch at Three Oaks" unchanged with no line.
- Ruled: clock-hour convention, one prompt edit appended to the `"time"` field rule — a bare hour with no am/pm reads as PM for 1–7, AM for 8–11, noon for 12, unless the activity makes the other reading obvious ("breakfast at 7" is 07:00, "dinner at 8" is 20:00); unresolvable → `"time"` null, never a guess. The 10/08 tightening sentence is not reapplied. Fixtures l (dinner at 8 → 20:00), m (coffee at 9 → 09:00), n (call at 6 → 18:00), o (breakfast at 7 → 07:00); graded live count is 27 (23 cases, 1 ungraded).
- This section supersedes the 10/08 what-grade bullet, which is left as written: the grade stays, and a failing title is now sanitized by the gate before grading rather than stopping wiring.
- Ruled and built: the `attributedBody` decoder, `attributed_body.py` (stdlib only), proven by `attributed_body_fixtures.py`. Layout: `NSString`, introducer `\x01` + any single byte + `\x84\x01\x2b` (a): the second byte is a typedstream bookkeeping index, not pinned; observed 0x94 at offset 60 (52 of 171 in the 30-day set, 48,640 of 152,030 over all history) and 0x95 at offset 108 (119 of 171, 103,390 of 152,030); the trailer check is the correctness guard. Length (b): 0x00–0x7F one byte; `0x81` + uint16 LE from 128; `0x82` + uint32 LE kept (c), encoder-only, never observed in real rows. Then exactly that many bytes, strict UTF-8, `\x86\x84` immediately after; any failure returns None, never partial, and `decode()` never logs. Fixtures 11/11: lengths 5, 127, 128, 300, 70,000; multibyte; both introducers; garbage, truncated and wrong-trailer negatives returning None; the length form is read from the encoded tag byte. Ground-truth scope: `--ground-truth PATH --since-days 30` is the gate; the unbounded run is informational, its exit code not read as a verdict. Skip reasons partition exactly, first match wins: tapback (`associated_message_type != 0`), attachment-only (`text` exactly U+FFFC), empty. Gate result: 170 rows, 158 matched, 12 skipped (tapback 4, attachment-only 8, empty 0), 0 mismatches. Informational result: 152,030 rows, 136,804 matched, 15,214 skipped (tapback 6,906, attachment-only 8,308, empty 0; 5 tapback ∩ U+FFFC counted as tapback), 12 mismatches, all `length=not trailer=yes decode=differs`, years 2019–2020 — recorded as a data-side finding (each blob internally consistent; the `text` column differs), not a decoder defect, and outside the 48-hour production window. The decoder is proven but unwired: nothing on the 07:00 path imports it.

## Rulings 2026-10-10 (iMessage build: fetch and wiring — shipped `6d2c733`)
- Chat in scope when every non-me participant handle is in `IMESSAGE_ALLOWLIST` (comma-separated env var, byte-exact against the stored handle). Group chats of only allowlisted participants are in scope; one unlisted participant takes the whole chat out. Reactions filtered in SQL via `COALESCE(associated_message_type,0)=0`; attachment-only rows skipped silently.
- `fetch_imessage.py` copies `chat.db` with `-wal` and `-shm` to a temp folder and opens the copy read-only; 48-hour window; allowlist gate runs in SQL before any body is decoded; decode via `attributed_body`; `None` → log guid and skip, morning delivers. `print`, not `logging`. `--dry-run` keeps the provenance header.
- Identity: text records key as `imsg:<guid>:<position>`, position = index in raw extraction output; the `(gmail message id, array position)` scheme is unchanged for mail. Records carry `source: "imessage"`; `synthesize.add_commitment` reads `.get("source", "gmail")`. `"[text] "` prefix stored in `what`. `sender` is `"me"`/`"them"` only; `subject` `None`.
- `digest.py`: `process_texts` is a sibling of `process_messages`; `fetch_inputs` returns `(messages, events, texts, text_failed)`; `build_digest(notes=())` with "Text source unavailable this morning." as first body line when the fetch fails. The watchdog does not fire on this case — the morning delivered.
- Correction to the 10/04 TCC bullet: `bin/python3` under the framework is a symlink to `bin/python3.14`, and TCC matches the grant against the executable that opens the file. The Full Disk Access grant sits on `bin/python3.14`; the LaunchAgent still runs `bin/python3`. A Python upgrade reopens the grant. Terminal's FDA was revoked after the 10/10 kickstart; read-back is the TCC query failing with "authorization denied" (`sudo` does not bypass TCC).
- Kickstart-while-watching proven 13:31:29/13:32:09: `IMESSAGE FETCH 12 messages from 1 allowlisted chats` under launchd, 12 extracted / 0 failures, `digest.err` 0, exit 0; state read-back 12 `imsg:` seen, 0 `imsg:` commitments, 71 gmail commitments untouched. Preview fixture 12 added to the corpus (not fixture 1); text case in `test_reminders_pipeline.py`.

## Rulings 2026-10-11 (`_distinct_times` — shipped `78a4762`)
- Specimen: Owners Update group, r4 calendar 17:00 UTC (primary), r6 gmail 13:00 zone-null, r8 gmail 08:30 zone-null. Calendar events written via the Personal Organization connector are UTC-labeled on correct instants (second instance: the 10/13 check-in event).
- Fix confined to `synthesize.py` + tests: a zoned member presents its stored-zone clock AND its process-local clock (`astimezone()` with no argument — no hard-coded zone); a zone-null member agrees on either. Zone-null vs zone-null and zoned vs zoned unchanged. `render_zone` stays out of `_distinct_times`.
- The fix proceeds even though it does not change the Owners Update line: the conflict still fires on count 2 (r8 at 08:30 is a real dissenter) and lists every timed member. Recorded as the next piece of the UTC/timezone backlog, not built: `_conflict_text` lists only dissenting members, with a zoned member's clock converted to local. `HOME_TZ` (imported in `digest.py` from `fetch_calendar.DEFAULT_TZ = "America/New_York"`, hard-coded) is a loose end for the zone-of-render design table.
- Tests pin process-local via `TZ=America/New_York` + `time.tzset()`, restored in `finally`; one case where stored zone equals process-local; case e proven discriminating by removing the fix. Verification: kickstart 09:39 rendered the line byte-identical as predicted; behavioral proof is the fixture suite. Zero-pad wart recorded (converted `"%H:%M"` vs unpadded stored clock; pre-existing).

## Rulings 2026-10-12 (docs; Owners Update resolved at the source)
- README Known limitations gained the iMessage sub-block (six items), the file map gained the seven iMessage modules and harnesses, line 263 gained the UTC-label finding, Roadmap line 310 updated to shipped. Docs only; no `.py` touched.
- The 8:30 AM email read: the 9/14 Marriott confirmation says Thursday 10/15 8:30am, so r8 was a correct extraction. The calendar's 1:00 PM was written 8/15, before that confirmation — a reschedule the calendar never received. The conflict line was the product working as intended.
- One-time exception, recorded so it is not precedent: a Calendar write was made from this engineering project on 10/12 — the Owners Update event moved to 10/15 08:30–10:00 with `America/New_York` explicit; read-back confirmed. Diagnostic result: the pre-write object carried `timeZone` `"UTC"` on a correct `-04:00` instant; the explicit-zone write stored the correct label. So the UTC label is a writing-side default, not a connector defect. Standing pass-back to Personal Organization: state the zone on every calendar write. Calendar writes otherwise remain Personal Organization's.
- Ruled: the `_conflict_text` fix (dissenters only; zoned member converted to local) is the first build item after the 10/13 trip, not before — `digest.py` edits need two watched mornings.
- Live proof pending: the 10/13 07:00 Owners Update line. Loose ends: the check-in event description still says "1:00 PM"; other events from that path still carry UTC labels; `fetch_imessage.py` and `attributed_body.py` docstrings still say "NOT on the 07:00 path" (first post-trip code commit); one slow run 10/12 (65 s vs 25–34 s), one data point.
- Tree hygiene (closes the 10/04 'logged, not ruled' item): `send_imessage.py`, `calendar_write.py` and `approve.py` removed — the killed write path and the retired delivery path. No live import, proven by grep before removal; history keeps them.

## Rulings 2026-10-18 (`_conflict_text` — dissenters only)
- The parenthetical lists dissenters only — members whose clock differs from the primary's — never the primary's own time.
- A zoned member's clock is converted to process-local via `astimezone()` with no argument and displayed bare; no hard-coded zone; `render_zone` stays out.
- Comparison is on `"%H:%M"` strings; display is via `format_time`.
- The primary is `g["primary"]` — the selector's pick. The tiebreak-(b) display swap (`digest.py:244`) is dead and not consulted.
- One rule covers every case: take the set of distinct converted clocks of the timed members; remove the primary's own clock if the primary is timed; render if the set is non-empty (timed primary) or holds two or more (untimed primary); otherwise render nothing.
- Dissenters are sorted by clock ascending.
- `CONFLICT EMPTY <primary id>` (a stdout line when synthesis fired a conflict and the renderer found zero dissenters) was proposed and withdrawn the same day: the 9/21 "never print unconditionally" rule and the 9/27 no-renderer-tripwire ruling both apply. The case it would have flagged — synthesis fired a conflict, zero dissenters — is unreachable with well-formed clocks; fixture cases a and f pin a `None` result, which comes from `filter_time_conflict` narrowing the conflict away before the dissenters-only rule runs.
- `synthesize.py` untouched. Tests live in a sibling `test_conflict_text.py` on `fixtures/conflict_text_fixtures.json`, TZ pinned as `test_distinct_times.py` does.
- Known hole: an all-day primary beside one timed member renders nothing (matches `_distinct_times`, which counts one time).
- Known hole: the process-local = `HOME_TZ` assumption carries; a mini running in another zone converts into that zone.

## Rulings 2026-10-20 (promotions boundary at the fetch stage)
- Messages whose Gmail labelIds carry CATEGORY_PROMOTIONS are skipped at the
  fetch stage, before extraction. One line per run in digest.out carries the
  fetched and skipped counts. This is a scope boundary on what the assistant
  reads (same class as the iMessage allowlist, 10/04), not a suppression.
- Candidate falsified on the state corpus (83 records / 53 messages): a
  List-Unsubscribe header boundary. Four real obligations carry the header
  (a vet appointment, a settlement claim, a Marriott check-in and check-out).
  The category separates the corpus 4/4 promos vs 0 real.
- Parked behind a trigger: a sender deny-list; trigger is the first promo
  reaching the page from a non-Promotions category.
- Correction to the 9/24 record: the Etsy Up record that "confirmed" Ruling 0's
  reasoning came from the same Etsy Sellers newsletter (CATEGORY_PROMOTIONS) and
  was a promo, not a booking. Ruling 0 stands; its live confirmation is
  withdrawn. The four Etsy records already in state keep their identity.
- Second instance of the 9/24 self-sent-mail class (a .mil → Gmail forward);
  Nick accepts it as a traceable wart; ruling unchanged.
- Return shape (ruled the same day): `fetch_recent_messages` returns `(messages, skipped)`, `skipped` the count dropped by `is_promotion`. The print lives in `fetch_inputs` in `digest.py`, unconditional on that path: `GMAIL FETCH {n} kept, {k} skipped (promotions)`, where `{n}` counts kept messages and kept + skipped = fetched (ruled 2026-10-20). Both call sites (`digest.py` `fetch_inputs`, `fetch_gmail.py` `__main__`) unpack the tuple. Proof: `test_fetch_skip.py` on `fixtures/fetch_skip_fixtures.json`, stub service, no network. The `__main__` `FOUND` line is unchanged.
- Accepted wart: promotions count toward `MAX_RESULTS` before being skipped, so a promotions-heavy window reaches the ceiling sooner. The existing fetch-ceiling `WARNING` is the tripwire.
- Wart on record against the "a library function must never print unconditionally" rule: `fetch_imessage.fetch_messages` prints its own `IMESSAGE FETCH` success line inside the library (shipped 10/10, `6d2c733`). Not edited in this build. Fix place: a follow-up commit moving that print to `fetch_inputs` by this same tuple shape.

## Rulings 2026-10-30 (wave-tops precondition: persisted grouping, stage timestamps)
- A weekly wave-tops process will read the 7:00 run's synthesis grouping. This build is only its precondition: persist that grouping every morning. Nothing on the 7:00 path changes what the page says; no prompt change, no change to `synthesize.py`'s contract or the renderer's input.
- Persisted grouping: `groupings/grouping_YYYY-MM-DD.json` under the log directory (beside `digest.out`), never the repo. Derived from mail and calendar, so git-excluded like `state.json` (`groupings/` in `.gitignore`, belt and braces: the folder is outside the tree). Date is the run's local date. Written by the 7:00 run, never read back on the 7:00 path.
- Writer is `write_grouping` in `digest.py`, not `synthesize.py`, called in `run_digest` at the hand-off: after the grouping dict is built, before `write_back` and the render. S6 posture — the file is never worth the morning: any failure prints `GROUPING WRITE FAILED <reason>` and the run continues; success prints `GROUPING WRITTEN <path>`.
- Ruled 2026-10-31 (1): `ref` persists unchanged — tuples become lists in the file, matching `replay_mornings.py`'s convention. Proof compares `json.load(file)` against `json.loads(json.dumps(<in-memory object>))`, a round-trip, not raw `==`.
- Ruled 2026-10-31 (2): records persist in the `_log_records` shape, the same as the `SYNTHESIS INPUT` line; `groups` and `cause` unchanged. The 9/17 ruling keeps raw email body (`description_snippet`) off disk under the log directory, and the weekly selector never needs it. The round-trip in (1) uses this filtered object as its in-memory side.
- Ruled 2026-10-31 (3): fallback mornings are written too — `groups: null` plus `cause`. A file distinguishes "synthesis failed" from "run never happened"; tripwires beat absence of evidence.
- Ruled 2026-10-31 (4), amended the same day: the log directory is `LOG_PATH`'s parent, and `LOG_PATH` lives in `paths.py` — the one definition in code; the plist's `StandardOutPath` is the other copy of the value. `digest.py` and `watchdog.py` each import it from `paths`, never from each other. Reason: the monitor and the monitored must not share an import-time point of failure — a bad edit to `watchdog.py` must never produce a morning with no `RUN START`.
- `write_grouping` imports `synthesize._log_records`, a private name, so the file carries exactly the INPUT line's shape; `synthesize.py` is untouched by this build.
- Stage timestamps: one `STAGE <name> <timestamp>` line after each stage boundary — `gmail-fetch`, `calendar-fetch`, `imessage-fetch`, `extraction`, `reconcile`, `synthesis`, in code order (reconcile runs before synthesis). Timestamp is `RUN START`'s expression (`deliver.py`, `datetime.now().isoformat(timespec='seconds')`). Printed from the `digest.py` call site, never from a library module. Lines carry a timestamp and a stage name only — no data, no counts.
- Reason for the stage lines: the slow series is ten run totals with no stage breakdown, and the 10/20 one-cause guess was wrong. A diagnosis needs the breakdown, not another guess.

## Rulings 2026-11-01 (Issue #1 — extraction guard and send retry; shipped `c7a31e1`)
- `extract.py` rejects any model reply that is not a list of dicts with a `ValueError` naming the offending type; the message takes the across-mornings retry path in `process_messages` (recorded as failed, id left out of `processed`, loop continues). One malformed reply no longer discards the run's extraction work.
- `send_push.py` retries a Pushover POST only on `requests.ConnectionError` (incl. `ConnectTimeout`) and 5xx — 3 attempts, 60 s apart, matching the watchdog's interval. It raises at once on `ReadTimeout`, 4xx, and a 200 with `status != 1`. This is the timeouts-raise ruling applied by shape: a `ReadTimeout` is a write that may have landed, whatever the transport. Verified on the 2026-11-02 scheduled run; no `SEND ATTEMPT` line through 11/07.

## Rulings 2026-11-07 (send retry boundary — connection never established)
- Amends the 11/01 `send_push.py` bullet. Finding: requests (2.34.2, `adapters.py:710–711`) raises `ConnectionError` for a `ProtocolError`/`OSError`, which includes a connection dropped after the request was sent, so `c7a31e1` retried a write that may have landed — the shape the timeouts-raise ruling excludes.
- Ruled: retry only connection-never-established causes. A `requests.ConnectionError` is retried when it wraps a urllib3 `MaxRetryError` whose `reason` is a `ConnectTimeoutError`, `NewConnectionError`, or `NameResolutionError` — urllib3 types, matched by class (`isinstance`), never by string. Every other `ConnectionError` raises at once: dropped after send, `SSLError`, `OSError`, `ClosedPoolError`, no wrapped cause. 5xx retry, attempts, and wait are unchanged. The dominant failure class (`NameResolutionError`) stays retried.
- Reason the direction is safe: a misclassified type costs a retry, and the watchdog pages either way.
- Built: `NEVER_CONNECTED` and `_never_connected` in `send_push.py`. Proof: `test_send_push_retry.py`, 14 cases, with failures built the way requests' adapter builds them. Six new raise-at-once cases FAILed on `c7a31e1` and pass after the patch; three runs, exit 0, identical output md5.

## Rulings 2026-11-07 (wave-tops selection rule, from the 10/30 design table, plus file-shape rulings)

The 10/30 rule (Nick, Q2/Q3): In — travel legs; timed events with a non-empty place; all-day events with a place. Out — tasks by `kind`; place-less events. Hard cap five. Every travel leg first, then remaining by duration descending, ties chronological. Zero vital → no video, logged. No judgment clause; trigger for adding one is a real crowding-out morning.

Ruled 2026-11-07 against the persisted grouping shape (all on Claude's recommendation):
- Unit: the group. Tests run on the group's `primary` record; a group is travel if any member is; `select()` returns groups.
- Travel signals in the file: `FLIGHT <n>` in `identifiers` on any member (one is enough; `_is_journey` is the renderer's two-flight test and is not used here), non-null group `container`, or `synthesize.codes_only(primary)` (`synthesize.py:425`). The Travel-calendar signal is not persisted — recorded gap; trigger: a leg on that calendar no other signal catches.
- Place: `location != ""`. Consequence: a gmail/iMessage item can be selected only as a travel leg.
- All-day: `source == "calendar" and kind == "event" and time is None`.
- Duration: timed = end − start from `time`/`zone` and `end_time`/`end_zone`, end-before-start read as next day (>24 h timed is an accepted wart). All-day = remaining span from the run date (`end_date − run_date + 1`, or 1 when `end_date` is null). Travel groups order chronologically among themselves; duration never ranks them.
- Window: `select(grouping, run_date)`; primary `date` in `[run_date, run_date + 6]`; null `date` out.
- Fallback morning (`groups` null): empty selection, one logged line carrying `cause`.
- Log lines: `WAVETOPS SELECT <k> of <n> groups`; on zero, `WAVETOPS SELECT 0 of <n> groups: <reason>`.
- (1) `TASK_KINDS` is `("todo", "attention")`; `"appointment"` and `"event"` are not tasks.
- (2) Kind beats everything: the task test runs first, on the primary; the travel test second, on any member. A todo primary carrying a `FLIGHT` identifier is out.
- (3) Duration is compared in minutes across timed and all-day groups, so a one-day all-day span (1440) outranks any timed event under 24 h. Intended.
- (4) Chronological order: primary date; all-day first on its date; zoned instants where time and zone are present, bare clock otherwise; file order last.
- (5) A fallback morning logs n as 0 (there are no groups to count) and the reason as `fallback: <cause>`; zero vital logs `no vital groups`.
- Mixed zones on one date: zoned primaries sort before bare-clock primaries; a bare clock is never read in the home zone for ordering (the 9/27 label-not-convert line, applied by shape). Recorded wart: a bare 06:00 leg sorts after a zoned 23:00 one on the same date. Reopen trigger: two same-day legs reading out of order.

## Rulings — 2026-11-09 (journey route-chain clause)
- Journey detection gains a second, additive clause, the route chain: a group of 2+ members qualifies when every member's summary yields exactly one airport-code pair (the existing codes-run matcher, without the location-empty test) and, ordered by start instant, each member's destination code equals the next member's origin code by byte comparison. A member with no start instant or no single code pair disqualifies the group. The FLIGHT-identifier test is unchanged.
- Basis: the 11/07–11/09 pages rendered a two-leg trip (calendar events with no flight number) as one line in the wrong zone with a false "sources disagree" note. $0 counterfactual over 105 multi-member groups in 56 files: the clause flags 3 groups (11-07, 11-08, 11-09), no others.
- Both copies of the journey test change together (`digest._is_journey`, `synthesize._is_journey`), through one predicate, `synthesize.route_chain`.
- Accepted wart: "Departure: Flight: …" double prefix, to be addressed later.
- On record, not built: the model's start `render_zone` for that group breaks rule 11 (Chicago for a Tampa departure); own design table after the travel-calendar signal; pulled forward by any non-journey line showing a wrong zone.
- New upstream writer: phone-side calendar additions land in Google (iPhone default calendar is the Gmail account). Signature: "Flight: XXX to YYY" title, airport street address, reservation number, no flight number.
- Round trip (four legs, two dates, one group) would render as one journey and lose the destination; left as built on the different-dates-split rule; reopen trigger: outbound and return legs in one group on any morning.

## Rulings 2026-11-08 (answer key; container clause falsified)
- Issue #1 closed on 145a828 (provisional lifted 11/08; 3a17bc8 was HEAD).
- select() matches the 10/30 rule 9/9 on the live groupings. Three
  place-less calendar faces ruled off (all-day renewal, timed work block,
  timed payment verify); tasks by kind off — wave-tops is travel and big
  meetings. Place test stays as written; reopen trigger: the first real
  meeting on the digest that misses the wave-tops (candidate second
  signal: timed calendar event with attendees).
- Backfill approved and run: replay_mornings.py --write-groupings into
  scratch 2026-11-08/groupings_backfill, 46 mornings, 45 calls, 0
  fallbacks; production groupings/ never written.
- Container clause ruled OUT: over 46 mornings it was the only signal that
  fired on a non-flight group, fired on 3 of 7 mornings over identical
  records, and swept in an errand. A coin-flip signal cannot carry rank.
  Removal waits for the clause that replaces what it covered (see
  2026-11-11). Model emits the container inconsistently — recorded, not
  worked.
- Reopen trigger for within-travel ordering: a flight cut by the cap on
  any morning after 9/22.

## Rulings 2026-11-10 (trip-evidence table)
- A flight, a hotel booking, or a calendar entry Nick wrote each proves a
  trip exists; only flights earn a sentence.
- The wave-top speaks the final destination only, never connections.
- Travel test gains: any member whose title yields exactly one airport
  pair (synthesize.route_pair), beside the FLIGHT-identifier test.
- There is no Travel calendar; "(Travel)" is a case-by-case title suffix,
  not a signal. No test for self-written trips; they reach the video by
  the place rule. Reopen trigger: a week Nick was away and the video did
  not know it.
- One pipe: the weekly video reads the saved grouping and nothing else;
  it may run its own model step to write the script; it never fetches
  from mail or calendar; the digest gains nothing for the video's sake.
  Code decides what is true to say; the model decides how to say it.
- Spoken destinations: full public airport list as a fixed snapshot plus
  a small override file; a code in neither is logged and the sentence
  leaves the destination out. Video side, separate from airports.py.
- Greeting is "Good Evening Nick" (video runs Sunday evening).
- Design criterion (standing): avoid anything that adds a recurring
  manual step; work harder now to work less later.

## Rulings 2026-11-11 (hotel test, no-flight week, $0 read of 58 groupings)
- A car rental, like a hotel, is evidence and never speaks (two-hour hold,
  pick-up pegged to the flight already spoken). On the current contract
  rentals arrive unplaced (the gmail extractor, airport in the title,
  location empty), so no clause is needed. Reopen trigger: a rental with
  no flight in its group or on its day.
- Ruled (a), historical: the backfill's 30 placed rentals (calendar
  entries at an airport street address) are parser-era — pre-Ruling-0,
  files 09-04…09-20 — and with the container clause gone they now speak
  through the place rule. Same class as 09-12 AA 3112. Reopen trigger: a
  placed rental on any morning after 9/22, re-checked at Ruling 0's
  checkpoint; candidate fix: an IATA token or "Airport," in the location,
  at the table.
- 09-12 AA 3112 now enters second ([1, 2, 3, 0, 7] → [3, 8, 1, 2, 7]):
  the 11/08 cap cut, made by container-only rental events, is undone.
- The "lodging" not-selected reason fired 0 times over 58 files: every
  hotel primary in the record is outside the window. The evidence read is
  record-level and is proven by the Orlando trip lines (10-16 and 10-17:
  Orlando, 10-16…10-17 and 10-17…10-17).
- Lodging clause, option (a): any all-day placed calendar event
  (_is_all_day and location != ""), multi-day or single-day, is trip
  evidence and never speaks. Basis: the spanning hotel event leaves the
  file once its start passes, so mid-stay only the check-out twin remains
  and a pair test would let it speak. Cost on record: an all-day placed
  event Nick writes himself goes silent; 0 such events in 58 files.
  Reopen trigger: the first all-day placed event on the digest that is
  not a hotel; first candidate fix a fixed generic token list on the
  title (hotel/inn/suites/resort/lodge). Fixture allday_place_in re-pins
  to not-selected with a comment naming the trigger.
- Container clause out and route_pair-on-any-member in, SAME commit as
  the lodging clause: 67 groups passed _is_travel on the container alone
  (hotels and ground legs); without the lodging clause beside the
  removal, a hotel would fall into the placed bucket and speak.
- Withdrawn same day — wavetops.py:108 is the 11/07 remaining-span rule,
  pinned by allday_remaining_span; Chat called it a defect without
  reading the 11/07 section. The rule stands but its fixture expectation
  changes: under the lodging clause above, the case's three all-day placed
  records go to evidence, so it re-pins to selected ['r1'], evidence
  ['r2', 'r3', 'r4']. The all-day branch of _duration_minutes is
  unreachable from select() while option (a) stands (an all-day group
  with no place fails the place test; one with a place is lodging); it is
  kept as the landing pad for the lodging reopen fix (title token list),
  and its removal is a backlog line.
- The 30 hotel groups (over 58 files) led by a timed gmail booking email
  with no place stay silent by the place rule and count as proof through
  no_flight_trip, which reads every _is_lodging record in the file, any
  group, any role — the 11/08 "gmail primary, no location" face,
  answered. no_flight_trip rulings: the window test is on the record's
  own date; exactly one distinct city is the destination, else None
  (reopen trigger: the first week with two lodging cities); the function
  is pure and the script step logs the drop.
- No-flight week: a trip proven with no flight is spoken as "traveling to
  <destination> <days>" — days from the evidence's date span, destination
  the city from the tail of its location by exact pattern: ", City, ST",
  then optionally a ZIP (" NNNNN", " NNNNN-NNNN", or ", NNNNN"), then
  optionally ", United States" or ", USA", anchored at the end; City
  verbatim, no scoring (hotel-city wart accepted: the hotel's city, not
  the trip's); no match → dropped and logged. Widened the same day: the
  first ruled form ended at ST and was read off digit-masked output; it
  matched 0 of 63 lodging records, every one carrying a ZIP and most a
  country. A week with no trip and no vital items: greeting
  plus a statement that the week is clear.
- Supersedes the 11/08 acceptance expectation: hotel legs do not return
  on 09-04…09-20; hotel groups leave the selection; flight groups keep
  their selection and order.
- Set on record: 46 backfill + 12 live files; the 11/10 figure "102"
  does not reconcile against anything on disk.

## Rulings 2026-11-12 (API timeouts; spoof TO DO)

- Finding: the 11/12 07:00 page was eleven minutes late. The whole delay was extraction (618 s, zero failures). The three API clients were bare constructors on SDK defaults: 600 s read timeout, 2 silent retries. Hypothesis on record, a fit and not a proof: one call hung to 600 s and succeeded on a silent retry.
- Ruled: explicit timeouts on all three clients together with per-call timestamps in extraction. The timeout caps what a hang costs; the timestamps make a hang provable. Neither alone closes both gaps.
- Ruled: 30 seconds for extraction (both files), 90 seconds for synthesis.
- These calls are reads. A retry here does not touch the ruling that timeouts on writes raise and never retry.
- Rates are computed over newly extracted items, never fetched items. Processed items are skipped, so fetched counts overstate the work by up to an order of magnitude.
- Ruled: a cold-outreach email from a spoofed sender rendering as a TO DO is left as built. The email asks for a reply, so the extractor did its job; the page cannot judge a sender. Reopen trigger: unsolicited-sender TO DOs becoming common. The sender deny-list stays parked.

## Rulings 2026-11-21 (timeout build)

- Read confirmed: one API call per new item, sequential, in both loops (digest.py process_messages, process_texts). A call that raises leaves its item unprocessed for the next morning, within the two-day fetch window.
- Ruled: SDK retries off (max_retries=0) for synthesis only. Its own RETRIES loop is the chosen retry; stacking the SDK's two under each attempt gave nine requests at ten minutes each. Worst case is now 3 x 90 s plus backoff, then SYNTHESIS FALLBACK. Cost on record: BACKOFF_SECONDS is (1, 3), so a one-minute service overload reaches the fallback page sooner than before.
- Extraction keeps the SDK's two retries: a hung call costs 30 s, or 90 s if all three attempts hang.
- Ruled: the per-call line is "EXTRACT CALL <mail|text> <k>/<n> <seconds>s <ok|failed ExceptionClass>", printed from digest.py at the two call sites. No id, guid, subject, sender or body. Timeouts are set inside the three functions, never threaded through signatures.
- Ruled: STAGE reminders-write after write_back. The synthesis to PRE-SEND gap ran 9 s (11/16), 48 s (11/17) and 54 s (11/21) with nothing timing it; write_back is the only step there that can take tens of seconds.
- Ruled: proof is offline and self-authored, never a live hang: constructor arguments asserted at all three sites; a timed-out call leaves its item unprocessed and the loop continues; one real timeout against a local server on 127.0.0.1 that accepts and never answers.
- Wart on record: the calendar fetch took 43 s on 11/21 against a usual 1 s. No Google call sets a timeout in this repo. Out of scope here; it belongs to the unruled fetch-retry design. Reopen trigger: a second slow fetch.
- Open ritual, 11/13 through 11/21: nine paired mornings, both err files at 0, extraction between 0.8 and 4.7 s per new item. No second slow morning.
- Limit on record: the read timeout is a wait between bytes, not a total (httpx sets it per socket read). A reply that trickles is not capped by the 30 s or the 90 s; only silence is.
- The `ok` on an `EXTRACT CALL text` line describes the call, not the item: the timer and the outcome cover `extract_text_commitments` alone, and the gate or the guard can still fail the item afterwards, leaving it unprocessed and listed as a failure in the run summary.
- `httpx` is pinned in `requirements.txt` (`0.28.1`, the installed version; `anthropic` 0.112.0 requires `httpx<1,>=0.25.0`) because the three modules now import it directly for `httpx.Timeout`, not only through the SDK.
- Scheduled-path proof: kickstart 2026-11-21 12:06, RUN START paired with PRE-SEND, seven STAGE lines ending reminders-write, one EXTRACT CALL mail line (0.8s ok), digest.err 0, runs 42, exit 0. Not yet seen live: an EXTRACT CALL text line; a non-zero reminders-write interval.

## Rulings 2026-11-23 (script table and build)

- Code writes every sentence of the weekly script from fixed patterns; there is no model call. This revises the 10/30 and 11/11 assumption that a model step writes the lines ("the model decides how to say it"). Next step if the meeting lines read badly: the model writes the meeting lines only.
- One sentence per journey: weekday, departure time, final destination. Arrival is never spoken, connections never.
- Clock is 12-hour, minutes only when non-zero ("5 PM", "5:26 PM"), no rounding. The zone is spoken as a word ("Central") and only outside Eastern; the test is on the word, never the IANA key, so a Detroit clock is spoken bare. Weekday alone, no date.
- Patterns as built, each one line ending in exactly one period:
  - greeting: `Good Evening Nick.`
  - flight: `<Day> at <time>[ <Zone>], flight to <destination>.`; no destination: `<Day> at <time>[ <Zone>], flight.` (drop logged)
  - meeting: `<Day> at <time>[ <Zone>], <title>.` (no place)
  - no clock: `<Day>, flight to <destination>.` / `<Day>, flight.` / `<Day>, <title>.` (the meeting form is unreachable from `select()` today: an all-day placed event is lodging)
  - no-flight trip: `Traveling to <destination>, <Day> through <Day>.`; one day: `Traveling to <destination> on <Day>.`; last date past `run_date + 6`: `Traveling to <destination> from <Day>.`; no destination: the same three without "to <destination>" (literal reading: "Traveling, Monday through Wednesday.")
  - clear week: `The week ahead is clear.`
- Titles: whole tokens pass through the swap file, then trailing whitespace and `. ? !` are stripped (swap before strip, trailing strip only), internal whitespace and newlines collapse to single spaces. A title empty after cleaning is spoken as `untitled event`; an item is never dropped for its title.
- Swap file `wavetops_swaps.json`: `w/`, `W/` -> "with"; `re:`, `Re:`, `RE:` -> "regarding". Exact, whole token only (bounded by whitespace or a string edge), display-only; "w/Name" does not swap. It grows from reads: 0 hits in 70 files today.
- `select()`'s ranking decides the cut; the chosen items are spoken in calendar order. Order is the spoken day, then within a day the trip row, items with no clock, every clocked item by its spoken (hour, minute), file order last. Within a day the order is the order of the clocks as heard: "9 AM Pacific" before "10 AM" Eastern, accepted and on record. The 11/07 zoned-before-bare tail survives in `select()` and `_chrono_key` only.
- The no-flight trip line counts as one of the five: when the selection is already full its lowest-ranked group is dropped, logged `WAVETOPS CAP DROPPED 1`. That is the only drop.
- A week with no trip and nothing chosen is two lines, greeting plus the clear-week line. This supersedes the 10/30 "zero vital -> no video" line; Nick's reason: the clear-week video proves the loop is alive. No script only on a fallback grouping (`groups` null): `script()` returns `[]` and `select()`'s `WAVETOPS SELECT 0 of 0 groups: fallback: <cause>` is the one log line.
- Clock and zone mirror the page. A journey (`synthesize._is_journey`) speaks the primary's stored zone; any other group follows the 9/27 label-vs-convert rule on `render_zone`, all or nothing on a primary with an end. The weekday comes from the clock as spoken, so a convert across midnight moves it. A zone with no word in `ZONE_WORDS` converts to Eastern, is spoken bare, and logs `WAVETOPS ZONE UNKNOWN <key>`. `America/Phoenix` is left out of the table ("Mountain" by name, Pacific's offset in summer). Eastern is a constant in `wavetops.py` (`EASTERN`); the other place home is set is `digest.py`'s `HOME_TZ`. `wavetops.py` does not import `digest`.
- Destination rule, amended after the read. Over the members with a `route_pair`: every pair identical -> that destination. Otherwise identical pairs dedupe to their first zoned member, those zoned legs must form a chain (`synthesize.route_chain`), and the destination is the latest leg's. A left-over pair, carried only by bare-clock members, is accepted only when it equals the chain's (origin, final destination); anything else is `pairs disagree`. A chain ending where it began is `round trip`. A zoned end-to-end pair beside zoned legs is not accepted (it enters the chain test and fails it; 0 instances). Basis: all 9 `pairs disagree` drops in the first read were one trip, two zoned calendar legs plus bare email copies naming the whole itinerary. Log line: `WAVETOPS DESTINATION DROPPED <reason>`, reasons `no route pair`, `pairs disagree`, `round trip`, `unknown code`, `no single lodging city`; an unknown code also prints `destinations.py`'s own `DESTINATION UNKNOWN <code>`.
- Built: `fact_sheet(grouping, run_date)` (one row of facts per spoken item, one `select()` call, one `no_flight_trip()` call) and `script(grouping, run_date)` (the list of lines). `script()` writes no file; `handoff()` is a stub. Nothing on `deliver.py`'s import closure changed, and that closure imports neither `wavetops` nor `destinations`.
- Script interface, ruled, not built: plain text, one sentence per line, greeting first, two to six lines; a `wavetops` folder beside the logs, out of git; `script_YYYY-MM-DD.txt`; a same-day rerun replaces the file; no file means the grouping failed.
- Proof: `test_wavetops_script.py` on `fixtures/wavetops_script_fixtures.json`, 32 cases plus 4 `_line` cases, invented data, pinned by script from captured runs; invented airport codes resolve through an in-memory override table the test restores. 36/36 on three runs, same md5.
- The read ($0, read-only): `script()` over 70 grouping files (46 backfill, 24 live), each file's own date as run date. Re-run counts: lines per script 2/3/4/5/6 = 32/12/18/6/2; 84 meeting lines, 37 flights with a destination, 1 without (`no route pair`), 4 trip lines, 18 clear weeks; `ZONE UNKNOWN` 0, `CAP DROPPED` 0, out-of-clock-order scripts 0. Predictions on record before the re-run all held: `pairs disagree` 9 -> 0, flight-with-destination 28 -> 37, out-of-order 1 -> 0. Outputs live in `../personal_assistant_scratch/2026-11-23/` (`read_scripts.py`, `read_counts.txt`, `wavetops_scripts_read.txt`, and the first read's `_run1` copies).
- Open, not ruled: 7 live meeting lines are car rentals speaking as meetings (`pick-up:` / `drop-off:` tokens) - two placed, timed calendar events from one trip, first seen in the 11-12 file. The 11/11 reopen trigger (a placed rental on any morning after 9/22) appears met. Next session's table; it is `select()`'s question, not `script()`'s.
- Warts: a title carrying its own clock is spoken twice, once from the pattern and once from the title (2 titles in the read). The unknown-zone convert path (UTC) is proven by fixture only; no UTC-labeled event reached a script in 70 files. Titles are spoken as typed, capitals and colons included.
- `preview_digest.py` md5 is date-dependent (`TODAY = date.today()`): today's value does not match the one recorded on 11/21 for `c8d66ab`. The before/after proof for this build is a same-day run from a clean export of `c8d66ab` against the edited tree, byte-identical.

## Rulings 2026-11-24 (model-written script; rental silence)

- R1. The model writes the whole weekly script from the fact sheet; code checks it; the fixed patterns from `79a5eda` are the fallback. Supersedes "code writes every sentence" (2026-11-23 Q2), "one sentence per item" (2026-10-30) and "one sentence per line" (2026-11-23 Q4). The hand-off file write is still held; `handoff()` is still a stub. Entry point `wavetops.model_script(grouping, run_date)`; `script()` is the pattern writer, unchanged and still callable, its body split into `_pattern_lines(rows)` so the fallback makes no second `fact_sheet()` call.
- R3, as extended. The model sees only the fact sheet (`_sheet_text`): per item its kind (flight, event, trip), the weekday, the clock and zone word exactly as code formats them, the destination, the title, and a trip's last day or its open-ended mark ("continues past the week"). Absent fields are left out. It never sees mail, calendar, the grouping, a record id, a ref, a date, a raw clock, a location, or any pipeline key.
- R4. Voice: second person, statements of what exists ("You have a Friday flight at 2:24 PM to Dallas."). Same-day items may be joined in one sentence. Calendar order. Days, clocks and zone words copied exactly. Titles may be reworded into natural speech. Nothing that is not on the sheet. The prompt (`SCRIPT_PROMPT`) was approved as proposed; the sheet goes in by `str.replace`, so a brace in a title is never read as a field.
- R5. Code writes the greeting "Good Evening Nick." itself. A clear week is "The week ahead is clear." with no model call. A fallback grouping is still no script and no call.
- R6, the check (`check_script`), all exact, no scoring, run in the order d, a, b, c; the first failure is the reason:
  - (d) structure: at least one line; every line ends in a period; "Good Evening" does not occur, in any case; no more lines than items.
  - (a) every item's weekday, clock, zone word and destination, and a trip's last weekday when present, occurs in the script as a whole token in the sheet's own bytes. A clock may not follow a digit or a colon, so "5 PM" is not found inside "12:15 PM".
  - (b) every weekday word (any case) and every digit run in the script occurs somewhere on the fact sheet; and every clock-shaped string in the script occurs on the sheet as a whole token, compared as the whole string. Clock-shaped (`CLOCK_SHAPED`): an hour of one or two digits, optional `:minutes`, AM or PM in any case, with or without one space (plain, no-break or narrow no-break), with or without dots. The clock rule was added the same day: digit runs alone passed an invented "2 PM" beside a real "2:24 PM".
  - (c) no instruction phrase (`INSTRUCTION_PHRASES`, 27) and no relative day word (today, tonight, tomorrow) occurs in the script, matched on word boundaries in any case with curly apostrophes folded, unless it also occurs on the fact sheet. "Pleasant" is not "please"; a title carrying "Reminder" may be repeated.
  - "On the fact sheet" means the row values (`_sheet_values`), titles included, never the sheet's labels or item numbers.
  - Honest limits: a reworded title is not checked for meaning; (a) does not bind a clock to its day or a destination to its flight; a number written as a word passes (b); an imperative using no listed phrase passes (c); a title's own clock must be repeated as typed, or the script fails `check b clock`.
- R7. A failed check, a reply cut at `max_tokens`, or a failed call gets one retry, with no wait. The retry carries the reason: after a failed check or a truncated reply the second prompt is the approved prompt, a blank line, and one fixed note for the class of failure (`RETRY_NOTES`: check a, check b, check c, check d and empty, truncated). A note names the class in general words and never carries a title, a value or the model's earlier reply. After a call error the second prompt is the first, unchanged. A second failure falls back to the pattern script and logs one line, `WAVETOPS SCRIPT FALLBACK <reason>`. Reason for the note: at temperature 0 an identical second prompt drew a byte-identical second reply, so a bare retry rescued nothing.
- Log lines, none carrying a title, a value or an id: `WAVETOPS SCRIPT MODEL ok attempt <1|2>`; `WAVETOPS SCRIPT RETRY <reason>`; `WAVETOPS SCRIPT FALLBACK <reason>`. Reasons: `call <ExceptionClass>`, `truncated`, `empty`, `check a weekday|clock|zone|destination`, `check b weekday|number|clock`, `check c phrase|relative`, `check d period|greeting|lines`.
- Client, built the way the 2026-11-21 build did it: `httpx.Timeout(30.0, connect=5.0)`, `max_retries=0`, model `synthesize.MODEL` (imported, not a second literal), temperature 0, `max_tokens` 400. Worst case is two 30-second silences. This is a fourth client site; `test_api_timeouts.py` still pins the first three and the new one is pinned in `test_wavetops_model_script.py`.
- R2, rental silence. A rental is silent when the script has a flight on the same spoken day, and spoken otherwise. Discriminator (`_is_rental`): the primary's raw summary begins with the bytes "Car rental" AND holds the whole token `pick-up:` or `drop-off:`, on non-travel rows only. The two tests agree on all 40 rental lines in the 70 files; the conjunction is the narrowest, and a miss fails toward speaking. Accepted wart: a rental and its flight on different days, an overnight flight included, speaks the rental. Reopen trigger: a rental line reaches a script and Nick considers it implied by a flight.
- Slot, option A. The filter sits in `fact_sheet()`, after `select()`'s cut, so it serves the model script and the pattern fallback alike and `select()`, its fixtures and the answer key are untouched. A silenced rental still holds one of the five slots. Reopen trigger: the first week the cap cuts while a rental is silenced. It cannot meet the trip-line cap drop: a trip line exists only when no chosen group is travel.
- `WAVETOPS RENTAL SILENCED <k>` prints whenever a rental is silenced. `WAVETOPS RENTAL SILENCED AT CAP <k>` prints as well when `select()` returned exactly five groups. It means a rental was silenced in a week where the selection was full. It does not mean an item was cut: `select()` does not report a cut, so a full selection and a cut one look the same. A week carrying the line is where to look for the slot trigger, not proof of it. Measured: 5 such lines over 70 files, none a cut (no file ranks more than five).
- This closes the 2026-11-23 "Open, not ruled" rental item and answers the 2026-11-11 placed-rental reopen trigger.
- Measured 2026-11-24, 70 grouping files (46 backfill, 24 live), each file's own date as run date: 18 clear weeks with no call; 52 scripts; 50 passed first try. The other 2 (backfill 10-14 and 10-15, each a sheet of one event) failed `check c phrase` on "you must", a phrase on neither sheet; with a bare retry both fell back, and in the two-file re-read with the note both passed on retry. Standing result: 50 first try, 2 on retry after the note, 0 fallbacks. Calls: 54 in the read, 4 in the re-read. Rentals: 37 silenced, 3 spoken (the 10-27, 10-28 and 10-29 files). Words per script, greeting included: median 24, maximum 54; 4 of 52 exceed 37 words (43, 54, 54, 54), all four-line scripts. The 11-24 live file, read apart, is a clear week.
- Proof: `test_wavetops_model_script.py` on `fixtures/wavetops_model_script_fixtures.json`, offline over a recording stub, invented data; 96 results on three runs, md5 `1926e5f031147b785b9e1a292c23f891`. The 36 pinned pattern cases and `test_wavetops.py` did not move (`e24e61d4c5dee474511ceddf244da062`, `8153676b1eb8cda85061fa655055695a`). Neither `deliver.py`'s nor `watchdog.py`'s import closure includes `wavetops` or `destinations`, so no kickstart was owed. Read outputs live in `../personal_assistant_scratch/2026-11-24/`.
- Not ruled: the cap, and any video-length extension (it belongs to the hand-off design).

## Rulings 2026-11-25 (selection by ranking; title shortening; to-do rule)

Built in `wavetops.py`, its three test harnesses and three fixture files. Nothing on the 07:00 path: neither `deliver.py`'s nor `watchdog.py`'s import closure includes `wavetops` or `destinations`, so no kickstart was owed. `handoff()` is still a stub.

Basis for the table: a $0 read of 72 grouping files (46 backfill, 26 live through 11-25) found 142 groups, 40 distinct events, left out only for having no place — 26 calendar, 13 email, 1 text. The persisted records carry no attendee, organizer or event-type field, so nothing could tell a meeting from a personal entry; the place test was standing in for a judgment the data cannot make.

- **R1.** The place test is retired. Location decides nothing. Supersedes the 10/30 "timed events with a non-empty place" rule, the 11/07 place line, and the 11/08 "place test stays as written".
- **R2.** Tier 1: flights; every calendar entry, timed or all-day, that is not a hotel stay; appointments whose source is a text.
- **R3.** Tier 2: rental cars, silent when a flight falls on the same spoken day (the 11/24 test, unchanged); hotel stays, silent when a flight falls on the check-in day.
- **R4.** Out: appointments whose source is email; to-dos. Email-sourced travel keeps its travel rules: an email flight is a flight; an email rental or hotel with no calendar member is silent.
- **R5.** The cap of five stands. Tier 1 fills first; tier 2 takes what is left. Ranking inside a tier is the 11/07 one: flights first in calendar order, then duration descending, ties chronological.
- **R6.** A hotel stay is an all-day calendar event whose title begins with the bytes `Stay: ` or `Stay at `, tested on any member of a group (`_is_stay`). Supersedes the 11/11 lodging clause (any all-day placed calendar event) and its token-list candidate fix. Measured on the 20 distinct all-day calendar records in the 72 files (15 stays, 5 others): the prefix and the place test both 15/15 and 0/5; a hotel/inn/suites/resort/lodge token list 11/15; non-empty identifiers 10/15; multi-day span 6/15 with 2 of 5 others caught. In all 31 in-window hotel groups the primary is the booking email, which is why the test is on any member.
- **R7.** One item per stay. A stay whose check-in record is in the window, with no flight on that spoken day, is spoken once as the trip item: the city from the stay's location, first day through last day. No hotel row, no check-in clock, nothing from the email primary. Tier 2. Supersedes `no_flight_trip()` and its week-level trigger ("no chosen group is travel"), `select()`'s evidence list, and the 11/23 rule that the trip line takes a slot after the cut.
- **R8.** A stay with only its check-out record in the window is silent — not an item, and not counted as silenced.
- **R9.** A multi-day all-day calendar entry is one item, at its start, with its span. Its end-date record is never its own item.
- **R10, R16.** A group with a calendar member is a calendar entry and speaks from the calendar member: the primary when it is one, else the first calendar member in member order (`_speaking_record`). Supersedes "tests run on the group's primary record" (11/07) for calendar entries.
- **R11.** The silences apply before the cap; a silent item holds no slot. Supersedes the 11/24 option A (filter in `fact_sheet()`, after the cut) and closes its reopen trigger.
- **R12.** A calendar entry whose title begins with the bytes `Task: ` is a to-do and is out. 0 such titles in the 72 files: proven by fixture only, near misses included (`task: `, `Task:` with no space, `Task: ` not at the start).
- **R13, R19.** Prompt rule 6 gains: "When items on the same day share a name, speak them as one event and give each part with its time; every time on the sheet is still said." Rule 7 reads "no flight on its first day" where it read "no flight on the sheet". No file in the 72 has two same-day rows sharing a title, so R13 is unexercised by the corpus by exact title. Observed in Nick's read of the live 11-18 script, 2026-11-25: 'Change of Command practice' and 'Change of Command Ceremony' on one day were spoken as one event with both times. 'Share a name' is the model's judgment, not a title comparison.
- **R14.** Location never decides inclusion. It still supplies a trip's city (`destinations.city_from_location`).
- **R15.** A multi-day entry already under way — its end record is in the file and its start record is not — is spoken from the end record as "continues through <last day>", tier 1. Amended the same day (part 4): when its last day is past the window it is still spoken, as "continues past the week". An end record dated before the run date is out.
- **R17.** The task tests run first: the primary's kind, then R12 on the record the group would speak from, both ahead of the travel test. A calendar entry titled `Task: ` with an airport pair in its title is out, not a flight.
- **R18.** Log lines: `WAVETOPS RENTAL SILENCED <k>`, `WAVETOPS STAY SILENCED <k>`, `WAVETOPS CAP CUT <k>`, each only when k > 0, ahead of the `WAVETOPS SELECT` line. `STAY SILENCED` counts stays a flight silenced, never R8's. Retired: `WAVETOPS RENTAL SILENCED AT CAP` and `WAVETOPS CAP DROPPED 1`. The stay's destination-dropped reason is now `no lodging city` (was `no single lodging city`).
- **R20.** Prompt rule 5, approved as written: "A title may be shortened to its subject and reworded into natural speech. Keep people's names. Leave out booking and confirmation codes, reference numbers, dates inside the title, and anything in parentheses. Add no fact that is not in the title." Supersedes "Keep every name and number in it" (11/24, R4). Basis: the 10/30 ruling that the script never speaks confirmation numbers or digest-level detail.
- **R21.** New prompt rule 10, approved as written, placed last so rules 1–9 keep their numbers: "A title that names something to do is an entry on the calendar, not an instruction to the listener: state it as an entry, with its day and time. Never write "you need to" or "a reminder to"."

Ruled in the build (Nick, 2026-11-25):
- The page's `[text] ` tag is not spoken: exactly that prefix is cut from a text item's title, on text items only (`_item_title`). All 5 text records in the corpus carry it.
- No prompt rule names the new event fields ("last day", "continues through", "continues past the week" on an event). Stood through both reads.
- All-day duration is the entry's own days inside the window, from max(start, run date) through min(end, run date + 6). Supersedes the 11/07 remaining-span expression (`end_date − run_date + 1`), which ranked the later of two equal-length entries as the longer. No selection in the 72 files changed.

Code's readings, not ruled:
- A one-day stay record (role `single`) counts as a check-in.

Shape of the build:
- `select(grouping, run_date)` returns `(chosen, silenced)`, both lists of items. An item is a dict: `kind` (flight, entry, text, rental, trip), `tier`, `group`, `record` (what it speaks from), and `when` on flights and rentals. `_has_place`, `_is_lodging` and `no_flight_trip` are gone. `_spoken_when(group, record, by_id)` takes the speaking record.
- A calendar record's role — `start`, `end`, `single` — is read from its `ref`, as `synthesize.build_records` writes it. `build_records` writes no `start` record once the first day has passed, so "under way" is exact: an `end` record whose event id has no `start` record in the file.
- Fact sheet and fallback wording for calendar entries, worded after the trip row: multi-day `event | day: Tuesday | last day: Thursday` → `Tuesday through Thursday, <title>.`; ending past the week `event | day: Friday | continues past the week` → `From Friday, <title>.`; under way `event | continues through: Tuesday` → `<title>, continues through Tuesday.`; under way past the week `event | continues past the week` → `<title>, continues past the week.` Rows carry `under_way`; an under-way row past the week has no weekday. Check (a) holds the last weekday in each form.
- An entry under way is spoken first, on the run date.

Measured, 72 files, each file's own date as run date:
- Against `5bc54e1`: selection changed in 64 files; 100 group selections new, 37 gone; the fallback script changed in 60 files, 109 → 189 lines. Items: 38 flights, 141 calendar entries, 2 texts, 3 rentals, 1 trip. Silenced: 37 rentals, 9 stays. 20 stay groups held only a check-out record. 4 clear weeks. Rows: 2 under way, 5 multi-day with a last day, 4 ending past the week.
- The cap cuts in 2 files: backfill 09-13 (six tier-1 items, one calendar entry cut) and live 11-19 (one trip item cut after an under-way entry made six).
- First paid read (prompt as of R19): 88 calls; 68 scripts, 4 clear weeks; 48 passed first try, 10 on retry, 10 fell back (`check a clock` 6, `check c phrase` 4). All 10 fallbacks, and 6 of the 10 retries, held a calendar to-do titled without `Task: `, spoken as "you need to" or "a reminder to". Words per script, greeting included: 29 of 68 over 37, median 34, longest 90.
- Second paid read (rules 5 and 10 added): 74 calls; 62 passed first try, 5 on retry, 1 fell back (`check a clock`, backfill 09-12: the entry stated without its clock on both attempts). No `check c` failure on any attempt. The 16 to-do files: 10 first try, 5 on retry, 1 fallback. The 67 model scripts hold no "need to" or "reminder", no parenthesis and no identifier value; 3 hold a digit outside a clock. Words: 29 of 68 over 37, median 34.5, longest 88 — the length follows the number of items, not the titles.
- An identifiers check (reject a script holding a value from a chosen group's `identifiers`) was assessed and not built: of 38 distinct spoken-title records, 5 carry identifiers and 1 has a value in its title; 7 titles hold digits no identifier covers (amounts, dates). The fuller guard would be cleaning the title in code before it reaches the sheet, which would cover the fallback too. Not ruled.

Proof: `test_wavetops.py` 55 cases (`5c36911590bc5558f198964c2e9115e9`), `test_wavetops_script.py` 41 cases and 9 line cases (`c4d58b33dd4b3a5803f9b9b7a02b914e`), `test_wavetops_model_script.py` 109 results (`6083a3c3c61e1202adab7f7bc7624386`), each on three runs; all 18 offline suites exit 0. Every rule has a case that fires and one that does not; expectations pinned by script from a captured run read first. The 11/08 answer key was re-made over the 72 files with titles withheld (`6c92bcf3163d25cdbb76defbbf7f2b05`, identical before and after the duration fix). Outputs live in `../personal_assistant_scratch/2026-11-25/` and its `build/` folder.

Honest limits:
- `Task: ` is proven by fixture only. An unmarked calendar to-do is spoken; rule 10 governs how it is worded, not whether.
- A hotel with no `Stay` calendar entry is silent. A stay written under another title is spoken as a tier-1 entry.
- One stay held as two calendar entries in two groups would be spoken twice; nothing exact joins them (different event ids). 0 instances; two copies in one group are one item.
- The fallback pattern speaks titles as typed, codes included. Rule 5 is the model's; nothing checks it.
- The check does not test order. In the first read the model moved an entry starting the following Monday ahead of that week's Tuesday item.
- The window includes the run day itself: an item earlier on the run day is spoken, and an entry under way is spoken on its own last day.
- A group with a text primary and no calendar member is a text whatever its other members are; R10 has no counterpart for texts.
- The cap and the video length are not ruled.

Reopen triggers:
- The same title spoken on back-to-back days: reopens joining separate one-day entries that share a title (R9 covers only one multi-day entry).
- A drive trip missing from a script: reopens R6 (a hotel known only by a booking email).
- A `WAVETOPS CAP CUT` line in a live week: reopens the cap and the ranking. On record: the replay of the live 11-19 file already prints `CAP CUT 1`, on that file's own Thursday date rather than a Sunday run.

## Rulings 2026-12-12 (cap of three; word budget; title strip; length-only scripts)

Built in `wavetops.py`, its three test harnesses and three fixture files. Nothing on the 07:00 path: neither `deliver.py`'s nor `watchdog.py`'s import closure includes `wavetops` or `destinations`, so no kickstart was owed. `handoff()` is still a stub.

Basis for the table: a $0 count of the 11/25 second read. With the cap at five, 29 of 68 scripts ran over 37 words, and every script of four or five items did (15 of 15, 7 of 7); the length follows the number of items.

- **R1.** The cap drops from five items to three (`CAP`). The ranking, the silences-before-cap order and the `WAVETOPS CAP CUT` line are unchanged. Supersedes "hard cap five" (10/30) and "the cap of five stands" (11/25, R5).
- **R2.** The whole script, greeting included, is at most 37 words: `WORD_BUDGET`, one named constant.
- **R3.** The model is told the budget in the prompt, and code counts the returned script as a new check beside the fact checks. Ruled on the Step 1 report: the model is told 34 (`MODEL_WORD_BUDGET`, the budget minus the greeting's three words, since code writes the greeting); the log lines state the whole script against 37. Prompt rule 11, approved as written and placed last: "The script is at most 34 words in all, counting every word on every line; "2:24 PM" counts as two words. To fit, shorten titles and join items on the same day. Never leave out an item, a day, a time, a zone or a destination." The word check runs last, as check (e); its reason is `check e words <count> of <budget>`.
- **R4, as amended by R8.** Over budget gets the one retry, with a note stating the count and the limit in the model's own frame (its lines against 34): `RETRY_NOTES["check e"]`. What follows a second failure is R8's.
- **R5.** A pattern fallback script over the budget is delivered as is, with one line, `WAVETOPS SCRIPT OVER BUDGET <count>`.
- **R6.** Before a title reaches the script, code removes every matched pair of parentheses with its contents and every dollar amount (`_strip_title`, called first in `_spoken_title`). Spoken side only: it is the fact sheet's title, so the model's script and the pattern fallback both get the cleaned title. Exact patterns, no scoring. The daily digest, the grouping files and state are untouched. Ruled on the Step A report, as proposed:
  - Parenthesis pair `\([^()]*\)`, replaced by a space and repeated until none is left, so a nested pair goes from the inside out. Dollar amount `\$\d[\d,]*(?:\.\d+)?`. Parentheses first, then amounts.
  - An unmatched parenthesis is left as typed; an amount after one is still removed.
  - Only a title the strip changed is tidied: a space before `, . ; : ! ?` is removed, and a comma, semicolon, colon, hyphen or dash left at either end is trimmed. A title with no pair and no amount comes out byte-identical to before.
  - A title the strip empties is `untitled event` (the 11/23 rule); the item is never dropped.
  - Every test that decides reads the record's raw summary and runs before the strip: the `Stay` prefixes, `Car rental`, `Task: `, the `[text] ` tag, the airport pair. The swap list runs after it.
- **R7, replaced the same day by R8.** The length fallbacks stay as built; revisit after the first real clip.
- **R8.** An attempt that fails check (e) and nothing else is kept as a candidate. After the two attempts, when none passed outright and at least one candidate exists, the greeting plus the shortest candidate is delivered (a tie goes to the later attempt), with one line, `WAVETOPS SCRIPT MODEL over budget <count> attempt <n>`, the count being the whole script's words. No `FALLBACK` line and no pattern script in that case. Check (e) is the last statement of `check_script()`, so a reason beginning `check e` means every other check passed.
- **R9.** The pattern fallback is reserved for weeks with no candidate: both attempts failed a fact, phrase or format check, were truncated, or raised. R5's `OVER BUDGET` line stays on that path.
- **R10.** The retry for check (e) and its note stay as built.
- **Added on the Steps F and G report.** When a candidate is delivered and the second attempt failed for a reason other than check (e), one line comes ahead of the closing line: `WAVETOPS SCRIPT ATTEMPT 2 <reason>`. No title or value in it.
- **Nick's reason for R8.** The script should sound like a person every week; if scripts keep running long, the remedy is to reassess what counts as a wave-top, not the machine voice.

Log lines after this build, none carrying a title, a value or an id: `WAVETOPS SCRIPT MODEL ok attempt <1|2>`; `WAVETOPS SCRIPT RETRY <reason>`; `WAVETOPS SCRIPT ATTEMPT 2 <reason>`; `WAVETOPS SCRIPT MODEL over budget <count> attempt <1|2>`; `WAVETOPS SCRIPT FALLBACK <reason>`; `WAVETOPS SCRIPT OVER BUDGET <count>`.

Code's readings, not ruled:
- A word is a whitespace-separated run (`_word_count`), so "2:24 PM" is two words and the greeting is three.
- The budget goes into the prompt before the sheet does, so a title holding the bytes `{budget}` stays as typed.
- `WAVETOPS SCRIPT OVER BUDGET` is printed by `model_script()`'s fallback path only, never by a direct `script()` call.
- The strip replaces a pair or an amount with one space, so "a(b)c" is spoken "a c".
- The end trim takes `, ; : -` and the en and em dash from both ends of a stripped title; `. ? !` are still stripped from the end only.
- The strip runs before the swap, so a swap token inside a pair goes with the pair.
- A candidate's count is the whole script's, greeting included; candidates order by (count, later attempt first).
- A candidate is delivered even in a week whose pattern script would have fit the budget. That is R8 as written; it is listed because the 7 measured weeks are all this case.
- The `ATTEMPT 2` line is printed for a raised call and a truncated reply as well as a failed check.
- Fixture cases the cap changed were re-pinned, several with records removed so each still shows its own clause under a cap of three.

Measured, 72 grouping files (46 backfill, 26 live through 11-25), each file's own date as run date:
- The cap: three cuts 22 weeks and 31 items (30 calendar entries, 1 trip, no flight); five cut 2 and 2. Items ranked per week before the cap: 0 in 4 weeks, 1 in 14, 2 in 20, 3 in 12, 4 in 15, 5 in 5, 6 in 2.
- First paid read (cap and budget, before the strip): 76 calls; 68 scripts, 4 clear weeks; 60 passed first try, 0 on retry, 8 fell back (`check e words` 7, `check a clock` 1). No model-written script over 37 (longest 37); 2 pattern fallbacks at 38, each with its `OVER BUDGET` line. Three-item scripts: median 33.5 words. The count-carrying retry rescued none of the 7: the second attempt was shorter in 3, longer in 2, the same in 2, and never within the limit. Predictions: 0 model-written over 37 held; 5 or fewer length fallbacks missed (7); three-item median between 30 and 37 held.
- The strip ($0): 53 of 117 spoken title rows change, 14 distinct titles of 33, in 42 weeks (30 backfill, 12 live). All 14 by parentheses. The one dollar amount in the corpus sits inside a pair (1 title, 13 rows); an amount outside parentheses, the end trim and the space-before-punctuation rule are proven by fixture only. Selection and silences identical in 72 of 72 files. Prediction of 10 or fewer distinct titles missed (14).
- Second paid read (the 42 weeks whose fact sheet the strip changed): 52 calls; 32 passed first try, 2 on retry, 8 fell back — the same eight weeks for the same reasons. No script of either kind over 37 or holding a dollar sign or a parenthesis (Step 3, same weeks: 3 and 8); 0 `OVER BUDGET` lines. Two one-item weeks (backfill 10-14, 10-15) went from first try to retry on `check c phrase`. Of the 42 scripts 15 are shorter than before the strip, 14 the same, 13 longer. All four predictions held.
- R8 ($0, the second read's saved replies fed back through the build): the seven length weeks deliver the model's script at 40, 42, 38, 38, 38, 40 and 39 words (09-14, 10-09 through 10-13, 10-27), all attempt 2, two of them ties; 09-12 still falls back on `check a clock`. Standing result: 67 model-written, 1 fallback, 4 clear. All predictions held. No live `MODEL over budget` or `ATTEMPT 2` line has been seen; both are proven by fixture and replay.
- Paid calls for the day: 128.

Proof: `test_wavetops.py` 58 cases (`a360b1419f330497aff82dabf06eb625`); `test_wavetops_script.py` 44 cases, 9 line cases and 28 title cases (`ce396bc3da0c30186ec05865309c5d8f`); `test_wavetops_model_script.py` 135 results (`df42f862fd88ff26b3ca49bc683e6620`); each on three runs, and all 18 offline suites exit 0. In-memory and scratch-copy mutations: the cap back at five fails 5 select cases; check (e) off fails 2 check cases; the strip off fails 19 of the 27 title cases of that step and 3 script cases; the candidate branch off fails 8 scenarios. The built strip equals the Step A proposal on all 610 record summaries in the 72 files. Title cases and the new script cases are pinned by script from a captured run read first; check-case reasons and the writer scenarios are typed from the rulings before the run. Outputs live in `../personal_assistant_scratch/2026-12-12/` and its `build/` and `build_strip/` folders.

Honest limits:
- 37 words is an estimate of 15 seconds of speech, unverified against a real clip. A length-only script is delivered over it (38 to 42 words in the 7 measured weeks), so a script can run past the clip until that is measured.
- A booking code outside parentheses is still on the fact sheet, and the pattern fallback speaks it. The model is told to leave it out (rule 5); nothing checks that it did.
- The check does not test order. A mid-week replay can speak a following-Monday item first.
- One event held as two groups is spoken as two. One instance: backfill 09-29, the same event from two sources on one day, spoken as two things in one sentence under one clock. Reopen trigger: a live Sunday script.
- `$50k` loses `$50` and keeps `k`; a comma straight after an amount goes with it ("$1,200, then" loses the comma); `re:` glued to a parenthesis pair becomes a whole token after the strip and swaps. All three pinned by fixture; 0 instances in the 72 files.
- A hotel written as a timed calendar entry rather than a `Stay` title is an ordinary item, and its check-in clock is spoken (backfill 10-07 through 10-13).
- The strip can leave two titles reading the same, and the model may then join them under prompt rule 6.
- "50 dollars" and "USD 50" are not amounts to the strip and are spoken.
- An unmarked calendar to-do is an ordinary calendar entry to `select()`, so it takes one of the three slots and can cut a real event. The `Task: ` marker is the remedy, and no real entry carries it yet. Observation, not a rule: in 21 of the 72 saved weeks (15 backfill, 6 live) the selection holds a title beginning "Verify", "Check for", "Pay", "Ask" or "Place" — 22 items, 5 distinct titles — and 2 of those weeks are among the 22 the cap cuts.

Reopen triggers:
- The first real clip: measures 15 seconds against 37 words, and reopens the budget and R8's over-budget delivery.
- Scripts that keep running long: reopens what counts as a wave-top (Nick's reason for R8), not the fallback.
- A live Sunday script speaking one event twice: reopens joining groups for the script.
- A `WAVETOPS CAP CUT` line in a live week no longer reopens the cap by itself: at three the cut is expected (22 of 72 weeks). The 11/25 trigger is retired.
- Nick reports that a week's script left out an item he wanted spoken: reopens the cap.

## Rulings 2026-12-13 (the week window; the script file; the Sunday job)

Built in `wavetops.py`, a new runner `run_wavetops.py`, a new tracked plist, two test harnesses and three fixture files. Nothing on the 07:00 path: `deliver.py`'s closure (16 modules) and `watchdog.py`'s (3) hold none of the changed or new files, and `paths.py` and `digest.py` are untouched. `wavetops.py` now imports `paths` for `LOG_PATH`. The plist is tracked only, not installed; no kickstart has been run. (Corrected 2026-12-15: that was true when this section was written and stale by the evening — the agent was installed and bootstrapped on 12/13 and has run twice, a hand kickstart at 13:50 and the scheduled 19:00 run, both `MODEL ok attempt 1`, exit 0, `wavetops.err` 0.)

Basis: a read-only pass the same day. The job is to run on Sunday evening, when the run day is spent, and under the old window ([run, run+6]) 39 of 175 selected items over 90 grouping files were dated the run day.

Part A, the week window:
- **R1.** The week is run date + 1 through run date + 7 (`_window`, the one place it is computed). Record dates in that range are in. Supersedes "primary date in [run_date, run_date + 6]" (11/07) and every later "run_date + 6".
- **R2.** A multi-day calendar entry that starts on the run day and whose last day is run+1 or later is under way: spoken once, from its end record, as "continues through <day>". In code, `started` holds only events whose start record is dated after the run day, and a start record outside it is not a candidate in `_speaking_record`. A stay that checks in on the run day is silent — no item, no `STAY SILENCED` line — like any stay whose check-in is not in the week.
- **R3.** An entry under way whose last day is the run day is out. Supersedes "its last day is the run date or later" (11/25).
- **R4.** `fact_sheet`'s window end is run+7; a span ending on that day reads "through <day>".
- **R5.** All-day duration counts the entry's days inside the new window, both ends shifted.
- Ruled at STOP A: a start record dated before the run day counts as under way too (it cannot occur in a same-day file; it can in a replay). `cap_six_travel`, `allday_remaining_span` and `allday_days_inside_window_only` were re-pinned by moving their run date back one day, so each still shows its own clause with its original expectation; `window_edges` was re-pinned with a run+8 record added.

Part B, the script file and the Sunday job:
- **R6.** `handoff(lines, run_date, folder=None)` writes the script: folder `wavetops` beside the groupings folder (`SCRIPTS_DIR`, derived from `paths.LOG_PATH` inside `wavetops.py`); file `script_YYYY-MM-DD.txt` dated by the run date; one returned string per line, nothing else; UTF-8; written to a temporary name and renamed (`os.replace`); a same-day rerun replaces the file. A pattern-fallback or clear-week script is written like any other. This builds the 11/23 interface ("ruled, not built"); its "two to six lines" is now two to four.
- **R7.** No file is written when `model_script()` returns `[]` (the morning's grouping failed) or when `grouping_<run date>.json` is missing. Each prints one line, `WAVETOPS NO SCRIPT <date> <reason>`, reasons `grouping failed` and `grouping file missing`. No fall-back to an earlier day's file.
- **R8.** `run_wavetops.py` is the runner; `wavetops.py` has no `__main__`. Run date is today's local date, `--date YYYY-MM-DD` for hand runs. It reads that date's grouping file read-only, calls `model_script`, calls `handoff`, and prints `WAVETOPS RUN START <stamp> <run date>` and `WAVETOPS RUN END <stamp> <outcome>`, the outcome `written <path>` or `no script <reason>`, stamps in `RUN START`'s expression. Exit 0 for every ruled outcome, non-zero only on an exception.
- **R9.** `com.nickrusso.dailydigest.wavetops.plist`, the same template shape as the other two: framework Python, `run_wavetops.py`, the repo as working directory, `RunAtLoad` false, `Weekday` 0, `Hour` 19, `Minute` 0, logs `wavetops.out` and `wavetops.err` beside `digest.out`. Tracked only. Installing it, and the kickstart-while-watching proof a new agent owes, are Nick's.
- Ruled at STOP B (Nick, 2026-12-13): accepted as built — `handoff([])` leaves an existing script file for that date in place. The three reopen triggers below stand.

Code's readings, not ruled:
- `WINDOW_DAYS` stays 7; the start offset lives in `_window`.
- An entry under way still sorts first in the script, keyed on the run date.
- Each line in the script file ends in a newline, the last included.
- The file carries no marker of which path wrote the script; the log lines do.
- `handoff([])` prints the `grouping failed` line itself and leaves an existing file for that date in place; the runner prints the `grouping file missing` line.
- `GROUPINGS_DIR` in `wavetops.py` repeats `digest.py`'s expression instead of importing `digest`, which would pull the 07:00 chain into the weekly job. `test_run_wavetops.py` reads `digest.py` as text and fails if the two expressions differ.
- A grouping file that is not JSON raises: `RUN START` with no `RUN END`, traceback in `wavetops.err`, exit 1. A failed write raises the same way.
- `--date` that is not a date is refused by the argument parser, exit 2.
- A hand run with `--date` writes into the live `wavetops` folder and can make up to two paid calls.
- `handoff` and `run` take folder arguments for the tests only; the command line offers none.

Measured ($0, selection only), 90 grouping files (46 backfill, 44 live through 12-13), each file's own date as run date, old window against the built one:
- All files: selection changes in 38; items selected 175 → 152; 43 leave (39 dated the run day, 2 under-way entries ending on it, 2 pushed out by the cap); 20 enter (10 dated run+7, 8 the cap used to cut, 2 run-day starts back as under-way entries); cap cuts 24 → 16 weeks and 33 → 21 items; empty selections 11 → 15; silenced 46 → 40.
- The 14 Sunday files: selection changes in 7; items 27 → 24; 7 leave, 4 enter; cap cuts 4 → 2 weeks and 7 → 3 items; empty selections 2 → 2; silenced 6 → 4.
- A prediction written before the run (`partA_prediction.txt`) held on every figure. R2 was the only rule that differed from the part-1 simulation: two live files (11-17, 12-05), neither a Sunday.
- Day +7 visibility, 43 consecutive live mornings: timed calendar events dated run+7 number 3 in the file seven days out and 9 in the next morning's file; on the 6 Sunday pairs, 0 and 1.

Proof: `test_wavetops.py` 66 cases (`876750c7cd6c0fcc09322a642a72c5bb`); `test_wavetops_script.py` 51 cases, 9 line cases and 28 title cases (`7a984fc7c47c2226907f6eab39dbc8b0`); `test_wavetops_model_script.py` 135 results, unchanged (`df42f862fd88ff26b3ca49bc683e6620`); `test_run_wavetops.py` 38 results (`cccfc812f5c01415522fc2c743f33baa`), its stamps, temporary folder and today's date masked; each on three runs, and all 19 offline suites exit 0. Window mutations in a temp tree: the window back at [run, run+6] fails 13 cases, R2 off 3, R2's candidate half 1, R3 off 2, R4 off 2, R5 off 1. The runner test writes only to a temporary folder and ends by comparing the live `wavetops` folder's listing before and after. `preview_digest.py` output is byte-identical to a same-day run from a clean `git archive` of `a45153d` (`28ccf4c203f0f42ad89475092f59f11a` on 2026-12-13; the value is date-dependent). New cases were pinned by script from a captured run read first; the runner test's expectations were typed from the rulings before the run. Outputs live in `../personal_assistant_scratch/2026-12-13/` and its `build_window/` and `build_handoff/` folders.

Not run: Part B's mutation checks (each new behaviour switched off in a temp tree to see `test_run_wavetops.py` fail) — the command was blocked and was not retried. Part A's window mutations stand.

Honest limits:
- Timed calendar events on the following Sunday that start after about 07:00 are not yet visible: the 07:00 fetch asks for `now` through `now + 7 days` (`fetch_calendar.py`). All-day events and text or email appointments on that day are in the file. The fix is a longer fetch in `digest.py`, on the 07:00 path; not ruled.
- The script is built from the 07:00 file, so a calendar addition made during Sunday is not in that evening's script.
- The Sunday job is not watched by the watchdog. A missing script pages nobody; `wavetops.out` is read after the fact.
- A spoken "Sunday" is the following Sunday. The script names weekdays, never dates.
- The 11/23 "two to six lines" is now two to four.
- Not yet seen: a run under launchd. Everything here is proven by fixture and by the $0 simulation; no script file has been written to the live folder, and no paid call was made in this build. (Corrected 2026-12-15: seen twice on 12/13, and `script_2026-12-13.txt` is in the live folder. See the correction at the top of this section.)
- The framework Python already holds whatever grant lets the other two agents run from `~/Documents`; that this job needs nothing further is expected, not proven, until the first watched run.

Reopen triggers:
- A Sunday script missing a timed event on the following Sunday: reopens the fetch horizon on the 07:00 path.
- A Sunday with no script file that nobody noticed: reopens watching the job (the watchdog, or a line on Monday's page).
- A listener hearing "Sunday" as the run day: reopens naming the last day ("next Sunday") in the fact sheet.

## Rulings 2026-12-15 (the weekly avatar video)

Built in a new module `wavetops_video.py`, the runner `run_wavetops.py`, two test harnesses and one new fixture file. Nothing on the 07:00 path: `deliver.py`'s closure (16 modules) and `watchdog.py`'s (3) hold none of the changed or new files. `send_push.py` is imported by the video module for `_never_connected` and is not edited. No paid call, no live Pushover send and no write into the iCloud folder was made in this build; the first paid end-to-end run is Nick's watched kickstart.

What the Sunday job does now: after the script file is written, one paid xAI clip of the avatar speaking the script, saved into an iCloud Drive folder, and one Pushover message carrying the script and a link that plays the clip. No script file means no video and no message.

The principle behind every rerun ruling: **a rerun may pay again only when the earlier attempt is known to have produced nothing.** If that cannot be known, the date is closed until Nick reopens it by hand.

The brief's rulings (Nick, 2026-12-15):
- **R1, the avatar.** Angelica. Her picture is the opening frame (`image`); her voice comes from the prompt's description; no named voice is used (`reference_audios` is never sent). The picture is `~/Documents/Claude/personal_assistant_avatar/IMG_3363.JPG`, outside the repo and never committed; the path is one setting, `AVATAR_IMAGE`. The prompt is fixed text (`PROMPT`) with the script's lines, joined by single spaces, inserted verbatim between the quotation marks by `str.replace`. Reopen trigger: the first Sunday video where she does not look or sound like her.
- **R2, the xAI call.** `POST https://api.x.ai/v1/videos/generations`, bearer `XAI_API_KEY`, JSON `model` = `grok-imagine-video-1.5`, `prompt`, `image` = `{"url": "data:image/jpeg;base64,..."}`, `duration`, `resolution` = `720p`; the answer carries `request_id`. **Sent once, never retried**: a send that times out or errors may have been accepted and billed, so it raises into the failure path. This is "timeouts on writes raise, never retry" applied to a paid request. The request id is written to disk before waiting begins. Waiting is `GET https://api.x.ai/v1/videos/{request_id}` until `status` is `done` (also seen: `pending`, `failed`); it is an idempotent read. On `done`: `video.url`, `video.duration`, `video.respect_moderation`, `usage.cost_in_usd_ticks` (one dollar is 10,000,000,000 ticks), and the clip is downloaded at once because the link is temporary.
- **R3, clip length.** `duration = min(15, ceil(words / 2.5 + 1))`, `words` the whitespace-split count of the whole script (`clip_seconds`, in whole-number arithmetic). Reopen trigger: the first clip where she is cut off; the remedy is a lower word budget, not a faster pace.
- **R4, where the clip lives.** `~/Library/Mobile Documents/com~apple~CloudDocs/Wavetops/` (`CLIPS_DIR`). A second sanctioned write surface beside the Reminders list, and that folder only. Every week's clip is kept; nothing is pruned. The clip appears there complete — downloaded elsewhere, then renamed in — because a Shortcut on the phone plays the most recently modified file.
- **R5, delivery.** One Pushover message each Sunday through the digest's Pushover application, after the clip is saved: the script as the message, `url` = `shortcuts://run-shortcut?name=Wavetop`, `url_title` = `This week's video`. No imperatives anywhere in it.
- **R6, a failed or missing video.** Any failure after the script exists produces one message stating the video was not made, then the script, with no link. The cause is logged as xAI's own response text. No matcher is written for a cause never captured.
- **R7, no balance read.** Ruled and withdrawn the same day. No Management API, no second key.
- **R8, logging.** `WAVETOPS VIDEO` lines in `wavetops.out`, enough to pair a send with its outcome; no key and no script text.

The eighteen items ruled after the Step 1 report:
1. Message title `This week's wave-tops`, the same on a failed week.
2. Clip file name `wavetop_YYYY-MM-DD.mp4`, dated by the run date.
3. One paid clip per run date. If that date's clip is already saved: no second clip, no second message, `WAVETOPS VIDEO SKIP already made <path>`. A paid clip is never overwritten.
4. The clip downloads into the logs `wavetops` folder and is then moved into the iCloud folder.
5. A failed move leaves the downloaded clip in the logs folder and sends the not-made message.
6. The request id file is `request_YYYY-MM-DD.txt` in the logs `wavetops` folder. A rerun that finds one with no saved clip resumes the wait and never sends again.
7. Poll every 10 s; timeouts 120 s for the send, 60 s for a status read, 300 s for the download; overall wait limit 15 minutes.
8. A failed status read is logged and polling continues to the limit. A status other than `done` or `failed` keeps waiting.
9. Three download attempts.
10. No moderation matcher. A failure is `status` `failed`, or `done` with no `video.url`. `respect_moderation` is logged as returned and decides nothing.
11. Fixtures are self-authored in the captured `done` body's shape. No `failed` body has been captured; that fixture is marked an unverified shape.
12. The message is one script line per message line. Failed week: `This week's video was not made.` on the first line, then the script lines.
13. A Pushover send that fails raises and the run exits non-zero.
14. The video step runs before `RUN END`, which keeps its `written <path>` outcome. Exit 0 when a failed video's message was delivered.
15. Clear-week and pattern-fallback scripts get a video like any other.
16. Sync lag (the message arriving before iCloud has the clip on the phone) is a recorded limit; the watched kickstart measures it. (Superseded 2026-12-16: the kickstart showed the lag and did not time it; a fixed wait now precedes the message. See Rulings 2026-12-16.)
17. A script over 35 words is a recorded limit; `WAVETOPS VIDEO OVER <words> words` is logged.
18. `--script-only` on the runner writes the script and skips the video step and the message, with one line, `WAVETOPS VIDEO SKIPPED script only`.

Also ruled after Step 1: the video module makes its own Pushover post, as `watchdog.py` does, with the 11/07 retry boundary (`send_push._never_connected` imported, `send_push.py` unedited); the video step is an injectable argument of `run_wavetops.run()`; the tests answer four addresses only (the send, the status read, the clip link, Pushover) and fail on any other.

Confirmed as built after Step 2 (eight):
1. The clip folder is listed before the paid send; if it cannot be listed the run fails before paying and the not-made message goes out.
2. The Pushover keys are checked before anything is spent; a missing one raises.
3. A `.wavetop_<date>.mp4.icloud` placeholder counts as already made.
4. Download retries wait 10 s.
5. xAI's text is logged up to 600 characters with line breaks as spaces; for an exception only the class name is logged, so neither a key nor the clip's link reaches the log.
6. Log lines `RESUME <id>`, `READ FAILED`, `DOWNLOAD ATTEMPT`, `PUSH ATTEMPT`, `NOT MADE delivered`.
7. A status read that is not HTTP 200 is a failed read and polling continues.
8. An empty request file is a failure; nothing is sent.

Rerun rulings, after Step 2 and Step 3:
- **A, after an errored send.** Known to have produced nothing: the connection was never established (`_never_connected`), or xAI answered 4xx. No marker; a same-day rerun may send. Anything else is ambiguous — a timeout, a connection dropped after the request went out, a 5xx — and leaves the marker `closed_<date>.txt` in the logs `wavetops` folder. A rerun that finds it sends nothing to xAI and no second not-made message, and logs `WAVETOPS VIDEO BLOCKED <path>`. Nick reopens the date by deleting the marker.
- **B, after a failed generation.** `failed` is terminal and known. The request file is renamed to `request_<date>.failed.txt`, so it is not resumed and a same-day rerun sends a new request. A cost in the `failed` body is logged (`WAVETOPS VIDEO COST`).
- **C, after a failed move.** A rerun that finds that date's downloaded clip in the logs folder skips the wait and the download, retries the move and delivers. No request to xAI.
- **D, `done` with no link.** Treated like B: terminal and known. The id is retired the same way, the cost is on the `CLIP` line when the body carries one, and the not-made message is sent.
- A wait that hit the 15-minute limit is unchanged: the id stays and a rerun resumes it.

Confirmed as built after Step 3 (six):
1. The names `closed_<date>.txt` and `request_<date>.failed.txt`; a second retired request the same day overwrites the first.
2. Also closing the date: a 200 with no `request_id`, any status that is neither 200 nor 4xx, and a request id that could not be written to disk after a successful send.
3. The order a rerun checks: saved clip, held clip, request id, marker. A request id beside a marker resumes.
4. Log lines `CLOSED`, `CLOSE FAILED`, `BLOCKED`, `HELD`, `COST`, `REQUEST RETIRED`, `REQUEST KEPT`, and the runner's `SKIPPED script only`.
5. A blocked rerun ends `RUN END … written <path>` with exit 0; the `BLOCKED` line is what shows it.
6. Case C when the move fails again: the clip stays and another not-made message is sent.

Ruled at Step 4:
- A Sunday with no script file at all (the morning digest failed, or no grouping file) is unchanged: a log line only, no message. The watchdog already reports a failed morning.
- Whether the watchdog watches the Sunday job is still open and not part of this build.

Log lines, all `WAVETOPS VIDEO …`, none carrying a key, the script or the clip's link: `SKIP already made <path>`; `OVER <words> words`; `SEND <model> <words> words <seconds>s <resolution>`; `REQUEST <id>`; `RESUME <id>`; `HELD <path>`; `CLOSED <path>` / `CLOSE FAILED <what>`; `BLOCKED <path>`; `STATUS <status>` on each change; `READ FAILED <what>`; `COST $<cost>`; `REQUEST RETIRED <id>` / `REQUEST KEPT <what>`; `CLIP <seconds>s $<cost> moderation <as returned>`; `DOWNLOAD ATTEMPT <i>/<n> failed: <what>`; `SAVED <path> <bytes> bytes`; `DELIVERED`; `FAILED <stage> <cause>`; `NOT MADE delivered`; `PUSH ATTEMPT <i>/<n> failed: <what>`; and the runner's `SKIPPED script only`. A paired good week reads `SEND`, `REQUEST`, `STATUS …`, `CLIP`, `SAVED`, `DELIVERED`, inside `WAVETOPS RUN START` / `RUN END`. Failure stages: `folder`, `key`, `image`, `send`, `request`, `generation`, `link`, `wait`, `download`, `save`.

Files the job leaves in the logs `wavetops` folder, beside `script_<date>.txt`: `request_<date>.txt` (the id being waited on), `request_<date>.failed.txt` (a retired id), `closed_<date>.txt` (the marker; delete it to reopen the date), and `wavetop_<date>.mp4` only while a clip is held after a failed move.

Measured and observed on 12/14 and 12/15, outside this build; none of it re-measured here:
- 27 words ended at 9.94 s and 20 words ended at 7.96 s, measured by Chat from the clips' audio tracks (ffmpeg silence detection); that is R3's basis.
- A 15 s clip at 720p cost $2.11; a 9 s clip cost $1.27.
- The captured `done` body, link masked: `{"status":"done","video":{"url":"https://REDACTED","duration":9,"respect_moderation":true},"model":"grok-imagine-video-1.5","usage":{"cost_in_usd_ticks":12700000000},"progress":100}`. It is the only captured body.
- Tapping the `shortcuts://` link in Pushover plays the newest clip in the folder.
- A scheduled-path probe on 12/15 showed the framework Python can list and read the Wavetops folder under launchd with no permission prompt. Writing there is not yet proven. (The Claude Code session's own shell cannot list that folder: "Operation not permitted". A Terminal or session pass proves nothing about the scheduled path, in either direction.)
- The account's billing as Nick set it on 12/15: auto top-up below $5, by $5, with a $15 monthly maximum. No balance read and no management key (R7).

Correction to the 12/13 record: the Sunday agent was not "tracked only". It was installed and bootstrapped on 12/13 and ran twice that day. The lines are corrected in place in that section.

Code's readings, not ruled:
- The picture is read before the `SEND` line is printed, so a missing picture never logs a send.
- On a `done` answer with no link the logged cause is the answer re-serialised by `json.dumps`, not xAI's raw bytes; a `done` body with a link is never logged, because it holds the link.
- A cost is logged only when `usage.cost_in_usd_ticks` is a number; otherwise the `CLIP` line says `not reported`.
- `--script-only` still makes up to two model calls and replaces that date's script file.
- `make_video` returns `None` both for a video not made and for a blocked date; the log lines tell them apart.
- The video module defines its own attempt count and wait for the message (3, 60 s), restated from `send_push.py`, not imported.

Proof: `test_wavetops_video.py` on `fixtures/wavetops_video_fixtures.json`, 65 results (`3d9017e41bbf475283560684eb7bf36a`); `test_run_wavetops.py` 52 results (`69107470c1a9e977403ae01fb192e834`); each on three runs, and all 19 offline suites exit 0. Every scenario pins the calls to each address, the waits, the files left behind, the message and every log line; expectations were typed from the rulings before the run. Mutations in scratch copies, each failing its suite: the send retried after a timeout (3 results fail) and after a 5xx (1) — "sent once" has its own proof because it is the ruling with money attached — and 19 more on the module (A four ways, B two, C, D, skip, resume, the length rule, the `failed` status, the link on a failed week, the message's retry boundary, download attempts, the request id file, a failed read, the over-35 line, the wait limit) and 3 on the runner (`--script-only` ignored, the step never called, the step called with no script). `preview_digest.py` output is byte-identical to a same-day run from a clean `git archive` of `088df23` (`2192562e7a0e33aba17b32352942c65f` on 2026-12-15; the value is date-dependent).

Honest limits:
- No `failed` body and no moderated result has ever been captured. Those fixtures are unverified shapes; the code reads only `status` and `video.url` and logs the body.
- Whether xAI bills a failed generation is not known. A rerun after B or D sends a new paid request.
- Writing into the iCloud folder from the scheduled job is unproven until the first watched run. (Corrected 2026-12-16: proven by the watched kickstart of 2026-12-15. See Rulings 2026-12-16.) If it is denied, the folder listing or the move fails and the not-made message goes out; a denied listing costs nothing, a denied move leaves a paid clip held in the logs folder for case C.
- The message can arrive before iCloud has put the clip on the phone. (Superseded 2026-12-16: a fixed 150-second wait, unconfirmed. See Rulings 2026-12-16.)
- A script over 35 words gets a 15-second clip and can be cut off. A length-only script of 38 to 42 words (12/12, R8) is in that range.
- The Sunday job is not watched. A Sunday where it never starts is silent, and a Sunday with no script produces no message.
- A Pushover failure raises: the run ends non-zero, possibly with the clip saved and nobody told. A rerun then finds the clip and skips, so that week's message is never sent.
- A closed date stays closed until the marker is deleted by hand, and a blocked run tells nobody but the log. If the marker cannot be written (`CLOSE FAILED`) the date is not closed.
- The scheduled interpreter listed and read the iCloud folder on 12/15 with no permission prompt; whether a grant attaches to the binary is not known; a framework upgrade is a reason to re-run the probe, and it reopens the grants recorded on 10/04 and 10/10.
- Timed events on the following Sunday after about 07:00 are not visible to the script (12/13).

Reopen triggers:
- The first Sunday video where she does not look or sound like her: reopens R1 (the picture, the prompt, a named voice).
- The first clip where she is cut off: reopens the word budget (R3); the remedy is fewer words, not a faster pace.
- The first captured `failed` or moderated body: reopens items 10 and 11 — replace the unverified fixtures with the captured shape and decide whether a matcher is warranted.
- A `WAVETOPS VIDEO COST` line on a failed generation, or a bill showing one charged: reopens B and D (whether a rerun should pay again).
- The watched kickstart failing at `folder` or `save`: reopens R4 (the grant for the scheduled Python, or the folder).
- A Sunday message that arrives before the clip is on the phone often enough to matter: reopens item 16 (a wait before the message).
- A Sunday with no message that nobody noticed: reopens watching the job (open since 12/13).

Open, not ruled: whether the watchdog watches the Sunday job.

## Rulings 2026-12-16 (the sync wait)

Changed: `wavetops_video.py` and `test_wavetops_video.py`, with this file and the README. Nothing on the 07:00 path: no digest kickstart is owed. No paid call and no live Pushover send was made in this build.

What was seen on 2026-12-15, the first watched kickstart of the Sunday job, on `222a6cb`: the run was clean under launchd (29 words, a 13-second clip, $1.83, saved into the iCloud folder, `DELIVERED`, exit 0, `wavetops.err` 0), which proves the scheduled job can write into that folder. The message reached the phone before the clip did: the first tap on the link played the previous clip, and a second tap played the new one. That is item 16's recorded limit, met.

Ruled (Nick, 2026-12-16):

1. A fixed wait of 150 seconds (`SYNC_WAIT_SECONDS`) between the clip landing in the clip folder and the message. `WAVETOPS VIDEO SYNC WAIT 150s` is printed and flushed before the sleep, so the log shows the wait began even if the run dies in it.
2. The wait sits inside `make_video`'s existing `if made_now:` branch. It runs on every path that has just moved a clip into the folder (a fresh clip, and rerun case C) and on no other: a skip sends nothing and does not wait, and a failed week sends its not-made message at once.
3. 150 is a judgment, not a measurement. The 12/15 lag was not timed. The scheduled run of Sunday 2026-12-20 is the first live reading.
4. No paid kickstart for this change. The proof is offline, and the 19:00 run on 2026-12-20 is the live proof.

Why a fixed wait and not a confirmed one. Three $0 probes on 2026-12-16, all negative:

- `brctl status` on the folder returns `BRCloudDocsErrorDomain:30` ("Client zone not found") and the daemon's log shows `Not Entitled`. `brctl quota` answers, so the tool is alive; per-file state is closed to it.
- PyObjC is not installed on the production interpreter (`No module named 'Foundation'`). Installing it would be a seventh pin and a change to the interpreter the grants attach to. Not taken for one wait.
- The clip's extended attributes carry no upload state.

Proof: with the module patched and the expectations not yet touched, `test_wavetops_video.py` failed exactly 20 of 65 results, every one a delivery-path case, each differing from its expectation only by the `SYNC WAIT` line after `SAVED` and 150 in the waits. Those 20 expectations were then updated (150 ahead of any Pushover retry wait). The failure-path and skip cases were not edited and still pass, which is the proof of item 2. Now 65 results, 0 failed (`3d9017e41bbf475283560684eb7bf36a`); `test_run_wavetops.py` 52 results (`69107470c1a9e977403ae01fb192e834`); all 17 `test_*.py` suites exit 0.

Honest limits:

- Nothing confirms the upload finished. A slow network or a larger clip can outrun the wait, and the first tap then plays the previous clip.
- The run now holds for 150 seconds with the clip already saved. A Pushover failure after the wait is the limit recorded on 12/15, reached 150 seconds later: the run ends non-zero with the clip saved and nobody told.
- Noticed, not ruled: `OVER_WORDS` is 35 and the script's word budget is 37, so a script of 36 or 37 words is inside its budget and still in the band that may be cut off.

### Addendum: the HTTP 202 status line (ruled 2026-12-16)

Seen on 2026-12-15: six `WAVETOPS VIDEO READ FAILED HTTP 202` lines, then `STATUS done`. HTTP 202 is xAI's "still working" answer to a status read; nothing failed. The 12/15 Step 2 confirmation that any status other than 200 is a failed read produced it.

Ruled (Nick): in `wait()`, a 202 is judged by its code alone and its body is not read. It is logged once as `WAVETOPS VIDEO STATUS pending (HTTP 202)`, under the existing print-on-change rule, and polling continues every `POLL_SECONDS`. Any other status but 200 stays a failed read.

Proof: the new case (three 202 answers, then `done`) was added first and failed against the unpatched code, which logged three `READ FAILED HTTP 202` lines (66 results, 1 failed). After the code change: 66 results, 0 failed (`71cc725446700c384d937d8844f02f59`); all 17 `test_*.py` suites exit 0. The case's 202 body is empty, so it passes only if the body is not read. The 65-result figure in the section above predates this addendum.

Limit: no live 202 body has been captured; anything xAI puts in it (a progress figure, say) is not seen. First live reading: the scheduled run of 2026-12-20.

## Rulings 2026-12-17 (the cap's ordering: timed before all-day)

Changed: `wavetops.py` (`_rank` and `select()`'s docstring) and `fixtures/wavetops_fixtures.json`, with this file, the README (file map and Known limitations) and `test_wavetops.py`'s docstring (the re-pin date). Nothing on the 07:00 path: none of `deliver.py`, `digest.py`, `watchdog.py` or `preview_digest.py` imports `wavetops`, so no kickstart was owed. No paid call was made.

Ruled (Nick, 2026-12-17; supersedes the 2026-10-30 cap ordering, "every travel leg first, then remaining by duration descending, ties chronological"):

- Items that survive the cap of three are ordered: travel legs, then timed calendar meetings, then all-day calendar events. Inside each: duration descending, calendar order as the tiebreak.
- Nick's reason: a short, important meeting is easier to forget than a long all-day event, so an all-day entry must never outrank a timed meeting.
- Everything else stays as built: the 11/25 tiers and their parts, the hotel and rental silences, the `Task: ` skip, multi-day handling, the cap of three, and the spoken order in `fact_sheet` (calendar order).

Withdrawn the same day: calendar order as the tiebreak inside each tier, with no duration term. It was the first form of the ruling and was read against the corpus ($0, read-only) before anything was built. The selected three changed in 8 of 9 live files and 5 of 6 replayed files with more than three eligible items, and inside the timed tier "earliest wins" cut the latest item of the week whatever it was: a five-hour entry for a fifteen-minute refund check (live 11-18 and 11-19) and a meeting titled MANDATORY for a fifteen-minute payment check (replay 10-10 and 10-11). Duration is kept inside each tier because it is the only rough stand-in for importance the code can see.

As built:

- One sort term, first in `_rank`: `0 if record.get("time") is not None else 1`, then the 11/07 pair (duration descending, `_chrono_key`). The four `select()` call sites are unedited; each already keys on `_rank`. Flights are keyed by `_chrono_key` alone, as before.
- Reading 1, accepted: the test is the clock on the record the item speaks from, not `_is_all_day`. A text appointment with no clock therefore ranks in the all-day half; after the all-day calendar entries, since it has no duration.
- Reading 2, accepted as the same principle one tier down, not a special case: the term also applies inside the 11/25 lower tier, so a rental (timed) now outranks a stay's trip item (all-day); until now the stay's days outranked the rental's hour. Recorded behavior, no clause. Proven by fixture only (`tier_two_takes_what_is_left`): no file in the corpus has a timed and an all-day lower-tier item eligible together, so no corpus file exercises it and none changes its selected three because of it.
- Reading 3: "tier" in `wavetops.py` still means the 11/25 tiers (1: flights, entries, texts; 2: rentals, trips). The docstrings call the new term "timed before all-day" to keep the two apart.

Accepted behavior, left as it falls out, no clause (Nick, 2026-12-17):

- A multi-day entry already under way (R15) is all-day, so it ranks in the bottom tier. On the live 11-18 file the class in progress drops out of the three.
- A meeting written on the calendar with no clock is all-day. On the live 12-15 file a tentative meeting with no time falls below a photo appointment and an evening entry, and drops out.
- Reopen trigger for both: Nick hears a Sunday script and finds something missing.

Measured ($0, selection only), each file's own date as run date, `select()` as built against `select()` at `3891047`:

- Live `groupings/`, 48 files (10-31 through 12-17): 9 hold more than three eligible items; the selected three change in 7. Named in the brief and as expected: 11-18 is the five-hour duty, the practice and the ceremony; 12-15 is the two timed entries and one all-day entry. The other five (11-10, 11-11, 11-12, 12-12, 12-16) each trade one all-day entry for one timed entry. 11-19 does not change.
- Replay `groupings_replay/`, 41 files (09-21 through 10-31): 6 over three, 0 change. The five differences the withdrawn rule produced are gone.
- The 17 scratch backfill files not in the replay folder (09-04 through 09-20): 4 over three, 0 change.
- Spoken order is `fact_sheet`'s, so the same three are spoken in the same order under either rule.

Proof: `test_wavetops.py` 71 cases (`266292d9c39c1d22e5d6ca7eb83cea01`) on three runs. Two cases re-pinned (`allday_remaining_span`, `tier_two_takes_what_is_left`) and five added (`timed_long_late_beats_short_early`, `allday_never_outranks_timed`, `timed_fill_before_allday`, `under_way_ranks_all_day`, `text_no_clock_ranks_all_day`), pinned by script from a captured run read first. Mutations in scratch copies of the tree: the code at `3891047` fails 6 cases against the new fixtures, `allday_never_outranks_timed` among them; the withdrawn chronological rule fails 10, `timed_long_late_beats_short_early` among them. All 17 `test_*.py` suites exit 0, and `attributed_body_fixtures.py`, `imessage_fixtures.py` and `primary_fixtures.py` in their offline modes; the other four wave-tops md5s did not move (`7a984fc7c47c2226907f6eab39dbc8b0`, `df42f862fd88ff26b3ca49bc683e6620`, `69107470c1a9e977403ae01fb192e834`, `71cc725446700c384d937d8844f02f59`). `preview_digest.py` output is byte-identical to a same-day run from a clean `git archive` of `3891047` (`bc78baaa4e4e3c8b91fd74a80c426d17` on 2026-12-17; the value is date-dependent). Outputs live in `../personal_assistant_scratch/2026-12-17/` and its `mut/` and `suites/` folders.

Honest limits:

- An unmarked calendar to-do is timed and usually short, so it now outranks every all-day event. In 2 of the 7 changed live files (11-12, 12-12) a fifteen-minute payment check enters the three ahead of an all-day entry. The `Task: ` marker is the remedy; no real entry carries it yet (12/12).
- Duration still decides inside the timed tier, so a long routine entry outranks a short important one there. The ruling fixes all-day against timed only.
- On replay 10-10 and 10-11 a hotel check-in written as a timed calendar entry, not a `Stay` title (the 12/12 limit), holds one of the three.
- No live Sunday run has yet been ordered by this rule. First live reading: the scheduled run of 2026-12-20.
