# APHRA

[![Live demo](https://img.shields.io/badge/demo-live-f04050)](https://gabrielyip1673.github.io/APHRA/)

A personal job-application tracker and outreach log. **[Try the live demo →](https://gabrielyip1673.github.io/APHRA/)**

> All data is stored in your browser's `localStorage` — nothing is uploaded anywhere. Open the demo, log a fake job or two, refresh, and your data is still there. Each visitor has their own private copy.

Single-page web app — one `index.html` file (HTML + CSS + vanilla JS, no framework, no build step) served by a tiny Python static-file server. All data persists in `localStorage`.

## Features

**Jobs tab** — a sortable, filterable, inline-editable table of every application:
- Title, company, cycle, source, location, pay, field, link, interview date/time
- Status flags: applied, progress, interview, rejected, expired
- Favorite / star, freeze-pane on the first three columns
- Import/export to JSON, autocomplete on company/source/location/field

**Messages tab** — track DMs and cold outreach as conversation threads:
- iMessage-style bubble layout: your messages on the right (blue), theirs on the left (gray)
- Conversations auto-sort by who replied last: "Their Move" floats to the top, "Waiting On Them" sinks, terminal statuses (ghosted / dead / complete) drop to "Dormant"
- Each conversation has a **purpose**: linked to a Job, Company, Cold outreach, Referral request, or Networking
- Status pill cycles through `sent → replied → scheduled → complete → ghosted → dead`
- The whole interaction (sidebar row + thread pane) recolors by status
- Composer supports bulleted lists (Word-style: `⌘+.` to toggle, Enter to continue, empty line exits)

## Running

```bash
python3 server.py
```

Then open <http://localhost:3001>.

On macOS, the included `com.gabriel.aphra.plist` LaunchAgent (not in this repo) can auto-start the server on login.

## Stack

- **Frontend:** vanilla HTML/CSS/JS in `index.html`
- **Backend:** `server.py` — `http.server.SimpleHTTPRequestHandler` on port 3001
- **Storage:** browser `localStorage` (keys: `aphra_jobs_v1`, `aphra_messages_v1`, `aphra_view`)
- **Optional seed:** `jobs.json` (gitignored; loaded on first run if present)

## File layout

```
APHRA/
├── index.html   # entire app
├── server.py    # 13-line static server
├── jobs.json    # (gitignored) optional seed data
└── README.md
```
