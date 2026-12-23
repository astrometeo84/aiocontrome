---
name: live-test-plan
description: How to write a live-test plan that the maintainer runs against the real Controme system – prerequisites, step format, safe write tests, sharing results, recording findings, and a plan template. Use whenever an API assumption needs evidence from the real system or a live test is planned, reviewed or evaluated.
---

# Live-test plans for the maintainer

Keep this file identical in both repositories. The scripts named here exist only in
**aiocontrome** (`scripts/`), so every plan is run from an aiocontrome checkout.

Claude writes the plan and evaluates the shared output. **Only the maintainer runs it.** Claude
never contacts a Controme system and never asks for credentials, the address or raw responses.

Before planning, check the fixtures and skill `controme-api`: do not re-test what is proven. For a
general regression check after a firmware update use `scripts/run-live-tests.ps1`
(`docs/LIVE_TESTS.md` in aiocontrome) instead of a new plan.

## Prerequisites

Every plan starts with this list; the maintainer confirms it before step 1.

- The maintainer has agreed to a date and time. Without an appointment there is only a draft.
- Only the maintainer's **first PC** (Windows, in the home network) is used – no second PC, no dev
  container, no CI.
- PowerShell is open in the root of the aiocontrome checkout, which contains
  `scripts/controme-get.ps1` and `scripts/compare_live.py`.
- `$env:CONTROME_IP` is set in **this** window. The plan never contains the address, not even as an
  example to fill in.
- The folder `temp` exists in the root of the checkout. All output goes there and nowhere else;
  `/temp/` is in `.gitignore` of aiocontrome because the files contain real data.
- For write tests: nothing else writes to the tested room (automations, Home Assistant).

## Steps

Each step has exactly these five parts:

1. **Number** – consecutive, so the maintainer can report "step 4 failed".
2. **Purpose** – one sentence: which assumption is tested.
3. **Command** – exactly one call of `controme-get.ps1`, complete and ready to copy. The only
   exception are comparison steps, which call `compare_live.py`.
4. **Expected output** – status, type and rough size, or the expected differences. Say whether the
   expectation is proven (name the source) or an assumption.
5. **Abort if** – a concrete condition, and what to do then.

Example of a read step:

```powershell
.\scripts\controme-get.ps1 -Path "get/json/v1/1/room_details/" -OutFile "temp\rd_before.json"
```

Rules for commands:

- Only `get/json/v1/…` and `set/json/v1/…`, with trailing slash. Never the internal `/api/v1/…`.
- Never put credentials in a command. The script asks for them (password hidden) or reads them
  from a vault. `-Prompt` forces the question, e.g. for a test with a wrong password.
- Use a new, neutral file name per step (`rd_before.json`): `compare_live.py` prints file names.
  Do not use `-Force`; an existing file stops the script and protects earlier results.
- Unexpected status, HTML instead of JSON or a `curl.exe` error: stop, do not retry blindly.

## Write tests

Only when no read test can answer the question, and only with a **harmless value**: the current
value again, offset 0 (= remove), or the smallest and shortest change that shows the effect.
Parameters come from skill `controme-api` (official docs), never from a guess. Always address one
room. `temperaturszenen/` without `room_id` and `rooms/` without a room ID act on **all rooms**;
do not use these forms.

Order:

1. **Query before** – save the state (`temp\rd_before.json`). Abort if the room is not in a normal
   state (temporary mode, open window, an API offset other than 0).
2. **Write** the harmless value with `-Write`. The script shows the request and sends it only after
   the answer `ja`.
3. *Optional:* **query during** – only if the effect itself is the question.
4. **Reset** to the original state.
5. **Query after** (`temp\rd_after.json`).
6. **Compare** before and after with `compare_live.py`.

The plan must contain the complete reset command before the write step is run. If the reset value
is only known from step 1, use a clear placeholder and say which key to read it from; the
maintainer fills it in locally. If no reset command exists, do not plan the test.

**Once the write step was sent, an abort never skips the reset:** run the reset and the query
after, then stop. This also applies if the write reported an error or a timeout, because it may
have taken effect. If the reset fails, the maintainer restores the state in the Controme UI.

Example (room offset, `<ROOM>` is the room ID):

```powershell
.\scripts\controme-get.ps1 -Write -Path "set/json/v1/1/roomoffset/<ROOM>/" -Field @{ offset = '1.00'; offset_name = 'live_test' } -OutFile "temp\offset_write.txt"
.\scripts\controme-get.ps1 -Write -Path "set/json/v1/1/roomoffset/<ROOM>/" -Field @{ offset = '0.00'; offset_name = 'live_test' } -OutFile "temp\offset_reset.txt"
```

Expected: status 200, empty `text/html` body (fixtures `write/roomoffset_ok.txt`). After the reset
`offsets["api"]` keeps the key `"raum"` with `0.0`; that is not a failed reset. API offsets live
only 10 minutes, so a "during" query must follow promptly.

