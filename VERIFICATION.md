# Verification report — 2026-11-26

## Executed in the build workspace

| Check | Observed result |
|---|---|
| Python | 3.13.18 |
| Virtual environment | `workspace/instagram-automation/venv/` created; yt-dlp installed |
| yt-dlp | 2026.11.23 |
| ffmpeg | 7.1.5; actual encoding exercised |
| ffprobe | 7.1.5; actual metadata probes exercised |
| Offline suite | **44 passed in 34.16s** (updated Instagram + YouTube suite) |
| Python compile check | All eleven application/setup modules passed |
| Synthetic HD input | 1080×1920, 30fps, 4.000s, with audio |
| Actual trimmed output | 1080×1920, **3.500s**, with audio |
| Actual difference | **0.500s** |
| Cover | Created; timestamp 1.000s; nonempty JPEG |
| Ready metadata | All seven requested fields present; additional hashes/resolution included |
| Disabled watcher | Exited successfully with `DISABLED`; no credentials needed |
| Operational queue | `[]` |

Synthetic-only evidence lives under `verification/`. The test URL contains `LOCAL_TEST_ONLY`; it is a label, **not a real Instagram reel**, and was never downloaded from Instagram or posted. The processor used the original-file fallback. Evidence JSON contains the build machine's absolute paths; rerun the test to generate paths for another machine.

## Offline tests cover

Real ffmpeg HD processing; refusal at 0.5s/0.6s; no invented caption; explicitly empty caption; cover fallback for a subsecond trimmed clip; Instagram-only extraction and case preservation; message/chat dedupe; authorization; callback-only queuing; wrong/replayed preview rejection; no downloader retries; no post without callback; decline latest-post lookup; single-use fresh approval; changed-caption invalidation; expiry; crash/timeout fail-closed behavior; live-Reel verification requirement; no acceptance of feed-only result; blocked FIFO; stale reconciliation invalidation; token-bearing exception sanitization; disabled-by-default operation.

**Telegram/CLI/adapter behavior in these tests is mocked.** They validate the application's state machine, not real external account connectivity or an actual platform approval card.

## Not executed — cannot honestly call this live end-to-end verified

- Repository creation/push on GitHub: no supported connected GitHub tool in this session. A downloadable repository archive is supplied instead.
- Bot identity lookup or real Telegram link delivery: token was not supplied, requested in chat, or invented.
- GitHub schedule creation in an actual repository: workflow file created locally; variable gate defaults disabled. No remote schedule is active.
- Actual installed Instagram CLI contract/native approval: `instagram-cli` was absent in this workspace. Your assertion that it exists elsewhere does not expose it here.
- Real latest-posts / live-verification adapters: must be implemented against that actual CLI; no fake adapter is shipped.
- Live Reel download from Telegram queue, owner approval, posting or live permalink: not attempted.

## Current requested report

- **Bot name:** not connected / not checked.
- **Watcher:** disabled; workflow file supplied, not deployed.
- **Queue:** empty.
- **Live post link:** none; no live post made.

Follow the acceptance checklist in README.md after securely configuring your runner. Do not mark external acceptance checks as passed until they actually happen.


## Instagram + YouTube extension — same build date

User selected **Public YouTube uploads** and **no filter; only 0.5s trim**. Fixed handle: `@Snakeva_blog`; actual channel ID is deliberately not guessed and will be resolved/verified with OAuth.

Added real YouTube Data API transport (OAuth refresh, authorized-channel/handle match, streamed resumable initiation/upload, exact video-ID public/processed verification, recent uploads), cross-platform destination state, both-destination approval preview, old-card invalidation, and a trusted-desktop OAuth-to-GitHub-Secrets setup helper.

Updated local suite: **44 tests passed in 34.16s**. New cases include no approval/no upload; immutable channel/visibility; successful dual submission state; partial-success preservation; uncertain upload no retry; verification-only repeated reads; skipping already-posted Instagram in a new remaining plan; exact caption-derived title; no silent title truncation; refusal of landscape/over-180s Shorts input without unauthorized crop/trim; refusal to requeue attempted destinations; subprocess credential stripping; wrong OAuth channel; no private-as-public verification; actual uploader's HTTP transport mocked to check streamed byte count/Public metadata; credential-bearing API errors sanitized. No real tokens were used in tests.

The real browser OAuth setup flow was **not executed**. Google/YouTube upload transport was mocked; no real public upload, channel lookup, Content ID check or Shorts classification was verified. Instagram dependencies remain pending as documented above. Public video API state is not a copyright-clearance guarantee.

Current YouTube state: **not connected; no upload; no live URL**. Watcher still disabled and operational queue still empty.
