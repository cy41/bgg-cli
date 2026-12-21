# BGG CLI reference

[Installation and sign-in](../README.md) · [简体中文](reference.zh-CN.md) / English

Run `bgg --help` for the command list or `bgg images --help` for a command’s options. These examples use the base game of [Grand Austria Hotel](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel).

| Resource | ID | Commands |
| --- | --- | --- |
| Game | `182874` | `game`, `components`, `rules`, `files`, `images` and local library commands |
| [English rules](https://boardgamegeek.com/filepage/155409/official-english-rules) | `155409` | `file`, `get` |
| [Staff and guest cards by number](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number) | `223537` | `file`, `get` |
| [Single image](https://boardgamegeek.com/image/3232424/grand-austria-hotel) | `3232424` | `images 182874 --image 3232424` |

## CLI language

The CLI defaults to English, regardless of the system language. Run `bgg language --json` to inspect `locale`, `source` and `saved`.

| Scope | Example | Effect |
| --- | --- | --- |
| One invocation | `bgg --locale zh status` | Show the connection status in Simplified Chinese |
| One shell or script | `BGG_LOCALE=en bgg status` | Override the saved preference |
| Current library | `bgg language zh` | Save Chinese for future commands |
| Switch back | `bgg language en` | Save English |
| Reset | `bgg language reset` | Clear the saved setting |

Precedence is `--locale`, then `BGG_LOCALE`, then the saved preference in `$BGG_HOME/.locale`, then English. The default library is `~/.local/share/bgg-cli/`. The flag works before or after the command. `zh-CN` also selects `zh`.

`bgg --locale zh rules 182874 --lang en` shows Chinese labels while looking for English rules. Switching languages preserves original titles, file contents, paths, JSON keys and status codes. Human-readable messages such as `error`, `hint` and `reason` follow the CLI language. Use structured fields and exit codes in scripts.

## Agent Skills

```sh
bgg setup skill --list --json
bgg setup skill claude gemini
bgg setup skill claude gemini --list
```

The first command checks all paths without changing them. The second links the bundled Skill to the selected personal directories. The third checks just those entries. With no arguments, `bgg setup skill` still targets Codex and returns `skill` in JSON. Named targets, `--list` and `--all` return a `skills` array with `agent`, `path` and `status`.

| Client | Name | Default parent of `bgg-research/` | Override |
| --- | --- | --- | --- |
| [Codex](https://developers.openai.com/codex/skills) | `codex` | `~/.codex/skills/` | `CODEX_HOME` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `claude` | `~/.claude/skills/` | `CLAUDE_CONFIG_DIR` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `gemini` | `~/.gemini/skills/` | `GEMINI_CLI_HOME` |
| [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | `copilot` | `~/.copilot/skills/` | `COPILOT_HOME` |
| [Cursor](https://cursor.com/docs/context/skills) | `cursor` | `~/.cursor/skills/` | — |
| [OpenCode](https://opencode.ai/docs/skills/) | `opencode` | `~/.config/opencode/skills/` | `XDG_CONFIG_HOME` |
| [Antigravity](https://antigravity.google/docs/skills/) | `antigravity` | `~/.gemini/config/skills/` | — |

`GEMINI_CLI_HOME` is the parent of `.gemini/`. `XDG_CONFIG_HOME` is the parent of `opencode/`. Use the same profile variables when running the installer and the assistant.

- `installed` means the entry points to this bundle. Start a new session to refresh discovery. Check `/skills` in Claude Code, `gemini skills list`, `copilot skill list` or `opencode debug skill` in a terminal. Agent settings and workspace skills can affect what the client actually loads.
- `missing` means there is no entry. Use the names above. `--all` creates paths even for clients you have not installed. Compatible clients can reuse an existing `~/.agents/skills/bgg-research` link. OpenCode can reuse Claude Code’s entry when that discovery option is enabled.
- `conflict` means another file, directory or link occupies the path. Check which installation owns it. The CLI checks all selected destinations before linking and leaves unrelated entries intact.

A client with local shell access can run the CLI from the Skill directory using `python3 -B scripts/bgg --version`. For a standalone ZIP, extract it to a permanent folder and run `python3 -B scripts/bgg setup skill claude gemini` inside `bgg-research/`. This requires no Codex or Chrome setup. Browser-only chats and remote shells cannot use the Mac’s Chrome connection directly.

## Public game data

```sh
bgg search 'Grand Austria Hotel' --exact
bgg game 182874 --via web
bgg components 182874
bgg rules 182874 --lang en --pages 3
bgg files 182874 --page 2 --pages 2 --kind cards
bgg files 182874 --match staff --pages 5
bgg file 155409
```

- `search` and `game` use headless WebKit by default. If you set `BGG_TOKEN` for an [approved application](https://boardgamegeek.com/using_the_xml_api), they prefer XML API2. Use `--via web` or `--via api` to select a source. BGG attachment downloads use your Chrome session separately.
- `--page` sets the first page. `--pages` sets how many consecutive pages to read, from 1 (default) to 5. The example above reads pages 2 and 3. If the JSON contains a nonempty `next`, continue from the page after `page`.
- `rules` and `files` accept `--lang en`, `--lang zh` or a full language name from BGG. Title-based classification can miss files. Try `files --match` with part of the title. Available kinds are `rules`, `cards`, `aid`, `errata`, `pnp`, `image` and `other`.
- Web queries rely on BGG’s English interface. Community component lists can mix editions or include both totals and individual counts. Check the rulebook for your edition before relying on materials, quantities or dimensions.

## Sign-in and attachments

```sh
bgg get 155409 --game 182874
bgg file 223537
bgg get 223537 --game 182874 --index 1 --kind cards
```

`file` and `get` also accept a BGG file page URL. `--game` checks that the attachment belongs to the game. For multiple attachments, run `file` first and pass the desired `--index` starting at 1. Check the date and language. The first entry may be an older version.

Public lookups, original photos and cache hits skip sign-in. For a live attachment download, `get` checks your Chrome session. To connect without downloading, use `bgg login`. Both commands register the native host if the connection is missing and wait for the extension to reconnect. The CLI never receives your password or cookies.

### Session recovery and background checks

**On demand, by default.** If BGG reports a guest session, the CLI silently rechecks before asking you to sign in. Extension 1.8+ can first fetch the BGG home page without opening a tab. Older extensions repeat the status check. The CLI reports verification challenges, access denials, rate limits and network errors separately.

**While idle, by request.** Run `bgg keepalive on` once to enable periodic checks, `bgg keepalive` to inspect the setting or `bgg keepalive off` to disable them. The setting applies to the Chrome connection shared by your macOS account. Running `bgg logout` in the default library pauses these checks too.

The native host (1.8+) checks the session about five seconds after enabling or connecting, then every two idle hours. BGG decides whether to renew it and for how long. Checks use the existing Chrome connection. They install no extra service, never launch Chrome and open no tabs or system alerts.

| `bgg keepalive --json` state | Meaning |
| --- | --- |
| `off` | Periodic checks are disabled |
| `waiting` | Waiting for a compatible host. An older host picks up the update on the next normal Chrome start |
| `scheduled` | Waiting for the first check |
| `active` | The last check confirmed sign-in. The expiration date is unknown |
| `deferred` | A network error delayed the check until the next interval |
| `paused` | Signed out, verification required, access denied or rate limited. Checks resume after a successful sign-in check |

Only a command that needs the session or checks it directly will prompt for sign-in. On older extensions, `--wait 0` skips the second check.

### Waiting for sign-in

Leave the command running while you complete any requested steps. It continues automatically once the extension and your BGG session are ready.

| Mode | Wait for `login` or `get` |
| --- | --- |
| Interactive terminal | Up to 180 seconds for the connection and sign-in |
| `--json` or a noninteractive shell | Up to 6 seconds for the extension to reconnect |
| `--wait SECONDS` | Override either default. Use `--wait 0` for a single check |

The wait covers connection and manual sign-in steps. It does not set the session lifetime or background check interval. The download itself can take longer.

```sh
bgg login --wait 0 --json
bgg get 155409 --game 182874 --wait 180 --json
```

Scripts receive the final JSON when the command exits. Check `next_action` for any required step and show the localized `hint` to the user. Read status results on stdout and runtime errors such as a blocked download on stderr. If the command has exited, rerun it after completing the requested step.

### Check the connection

`bgg status --json` checks the current session without opening a tab. `bgg logout` pauses web access for this library and leaves your BGG sign-in intact in Chrome. After an explicit logout, only `bgg login` restores access.

| `session` or hint | What to do |
| --- | --- |
| `signed_in` | The extension is ready when `mode=background` and `extension_version` is at least `1.4.0`. BGG still controls access to each file |
| `guest` | [Sign in to BGG](https://boardgamegeek.com/login) in the Chrome profile with the extension enabled |
| `verification_required` | Complete any verification BGG requests in that profile |
| `unavailable` | Open a regular Chrome 116+ window. Enable the extension or load the folder shown by the CLI at `chrome://extensions` under **Developer mode → Load unpacked** |
| `disconnected` | Run `bgg login` to reconnect this library |
| Reload prompt | Reload the existing extension at `chrome://extensions` |

For manual registration or to check the extension folder, run `bgg setup chrome` from the original installation. If another installation owns the registration, the CLI leaves it unchanged. If you see `next_action=open_window`, open a regular Chrome window and repeat the download.

Only a live BGG attachment download needs a temporary inactive tab in an existing regular Chrome window. The extension closes it when finished. If you select it, move it to another window or navigate away, the extension stops and leaves the tab open. Pause requests if BGG denies access or rate-limits you. HTTP 403 alone does not establish that your session expired.

If the file page times out before a download link appears and the extension confirms cleanup, BGG CLI tries that page once more. It never retries a transfer that has started, a verification request, a denial or a tab you took over.

### Network or cache

`get` reuses a single matching copy after verifying its SHA-256 digest. Use `--refresh` to require a fresh download and report an error if it fails. Check the result with `--json`.

| Fields | Meaning |
| --- | --- |
| `via=chrome-extension` and `cached=false` | Chrome downloaded the attachment. `duplicate=true` means the library already held identical content |
| `via=cache` and `cached=true` | The CLI reused a local copy |
| `via=webkit` or `via=xmlapi2` | The query used a public web page or XML API2 |
| `via=https` | `fetch` downloaded a public file from a direct link |

## Offline search and card lists

```sh
bgg list 182874 --kind rules
bgg find 182874 'Guest cards' --source bd8876eaa18c --json
bgg find 182874 'staff' --kind cards --ocr --limit 20
```

`--source` takes a unique SHA-256 prefix from `list`. The example refers to the [English rulebook](https://boardgamegeek.com/filepage/155409/official-english-rules). Page 2 lists 56 guest cards. Substitute your local digest if you have a different copy.

`find` keeps physical PDF page numbers and treats UTF-8 tables and text files as one page each. It returns 10 hits by default, up to 500 with `--limit`. `--ocr` uses Apple Vision locally for PDF pages without text and for PNG and JPEG images. OCR results have a separate cache. In scripts, inspect `skipped`, `truncated` and each hit’s `ocr` flag. Double-check numbers and icons.

For local files, substitute your paths and card number column header.

```sh
bgg add 182874 ./guests.tsv --kind cards --edition 'Base game'
bgg check-cards ./guests.tsv --column id --range 49 104 --json
bgg add 182874 ./rules.pdf --kind rules --from-page 155409
```

Without `--column`, the CLI looks for `牌号` first and then `id`, in either language. `check-cards` reads UTF-8 CSV or TSV and flags missing, duplicate or out-of-range numbers and malformed rows. The range is inclusive, so 49 through 104 gives 56 numbers. Check card values and effects separately. `--from-page` records a source you supply manually.

`fetch` accepts direct HTTPS links to public files. Check the edition on the [publisher’s page](https://www.lookout-spiele.de/en/games/grandaustriahotel.html).

```sh
bgg fetch 182874 'https://www.lookout-spiele.de/upload/en_grandaustriahotel.html_Rules_GrandAustriaHotel_EN.pdf' --kind rules --edition 'Lookout EN'
```

## Original images, resuming and categories

| Task | Command |
| --- | --- |
| List images from the game overview | `bgg images 182874` |
| List gallery page 2 | `bgg images 182874 --page 2` |
| Select the first 10 matching titles across the gallery | `bgg images 182874 --all --match cards --limit 10` |
| Download one original by image ID or image page URL | `bgg images 182874 --image 3232424` |
| Download the overview images | `bgg images 182874 --download` |
| Download the entire public gallery | `bgg images 182874 --all --download` |
| Check the last batch offline | `bgg images 182874 --progress --json` |
| Retry only images that failed verification or are missing | `bgg images 182874 --resume` |
| Make contact sheets of unclassified images | `bgg images 182874 --review other` |
| File two local images under boards | `bgg images 182874 --categorize 2649932,2649933 boards` |
| Verify and rebuild the gallery offline | `bgg images 182874 --local --json` |

- The CLI saves the original bytes only when the image page identifies an original. It checks the game, image ID, source domain, format and pixel dimensions. `--match` runs before `--limit`. Titles may be truncated and several photos may show the same card. Use the rulebook or a card list for counts.
- A new batch replaces the saved selection for that game and archives images one at a time. Single downloads and offline operations preserve it. Inspect `plan`, `verified` and `missing` with `--progress`. Resuming uses the saved selection. Run `--all --download` again to include new submissions.
- Initial categories come from titles and tags. `--review` without a category produces contact sheets of all images, up to 36 per page. `--categorize` requires verified local images. Categories are `cards`, `boards`, `components`, `play`, `box`, `aids`, `storage`, `extras` and `other`.
- Batch JSON reports `selected`, newly `downloaded` and `cached` counts. `failed` lists errors. `remaining` counts only images the CLI has yet to attempt. Check `invalid` during offline verification.

## Library and output

The default directory is `~/.local/share/bgg-cli/games/182874/`. Set `BGG_HOME` to change the parent of `games/`. The library deduplicates files by SHA-256 within a game. `source.json` records provenance and archive time. Files can be up to 128 MiB each. Supported formats include PDF, images, ZIP, DOCX, XLSX, PPTX, CSV, TSV, Markdown and plain text. ZIP and Office files are stored without indexing.

- `images/index.html` is the offline gallery. Filter by category, title, author or ID. Open a thumbnail, use the left and right arrow keys to navigate, and press Esc to close. Category folders contain separate copies, so allow space for both originals and copies.
- In `images/manifest.json`, `images[].path` is relative to the gallery directory. `count` counts image IDs, `unique_count` counts distinct files by content and `duplicate_groups` lists duplicates. Each entry includes the source, dimensions, category, `sha256` and a manual review flag (`reviewed`). Author, tag and rights information may be missing.

Galleries can include expansions and homemade pieces. Use images for design research and verify permission on the original post before distribution. See the [BGG website terms](https://boardgamegeek.com/terms) and [XML API terms of use](https://boardgamegeek.com/wiki/page/XML%20API%20Terms%20of%20Use).

### Scripts and exit codes

`--json` writes results to stdout. Runtime errors go to stderr. Scripts should check both the exit code and the result fields.

| Exit code | Meaning |
| --- | --- |
| 0 | Completed. `status` also succeeds after an explicit disconnect, so inspect `session` |
| 1 / 2 | Runtime error / argument error |
| 3 | `check-cards` found numbering or row errors |
| 4 | `find` skipped every candidate. For a searchable file with no matches, check `hits` |
| 5 | `images` returned an incomplete gallery or download result |
| 6 | `status` could not confirm sign-in or `login` needs another step. Read the result on stdout |
| 130 | Interrupted by the user |

## Build from source

In the root of your Git checkout, sync changes to the CLI or extension into the bundled Skill before testing and packing. Tests use temporary directories and need no BGG account.

```sh
python3 -B scripts/package.py --sync-skill
npm test
npm run pack:public
```

- `npm run pack:public` writes a `.tgz` archive to `output/release/`.
- The npm package includes the CLI, Chrome extension, and [Skill](../skills/bgg-research/SKILL.md). Installation leaves Chrome and assistant settings untouched. Follow the [setup instructions](../README.md) to enable each component.
- For a standalone Skill, run `python3 -B scripts/package.py bgg-research.zip --skill`. To include the full source and tests, run `python3 -B scripts/package.py bgg-cli.zip`. Use new output filenames.
- If you already use a source checkout or standalone Skill, run `bash scripts/install.sh` in its original directory to install the native host, CLI, and Codex Skill together. Keep that directory in place and add `~/.local/bin` to `PATH`. Avoid registering a second installation for the same Chrome profile.
