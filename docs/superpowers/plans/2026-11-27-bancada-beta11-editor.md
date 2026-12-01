# Bancada beta 1.1 (editor) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the editor problems found in beta 1.0 and add drop/paste of files, inline links, undo/redo, a block menu and a collapsible sidebar.

**Architecture:** Same as Part 1: Python core + one inlined plain-JS document in pywebview. New pure JS logic (link parsing, undo stack) lives in testable modules; Python gains three endpoints (`add_attachment_data`, `open_url`, `set_sidebar`).

**Tech Stack:** Python ≥ 3.12, pywebview 6.2, pytest; zero JS dependencies.

**Spec:** `C:\Users\Retrobat\Desktop\tvbox-microscopio\docs\superpowers\specs\2026-11-27-bancada-beta11-editor-design.md` (Portuguese, private). Context: `...\specs\2026-11-26-app-bancada-visao-design.md`.

**Repo:** `C:\Users\Retrobat\Desktop\bancada`, branch `beta-1.1-editor` from `main` (`v0.1.0-beta.1`).

## Global Constraints

- All Part 1 constraints still hold: GPL-3.0, no comments in source, English identifiers/README, zero JS deps, no network port, CSP unchanged, atomic writes, every UI string in `en.json` and `pt-BR.json` with identical keys, text never inserted as HTML.
- Data format stays 1. New text rule: `<` + `http://` or `https://` + characters other than whitespace, `<`, `>` + `>` is a link; anything else with `<` stays literal.
- Only `http` and `https` URLs are ever opened, always in the system browser, only after the user confirms in the link bar.
- Upload limit `MAX_UPLOAD = 50 * 1024 * 1024` bytes per file, enforced in JS (warning) and Python (`too_large`).
- Undo: max 100 steps, typing grouped by `UNDO_GROUP_MS = 1000`, memory only, reset on page switch.
- Files with backslashes are written with the Write/Edit tools, never bash heredocs.

## Review Focus

1. **A dropped or pasted file with a hostile name** (`../x.png`, `CON.png`, `<img>.png`, 0 bytes) is stored with a safe unique name inside `attachments/`. → Task 1.
2. **A URL with tricks** (`javascript:alert(1)`, `file:///C:/`, `https://a b`, `<https://x>` inside a code block) never opens and never becomes a link where it should not. → Task 1, Task 2.
3. **Undo after a page switch or after a failed save** never applies another page's snapshot and never loses the current text. → Task 3.
4. **Text that was valid before beta 1.1** (`a < b > c`, `<tag>`, `x<y`) keeps exactly the same rendering. → Task 2.
5. **Menus near window edges** (slash menu on the last block, block menu on a short window) stay fully visible. → Task 4.

---

### Task 1: Python endpoints — upload bytes, open URL, sidebar setting

**Files:**
- Modify: `src/bancada/attachments.py`, `src/bancada/api.py`, `src/bancada/settings.py`, `src/bancada/window.py`, `src/bancada/i18n/*.json`
- Test: `tests/test_attachments.py`, `tests/test_api.py`, `tests/test_settings.py`

**Interfaces:**
- Produces:
  - `MAX_UPLOAD = 50 * 1024 * 1024` in `attachments.py`
  - `add_attachment_bytes(store, slug: str, name: str, data: bytes, author: str = "user") -> dict` (same naming/collision rules as `add_attachment`, which now delegates the naming to a shared helper; raises `PageError("too_large")` above `MAX_UPLOAD`)
  - `Settings.sidebar: bool = True` (non-bool in file → `True`)
  - `Dialogs.open_url(self, url: str) -> None` (pywebview: `webbrowser.open(url)`)
  - `Api.add_attachment_data(slug: str, name: str, b64: str) -> {"ok", "file": {"file", "kind", "size"}}` (bad base64 → `invalid`)
  - `Api.open_url(url: str) -> {"ok"}` (`urllib.parse.urlsplit`: scheme in {http, https} and non-empty netloc and no whitespace, else `invalid`)
  - `Api.set_sidebar(visible: bool) -> {"ok", "sidebar"}`; `state()` gains `"sidebar"`
  - i18n: `error.too_large` text updated to cover uploads ("This file is too large (limit 50 MB).")

