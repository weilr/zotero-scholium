<div align="center">

<img src="plugin/scholium/content/icon96.svg" width="88" alt="">

# zotero-scholium

**Annotate a paper, ask about a figure or compare papers in Zotero with Claude Code or Codex.**

Read translated highlights and margin notes beside the PDF. Follow page links from a chat or a reading note back to the source.<br>
Zotero stores the annotations and notes in your library, where you can edit, search and sync them.

[![CI](https://github.com/weilr/zotero-scholium/actions/workflows/ci.yml/badge.svg)](https://github.com/weilr/zotero-scholium/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/weilr/zotero-scholium?color=blue)](https://github.com/weilr/zotero-scholium/releases/latest)
[![Zotero 7–10](https://img.shields.io/badge/zotero-7%20%7C%208%20%7C%209%20%7C%2010-cc2936.svg)](https://www.zotero.org/)

English | [中文](README.zh-CN.md)

[Annotations](#annotations) · [The Scholium section](#the-scholium-section) · [Quick start](#quick-start) · [How it works](#how-it-works) · [Command line](docs/cli.md) · [Plugin](plugin/README.md) · [Changelog](CHANGELOG.md)

</div>

**[New in 0.2.5](CHANGELOG.md#025-2026-12-26)** · Compare up to eight papers in one question, ask about a selected area of a PDF,
and see highlights appear as the agent works. The Zotero plugin now includes the skill.

<img src="docs/images/hero-en.webp" alt="A one-click run in Zotero: the Annotations tab opened from the Chat tab, &quot;Pages 1-3 only.&quot; typed as the extra instructions, Annotate pressed, the agent working while the highlights and margin notes appear on page 2, the result card with the numbers counted in Zotero, then the paper with red and yellow highlights and blue margin notes beside the annotation list" width="100%">

<sub>One run of Claude Code (Opus 5.5) on the first three pages of <i>Direct Preference Optimization</i> (CC BY 4.0) with the default settings, sped up (it took a little over a minute). The paper is in English, the language of this Zotero, so its highlights carry no comments; the examples below come from an earlier run that translated them into Chinese. The chat below asks about the same annotated paper.</sub>

## Annotations

<table>
<tr>
<td width="32%"><b>Highlights by meaning</b><br>Red for the claims that carry the paper, green for the method, yellow for the rest. The colours and what they stand for come from your profile.</td>
<td><img src="docs/images/f-highlights.webp" alt="A paragraph with yellow, red and green highlights"></td>
</tr>
<tr>
<td><b>A translation for every highlight</b><br>Each highlight's comment translates its sentence, and the sidebar shows the two together. A paper already in your language gets highlights without comments.</td>
<td><img src="docs/images/f-translations.webp" alt="Two highlight cards in the sidebar, each with the English sentence and its Chinese translation"></td>
</tr>
<tr>
<td><b>Margin notes</b><br>One or two sentences beside the paragraph: a reaction, a question, a link to another section. They stay clear of the text, the figures and each other.</td>
<td><img src="docs/images/f-margin.webp" alt="A blue margin note beside the paragraph it comments on"></td>
</tr>
<tr>
<td><b>A summary above the title</b><br>Three or four sentences across the top of page 1.</td>
<td><img src="docs/images/f-summary.webp" alt="A blue four-line summary above the paper's title"></td>
</tr>
<tr>
<td><b>Underlines and sticky notes</b><br>Definitions underlined, a sticky note at each figure saying what to read from it, when your profile asks for them.</td>
<td><img src="docs/images/f-marks.webp" alt="A purple underlined definition with a margin note beside it, and a sticky note at Figure 1 with its text in the sidebar, swept in over the plain page"></td>
</tr>
<tr>
<td><b>A reading note</b><br>A child note under the item: what the paper does, the numbers that matter, what convinces and what does not, open questions. What it takes from the paper links to the page; equations are rendered.</td>
<td><img src="docs/images/f-note.webp" alt="The reading note in Zotero's note editor, scrolled from the summary through Method, Results and Open questions, with rendered equations"></td>
</tr>
<tr>
<td><b>Your profile</b><br>How you annotate, learned from the annotations already in your library, plus your own rules. Every run follows it; edit it inside Zotero.</td>
<td><img src="docs/images/f-profile.webp" alt="The profile editor: the Markdown rules on the left and their preview on the right"></td>
</tr>
<tr>
<td><b>Show or hide</b><br>The eye button in the reader toolbar hides the tool's annotations in every reader and brings them back.</td>
<td><img src="docs/images/f-toggle.webp" alt="The eye button pressed twice: the annotations disappear from the pages and the sidebar, then come back"></td>
</tr>
</table>

Each write is checked first: unmatched sentences, stock phrases and overlapping highlights hold it back until they are fixed, and translations that add terms or numbers are reported; a margin note without room moves to the other margin or becomes a sticky note. The skill follows the [Agent Skills](https://agentskills.io/) format, so Claude Code, Codex, Cursor and other agents can use it.

## The Scholium section

The plugin adds a **Scholium** section to Zotero's item pane, in the library and beside the PDF in the reader. It runs
the Claude Code or Codex installed on your computer on the paper shown.

<img src="docs/images/f-pane-en.webp" alt="A sentence of page 2 selected and right-clicked, Ask Scholium chosen in the menu: the sentence quoted above the Chat tab's box, the question sent, the answer citing the paper's sentences as page chips, a chip's card with Locate, and the cited sentence found and flashed on page 6" width="100%">

**Annotations tab**

- **Annotate** with extra instructions if you like, such as *pages 3–5 only*. In a longer paper the first highlights appear
  while the agent still writes the others. A card at the end counts what is in Zotero: highlights (and the core
  ones), margin notes, sticky notes and reading notes, with the turns and tokens.
- To change one annotation, ask in the same session, for example *Shorten the translation on page 5*. Scholium
  keeps your edits to other annotations and the reading note. If the proposed change conflicts with your own
  edit, Scholium asks before overwriting it.
- **Annotate again** deletes the paper's Scholium annotations and moves its Scholium reading notes to the trash, then
  annotates anew. **Delete annotations** in the ⋯ menu removes them without a new run. Your own annotations and notes
  stay either way.
- Papers in group libraries work too, when you can edit the group; every member of the group sees the annotations.

**Chat tab**

- **Ask about a passage or image.** Right-click selected text, a highlight, an underline or an area marked with
  Zotero's *Select area* tool and choose **Ask Scholium**. You can also name a figure or table in a question,
  such as *What does the shaded region in Fig. 3 mean?* Scholium extracts the image when it can locate it.
- **Compare papers.** Select 2–8 papers or PDFs in the items list, right-click and choose **Ask Scholium (N papers)**.
  A new chat opens on the first paper. Try *Which datasets did these studies use, and where do their results disagree?*
  Click ✕ above the box to leave a paper out of later questions.
- **Check a source.** Hover over a page chip (`p.4`) to see the sentence or click to find it in the PDF. In a comparison,
  chips link to the first paper. Other papers are cited by title and page.
- **Find a conversation.** Use **＋** for a new chat or the clock to search titles, questions and answers across papers.
  Several chats can run at once. Each opens where you left off. Switch agents to continue the same chat with Claude Code or Codex.
- **Edit or ask again.** Use ✎ to revise a question. The edit replaces that turn and the ones after it when the new run
  starts. Use ↻ under the last answer to ask again with the selected model. **Undo** restores the original conversation.
- **Save an answer.** Use the note button under an answer to save that exchange or **Save as note** in the ⋯ menu for the
  whole chat. The note keeps page links and embeds pictures when Zotero can save them.
- Saved prompts above the box send with a click.
- Messages sent while the agent answers wait in a queue you can reorder. With Codex they can also steer the current
  answer if the selected papers are the same. A change of papers queues the next question.

**Runs**

- The chip under the tabs picks the agent, its configuration, the model and the effort.
- The ring beside the send button shows how much of the context window the conversation takes; `/compact` compacts it.
- When an agent reaches its usage limit, only its runs pause, and they go on by themselves after the reset, or at once
  with another agent or configuration.
- Click **■** to stop the current run. Annotations already shown stay in the PDF. When you quit Zotero, queued messages
  return to the draft box for their conversation. Scholium keeps unsent text locally for up to 60 days.
- If a run is interrupted, use **Retry** to try it again. Check any changes already made in Zotero before retrying a write.
- A Scholium page in Zotero's settings holds the send shortcut, the follow-up behavior, the context ring and the paths
  of Claude Code and Codex. **Report a problem** there copies the setup check and the last errors and opens the form on
  GitHub.
- The plugin follows Zotero's language: English, Simplified Chinese, Traditional Chinese, Japanese, Korean, German,
  French, Spanish, Russian or Portuguese, and the agent writes the translations, notes and answers in it.

Every detail is in [plugin/README.md](plugin/README.md).

## Quick start

You need Zotero 7 or later, and [uv](https://docs.astral.sh/uv/) (recommended: it brings Python and PyMuPDF on first use; one command installs it) or Python 3.9+ with PyMuPDF (`pip install pymupdf`):

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh                                     # macOS, Linux (or brew install uv)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # Windows
```

In China, set the environment variable `UV_DEFAULT_INDEX` to a mirror such as `https://pypi.tuna.tsinghua.edu.cn/simple`.

### One click in Zotero

1. Install [Claude Code](https://claude.com/claude-code) or [Codex](https://github.com/openai/codex) and sign in.
2. Download [`scholium.xpi`](https://github.com/weilr/zotero-scholium/releases/latest/download/scholium.xpi) and install it in Zotero: Tools → Plugins → ⚙ → Install Plugin From File.
3. Select a paper, open the **Scholium** section and press **Annotate** on its **Annotations** tab. To ask about the paper, type the question on its **Chat** tab and send it.

The first run asks to turn on Zotero's local API. The plugin brings the skill along: there is nothing to install in the agent. Zotero Settings → Scholium → **Setup check** shows what is missing and how to fix it.

### From your agent

To annotate from a conversation with your agent, outside Zotero, install the skill:

```bash
npx skills add weilr/zotero-scholium -g -y
```

`npx` comes with Node.js; Claude Code can also install it with `/plugin` (see below). Turn on Zotero's local API (Settings → Advanced → *Allow other applications on this computer to communicate with Zotero*), then ask in the conversation:

```
Annotate "Direct Preference Optimization" in my Zotero library
Highlight the key claims of "Direct Preference Optimization" with translations and add margin notes
Write a reading note for "Direct Preference Optimization"
```

The annotations appear in an open PDF by themselves; with the plugin, the eye button in the reader toolbar shows or hides them. Without the plugin, Zotero 10 asks once whether the tool may write: choose *Always Allow*.

<details>
<summary>Other ways to install the skill, updating, and coming from Scholium Bridge</summary>

**Claude Code plugin**, kept up to date by `/plugin`:

```
/plugin marketplace add weilr/zotero-scholium
/plugin install zotero-scholium@zotero-scholium
```

**Manual:** copy [`skills/zotero-scholium/`](skills/zotero-scholium/) into the agent's skills directory: `~/.claude/skills/` for Claude Code, `~/.codex/skills/` for Codex, `~/.agents/skills/` for other agents. The directory is self-contained.

**Updating:** `npx skills update zotero-scholium`, or `/plugin update zotero-scholium@zotero-scholium`. The plugin updates itself through Zotero's add-on updater, and its own copy of the skill with it.

**From Scholium Bridge (0.1.9 or earlier):** Scholium Bridge does not update to Scholium by itself. Install Scholium as in step 2: it removes Scholium Bridge and keeps its settings and conversations; a run under way in Scholium Bridge stops, and its queued messages are not kept.

</details>

## How it works

```mermaid
flowchart LR
    A["PDF in Zotero"] -->|extract| B["numbered sentences"]
    B --> C["agent reads once and writes a configuration:<br/>sentence ids, translations, margin notes, reading note"]
    C -->|apply| D["checks: missed sentences,<br/>style, translation, layout"]
    D -->|held back: corrections| C
    D -->|passed| E["Zotero local API<br/>or the bundled plugin"]
    E --> F["native annotations<br/>and a child note"]
```

The agent only picks sentence numbers and writes the text. The tool finds the exact words and their position on the page, places each margin note beside its paragraph where there is room, and writes everything through the bundled plugin, or through Zotero 10's local API without it.

From the Scholium section, the plugin starts Claude Code (`claude -p`) or Codex (`codex app-server`) on your computer, with the sign-in you already use for them; it does not read or store their credentials. The agent then follows the same skill.

More in [docs/design.md](docs/design.md) (data model, write channels, repeated runs) and [references/configuration.md](skills/zotero-scholium/references/configuration.md) (every option and report field).

## Contributing

Bug reports and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)

## Acknowledgements

- [Zotero](https://www.zotero.org/), whose local API made a plugin-free write channel possible.
- [PyMuPDF](https://pymupdf.readthedocs.io/), used for text extraction and page geometry.
- The screenshots show *Direct Preference Optimization: Your Language Model is Secretly a Reward Model* by Rafailov et al. (NeurIPS 2023, [arXiv:2305.18290](https://arxiv.org/abs/2305.18290), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
