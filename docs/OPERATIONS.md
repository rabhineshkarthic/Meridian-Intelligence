# Meridian Intelligence operations

Commands run from `backend/` unless stated. Nothing here uploads data anywhere.

## Before every release

1. `.venv/bin/python -m pytest -q tests` (all must pass) and, from the project root, `npm run typecheck && npm test`.
2. `.venv/bin/python -m eval.validation` (offline, synthetic scenarios: every check must pass) and `.venv/bin/python -m eval.retrieval_bench --holdout --sizes 25,100`.
3. Build the frontend into a **new** folder, never one a running app serves: `npx vite build --outDir dist-team-<date> --emptyOutDir`.
   (`dist` is served by the demo on :8787 and `dist-team-otp` by the team app on :8788.)
4. Back up: `.venv/bin/python scripts/backup.py backup`, then `scripts/backup.py restore-test <folder>`.
5. Rehearse the team migration on a copy: `scripts/staging_team.py prepare`, `migrate`, `rollback --old-code backups/deploy-sendfail-fix-20261105-154543/code-backend`.

## Team app cutover to the modular workflow (needs the owner's approval)

The team app runs `python -m app.demo_gateway --mode friends --port 8788` from `backend/` and serves `dist-team-otp`.

1. Steps 1–5 above, the same day.
2. Announce a short interruption; wait until no analysis is running (`scripts/healthcheck.py` shows no stuck runs).
3. Stop the team app (only that process, PID shown by `lsof -i :8788`); the tunnel can stay up (it will show an error page for a minute).
4. Back up again (`scripts/backup.py backup`) and note the folder.
5. Start it with the new frontend and the workflow switch:
   `SKIP_BUILD=1 MERIDIAN_FRIENDS_DIST="$PWD/../dist-team-<date>" MERIDIAN_EMAIL_OTP=true MERIDIAN_TRUST_LOCAL_PROXY=true MERIDIAN_TEAM_WORKFLOW=true scripts/run_friends.sh`
   (`run_friends.sh` passes `MERIDIAN_TEAM_WORKFLOW` through, default `false`; without it the team app stays single-pass).
   On start-up the database gains the `run_tasks`, `workflow_auth` and `corrections` tables and two columns (additive only).
6. Verify: sign in, open the existing cocoa project and its review decisions, run a free workflow plan, check `/api/config` shows `"analysisMode": "workflow"`,
   and `scripts/healthcheck.py` reports nothing. The first paid workflow run needs its own approval in the app.

### Rollback

- **Fast (keep data):** stop the app and start it as before (without `MERIDIAN_TEAM_WORKFLOW`, with `dist-team-otp`). The migrated
  database works with earlier code (rehearsed: the code of 5 November reads every project of a migrated copy). Workflow runs created
  after the cutover remain stored; earlier code shows them less completely.
- **Full:** stop the app; put back the exact code the team app ran before the cutover
  (`mv backend/app backend/app.workflow && cp -R backend/backups/deploy-sendfail-fix-20261105-154543/code-backend/app backend/app`);
  if data must also go back, copy `team.sqlite3` from the pre-cutover backup to `backend/friends_data/meridian.sqlite3` (remove its `-wal`/`-shm`
  files first); start as before (without `MERIDIAN_TEAM_WORKFLOW`, with `dist-team-otp`). Anything created after the cutover is lost if the data is restored.
  Note: `backend/app` is shared with the local app, so restart :8001 only after moving `app.workflow` back.

## Meridian Intelligence release (17 November 2026): layout, cutover and rollback

- **Release code** runs from `~/Documents/Meridian-release` (a frozen copy of `~/Documents/Meridian-dev`, where development
  happens with its own data and no API key). **Data stays** in `~/Documents/AI-Intelligence-Platform/backend/friends_data`;
  the local app on :8001 and the demo on :8787 keep running from `~/Documents/AI-Intelligence-Platform` unchanged.
- Start (from `Meridian-release/`), with the team data, the local app's ledger and the shared spending lock of the original folder:
  `SKIP_BUILD=1 MERIDIAN_FRIENDS_DIST="$PWD/dist-team-20261117" MERIDIAN_FRIENDS_DATA=<orig>/backend/friends_data MERIDIAN_PEER_LEDGER=<orig>/backend/data/meridian.sqlite3 MERIDIAN_SPEND_LOCK=<orig>/backend/.meridian-spend.lock MERIDIAN_EMAIL_OTP=true MERIDIAN_TRUST_LOCAL_PROXY=true MERIDIAN_TEAM_WORKFLOW=true nohup backend/scripts/run_friends.sh`
  (`<orig>` = `~/Documents/AI-Intelligence-Platform`). Without the peer ledger and the shared lock, the $5 overall safeguard would not see the local app's spending.
