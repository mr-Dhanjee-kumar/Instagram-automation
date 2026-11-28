# Security policy

- Never submit bot/Instagram credentials in chat, repository files, issues, shell arguments, `.env`, workflow output or recovery notes.
- Use GitHub's encrypted Actions Secret entry for the Telegram token. The workflow uses a transient environment injection, not an env file. If that violates policy, use an approved external secret provider before enabling it.
- No Instagram raw token integration is included. Authenticate the installed CLI via its supported connector.
- Never run this self-hosted workflow on an untrusted public repo or runner. Protect workflow/code changes and runner administration. Secret masking is not a substitute for trusted code.
- Secrets enter process memory during authentication. Disable core dumps and debug tracing. Audit OS backups, crash reporting, runner internals, and CLI-managed credential storage separately.
- Token-bearing urllib errors and CLI output are not logged. Python subprocesses do not inherit the Telegram/GitHub tokens.
- Persistent media, Telegram messages, approval events and queue metadata are private personal data. Restrict filesystem access, encrypt disks/backups and choose your own retention/deletion policy. Do not commit runtime queue/media.
- Only authorized owner IDs can approve. The approval covers one immutable item and fixed account. No bypass flag exists.
- Read-only latest-post and verification adapters are part of the trusted computing base. Fake adapters defeat verification and must never be installed.
- Third-party/unclear ownership: hold, ask for confirmation/evidence. Never infer ownership solely from username, or claim trimming removes copyright.
- On delivery/posting uncertainty, stop and reconcile. Never automatically reset a consumed approval or retry a submission.

## YouTube extension

- Three OAuth values are stored only as encrypted GitHub Secrets: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN. Access tokens remain transient in memory.
- `youtube_oauth_setup.py` is for an interactive trusted desktop with a local browser and authenticated gh. It uses PKCE/state, a silent local callback, and stdin secret-store writes. Never run it in a public preview/CI or modify it to print refresh tokens.
- No OAuth code/token/session URL is logged. Review trusted browser/OS/gh storage separately; platform internals cannot be guaranteed by this code.
- Channel authorization must uniquely match @Snakeva_blog, not merely any channel on the Google account. Public privacy/title/description/channel are bound to approval.
- Read-only processing verification may repeat; no attempted YouTube upload is automatically retried. Partial success never replays a successful Instagram destination.
- Old approval cards cannot authorize the newly added destination. No copyright-detection evasion or extra editing is included.
