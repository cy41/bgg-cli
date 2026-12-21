![BGG CLI — BoardGameGeek in your terminal](docs/images/banner.svg)

[![npm v1.8.0 · macOS · Chrome 116+ · MIT](docs/images/badges.svg)](https://www.npmjs.com/package/@cy41/bgg-cli)

**English** · [简体中文](README.zh-CN.md) · [AI use cases](#ai-use-cases) · [Commands](docs/reference.en.md) · [Changelog](CHANGELOG.md)

Find [BoardGameGeek](https://boardgamegeek.com/) rulebooks, check card counts by page, and organize original photos of cards, boards, and components into an offline gallery. BGG CLI is an unofficial macOS tool.

## Quick start

```sh
npm install -g @cy41/bgg-cli
bgg --version
bgg search 'Grand Austria Hotel' --exact
```

Requires macOS, Node.js 18.17+ with npm, Python 3.9+, and Apple Command Line Tools (`xcode-select --install`). Use a writable npm prefix. The optional Chrome extension and [AI Skill](#ai-assistants) are included.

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

Get the [English rulebook](https://boardgamegeek.com/filepage/155409/official-english-rules) with one command.

```sh
bgg get 155409 --game 182874
```

![One command checks your Chrome session and saves the rulebook](docs/images/auth.en.svg)

A verified local copy works without Chrome. For a new download, keep a regular Chrome 116+ window open. The CLI reuses your BGG session and tries to restore it silently. It asks you to sign in only if BGG still sees you as a guest.

If the CLI asks for help, follow the matching step.

- **Load the extension.** At `chrome://extensions`, enable **Developer mode**, select **Load unpacked**, then press ⌘⇧G and paste the folder path the CLI prints.
- **Sign in or verify.** [Open BGG](https://boardgamegeek.com/login) in the same Chrome profile and complete the requested step.

The command waits up to three minutes in an interactive terminal and continues as soon as you’re ready. The extension closes its temporary background tab unless you take it over. [Connection help and scripts](docs/reference.en.md#sign-in-and-attachments)

### Optional background checks

Run `bgg keepalive on` once to enable [background checks](docs/reference.en.md#session-recovery-and-background-checks). The CLI checks when Chrome connects, then about every two idle hours. It opens no tabs or notifications. BGG decides whether to renew the session. Check with `bgg keepalive` or turn it off with `bgg keepalive off`.

### How many guest cards are there?

Get the [numbered card list](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number) and search the rulebook you just saved.

```sh
bgg get 223537 --game 182874 --kind cards
bgg find 182874 'Guest cards' --kind rules
```

**56 guest cards** appear on page 2 of the rulebook. The card list numbers them 49–104. Add `--refresh` to `bgg get` to download again.

## AI assistants

Link the same `bgg-research` Skill to one or more local assistants on your Mac. Choose the names you use.

```sh
bgg setup skill claude gemini
bgg setup skill --list
```

| Assistant | Install | Try it |
| --- | --- | --- |
| Claude Code | `bgg setup skill claude` | Type `/bgg-research` with your question |
| Gemini CLI | `bgg setup skill gemini` | Run `/skills reload`, then ask about a game |
| Codex | `bgg setup skill` | Start a new chat with `$bgg-research` |
| GitHub Copilot | `bgg setup skill copilot` | Check `copilot skill list` in a terminal |
| Cursor | `bgg setup skill cursor` | Find `bgg-research` in the slash menu |
| OpenCode | `bgg setup skill opencode` | Ask to use `bgg-research` |
| Antigravity | `bgg setup skill antigravity` | Ask to use `bgg-research` |

The assistant needs local shell access. All assistants use the same library and Chrome connection. For every supported assistant, use `bgg setup skill --all`. See [paths and troubleshooting](docs/reference.en.md#agent-skills).

### AI use cases

Try any of these prompts with `bgg-research` in your assistant.

**Check the deck**

> Download the English rulebook and numbered card list for the Grand Austria Hotel base game. How many guest cards are there? Cite the PDF page and check the count against the printed card numbers.

**Turn a rule into test cases**

> In the Grand Austria Hotel base game, what happens when a guest’s order is complete but no suitable room is ready? Give me two test cases with the starting state, action and expected result. Cite the rulebook and flag any assumptions.

**Audit a local card table**

> Work offline. Compare the `id` column in `guests.csv` with the saved Grand Austria Hotel guest card list. Report missing, duplicate and unexpected numbers. Leave the CSV unchanged.

**Build a visual reference library**

> Download all available original photos for Grand Austria Hotel (182874). Group them by subject, including cards, boards and components. Link the offline gallery and list any failed downloads or uncertain labels.

## Help and updates

- Run `bgg --help` for commands or add `--json` for structured output. Offline guides are in `$(npm root -g)/@cy41/bgg-cli/docs/`.
- To update, rerun the install command with the same npm prefix. Reload the extension at `chrome://extensions` if prompted. Keep an existing source or standalone Skill installation in its original directory.

## License

[MIT](LICENSE) covers this software. Rulebooks, photos and community contributions belong to their respective rights holders. Check permissions and the [BGG terms](https://boardgamegeek.com/terms) before redistributing them.
