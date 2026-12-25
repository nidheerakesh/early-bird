# Task list

Each feature has its own branch and may touch only the files listed for it. The shared files in [docs/building.md](docs/building.md) belong to nobody and change only on `main`. Before a branch is merged, its changed files are checked against this list.

Status: ○ not started, ✱ in progress, ✓ merged

| # | Feature | Branch | Status |
| --- | --- | --- | --- |
| 0 | Base: database, data isolation, API outline, app shell | `main` | ✓ |
| 1 | Accounts, profile and resumes | `feature/accounts` | ✓ |
| 2 | Openings list and eligibility | `feature/openings` | ✓ |
| 3 | Daily scan | `feature/scanner` | ✓ |
| 4 | Application tracking | `feature/tracking` | ✓ |
| 5 | Morning email and alert mailbox | `feature/email` | ✓ |
| 6 | Desktop app: sign-in, offline copy, packaging | `feature/desktop-shell` | ✓ |
| 7 | Desktop screens: openings and applications | `feature/desktop-lists` | ✓ |
| 8 | Desktop screens: profile, settings and admin | `feature/desktop-account` | ✓ |
| 9 | Chrome extension for easy apply | `feature/extension` | ✓ |
| 10 | Server setup, backups, automated checks and guides | `feature/deploy` | ✓ |
| 11 | Everything working together | `main` | ○ |

## 1. Accounts, profile and resumes

**May touch:** `server/app/accounts/**`, `server/tests/test_accounts*.py`, `server/tests/test_profile*.py`

- [x] Sign-up limited to the college domain, with an emailed code, consent and password reset
- [x] Sign-in with the college or verified personal email, sessions that can be ended, rate limits
- [x] Profile, and encrypted resumes checked by type and size
- [x] Export everything, delete everything, privacy policy text
- [x] Admins can make other users admins, and see nothing private

## 2. Openings list and eligibility

**May touch:** `server/app/openings/**` except `drafts.py`, `server/tests/test_openings*.py`

- [x] Saving: duplicates merged, changes updated, missing ones closed, admin corrections kept
- [x] Only India or remote, only the listed fields, no senior roles
- [x] Filters, sorting, eligibility per user with a reason, "Show all"
- [x] Sources added and edited by admins, suggested by users
- [x] Openings for the morning email

## 3. Daily scan

**May touch:** `server/app/scanner/**`, `server/tests/test_scan*.py`, `server/tests/samples/scan/**`

- [x] Polite reader: robots.txt every run, request spacing, size and time limits
- [x] Readers for the 10 starting sources
- [x] Readers for JSearch, Adzuna, Kaggle, Codeforces, MLH and Devfolio, with their limits
- [x] A failed source keeps its openings, a blocked one is paused
- [x] Scan history and manual scan for admins

## 4. Application tracking

**May touch:** `server/app/tracking/**`, `server/tests/test_tracking*.py`

- [x] Track an opening, add by hand, edit, delete, with separate stages for hackathons
- [x] Full status history, "No response" after 30 quiet days
- [x] CSV template and import that never adds the same row twice
- [x] Submissions recorded from the extension
- [x] Email draft with the resume attached

## 5. Morning email and alert mailbox

**May touch:** `server/app/digest/**`, `server/app/alerts/**`, `server/tests/test_digest*.py`, `server/tests/test_alerts*.py`, `server/tests/samples/alerts/**`

- [x] One opt-in digest per person and day, and messages to the admin about failed scans
- [x] A private forwarding address per user, with Gmail's confirmation shown in the app
- [x] Alert emails from LinkedIn, Naukri, Internshala, Devpost and Unstop become private openings
- [x] Only known senders accepted, emails deleted after reading

## 6. Desktop app: sign-in, offline copy, packaging

**May touch:** `desktop/src-tauri/**`, `desktop/src/app/**`, `desktop/src/lib/bridge/tauri.ts`

- [x] Server address on first launch, HTTPS only
- [x] Sign-up, sign-in, email code and password reset screens
- [x] Sign-in token in the system keyring, offline copy in SQLite
- [x] Navigation, offline banner, deadline alerts 3 days and 1 day before
- [x] .deb and AppImage

## 7. Desktop screens: openings and applications

**May touch:** `desktop/src/screens/openings/**`, `desktop/src/screens/applications/**`

- [x] Openings list, filters, details, "Show all", Unpaid and Expected labels
- [x] Save or mark as applied from an opening
- [x] Applications list, history, manual add, CSV import, email draft
- [x] Both lists readable offline

## 8. Desktop screens: profile, settings and admin

**May touch:** `desktop/src/screens/profile/**`, `desktop/src/screens/settings/**`, `desktop/src/screens/admin/**`

- [x] Profile and saved answers, resumes
- [x] Theme, morning email, personal email, password, signed-in devices, export and delete
- [x] Guide for forwarding job alerts
- [x] Admin: sources, suggestions, corrections, scan history, users

## 9. Chrome extension for easy apply

**May touch:** `extension/**`

- [x] Signs in to the user's own server
- [x] Fills Greenhouse, Lever and Google Forms, highlights what is missing or uncertain
- [x] Attaches the chosen resume, or asks the user to
- [x] Never submits, records the application only after the user confirms
- [x] Off on linkedin.com, tested on made-up local forms

## 10. Server setup, backups, automated checks and guides

**May touch:** `deploy/**`, `.github/**`, `README.md`, `docs/**` except `building.md`

- [x] Docker Compose for a 1 GB server, with HTTPS
- [x] Nightly encrypted backup kept elsewhere, and a tested restore
- [x] Checks on every push that need no secrets
- [x] Guides: server on Azure, installing the app, adding sources, releases

## 11. Everything working together

- [ ] Sign up, scan, save, apply and track, on the real server, app and extension
- [ ] Two users side by side, neither seeing the other's data
- [ ] Offline start with the last synced lists
- [ ] Memory use of the server against its 1 GB
- [ ] Security review
