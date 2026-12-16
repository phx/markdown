# markdown

**Read Markdown in your terminal, edit it with a live preview, and share it as PDF or standalone HTML.**

`markdown` packs a terminal reader, a local browser preview, and a Linux split editor into **one executable Python script**. It searches folders, checks links, compares drafts, and tracks tasks. Mermaid diagrams, MathJax equations, maps, and 3D models render offline.

Keep your notes where they are. Pipe text into the terminal, preview changes from your usual editor, or edit one file while browsing the rest read-only. Export an unsaved draft straight from the preview and the resulting HTML opens without scripts or a server. There’s no account, project setup, or `pip` install. Direct command-line export uses Chrome or Chromium.

```sh
markdown README.md          # Terminal
markdown -ui README.md      # Read only
markdown --split README.md  # Autosave
```

![Dark split editor showing Markdown source beside a rendered Mermaid flowchart and a checklist with two of three tasks complete](screenshots/split-editor.png)

*Edit a Mermaid diagram as text on the left. Check a task on the right and the corresponding Markdown changes on the left.*

[Install](#installation) · [Terminal](#terminal-reader) · [Browser](#browser-reader) · [Editor](#split-editor) · [Search](#folders-and-search) · [Reports](#command-line-reports) · [Export](#pdf-and-html-export) · [All options](#command-line-reference) · [Troubleshooting](#troubleshooting)

## Installation

The only file you need from this repository is **`markdown`**. Download the raw file or use a checkout. The screenshots and tests are not required to run it.

| What you want to do | What you need |
| --- | --- |
| Read in the terminal, compare files, or run reports | Python 3.10 or newer. `less` is optional for paging. |
| Use the local reader | Python and a modern browser with JavaScript enabled. |
| Browse directories or search their contents | A system with secure directory traversal support (`os.fwalk`), such as Linux. |
| Edit and save | Linux with file locking, permissions, and access control list (ACL) support. |
| Export directly from the command line | Chrome or Chromium on a POSIX system with directory descriptor and hard-link support. |

The rendering libraries are bundled. From the directory containing the executable, try the built-in showcase without installing anything else:

```sh
python3 --version
chmod +x ./markdown
./markdown --demo
./markdown -ui --demo
```

The browser command keeps running in the terminal. Press **Ctrl+C** there to stop the reader. You can also run `python3 ./markdown --demo` without changing the file mode.

To install for your user on Linux, first check whether another program already uses the name. If you want to keep an existing `markdown` command, use `./markdown` from this checkout instead.

```sh
command -v markdown
mkdir -p "$HOME/.local/bin"
cp -i ./markdown "$HOME/.local/bin/markdown"
export PATH="$HOME/.local/bin:$PATH"
markdown --version
```

If needed, add the `export PATH` line to your shell profile. To run straight from a checkout instead of installing a copy, use `ln -s "$PWD/markdown" "$HOME/.local/bin/markdown"` in place of `cp`. A symlink tracks changes to the checkout.

## Terminal reader

```sh
markdown README.md CHANGELOG.md             # Labeled documents, in order
markdown -p --width 100 README.md           # Page through a long document
markdown --plain README.md > README.txt     # Rendered text without ANSI styling
printf '# Status\n\n- [x] Ready\n' | markdown
```

![Terminal output from markdown report.md showing styled prose, an aligned table, a Tip alert, and highlighted Python](screenshots/terminal.png)

- **Text and structure:** headings, horizontal rules, wrapped paragraphs, emphasis, strikethrough, inline code, nested ordered and unordered lists, task markers, blockquotes, and aligned tables.
- **References:** links, automatic URLs, footnotes, emoji shortcodes, image descriptions, and readable text from HTML. Terminal control sequences in the source are stripped.
- **Code and alerts:** indented and fenced code, syntax highlighting for recognized languages, and distinct `NOTE`, `TIP`, `IMPORTANT`, `WARNING`, and `CAUTION` callouts.
- **Technical documents:** equations, diagrams, map data, and models stay readable as source. Use `-ui` to see them rendered.

With `--color auto`, output sent to a pipe or file has no ANSI styling. The terminal also respects `NO_COLOR` and `TERM=dumb` in auto mode. `--plain` keeps the rendered layout; it doesn't print raw Markdown. `--pager` uses `less` on an interactive terminal when available. Press **q** to quit.

## Browser reader

```sh
markdown -ui README.md
markdown -ui --offline --theme dark README.md
markdown --app README.md
markdown -ui --no-open --port 8765 README.md
```

`-ui` starts a local server on `127.0.0.1` and opens the document in your browser. Save the file in another editor and the page refreshes. Use `--no-watch` for a fixed view, or `--no-open` to open the printed address yourself. Closing the tab does not stop the server.

![Light browser reader with a linked outline, an image-stacking flowchart, zoom and SVG controls, and a typeset signal-to-noise equation](screenshots/browser-reader.png)

Use **On this page** to jump between headings. The outline tracks your position, and each heading has a direct link. On narrow screens, use **Contents**. Switch between **Source** and the rendered document, copy the original Markdown or an individual code block, print, export, or switch among system, light, and dark themes.

### What renders in the browser

| Content | Support |
| --- | --- |
| Everyday Markdown | Headings, emphasis, strikethrough, inline and fenced code, syntax highlighting, rules, nested lists, blockquotes, links, reference links, automatic URLs, and images. |
| GitHub-style formatting | Aligned tables, task lists, footnotes with return links, emoji shortcodes, and all five alert types. |
| Metadata and HTML | YAML front matter in a collapsible metadata panel. Sanitized HTML supports details and summaries, keyboard labels, superscripts, subscripts, pictures, audio, and video. |
| Mathematics | MathJax renders TeX as SVG. Use `$…$` or `\(…\)` inline, `$$…$$` or `\[…\]` for display math, or a `math` fence. GitHub-style backtick-protected inline math also works. |
| Diagrams and charts | `mermaid` fences render flowcharts, sequence and class diagrams, mind maps, charts, and other diagrams supported by the bundled renderer. |
| Maps | `geojson` and `topojson` fences draw local geographic data over bundled outlines, without requesting map tiles. |
| 3D models | `stl` fences display ASCII STL meshes. Drag to rotate, zoom, toggle **Wireframe**, reset the view, or save the current view as PNG. |

For diagrams and maps, drag to pan, use **+** and **−** to zoom, and double-click or choose **Fit** to reset. You can inspect and copy the source, download an SVG, or choose **Expand** where fullscreen is available. With a visual focused, use the arrow keys to pan or rotate, `+` and `-` to zoom, and `0` to fit an SVG. Ctrl or Command plus the mouse wheel zooms in place.

Try this in a Markdown file, or run `markdown -ui --demo` for examples of all four visual fence types and math:

````markdown
```mermaid
flowchart LR
  A[Focus] --> B[Capture] --> C[Stack]
```

For independent noise, the signal-to-noise ratio scales with $\sqrt{N}$.
````

### Checklists and tables

In the reader, check off tasks to track progress temporarily. **Reset tasks** restores the original checkboxes. In the [split editor](#split-editor), checking a Markdown task changes its `[ ]` or `[x]` marker in the draft and follows your save setting.

Open **Table tools** to filter rows, sort a column in either direction, see how many rows match, or reset the table. Numeric columns sort by value. These controls appear on simple tables with headers and at least two body rows, not nested tables or tables with merged cells. Sorting and filtering never rearrange the Markdown.

![Read-only task progress and a table filtered to four galaxies, sorted by frame count from highest to lowest](screenshots/tasks-and-tables.png)

## Split editor

```sh
markdown --split notes.md                    # Autosave after a pause
markdown -ui --edit notes.md                 # Same editor, explicit browser flag
markdown --split --no-autosave notes.md      # Live preview, manual saves
markdown --split --browse notes.md           # Consult nearby files while editing
```

**Only the existing local file you name is editable.** To start a new note, create it first, for example with `touch notes.md`. Following a link or expanding the reading area with `--root` does not grant write access to another document.

- **Write and preview.** The source pane has syntax coloring, line numbers, word and line counts, cursor position, and save status. Preview updates as you type, independently of saving. Simple prose edits can preserve an unchanged diagram's zoom and expanded sections.
- **Arrange the panes.** Switch among **Split**, **Edit only**, and reading view. Drag the divider or focus it and use the arrow keys. Home and End set the extremes (30% and 70%); Enter or a double-click restores equal panes. The panes stack vertically on small screens.
- **Navigate.** Filter **Outline** by heading, then press Enter to jump. **Sync scroll** links the panes in either direction and can be turned off.
- **Edit text.** Use the formatting toolbar or shortcuts below. Paste an HTTP or HTTPS URL over a single-line selection to turn it into a link. Enter continues lists, tasks, and quotes outside code blocks. Press Enter on an empty item to end it, or Shift+Enter to insert a plain newline.
- **Find and replace.** Search is literal and case-sensitive. Highlight the current match, move between hits, replace one, or replace all as one undoable change. At 100,000 matches, narrow the query to use **Replace all**.
- **Insert images.** Paste or drop one PNG, JPEG, or WebP into the source. The editor embeds the pixels in the Markdown instead of creating a companion file. A single-line selection of up to 250 characters becomes the alt text. Undo removes the insertion.

![Find and replace highlighting the word galaxy in Markdown source while the preview shows the corresponding task and a Tip alert](screenshots/find-and-replace.png)

### Keyboard shortcuts

Use Ctrl or the corresponding Command key where the browser passes it through. For source shortcuts, focus the editor first.

| Keys | Action |
| --- | --- |
| `Ctrl+S` | Save now, including in manual mode. |
| `Ctrl+F` or `Ctrl+H` | Open source find and replace, using a short selection as the query. |
| `Enter` / `Shift+Enter` in Find | Next / previous match. |
| `Enter` in Replace / `Esc` | Replace one / close search. |
| `Ctrl+B` / `Ctrl+I` / `Ctrl+E` | Toggle bold, italic, or inline code around a selection. |
| `Ctrl+K` | Insert a link and select the destination. |
| `Ctrl+Shift+7` / `Ctrl+Shift+8` / `Ctrl+Shift+.` | Add numbered list items, bullets, or blockquotes. |
| `Ctrl+Z` | Undo a source edit, including formatting, task changes, and replace-all. |
| `Ctrl+\` | Cycle through split, edit-only, and reading views. |

### Saving and conflict recovery

Autosave waits about 600 ms after the last change. With `--no-autosave`, only **Save** or **Ctrl+S** writes to disk. `--no-watch` disables external change notifications, not live preview or save-time checks.

If another program updates the file while you have unsaved edits, the next save checks the disk revision and pauses instead of silently overwriting it. The editor keeps the draft in the tab.

1. Choose **Compare** to read the unsaved draft beside the version on disk. Use **Keep editing** to return to the draft.
2. Choose **Download draft** to save a separate `.draft.md` copy before discarding anything.
3. Choose **Reload from disk** and confirm when ready. Reapply the changes you want from the downloaded draft. There is no automatic merge.

![Conflict comparison showing different filters, exposure times, and frame counts in the unsaved draft and on disk](screenshots/compare-drafts.png)

The editor checks the original bytes, locks the directory during a save, and replaces the file atomically. It checks ownership, group, permissions, access ACLs, and security labels. It preserves the encoding, byte-order mark, and consistent line endings when they can round-trip safely. Mixed line endings, hard-linked files, files you don't own, and unsafe replacements are refused. Other applications can ignore advisory locks, so avoid editing the same file in two places at once.

## Folders and search

```sh
markdown -ui docs/                           # Open the folder picker offline
markdown --browse docs/guide.md              # Start on a specific file with Files available
markdown --split --browse docs/guide.md --root .
markdown --search "exposure" docs/           # Search from the shell
```

Opening a directory brings up **Files** and prefers a readable top-level README as the starting document. With a file, `--browse` adds **Files** to the toolbar. In an editing session, other documents selected there open read-only in a new tab, leaving your draft in place.

<img src="screenshots/folder-search.png" width="600" alt="Files search for exposure, with two heading matches followed by a filename match and a line of body text">

Folder search is case-insensitive and uses no persistent index. It returns one result per file, ranking `#`-style heading matches ahead of paths, then body text. Text hits include a line number and excerpt. In **Files**, press Enter to open the first result, use the down arrow to focus it, or choose **More files** for the next 150 results.

- Recognized extensions: `.md`, `.markdown`, `.mdown`, `.mkd`, `.mkdn`, and `.mdx`. MDX is treated as Markdown. JavaScript components and hosted widgets do not run.
- The scan skips hidden entries, symlinks, `node_modules`, and `__pycache__`. It looks at the files on disk, not unsaved edits.
- Searches accept up to 256 characters after case folding. The scan budget is 4 MiB of text per file, 64 MiB total, and 10,000 directories and candidate files combined. Large files may match only by path. The reader and CLI flag incomplete scans.

## Command-line reports

```sh
markdown --stats README.md
markdown --toc --depth 2 README.md
markdown --lint README.md
markdown --diff old.md new.md
printf '# Draft\n' | markdown --diff - notes.md
```

| Report | What it tells you |
| --- | --- |
| `--stats` | Words, lines, estimated reading time at 200 words per minute, headings, code blocks, and completed versus total tasks. It counts inline code but skips fenced and indented code blocks, so the total can differ from the editor’s live source count. |
| `--toc` | A heading outline with source line numbers. `--depth 2` includes only levels one and two. |
| `--lint` | Repeated headings, missing local links and images, missing image alt text, and broken Markdown heading anchors, including anchors in linked notes. No network requests or edits. |
| `--diff` | A unified, line-by-line comparison of two source documents. `-` may stand in for either one, but not both. |

Use one report at a time. Stats, outline, and lint take one document, stdin, or the demo. They skip leading YAML front matter. Lint resolves links inside the input file's directory, or the working directory for stdin. It does not use the browser's `--root`. Checks of anchors in other Markdown files are bounded by a 32 MiB budget and a 200-entry target cache. Warnings go to standard error and return status `1`, which makes `--lint` useful in a script.

## PDF and HTML export

```sh
markdown --export pdf notes.md               # Creates notes.pdf next to notes.md
markdown --export html notes.md              # Creates one standalone notes.html
markdown notes.md -o review.pdf              # Infer the format from the suffix
markdown --root . docs/guide.md -o guide.html
printf '# Handoff\n' | markdown -o handoff.pdf -
markdown --demo -o showcase.html
```

**CLI export** uses a temporary browser profile, runs offline, and writes a new file. The output directory must exist. Existing paths, including symlinks, are never overwritten. Use `-o` for a different destination, stdin, or the demo. If you supply both `--export` and `-o`, the extension must match the format.

**Browser export** uses the current preview, **including unsaved changes**. Choose **Export → Download HTML** or **Export → Print / Save as PDF** and select the PDF destination in the print dialog. Turn off the browser's headers and footers to keep the private reader address out of the PDF.

<img src="screenshots/export.png" width="480" alt="Export document dialog offering Download HTML and Print / Save as PDF for the current preview">

### What travels with the document

- **HTML** includes the rendered article, styles, and supported local images in one file. It opens without JavaScript, the reader, a server, or a network connection. It is a static reading copy, not another editor.
- **PDF** uses a print layout without the reader toolbar or editor. The command-line version omits browser headers and footers automatically.
- **Both formats** keep rendered math and diagrams, with still views of maps and models. They use the document's original table order, all rows, and the tasks in the source, not temporary reader changes. Remote or unavailable images and audio/video are replaced by labels. Linked documents aren't bundled into the export.

Review the result before sharing. Anything visible in the document, including local images and metadata, may be included.

## Command-line reference

```text
markdown [OPTIONS] [FILE ...]
```

Terminal mode accepts multiple files. Browser mode accepts one file, a directory, the demo, or stdin. A lone `-` means standard input. With no filename, `markdown` reads a pipe or shows help at an interactive prompt. Use `--` before a filename that begins with a dash.

### Input and information

| Option | Meaning |
| --- | --- |
| `-h`, `--help` | Show usage, options, examples, and keyboard shortcuts. |
| `--version` | Print the program version. |
| `--licenses` | Print the embedded license texts and third-party notices. |
| `--demo` | Use the bundled showcase instead of a file. Works in terminal and browser modes, with single-document reports, and with `-o`. |
| `--encoding NAME` | Set the input codec. Default: `utf-8-sig`, which accepts UTF-8 with or without a byte-order mark. |

### Terminal options

| Option | Meaning |
| --- | --- |
| `-p`, `--pager` | Use `less` if available on a terminal. Off by default. |
| `--width N` | Set layout width to 20–500 columns. Otherwise use automatic sizing. |
| `--color MODE` | `auto` (default), `always`, or `never`. |
| `--plain` | Disable styling even when color is forced. Preserve the rendered layout. |

### Browser and editor options

| Option | Meaning |
| --- | --- |
| `-ui`, `--ui` | Start the local reader. Read-only unless editing is explicitly enabled. |
| `--app` | Prefer a Chrome, Chromium, or Edge app window. Fall back to the default browser if none is found. Implies `-ui`. |
| `--edit`, `--split` | Open one existing local file in the Linux split editor with autosave. Implies `-ui`. |
| `--no-autosave` | Require explicit saves. Only valid with `--edit` or `--split`. |
| `--browse` | Enable the Files dialog for a local file or directory. Implies `-ui`. |
| `--root DIR` | Set the allowed directory for linked files and media in browser mode and export. Also sets the search area for `--browse FILE`. |
| `--theme MODE` | Start with `system` (default), `light`, or `dark`. |
| `--no-open` | Print the local address without launching a browser. |
| `--no-watch` | Stop watching the file for external changes. |
| `--offline` | Block remote images and media. Automatic for directory mode and CLI export. |
| `--port N` | Bind the loopback server to a port from 0 to 65535. Default `0` chooses a free port. |

### Reports and output options

| Option | Meaning |
| --- | --- |
| `--search TEXT` | Search one directory for a nonempty query. Quote phrases containing spaces. |
| `--stats` | Print counts, reading time, and task progress. |
| `--toc` | Print the heading outline with line numbers. |
| `--depth N` | Limit `--toc` to heading levels 1 through N. Choose 1–6; default 6. |
| `--lint` | Check local references, image alternatives, and headings. |
| `--diff` | Compare exactly two inputs as a unified diff. |
| `--export FORMAT` | Convert one document to `html` or `pdf` without opening the interactive reader. |
| `-o FILE`, `--output FILE` | Write a new `.html` or `.pdf` file. The suffix selects the format. |

Choose one primary operation: render, open the UI, search, run a report, or export. Don't combine reports or direct export with `--pager` or an interactive browser mode. Use the UI's **Export** button to export while editing.

**Exit status:** `0` for success (including differences from `--diff` or no search hits), `1` for lint warnings or an operation that failed, and `2` for invalid arguments. A partial search can still exit `0`; check standard error for skipped files.

## Privacy and limits

- **Local access:** the server listens on loopback and uses a private address for each session. Treat that address as sensitive. Don't publish it or forward the port. Stop the server with Ctrl+C when finished.
- **Reading area:** the default root is the file's parent, or the working directory for stdin and the demo. A directory argument is its own root. Choose the smallest `--root` containing the document and any required assets. Hiding a file from search is not an access restriction.
- **External content:** the renderers are bundled, but a file may reference remote images or media. Use `markdown -ui --offline FILE` for untrusted documents. Links you deliberately follow can still open external sites. Document HTML is sanitized; arbitrary scripts and frames are not supported.
- **Document size:** the limit is 32 MiB per document. Above 300,000 characters or 8,000 lines, the editor switches to plain source without highlighting or line numbers. Find and heading navigation remain available.
- **Images:** paste or drop up to 4 MiB and 12 megapixels per image, with a 6 MiB limit on its encoded data URL. For larger images, use a relative link. Export accepts images up to 24 megapixels each and limits combined encoded image data to 64 MB.

## Troubleshooting

| Symptom | What to try |
| --- | --- |
| The wrong command runs | Check `type -a markdown` and `./markdown --version`. Run `python3 ./markdown --help` to use this file directly. |
| The browser does not open | Run `markdown -ui --no-open README.md` and open the printed address on the same machine. Omit `--port` to avoid a port conflict. |
| A sibling image or document is missing | From the project root, try `markdown -ui --root . docs/guide.md`. Check the relative path and filename case. Folder mode skips symlinks. |
| The editor won't save | Download the draft first. Check Linux support, file ownership, the file and directory permissions, locks, encoding, and line endings. Use `-ui` to read without editing. |
| An export fails | Choose an unused filename in a private, writable directory. Verify Chrome or Chromium runs with its sandbox enabled, or use **Export** in the browser. |
| A diagram shows source or an error | Check the fence label and syntax against `markdown -ui --demo`. Terminal mode deliberately displays source. |

## Development and licenses

The executable contains the Python launcher and local server, editor code, and a checksum-verified archive of renderer code, assets, examples, and license notices. There is no separate application build. The Python and browser tests live alongside it and are not runtime dependencies.

Run the Python regression suite from the checkout:

```sh
python3 -B -m unittest -v
```

Some Python tests skip themselves when browser or system features are unavailable. The browser tests need Node.js, `playwright-core`, and an installed Chrome or Chromium. To keep test dependencies outside the repository, run the following in a shell with npm available. Export `CHROME` with the browser executable path if it isn't `/usr/bin/google-chrome`. Export `MARKDOWN_BIN` to test a different copy of the launcher.

```sh
qa_dir=$(mktemp -d)
npm install --prefix "$qa_dir" --no-save --no-package-lock playwright-core
NODE_PATH="$qa_dir/node_modules" node test_editor.cjs
NODE_PATH="$qa_dir/node_modules" node test_features.cjs
```

The original launcher, terminal renderer, and browser UI are MIT licensed. Bundled components retain their own licenses. Run `markdown --licenses` for the full notices.
