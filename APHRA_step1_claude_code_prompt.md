# Prompt to paste into Claude Code (run inside ~/Projects/APHRA)

---

I work on APHRA, my local HTML job-application tracker in this folder
(`~/Projects/APHRA`: `index.html`, `server.py`, `jobs.json`, plus backups). A
separate Claude assistant (in Cowork) helps me analyze my job search, but it can
ONLY read files on disk — it cannot read the APHRA app's browser `localStorage`,
which is where my live job statuses actually live. I need you to build a reliable
on-disk mirror of that live data so the other assistant can read it.

## Background (please verify against the actual files before building)

- The app stores all live job data in `localStorage` under key **`aphra_jobs_v3`**,
  seeded from `jobs.json` only when localStorage is empty.
- Each job object carries these status fields: `applied`, `followedUp`, `interview`,
  `rejected`, `expired` (booleans), **`onHold`** (boolean — exists in the app via
  `data-field="onHold"` but is NOT written to `jobs.json`), plus `interviewDate` and
  `interviewTime` (strings), plus the catalog fields `id`, `title`, `company`,
  `cycle`, `source`, `location`, `locationType`, `pay`, `payType`, `field`, `link`.
- `server.py` is currently a stdlib static file server (port 3001) with no write
  endpoint, so statuses never reach disk.
- There is a fuller design already written in this folder:
  **`APHRA_local_api_build_plan.md`** — read it; it's the durable target (Option A).

## What I need (Step 1 only — do not build the whole analysis system)

Deliver a single on-disk file the other assistant can read:

**Path:** `~/Projects/APHRA/aphra-state.json`
**Format:** a JSON array of job objects, each preserving (do not drop unknown fields):
`id`, `title`, `company`, `cycle`, `source`, `location`, `locationType`, `pay`,
`payType`, `field`, `link`, `applied`, `followedUp`, `interview`, `rejected`,
`expired`, `onHold`, `interviewDate`, `interviewTime`, and add `updatedAt` (ISO8601)
when you write it. `id` must be present and stable on every entry (generate one for
any entry missing it, matching APHRA's `j-<base36 time>-<6 base36>` format).

Please do it in three parts, in this order:

1. **Don't lose my current statuses.** My real statuses live only in `localStorage`
   right now. First capture them safely: add a temporary "Export state" button to the
   app (or give me a one-line browser-console snippet) that dumps the full
   `aphra_jobs_v3` array to `~/Projects/APHRA/aphra-state.json`. Back up `jobs.json`
   first (`jobs.premigration-<timestamp>.backup.json`).

2. **Make the feed stay current.** Pick the most reliable mechanism for keeping
   `aphra-state.json` (or `jobs.json` itself) fresh whenever I change a status, and
   implement it. Preferred = the local-API approach in `APHRA_local_api_build_plan.md`
   (upgrade `server.py` to persist status changes to disk on every toggle, stdlib
   only, atomic temp-file writes, keep backups, bind 127.0.0.1). If that's too big for
   one step, implement the File System Access API auto-mirror, or at minimum leave me
   the manual export from step 1 and document exactly how/when to run it. Tell me
   which mechanism you chose and how I refresh the file going forward.

3. **Verify the feed carries real data.** After building, print a summary read from
   `aphra-state.json`: total job count, and counts of `onHold`, `applied`,
   `interview`, `expired`, `rejected` that are `true`. I want to confirm the live
   statuses (especially `onHold`) actually made it to disk.

## Constraints

- Standard library only — no new dependencies, no database.
- Do NOT break the daily job-search pipeline, which reads `jobs.json` and prepends new
  entries. If you make `jobs.json` writable from the app, use atomic writes and the
  `jobs.lock` convention from the build plan so the unattended pipeline and the app
  can't clobber each other.
- localhost only; don't bind `0.0.0.0`; no auth needed.
- Leave the `Jobs Spreadsheet .xlsx` untouched.

When you're done, confirm the exact path and schema of `aphra-state.json` so I can
hand that contract back to the Cowork assistant.
