# Changelog

The [MIT license](LICENSE) covers BGG CLI and its documentation. Downloaded rulebooks, images, and community contributions remain subject to their owners’ terms.

## 1.8.0

### Added

- Try four AI prompts for Grand Austria Hotel in either README. Check guest card counts, write rule tests, audit a local CSV or organize original photos.
- Use `bgg keepalive on` to request a background session check at connection and about every two idle hours. Use `bgg keepalive` to see the state or `bgg keepalive off` to stop. Checks use the existing Chrome connection. BGG controls renewal.

### Fixed

- Recheck a guest session silently before prompting for sign-in. Extension 1.8 can also request the BGG home page without opening a tab.
- Verify account status after an ambiguous download failure from an older extension. A storage server refusal no longer triggers a sign-in prompt. Transfers are never replayed.

## 1.7.0

### Changed

- Start with `bgg get`. For a live BGG attachment, the CLI registers the Chrome connection if needed, waits for the extension and checks sign-in. Public queries and verified cache hits skip this step.
- Retry a file page once if it times out before producing a download link and Chrome confirms the temporary tab was closed.
- Use `bgg login` to connect without downloading or to reconnect after `bgg logout`. The terminal waits up to three minutes for setup or sign-in, then continues automatically once ready.
- Both commands accept `--wait SECONDS`. Scripts can use `--json` to read `next_action` and `hint` when help is needed. Updated the Skill and both setup guides.

## 1.6.0

### Added

- Install the bundled `bgg-research` Skill for Claude Code, Gemini CLI, GitHub Copilot, Cursor, OpenCode and Antigravity. Running `bgg setup skill` without a name still sets up Codex.
- Select multiple assistants in one command, inspect paths with `--list` or explicitly link every supported assistant with `--all`. Existing installations are preserved.
- Use the bundled CLI directly from the Skill directory when the assistant cannot find `bgg` on its PATH.

## 1.5.1

### Fixed

- Restore the bilingual overview on npm and show how to clear a saved language with `bgg language reset` in both quick starts.

## 1.5.0

### Added

- Switch between English and Simplified Chinese with `bgg language`. Save a preference per library, use `BGG_LOCALE` in a shell, or pass `--locale` for one command.
- Recognize an `id` column in card lists when `牌号` is absent and no explicit column was requested.

### Changed

- Help, results and diagnostic messages now default to English. Run `bgg language zh` to keep using Chinese. The `--lang` file filter, JSON keys, status values, exit codes and existing archive paths are unchanged.
- Update both guides and the bundled Codex Skill with bilingual examples.

## 1.4.2

### Changed

- Publish releases from a version tag using npm trusted publishing in GitHub Actions.
- Check the package integrity and bilingual README, then verify a clean, signed-out installation on macOS.

## 1.4.1

### Fixed

- Show the English guide first on npm. The Chinese guide follows on the same page.
- Bundle the version, macOS, Chrome, and MIT badges with the package so they render without a separate badge service.

## 1.4.0

First npm release for macOS. Install with `npm install -g @cy41/bgg-cli`.

### Added

- Bundle the Chrome extension and Codex Skill with the CLI. Enable each independently with `bgg setup chrome` or `bgg setup skill`.
- Add English and Simplified Chinese guides that walk through finding rules, checking a card list, and archiving original images for *Grand Austria Hotel*.

### Changed

- Use the download link on the BGG file page in a temporary background tab. Chrome reuses your signed-in session and closes the tab after the transfer. If you take over the tab, the extension leaves it open.
- Only live BGG attachment downloads need a Chrome tab. Public lookups, session checks, cache hits, and offline searches run without one.

### Fixed

- Correct category matching for storage and merchandise photos while preserving manual classifications.

## Earlier local builds

- **1.3.x** checked Chrome sign-in without a dedicated tab. Direct requests for attachment links failed with HTTP 403 in 1.3.3.
- **1.2.1** supported consecutive downloads through a dedicated Chrome tab and verified cached files by SHA-256.
- **1.1** supported windowless game, component, and file searches, plus local archiving of public publisher downloads.