- [ ] **Step 1: Failing tests:** `test_add_bytes_safe_name_and_collision` (`../x.png` twice → `.._x.png`, `.._x (2).png`), `test_add_bytes_zero_length`, `test_add_bytes_too_large` (monkeypatch `MAX_UPLOAD=3`), `test_api_add_attachment_data_roundtrip` (PNG base64 → `kind == "image"`, `attachment_data` works), `test_api_add_attachment_data_bad_base64` → `invalid`, `test_open_url_allowed` (http/https recorded by FakeDialogs), `test_open_url_rejected` (parametrized: `javascript:alert(1)`, `file:///C:/x`, `https://a b`, `ftp://x`, `https:///nohost`, `""` → `invalid`, nothing recorded), `test_sidebar_setting_roundtrip_and_state`, `test_settings_sidebar_non_bool_defaults_true`.
- [ ] **Step 2: Run** `uv run pytest -q` → new tests FAIL.
- [ ] **Step 3: Implement.** `FakeDialogs` in `tests/test_api.py` and `tests/ui/runner.py` gain `open_url` recording into a list.
- [ ] **Step 4: Run** `uv run pytest -q -W error` → PASS.
- [ ] **Step 5: Commit** `"Add upload, open-url and sidebar endpoints"`

---

### Task 2: Inline links in text

**Files:**
- Modify: `src/bancada/ui/inline.js`, `src/bancada/markdown_export.py` (no change needed if text is copied verbatim; verify), `README.md`, `README.pt-BR.md`
- Test: `tests/ui/specs/inline.spec.js`

**Interfaces:**
- Produces:
  - `Bancada.inline.parse` emits `{kind: "link", text: url}` for `<http(s)://...>` per the global rule; escapes and code spans win over links (`` `<https://x>` `` is code).
  - `Bancada.inline.render` renders links as `<span class="link" role="link" tabindex="0" data-url="...">url</span>` built with `textContent`/`dataset`.
  - `Bancada.inline.URL_RE` = `/^https?:\/\/[^\s<>]+$/`
  - `Bancada.inline.linkBefore(text: string, pos: number) -> {start: number, end: number, url: string} | null` — the bare URL token ending exactly at `pos` (token = run of non-whitespace), only if it matches `URL_RE` and is not already inside `<...>`.

- [ ] **Step 1: Failing specs:** `parse("see <https://a.com/x> ok")` → `[text "see ", link "https://a.com/x", text " ok"]`; unchanged literals: `"a < b > c"`, `"<tag>"`, `"x<y"`, `"<https://a b>"`, `"<javascript:alert(1)>"` all → single text token; `` "`<https://x>`" `` → code; render of a link creates `span.link` with `dataset.url` and no `a` element; `linkBefore("go https://x.io", 15)` → `{start: 3, end: 15, url: "https://x.io"}`; `linkBefore("go <https://x.io>", 17)` → null; `linkBefore("go www.x.io", 11)` → null.
- [ ] **Step 2: Run** `uv run python tests/ui/runner.py` → FAIL. **Step 3: Implement.** README "Block types" paragraph gains the link rule (both languages).
- [ ] **Step 4: Run** `uv run pytest -q -W error` → PASS. **Step 5: Commit** `"Add inline link syntax"`

---

### Task 3: Undo and redo

**Files:**
- Create: `src/bancada/ui/undo.js`, `tests/ui/specs/undo.spec.js`
- Modify: `src/bancada/window.py` (`SCRIPT_ORDER` gains `"undo.js"` after `"model.js"`), `src/bancada/ui/app.js`, `src/bancada/ui/editor.js`, `src/bancada/ui/blocks.js`, `tests/test_document.py` (order check includes `Bancada.undo =`)

**Interfaces:**
- Produces:
  - `Bancada.undo.create({limit = 100, groupMs = 1000, now = () => Date.now()}) -> {reset(snapshot), record(snapshot, kind: "typing" | "structure"), undo() -> snapshot | null, redo() -> snapshot | null, canUndo() -> bool, canRedo() -> bool}`. Snapshots are deep-copied in and out. `record` drops the redo branch. A `"typing"` record within `groupMs` of a previous `"typing"` record replaces the top entry instead of pushing.
  - `Bancada.app.changed(affectsTree = false, kind = "typing")` records `{title, props, blocks}` of the current page after each change; `Bancada.app.undo()` / `Bancada.app.redo()` apply a snapshot to the current page, re-render it, and save it as a normal change without recording.
  - Structure kinds: editor `setBlocks`, block type change, table row/column add/remove, checklist item add/remove, image/attachment pick, status/work change. Typing kind: text, table cell, caption, title, code lang.
  - `ctx.change(data, kind = "typing")` in `blocks.js`.
  - Keyboard: `Ctrl+Z` undo, `Ctrl+Y` and `Ctrl+Shift+Z` redo, handled at document level while a page is open (`preventDefault`), including inside editables and inputs of `#page`.

