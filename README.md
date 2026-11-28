# Instagram + YouTube Shorts Automation

This project prepares Instagram Reels for review, then can publish an approved video to Instagram and YouTube. Telegram is used to submit links and approve each prepared item.

> **Important:** The automation is disabled by default. Offline preparation and tests do not mean that Instagram or YouTube is connected or that live publishing has been tested. Do not enable the watcher until every setup and account-verification step below is complete.
>
> The supplied source package is configured for Instagram `@wb_themes` and YouTube `@Snakeva_blog`; YouTube visibility is Public. Confirm these are the intended destinations before enabling live publishing.

## What it does

1. An allowlisted Telegram user sends an Instagram Reel link to the bot.
2. The watcher queues the link, downloads the video, and prepares a preview. Processing removes only the final 0.5 seconds; it does not add filters, crop, change speed, or add music.
3. Telegram shows the prepared video, caption, destination accounts, YouTube title, and visibility setting.
4. An authorized user approves that specific item. The automation submits to Instagram, verifies the Reel, then submits to YouTube and verifies the video before sending the live links.

The two platforms are published sequentially, not as one atomic transaction. If a submission has an uncertain result, the automation stops rather than blindly retrying and risking a duplicate.

## What you need

### Accounts and services

- A **private GitHub repository** with Actions enabled.
- A **persistent, trusted Linux self-hosted GitHub Actions runner**, registered with the labels `self-hosted`, `linux`, and `ig-reels`. The workflow stores its queue and media outside the checkout, so the runner must keep its home directory and state between runs.
- A Telegram bot created through **BotFather**, plus the numeric Telegram chat ID(s) and user ID(s) allowed to submit and approve items.
- Access to the Instagram account you intend to publish to, with an authenticated `instagram-cli` installed on the runner.
- A Google Cloud project with **YouTube Data API v3** enabled, an OAuth Desktop client, and permission to upload to the intended YouTube channel.
- A trusted desktop with an interactive browser and GitHub CLI (`gh`) for the one-time YouTube OAuth setup.

### Runner software

- Python **3.10 or later** and Python `venv` support.
- `ffmpeg` and `ffprobe`, with an FFmpeg build that includes `libx264`.
- The authenticated `instagram-cli` executable on `PATH`.
- Network access to GitHub Actions, Telegram, Instagram, Google OAuth, and the YouTube Data API.

Python packages are installed from the project manifests:

- Runtime: `yt-dlp` (pinned in `requirements.txt`).
- Development/tests: runtime dependencies plus `pytest` (pinned in `requirements-dev.txt`).

## Get the project files ready

The source files belong at the root of your private repository. If you received only the supplied ZIP, extract the contents of its `instagram-automation/` directory into the repository root before following the setup steps. Preserve hidden files, especially `.github/workflows/`; do not extract the project into an extra nested folder. In this repository, the source files are already at the root.

The resulting repository root should contain files such as:

```text
.github/workflows/ig-reel-automation-watcher.yml
bootstrap.sh
watcher.py
process_video.py
crosspost.py
youtube_api.py
youtube_oauth_setup.py
requirements.txt
requirements-dev.txt
```

Do not upload a virtual environment (`venv/`) from another machine. The setup script creates a local one.

## Set up the runner and run offline checks

On the self-hosted runner, from the project root:

```bash
bash bootstrap.sh
```

This creates the virtual environment and local working directories, installs the development dependencies, runs the offline tests, and prints the automation status. It does **not** connect accounts or publish a post.

The watcher workflow runs on a best-effort 10-minute schedule and can also be started manually. GitHub scheduled runs are not a guaranteed pickup-time service.

## Configure GitHub Actions

In the private repository, open **Settings → Secrets and variables → Actions**. Add the following as **repository secrets**:

| Secret | Purpose |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Authenticates the Telegram bot |
| `YOUTUBE_CLIENT_ID` | Google OAuth Desktop client ID |
| `YOUTUBE_CLIENT_SECRET` | Google OAuth Desktop client secret |
| `YOUTUBE_REFRESH_TOKEN` | Long-lived OAuth refresh credential for the intended YouTube channel |

Add these as **repository variables** (not secrets):

| Variable | Purpose |
|---|---|
| `WATCHER_ENABLED` | Keep `false` or unset during setup; set to `true` only after all checks pass |
| `TELEGRAM_ALLOWED_CHAT_IDS` | Comma-separated numeric chat IDs permitted to interact with the bot |
| `TELEGRAM_ALLOWED_USER_IDS` | Comma-separated numeric user IDs permitted to interact with the bot |
| `INSTAGRAM_CLI_CONTRACT_CONFIRMED` | Set to `true` only after validating the installed CLI's command, account, Reel behavior, and native approval behavior |
| `IG_LATEST_COMMAND_JSON` | JSON array for a real, trusted Instagram recent-posts adapter |
| `IG_VERIFY_COMMAND_JSON` | JSON array for a real, trusted adapter that verifies the newly published Reel |

The two Instagram adapter variables must refer to actual executable commands on the runner. They are not included as fake/example implementations. The verifier must uniquely confirm the new Reel, account, media type, and permalink; a successful command exit alone is not proof of publication.

Keep all credentials in GitHub's secure secret-entry UI or another approved secret manager. **Do not** put tokens in this README, source code, chat messages, `.env` files, command-line arguments, workflow files, or logs. Do not paste credentials here.

## Connect Telegram