## Compare and share

```powershell
python .\scripts\compare_live.py "temp\rd_before.json" "temp\rd_after.json"
```

The first file is the reference. The output shows whether the files are identical, the paths of
the differences and changed numbers; texts only as "Text unterschiedlich".

- **The output of `compare_live.py` is enough for the chat.** Never paste or upload raw responses,
  header files or anything else from `temp`.
- From `controme-get.ps1` report only the lines `Status`, `Typ` and `Größe`. Its other output can
  contain the address (`-Write`) and local paths.
- Keys that look like field names are printed in clear text. No recorded fixture has a name as
  key, but for responses of unknown shape (`vtr/`, `wetter_pro/` with data) the maintainer reads
  the output before sharing it.
- Measurements and timestamps always differ between two queries. Name the keys that must
  **not** differ (e.g. `setpoint`, `offsets`, `isTemporaryMode`).
- At most 60 differences are listed per file. If the output ends with `... und <n> weitere`, the
  missing lines may hide a relevant change: the comparison proves nothing about them.

## New fixtures

Usually not needed: a dated finding is enough. If a recording is required, it goes through
`pseudonymize.py`, which exists only on the maintainer's PC together with its mapping (real →
pseudonym).

**Blocked while the mapping is missing:** without it new recordings would not match the existing
pseudonyms. Then record no new fixtures. Claude does not rebuild the script or the mapping and
does not pseudonymize by hand. Ask the maintainer whether the mapping is available before a plan
includes a fixture.

## Record the findings

- Result **with date** in skill `controme-api`, at the endpoint or quirk concerned: what was
  tested, on which kind of system, what was observed, what stays open. Add "not recorded as
  fixture" if so. Strike through refuted statements and mark them as refuted.
- New fixtures in `tests/fixtures/README.md` (file, endpoint, scenario, date).
- Update the list of open assumptions in `.claude/agents/api-expert.md` if one is settled.
- These files are shared: sync them afterwards (skill `shared-sync`).
- The maintainer deletes the files in `temp` once the findings are recorded.

## Plan template

Write the plan in the maintainer's language (German); translate the headings. Leave out the write
steps for a read-only test.

````markdown
# Live-test plan: <topic>

- Date/time: <agreed with the maintainer | DRAFT, no appointment yet>
- Question: <assumption to be proven, with file:line or skill section>
- Type: <read-only | write test, room <ROOM>, harmless value <value>>
- Must not differ afterwards: <keys>

## Prerequisites
- [ ] Appointment confirmed, first PC, PowerShell in the root of the aiocontrome checkout
- [ ] `$env:CONTROME_IP` is set in this window
- [ ] Folder `temp` exists, file names of this plan are not in use yet
- [ ] Write test: nothing else writes to the room, reset command (step 3) is complete

## Steps

### 1. Query before
- Purpose: <…>
- Command:
  ```powershell
  .\scripts\controme-get.ps1 -Path "get/json/v1/1/<endpoint>/" -OutFile "temp\<name>_before.json"
  ```
- Expected: <status, type, size; proven by … | assumption>
- Abort if: <condition> → stop, nothing was changed

### 2. Write the harmless value
- Purpose: <…>
- Command:
  ```powershell
  .\scripts\controme-get.ps1 -Write -Path "set/json/v1/1/<endpoint>/<ROOM>/" -Field @{ <field> = '<value>' } -OutFile "temp\<name>_write.txt"
  ```
- Expected: <…>
- Abort if: <condition> → continue with step 3 (reset), then 4 and 5, then stop

### 3. Reset
- Purpose: restore the original state
- Command:
  ```powershell
  .\scripts\controme-get.ps1 -Write -Path "set/json/v1/1/<endpoint>/<ROOM>/" -Field @{ <field> = '<original value>' } -OutFile "temp\<name>_reset.txt"
  ```
- Expected: <…>
- Abort if: status is not <…> → restore the state in the Controme UI, then step 4

### 4. Query after
- Purpose: record the state after the reset
- Command:
  ```powershell
  .\scripts\controme-get.ps1 -Path "get/json/v1/1/<endpoint>/" -OutFile "temp\<name>_after.json"
  ```
- Expected: <as step 1>
- Abort if: <condition> → check the room in the Controme UI

### 5. Compare
- Purpose: show that nothing was changed permanently
- Command:
  ```powershell
  python .\scripts\compare_live.py "temp\<name>_before.json" "temp\<name>_after.json"
  ```
- Expected: only measurements and timestamps differ
- Abort if: a key from "Must not differ afterwards" is listed → check the room in the Controme UI

## Please report
- Per step: `Status`, `Typ`, `Größe`
- The output of step 5

## Result (after the test)
- <date>: <finding> → recorded in <skill controme-api section | tests/fixtures/README.md>
````