- [ ] **Step 1: Failing specs:** pure stack (fake clock): typing at t=0, 500 → one step; typing at 0, 1500 → two; structure always pushes; limit 3 keeps last 3; record after undo clears redo; snapshots isolated from caller mutation. Integration: type in a text block, add a table row, `Ctrl+Z` twice (dispatch keydown on the editable) → original text and no extra row, persisted after `Bancada.editor.flush()`; `Ctrl+Y` → row back; open another page then `Ctrl+Z` → no change to either page.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `uv run pytest -q -W error` → PASS.
- [ ] **Step 5: Commit** `"Add undo and redo"`

---

### Task 4: Menus — slash fixes and block menu

**Files:**
- Modify: `src/bancada/ui/editor.js`, `src/bancada/ui/blocks.js`, `src/bancada/ui/app.css`, `src/bancada/i18n/*.json`
- Test: `tests/ui/specs/menus.spec.js`

**Interfaces:**
- Produces:
  - `placeMenu(menu: HTMLElement, anchorRect: DOMRect) -> void` (internal to `editor.js`): below the anchor if it fits in `window.innerHeight`, else above; clamped inside the viewport horizontally and vertically.
  - Slash menu reopens when a text-type block whose text is exactly `/` gets focus or a click.
  - Clicking `.block-handle` (no drag) opens `#block-menu`: one `.block-menu-item[data-type]` per block type labelled `t("block.turn_into", {type: t("block.type.<type>")})`, plus `.block-menu-delete`. Choosing a type calls `model.changeType` (structure); delete removes the block (structure). Escape or outside click closes it. Unknown-type blocks offer only delete.
  - New i18n keys: `block.turn_into`, `block.menu`.

- [ ] **Step 1: Failing specs:** last block of a page with 40 text blocks: slash menu `getBoundingClientRect().bottom <= innerHeight` and `top >= 0`; type `/`, `mousedown` on `document.body`, focus the block again → menu visible; handle click shows `#block-menu`; choosing `heading` on a text block keeps the text; `.block-menu-delete` on an image block removes it; block menu also fits the viewport for the last block.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS. **Step 5: Commit** `"Fix slash menu placement and reopen; add block menu"`

---

### Task 5: Table keyboard

**Files:**
- Modify: `src/bancada/ui/blocks.js`
- Test: `tests/ui/specs/menus.spec.js` (append) or `tests/ui/specs/table.spec.js`

**Interfaces:**
- Produces: in a table cell input, `Enter` focuses the same column one row down; on the last body row it appends a row (structure change) and focuses its cell in the same column; in the header row it goes to the first body row. `Shift+Enter` goes up. Tab keeps the browser default.

- [ ] **Step 1: Failing specs:** Enter in body row 1 col 2 → focus row 2 col 2 (after adding a row first); Enter in last row → rows + 1 and focus in new row same column, persisted after flush; Enter in header → first body row.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS. **Step 5: Commit** `"Add Enter navigation in tables"`

---

### Task 6: Drop and paste files

**Files:**
- Modify: `src/bancada/ui/editor.js`, `src/bancada/ui/app.css`, `src/bancada/i18n/*.json`
- Test: `tests/ui/specs/files.spec.js`

**Interfaces:**
- Consumes: `add_attachment_data` (Task 1), `MAX_UPLOAD` value (50 MB, duplicated as a JS constant `Bancada.editor.MAX_UPLOAD`).
- Produces:
  - `#blocks` and `#page` accept file drops: `dragover` with `Files` shows a drop line (`.drop-target` on the row under the pointer) and `dropEffect = "copy"`; `drop` reads each file with `FileReader.readAsDataURL`, strips the prefix, calls `add_attachment_data`, and inserts one `image`/`attachment` block per stored file after the row under the pointer (or at the end) in one structure step.
  - Document `paste` while a page is open and the clipboard has image files: `preventDefault`, upload each as `pasted-<YYYYMMDD-HHMMSS>.<ext>` (ext from MIME: png, jpg, gif, webp, bmp; else png), insert after the focused block's row (or at the end).
  - Files over the limit: toast `t("upload.too_large", {name})`, skipped, nothing sent.
  - The app-level `drop`/`dragover` prevention from Part 1 stays; a drop outside `#page` still does nothing.
  - New i18n key: `upload.too_large`.

- [ ] **Step 1: Failing specs:** synthetic `DragEvent("drop")` on the second row with a `DataTransfer` holding a 1×1 PNG `File` named `../evil.png` → a new image block right after row 2 whose `data.file` is `.._evil.png` and whose `img.src` starts with `data:image/png`; drop of a `.txt` file → attachment block; `ClipboardEvent("paste")` with an image file while focus is in row 1 → image block after row 1 named `pasted-*.png`; an oversize file (fake `File` whose `size` is overridden via `Object.defineProperty`) → toast shown, no block, no API call; drop on the sidebar → no block.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS. **Step 5: Commit** `"Add file drop and image paste"`

