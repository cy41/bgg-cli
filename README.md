![BGG CLI — BoardGameGeek in your terminal](docs/images/banner.svg)

[![npm v1.5.1 · macOS · Chrome 116+ · MIT](docs/images/badges.svg)](https://www.npmjs.com/package/@cy41/bgg-cli)

**English** · [简体中文](README.zh-CN.md) · [Commands](docs/reference.en.md) · [Changelog](CHANGELOG.md)

Find [BoardGameGeek](https://boardgamegeek.com/) rulebooks, check card counts by page, and organize original photos of cards, boards, and components into an offline gallery. BGG CLI is an unofficial macOS tool.

## Quick start

```sh
npm install -g @cy41/bgg-cli
bgg --version
bgg search 'Grand Austria Hotel' --exact
```

Requires macOS, Node.js 18.17+ with npm, Python 3.9+, and Apple Command Line Tools (`xcode-select --install`). Use a writable npm prefix. The Chrome extension and Codex Skill are bundled and optional.

### CLI language

The CLI defaults to English. Use `bgg language zh` to save Simplified Chinese for this library or `bgg language en` to switch back. Run `bgg language` to check the active setting and `bgg language reset` to clear the saved preference.

```sh
bgg --locale zh --help
bgg --locale zh rules 182874 --lang en
```

`--locale zh` switches the interface to Chinese for one command. In the second example, `--lang en` filters the results to English rulebooks. For scripts, set [`BGG_LOCALE`](docs/reference.en.md#cli-language) to override the saved preference.

## Explore Grand Austria Hotel

The [2015 base game](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel) has game ID **182874**. Public lookups and original images need no BGG account.

| Task | Command |
| --- | --- |
| Game details and mechanisms | `bgg game 182874` |
| Components, sizes and materials | `bgg components 182874` |
| English rules in the first three pages | `bgg rules 182874 --lang en --pages 3` |
| Card lists | `bgg files 182874 --kind cards --pages 5` |
| Check a file’s versions | `bgg file 155409` |
| Download one original image | `bgg images 182874 --image 3232424` |
| Archive the gallery | `bgg images 182874 --all --download` |
| Resume or verify locally | `bgg images 182874 --resume` · `bgg images 182874 --local` |

Open `index.html` in `~/.local/share/bgg-cli/games/182874/images/` or read `manifest.json` in your own tools. Categories are suggestions based on titles and tags. [Review and correct them](docs/reference.en.md#original-images-resuming-and-categories).

## Download files with Chrome

Register the native host once and copy the extension path it prints.

```sh
bgg setup chrome
```

![Load the extension, sign in to BGG, and verify the connection](docs/images/auth.en.svg)

1. Open `chrome://extensions` in a regular Chrome 116+ window. Enable **Developer mode** and click **Load unpacked**. Press ⌘⇧G and paste the path.
2. [Sign in to BGG](https://boardgamegeek.com/login) in the same profile. You can close the BGG tab.
3. Run `bgg status --json`. Look for `session=signed_in`, `mode=background` and `extension_version` ≥ 1.4.0.

Keep a regular Chrome window open. Downloads use a temporary inactive tab that closes automatically unless you take it over. The CLI never receives your password or cookies. [Troubleshooting](docs/reference.en.md#sign-in-and-attachments)

### How many guest cards are there?

Use the file page IDs for the [English rulebook](https://boardgamegeek.com/filepage/155409/official-english-rules) and the [numbered card list](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number).

```sh
bgg get 155409 --game 182874 --kind rules --json
bgg get 223537 --game 182874 --kind cards --json
bgg find 182874 'Guest cards' --kind rules
```

**56 guest cards** appear on page 2 of the rulebook. The card list numbers them 49–104. A result of `cached: true` means the local copy passed verification. Use `--refresh` to download again.

## Use with Codex

```sh
bgg setup skill
```

This links the Skill under `$CODEX_HOME/skills/` (default `~/.codex/skills/`). Start a new Codex chat and try this prompt.

> Use $bgg-research to check the guest card count in Grand Austria Hotel. Cite the rulebook page and compare it with the numbered card list. Group the original images by component and give me the offline gallery path.

## Help and updates

- Run `bgg --help` for commands or add `--json` for structured output. Offline guides are in `$(npm root -g)/@cy41/bgg-cli/docs/`.
- To update, rerun the install command with the same npm prefix. Reload the extension at `chrome://extensions` if it changed. Keep an existing source or standalone Skill installation in its original directory.

## License

[MIT](LICENSE) covers this software. Rulebooks, photos and community contributions belong to their respective rights holders. Check permissions and the [BGG terms](https://boardgamegeek.com/terms) before redistributing them.