- The upgrade adds one table (`synthesis_sources`); nothing existing changes. No limit on the number of analyses
  (`MERIDIAN_FRIENDS_ANALYSES_PER_USER` unset); the $0.33 cap, $1 team budget and $5 safeguard are unchanged.
- **Rollback (keep data):** stop the release app (`lsof -i :8788`), then from `~/Documents/AI-Intelligence-Platform`:
  `SKIP_BUILD=1 MERIDIAN_FRIENDS_DIST="$PWD/dist-team-20261114" MERIDIAN_EMAIL_OTP=true MERIDIAN_TRUST_LOCAL_PROXY=true MERIDIAN_TEAM_WORKFLOW=true nohup backend/scripts/run_friends.sh`.
  The 14 November code reads the upgraded database (rehearsed). Grand Synthesis runs then show as ordinary analyses; the per-member count of five applies again.
- **Project picker update (17 Nov 2026, git e65dd2d, bundle `dist-team-20261117c`):** to return to the previous release interface, restart the
  release app as above with `MERIDIAN_FRIENDS_DIST="$PWD/dist-team-20261117b"` (git 3a2cb0b). No data change is involved; the pre-deploy backup is
  `backups/auto/marketradar-20261117T155830Z` (with `team-fingerprint.json`).
- **Consolidated workspaces (17 Nov 2026, git 6b5ee01, bundle `dist-team-20261117d`):** Combine Analyses can combine analyses saved in separate
  projects ("Combine analyses from matching projects"). A workspace project receives copies of their documents (once per SHA-256) and links the
  analyses (table `workspace_links`; the originals are never changed). Starbucks workspace: SBT-07 `p_656d1ca958` (5 linked analyses, 18 documents),
  created after backup `backups/auto/marketradar-20261117T164437Z`. Rollback of the interface: restart with `dist-team-20261117c`; the workspace can
  be removed with Delete Project (administrator) without touching the five original projects.
- **Full rollback (data too):** additionally restore `team.sqlite3` from the pre-cutover backup folder noted in the deployment report.

## Backups

- `scripts/backup.py backup [--dest DIR] [--keep 14]`: both databases (SQLite online backup, consistent while the apps run), uploads and archives,
  with a SHA-256 manifest. `verify DIR` re-checks checksums and integrity; `restore-test DIR` restores into a temporary folder and reads every project.
- Daily schedule: `scripts/install_backup_schedule.sh` (installs a launchd job; not installed by default).
- **Off-machine copies are not set up.** Everything is on this Mac. Options, all requiring your decision: an external drive
  (`BACKUP_DEST=/Volumes/<drive>/marketradar-backups scripts/install_backup_schedule.sh`), or an encrypted backup tool such as restic
  to a storage provider you choose. Backups contain private research documents and member emails: encrypt anything that leaves this machine.

## Monitoring and logs

- `scripts/healthcheck.py --ports 8788,8001`: services, database checks, stuck runs, uncertain billing, budget headroom, disk, last backup age, configuration.
- Errors and warnings: `<data dir>/logs/marketradar.log` (rotated, keys, codes and email addresses redacted).
- Spending: `scripts/usage_report.py` (both ledgers, by month and by member). The $5 overall safeguard covers both apps.

## Retention

`scripts/retention.py` (dry run) lists expired sessions, old sign-in records and surplus backups; `--apply` removes only those, never research data.
Run `--apply` on the team database only while the team app is stopped and after a backup.

## Real-industry validation (two further analyses)

1. Create a project in the team or local app, upload 12–25 documents with publisher and region set, write the research question.
2. `.venv/bin/python -m eval.real_analysis prepare --db <database> --project <id> --question "<question>" --out key.json` (free):
   check the plan, maximum cost and unused relevant documents; fill `key.json` with the facts a good analysis must contain.
3. Run the analysis in the app (paid: approve the shown maximum).
4. `.venv/bin/python -m eval.real_analysis score --db <database> --run <run id> --key key.json`; then complete analyst review in the app.

## Capacity

The limit stays at 25 documents per project. Offline measurements (`eval/retrieval_bench.py`) show stable retrieval up to 200 documents,
but AI output quality above 25 documents has not been validated with real runs.