---

### Task 7: Auto-link, Backspace unlink, link bar

**Files:**
- Modify: `src/bancada/ui/blocks.js`, `src/bancada/ui/editor.js`, `src/bancada/ui/index.html`, `src/bancada/ui/app.css`, `src/bancada/i18n/*.json`
- Test: `tests/ui/specs/links.spec.js`

**Interfaces:**
- Consumes: `Bancada.inline.linkBefore`, `URL_RE`, `open_url` (Task 1).
- Produces:
  - In text-type editables (`heading`, `text`, `note`, checklist items; not `code`): on `keydown` Space or Enter, if `linkBefore(text, caret)` finds a URL, the text becomes `text.slice(0, start) + "<" + url + ">" + text.slice(end)`, caret placed after `>`, then the key proceeds as usual; on `paste` of plain text matching `URL_RE` (trimmed), `<url>` is inserted at the caret instead. Both record `lastLink = {start, end}` (positions of `<` and after `>`).
  - The next key after a conversion: if it is Backspace, the `<` and `>` of `lastLink` are removed (text otherwise unchanged, caret kept at the same logical place), `preventDefault`; any other key clears `lastLink`.
  - Clicking (`mousedown`) a rendered `span.link` while the editable is not focused: `preventDefault`, show `#link-bar` with `#link-url` (full URL as text), `#link-open`, `#link-cancel`. Open → `api.call("open_url", url)` and hide; Cancel or Escape → hide.
  - New i18n keys: `link.open`, `link.cancel`, `link.prompt`.

- [ ] **Step 1: Failing specs:** type `"see https://example.com"`, caret at the end, synthetic Space keydown (synthetic keys insert no character) → stored text `"see <https://example.com>"`; Backspace keydown right after → `"see https://example.com"`; paste event with text `https://x.io/a` into an empty text block → `"<https://x.io/a>"`; Backspace → `"https://x.io/a"`; typing a letter after conversion then Backspace → link kept; code block: Space after a URL → unchanged; blur then `mousedown` on `span.link` → `#link-bar` visible with exact URL text; `#link-open` → `open_url` was called with that URL (the spec wraps `window.pywebview.api.open_url` to record calls, then restores it); `#link-cancel` hides without calling it.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS. **Step 5: Commit** `"Add auto-link, Backspace unlink and link bar"`

---

### Task 8: Collapsible sidebar, README, acceptance

**Files:**
- Modify: `src/bancada/ui/index.html`, `src/bancada/ui/app.js`, `src/bancada/ui/app.css`, `src/bancada/i18n/*.json`, `README.md`, `README.pt-BR.md`
- Test: `tests/ui/specs/shell.spec.js` (append)

**Interfaces:**
- Consumes: `set_sidebar`, `state().sidebar` (Task 1).
- Produces: `#toggle-sidebar` button first in `#topbar` (`title = t("sidebar.toggle")`); `#main.no-sidebar` hides `#sidebar` and the grid gives the page the full width; state applied at boot; each toggle calls `set_sidebar`. New i18n key `sidebar.toggle`. README sections updated: editing (slash, block menu, undo, drop/paste, links, sidebar), Security (links only http/https after confirmation, 50 MB upload limit, uploads via the same safe-name rules).

- [ ] **Step 1: Failing specs:** click `#toggle-sidebar` → `#sidebar` not visible (`offsetParent === null`), `state()` after `Bancada.api.call("state")` has `sidebar: false`; click again → visible and `true`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** (UI + README). **Step 4: Run** `uv run pytest -q -W error` → all PASS; comment check `git grep -nE "^\s*//|/\*" -- "*.py" "*.js" "*.css"` → nothing.
- [ ] **Step 5: Commit** `"Add collapsible sidebar; document beta 1.1"`
- [ ] **Step 6: Acceptance with Arthur** (after the final review fix pass): drag photos from Explorer, paste a screenshot, paste and type links (Backspace unlink, open in browser), Ctrl+Z/Ctrl+Y on table edits, slash menu on the last line, block menu transform/delete, Enter in tables, hide sidebar and reopen the app.

## Self-Review

- Spec coverage: decisions 1→T4, 2→T4, 3→T5, 4→T3, 5→T1+T6, 6→T1+T2+T7, 7→T1+T8, 8→T2 README. Non-goals untouched.
- Types: `add_attachment_data` returns `{file:{file,kind,size}}` used in T6; `ctx.change(data, kind)` defined T3 and used by T5/T7; `linkBefore` defined T2 used T7.
- Review Focus lines each have a test in T1, T2, T3, T4.
