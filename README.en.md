# BGG CLI

[简体中文](README.md) · English · [Command reference](docs/reference.en.md) · [Test results in Chinese](CHECKS.md)

An unofficial macOS command-line tool for [BoardGameGeek](https://boardgamegeek.com/). Find rules and card lists, search PDFs by page, and organize full-resolution photos of cards, boards, and components in an offline gallery.

| Task | What to install |
| --- | --- |
| Look up games, components, and files, download original images, or search local files | [CLI](#install-the-cli-with-npm) |
| Download BGG attachments that require sign-in | CLI and [Chrome extension](#use-your-chrome-session-for-attachments) |
| Run these tasks in natural language from Codex | Add the [bgg-research Skill](#use-the-skill-in-codex) |

## Install the CLI with npm

You need macOS, Node.js 18.17+ with npm, Python 3.9+, Git, and Apple Command Line Tools. Run `xcode-select --install` if the tools are missing. Use a global npm prefix that your account can write to.

This repository is private. npm installs directly from GitHub, so Git needs HTTPS read access. If you use the GitHub CLI, you can configure it with `gh auth login` and `gh auth setup-git`.

```sh
npm install -g git+https://github.com/cy41/bgg-cli.git
bgg --version
bgg search 'Grand Austria Hotel' --exact
```

Look for the [2015 base game](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel). Its **game ID is `182874`**. The [English rules](https://boardgamegeek.com/filepage/155409/official-english-rules) and [numbered card list](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number) have separate **file page IDs, `155409` and `223537`**.

### Try it without signing in

| Task | Command |
| --- | --- |
| Look up game details and mechanisms | `bgg game 182874` |
| Check components, dimensions, and materials | `bgg components 182874` |
| Find English rules in the first three pages | `bgg rules 182874 --lang en --pages 3` |
| Filter for card lists | `bgg files 182874 --kind cards --pages 5` |
| Check attachment versions | `bgg file 155409` |
| Download one original image | `bgg images 182874 --image 3232424` |
| Download the full gallery or resume a batch | `bgg images 182874 --all --download` or `bgg images 182874 --resume` |
| Verify the gallery and print its paths | `bgg images 182874 --local` |

Open `index.html` under `~/.local/share/bgg-cli/games/182874/images/` to browse the gallery. Use `manifest.json` in your own tools. Titles and tags suggest an initial category. [Review or correct categories](docs/reference.en.md#original-images-resuming-and-categories).

## Use your Chrome session for attachments

This step requires Chrome 116+. Run the following command once to register the native messaging host for your macOS account. Copy the extension directory it prints.

```sh
bgg setup chrome
```

![Load the unpacked extension, sign in to BGG in the same Chrome profile, and check the connection with bgg status](docs/images/auth.en.svg)

1. In a regular window, open `chrome://extensions`, enable **Developer mode**, and click **Load unpacked**. Press ⌘⇧G, paste the printed path, and select the folder.
2. [Sign in to BGG](https://boardgamegeek.com/login) in that Chrome profile. Skip this step if already signed in. You can close the BGG tab.
3. Run `bgg status --json`. Check for `mode` set to `background`, `session` set to `signed_in`, and `extension_version` of at least `1.4.0`.

Keep a regular Chrome window open during downloads. The extension opens an inactive tab only when fetching a BGG attachment. It closes the tab afterward unless you take it over. The CLI never receives your password, cookies, or temporary download links.

### Download the files and check the guest count

```sh
bgg get 155409 --game 182874 --kind rules --json
bgg get 223537 --game 182874 --kind cards --json
bgg find 182874 'Guest cards' --kind rules
```

The English rulebook we checked lists **56 guest cards on page 2**. For a page with multiple attachments, inspect it with `bgg file` and choose the appropriate `--index` starting at 1. A result of `cached: true` means the CLI reused a local copy. Add `--refresh` to fetch it again.

**Troubleshooting** · For `guest`, sign in on the website. For `unavailable`, check Chrome and the extension. For `verification_required`, follow the prompts on BGG. `bgg logout` pauses web access for this library and `bgg login` restores it. Both leave your Chrome session intact. [More states and exit codes](docs/reference.en.md#sign-in-and-attachments)

## Use the Skill in Codex

```sh
bgg setup skill
```

This links the bundled Skill at `~/.codex/skills/bgg-research`, or under `$CODEX_HOME/skills/` if set. Start a new Codex chat and try this prompt.

> Use $bgg-research to check the number of guest cards in the Grand Austria Hotel base game. Compare the English rulebook with the numbered card list and cite filenames, pages, and sources. Organize original photos of cards, boards, and components and give me the offline gallery path.

## Updates and development

- Rerun the install command with the same npm prefix. If the extension changed, reload it in `chrome://extensions` and run `bgg status`. If you already use the source or standalone Skill installation, update it in place to avoid registering a second copy.
- In a source checkout, run `npm test` for offline checks or `npm pack` to build a tarball. Install it with `npm install -g ./cy41-bgg-cli-1.4.0.tgz`. The package is currently unpublished on the public npm registry.
- The CLI displays messages in Chinese. Run `bgg --help` for all commands and use `--json` for structured output. Approved applications can use the [BGG XML API](https://boardgamegeek.com/using_the_xml_api) for public lookups. Attachments still use your Chrome session.

Rulebooks, images, and community contributions belong to their respective rights holders. Check permissions and the [BGG terms](https://boardgamegeek.com/terms) before distributing these materials with a game.