1. Create a bot with BotFather and add its token as `TELEGRAM_BOT_TOKEN`.
2. Determine the approved numeric chat and user IDs using a trusted local method.
3. Set `TELEGRAM_ALLOWED_CHAT_IDS` and `TELEGRAM_ALLOWED_USER_IDS`.
4. The bot uses polling, not webhooks. If Telegram reports an existing webhook, the poller stops; review and remove that webhook yourself if appropriate.

Both chat ID and user ID are checked. A Telegram username alone is not an authorization control.

## Connect Instagram

The runner needs the real authenticated `instagram-cli` integration for the intended account. Before enabling the watcher, verify locally that the installed CLI:

- Is authenticated to the intended Instagram account.
- Supports the exact publish arguments and media paths used by this project.
- Publishes a Reel (not merely a feed post).
- Preserves any native approval prompt; this project does not add an approval bypass.
- Can be used with the recent-posts and live-Reel verification adapters configured above.

The project’s Telegram approval is an additional per-item confirmation; it does not replace an approval step required by the Instagram CLI.

## Connect YouTube

1. In Google Cloud, enable **YouTube Data API v3** and configure the OAuth consent screen.
2. Create an OAuth client of type **Desktop app**.
3. Grant the upload and read-only scopes:
   - `https://www.googleapis.com/auth/youtube.upload`
   - `https://www.googleapis.com/auth/youtube.readonly`
4. On your trusted desktop, authenticate GitHub CLI to the private repository and run the project's OAuth helper interactively:

   ```bash
   python3 youtube_oauth_setup.py --repo YOUR_GITHUB_USERNAME/YOUR_PRIVATE_REPO
   ```

   The helper opens a browser for consent, checks the authorized channel, and provisions the YouTube secrets in GitHub. Do not run it on the Actions runner or paste OAuth values into commands, chat, or files.
5. Confirm the consent and publishing settings permit the refresh credential to remain valid. Revoked or expired access should stop publishing and require operator attention.
6. Review the channel’s audience and made-for-kids defaults in YouTube Studio; the automation does not infer that classification.

The destination channel is checked against the configured channel identity before upload. YouTube visibility is **Public**. YouTube decides final Shorts classification; the automation cannot guarantee Shorts-feed placement or upload a custom Shorts thumbnail.

## First live run

1. Confirm offline setup and tests pass.
2. Confirm Telegram allowlists, Instagram CLI behavior and both verification adapters, and YouTube OAuth/channel access.
3. Keep `WATCHER_ENABLED` false until all the above is ready.
4. Set `WATCHER_ENABLED` to `true`, then manually run `ig-reel-automation-watcher` once from the **Actions** tab.
5. Send a Reel link you own or are authorized to use to the bot.
6. Review the actual preview, caption, destination accounts, YouTube title, and Public visibility. Approve only if everything is correct.
7. Verify the resulting Instagram and YouTube links in the destination accounts.

For copyright and licensing, confirm you have the rights to publish both the video and its audio on both platforms. A trim or other edit does not grant rights or avoid copyright claims.

## Read-only connection check

Before enabling the publishing watcher, keep `WATCHER_ENABLED` unset or `false`. From the Actions tab, run **read-only-connection-check** on the `main` branch. It uses the self-hosted `ig-reels` runner and configured GitHub Secrets to check Telegram bot authentication, YouTube OAuth/channel matching, Instagram CLI availability, and the configured recent-posts adapter. It does not publish or upload media. The Instagram adapter must be a trusted, read-only recent-posts command.

The workflow is skipped on other branches or while `WATCHER_ENABLED=true`. A successful connection check does not validate Instagram publishing or prove that a post would succeed; review the CLI contract and verifier before enabling publishing.

## Local processing commands

These commands require the project files to be extracted and `bootstrap.sh` to have completed:

```bash
# Inspect current local status
venv/bin/python status.py

# Prepare a video from a Reel URL; this command does not publish
venv/bin/python process_video.py --url https://www.instagram.com/reel/REEL_ID/
```

For a locally supplied original file, set the same persistent data directory used by the runner and provide the exact caption:

```bash
export REEL_DATA_DIR="$HOME/.local/state/instagram-automation"
venv/bin/python process_video.py \
  --url https://www.instagram.com/reel/REEL_ID/ \
  --file /secure/path/original.mp4 \
  --caption 'Your exact caption' \
  --id QUEUE_ITEM_ID
venv/bin/python operator_review.py QUEUE_ITEM_ID attach-prepared \
  --note 'Owner provided original video and exact caption'
```

Telegram attachments are not automatically downloaded, and caption replies are not silently accepted. Transfer the original file securely and use this fallback only when needed.

## Data, safety, and limitations

- The workflow keeps queue and media state under `$HOME/.local/state/instagram-automation` on the self-hosted runner. Use one persistent state directory for one bot deployment; do not run multiple deployments against the same bot with separate state.
- Approval is bound to the reviewed item and expires. The FIFO queue holds later items while an earlier one is unresolved.
- Instagram and YouTube are separate services; a partial result is possible. Uncertain submissions are not automatically repeated.
- The project does not bypass platform approvals, automate rights checks, or guarantee that a public upload will be available in every region.
- Use a dedicated runner with restricted access, protected repository changes, encrypted storage/backups, and no shell tracing or core dumps where credentials could be exposed.

## Troubleshooting and verification

- Run `venv/bin/python status.py` on the runner to inspect local status.
- Review `SECURITY.md` and `VERIFICATION.md` before connecting real accounts.
- If a publish result is uncertain, inspect the destination account and follow the operator-review guidance. Do not manually reset an attempted or uncertain destination to pending; that can create duplicates.
- Keep the watcher disabled while diagnosing setup or credential issues.
