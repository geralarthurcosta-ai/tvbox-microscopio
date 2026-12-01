# Bancada — Part 1 (Core) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A desktop app where the user picks a data folder, creates board pages in a tree, edits them with Notion-style blocks (heading, text, note, checklist, table, image, attachment, code, link), attaches photos, and reopens everything exactly as left — in English or Portuguese, fully offline, with no network port open.

**Architecture:** One Python process. `pywebview` (WebView2 on Windows) shows a single HTML document that Python assembles at startup by inlining the CSS and plain-JS files; the page talks to Python only through pywebview's `js_api` bridge. Python owns all disk access: a data folder of plain JSON/Markdown/image files with atomic writes and an append-only history. UI logic is tested without Node through a hidden-window harness that runs JS specs inside the real WebView.

**Tech Stack:** Python ≥ 3.12 (machine has 3.14.10), uv 0.12.9, pywebview 6.2.x (pythonnet 3.2.x on Windows), pytest. Zero JavaScript dependencies.

**Spec:** `C:\Users\Retrobat\Desktop\tvbox-microscopio\docs\superpowers\specs\2026-11-26-app-bancada-visao-design.md` (Portuguese; private — it names the owner and his hardware, so it is **not** copied into the public repo).

**Repo:** new git repo at `C:\Users\Retrobat\Desktop\bancada`. Initial empty commit on `main`, all work on branch `part-1-core`. No remote until Part 5.

## Global Constraints

- License GPL-3.0; every dependency GPL-compatible.
- No comments in source code (Python, JS, CSS, HTML). Explanations go in README.md (English) and README.pt-BR.md.
- Identifiers, file names, commit messages and README in English.
- Runtime dependency: `pywebview` only. Dev dependency: `pytest` only. Zero JS dependencies, no npm, no build step, no CDN.
- No network: no HTTP server (`http_server=False`, document loaded with `html=`), no remote URL anywhere in the document, CSP blocks every fetch. Nothing in Part 1 touches the internet.
- Every write to the data folder is atomic (temp file in the same directory + `os.replace`).
- On-disk names: `bancada.json`, `boards/<slug>/page.json`, `boards/<slug>/page.md`, `boards/<slug>/attachments/`, `library/datasheets/`, `library/cases/`, `mods/`, `history.jsonl`, `.trash/`.
- App settings outside the data folder: `%APPDATA%\Bancada\settings.json` (Windows), `$XDG_CONFIG_HOME/bancada/settings.json` or `~/.config/bancada/settings.json` (other); env `BANCADA_SETTINGS_DIR` overrides (tests).
- Every UI string goes through `src/bancada/i18n/en.json` and `pt-BR.json`; both files always have the same key set.
- Block authors: `user`, `agent`, `claude`, `mod:<id>`. Part 1 only creates `user` blocks but accepts all.
- Timestamps: UTC, `YYYY-MM-DDTHH:MM:SSZ`.
- `src/bancada/ui/api.js` is the only file that touches `window.pywebview`; every other UI file calls `Bancada.api.call`. This keeps the UI transport-agnostic so a future lite build (ESP32-S3 serving the same UI files over HTTP) only swaps `api.js`.
- The data format (`page.json` format 1) is a language-neutral spec documented in README so a future Rust or embedded implementation can read and write the same files.

## Review Focus

1. **Text containing HTML or script** (`<img src=x onerror=alert(1)>` in a title, note, table cell, file name) must render as literal text, never as markup. → Task 11 and Task 13 specs.
2. **`page.json` corrupted or hand-edited into invalid JSON** must show an error for that page only, never be overwritten by a save, and leave other pages working. → Task 6.
3. **A block of unknown type** (from a future version or an uninstalled MOD) must survive load → edit other blocks → save byte-for-byte in its `data`, and render as a placeholder. → Task 3, Task 6, Task 13.
4. **Hostile titles and file names** (accents, `CON`, `COM1`, `???`, 200 chars, `../`, names differing only in case) must yield valid, unique, contained paths. → Task 2, Task 6, Task 7, Task 9.
5. **Power loss or crash mid-save** must leave the previous `page.json` intact and no stray temp file visible as a page. → Task 1, Task 6.

---

### Task 1: Repository and atomic writes

**Files:**
- Create: `pyproject.toml`, `LICENSE`, `.gitignore`, `src/bancada/__init__.py`, `src/bancada/atomic.py`
- Test: `tests/test_atomic.py`

**Interfaces:**
- Produces: `write_atomic(path: Path, data: bytes) -> None`, `write_json_atomic(path: Path, obj: object) -> None`

- [ ] **Step 1: Create the repo**

```bash
mkdir C:/Users/Retrobat/Desktop/bancada && cd C:/Users/Retrobat/Desktop/bancada
git init -b main && git commit --allow-empty -m "Initial commit" && git switch -c part-1-core
```

`pyproject.toml`: name `bancada`, version `0.1.0`, `requires-python = ">=3.12"`, license `GPL-3.0-or-later`, dependencies `["pywebview>=6.2,<7"]`, `[dependency-groups] dev = ["pytest>=8"]`, `[project.scripts] bancada = "bancada.__main__:main"`, src layout with hatchling, package data includes `ui/*` and `i18n/*.json`. `LICENSE` = text from `https://www.gnu.org/licenses/gpl-3.0.txt` (check that it starts with `GNU GENERAL PUBLIC LICENSE` / `Version 3, 29 June 2007`). `.gitignore`: `.venv/`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`, `/workspace*/`, `/Bancada/`.

Run: `uv sync` → creates `.venv` and `uv.lock` (hashes included; commit it).

- [ ] **Step 2: Write the failing tests** in `tests/test_atomic.py`

```python
def test_write_atomic_creates_and_replaces(tmp_path):
    p = tmp_path / "a.bin"
    write_atomic(p, b"one"); write_atomic(p, b"two")
    assert p.read_bytes() == b"two"
    assert [x.name for x in tmp_path.iterdir()] == ["a.bin"]

def test_failure_keeps_old_file_and_no_temp(tmp_path, monkeypatch):
    p = tmp_path / "a.bin"; write_atomic(p, b"old")
    monkeypatch.setattr("bancada.atomic.os.replace", lambda *a: (_ for _ in ()).throw(OSError("boom")))
    with pytest.raises(OSError): write_atomic(p, b"new")
    assert p.read_bytes() == b"old"
    assert [x.name for x in tmp_path.iterdir()] == ["a.bin"]

def test_write_json_atomic_utf8_indented(tmp_path):
    p = tmp_path / "x.json"; write_json_atomic(p, {"t": "Ação"})
    assert p.read_text("utf-8") == '{\n  "t": "Ação"\n}\n'
```

- [ ] **Step 3: Run** `uv run pytest tests/test_atomic.py -v` → FAIL (import error).
- [ ] **Step 4: Implement** in `src/bancada/atomic.py`: temp file named `.<name>.<token_hex(4)>.tmp` in the same directory, write, `flush` + `os.fsync`, `os.replace`; on any exception unlink the temp and re-raise. `write_json_atomic` uses `json.dumps(obj, ensure_ascii=False, indent=2) + "\n"` encoded UTF-8.
- [ ] **Step 5: Run** `uv run pytest -v` → PASS.
- [ ] **Step 6: Commit** `git add -A && git commit -m "Add project skeleton and atomic writes"`

---

### Task 2: Slugs

**Files:**
- Create: `src/bancada/slugs.py`
- Test: `tests/test_slugs.py`

**Interfaces:**
- Produces: `slugify(title: str, taken: Collection[str]) -> str`, `SLUG_RE` = `re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")`, `is_slug(s: str) -> bool`

- [ ] **Step 1: Failing tests** (parametrized)

```python
@pytest.mark.parametrize("title,taken,expected", [
    ("JFL ME-05 WB V2", set(), "jfl-me-05-wb-v2"),
    ("Ação de teste", set(), "acao-de-teste"),
    ("???", set(), "page"),
    ("", set(), "page"),
    ("CON", set(), "con-page"),
    ("com1", set(), "com1-page"),
    ("CON2", set(), "con2"),
    ("  --a--  ", set(), "a"),
    ("JFL", {"jfl"}, "jfl-2"),
    ("JFL", {"jfl", "jfl-2"}, "jfl-3"),
    ("../etc", set(), "etc"),
])
def test_slugify(title, taken, expected): assert slugify(title, taken) == expected

def test_long_title_capped(): assert len(slugify("x" * 200, set())) <= 60
def test_long_title_with_suffix_capped(): assert len(slugify("x" * 200, {"x" * 60})) <= 60
def test_is_slug(): assert is_slug("jfl-2") and not is_slug("../a") and not is_slug("A") and not is_slug("")
```

- [ ] **Step 2: Run** `uv run pytest tests/test_slugs.py -v` → FAIL.
- [ ] **Step 3: Implement** `slugify`: NFKD + drop combining marks, lowercase, runs of non `[a-z0-9]` → `-`, strip `-`, cut to 60 and strip `-` again, empty → `page`, Windows reserved (`con prn aux nul com1-9 lpt1-9`) → append `-page`, collision → `-2`, `-3`… with the base cut so the result stays ≤ 60.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -am "Add slugify"` (add new files first).

---

### Task 3: Page document schema

**Files:**
- Create: `src/bancada/schema.py`
- Test: `tests/test_schema.py`

**Interfaces:**
- Produces:
  - `FORMAT = 1`
  - `BLOCK_TYPES: tuple[str, ...] = ("heading", "text", "note", "checklist", "table", "image", "attachment", "code", "link")`
  - `STATUSES = ("analysis", "resolved", "paused")`, `WORK_TYPES = ("repair", "reverse")`
  - `class InvalidDocument(ValueError)` with `.reason: str`
  - `now_iso() -> str`
  - `default_data(block_type: str) -> dict`
  - `new_block(block_type: str, author: str = "user", data: dict | None = None) -> dict`
  - `new_page_doc(title: str, parent: str | None = None) -> dict`
  - `validate_page_doc(raw: object) -> dict` (returns a normalized copy; raises `InvalidDocument`)

Format 1 page document:

```json
{"format": 1, "title": "JFL ME-05 WB V2", "parent": null,
 "props": {"status": "analysis", "work": null, "devices": []},
 "created": "2026-11-26T23:00:00Z", "updated": "2026-11-26T23:00:00Z",
 "blocks": [{"id": "b_0a1b2c3d4e5f", "type": "text", "author": "user",
             "created": "...", "updated": "...", "data": {"text": ""}}]}
```

Default data: heading `{"text": "", "level": 1}`; text/note `{"text": ""}`; checklist `{"items": []}` (item `{"text": str, "done": bool}`); table `{"columns": ["", ""], "rows": [["", ""]]}`; image `{"file": "", "caption": ""}`; attachment `{"file": ""}`; code `{"text": "", "lang": ""}`; link `{"slug": ""}`.

Rules: title 1–200 chars after strip; `parent` is `None` or a valid slug; block id matches `^b_[0-9a-f]{12}$` and is unique; author matches `^(user|agent|claude|mod:[a-z0-9][a-z0-9_-]{0,63})$`; timestamps match the global format; heading level 1–3; every table row has `len(columns)` cells; all text fields are `str`. Unknown block types need only valid id/author/timestamps and a `data` that is a JSON object, kept untouched. Unknown top-level keys and unknown `props` keys are preserved.

- [ ] **Step 1: Failing tests**

```python
def test_new_page_doc_validates(): assert validate_page_doc(new_page_doc("JFL"))["title"] == "JFL"
def test_new_block_defaults_are_copies():
    a, b = new_block("checklist"), new_block("checklist"); a["data"]["items"].append({"text": "x", "done": False})
    assert b["data"]["items"] == []
def test_block_id_format(): assert re.fullmatch(r"b_[0-9a-f]{12}", new_block("text")["id"])
@pytest.mark.parametrize("mutate,reason", [
    (lambda d: d.update(title="  "), "title"),
    (lambda d: d.update(format=2), "format"),
    (lambda d: d["blocks"].append(dict(d["blocks"][0])), "duplicate_id"),
    (lambda d: d["blocks"][0].update(author="root"), "author"),
    (lambda d: d["blocks"][0]["data"].update(text=5), "data"),
    (lambda d: d.update(parent="../x"), "parent"),
])
def test_invalid(mutate, reason):
    d = new_page_doc("P"); d["blocks"].append(new_block("text")); mutate(d)
    with pytest.raises(InvalidDocument) as e: validate_page_doc(d)
    assert e.value.reason == reason
def test_table_row_width_checked(): ...  # rows [["a"]] with 2 columns -> reason "data"
def test_unknown_block_type_preserved():
    d = new_page_doc("P"); blk = new_block("text"); blk.update(type="mod_capture", author="mod:station", data={"x": [1, {"y": None}]})
    d["blocks"].append(blk); assert validate_page_doc(d)["blocks"][0] == blk
def test_unknown_top_level_keys_preserved():
    d = new_page_doc("P"); d["future"] = {"a": 1}; assert validate_page_doc(d)["future"] == {"a": 1}
def test_mod_author_accepted(): ...  # author "mod:webcam-uvc" valid
```

- [ ] **Step 2: Run** `uv run pytest tests/test_schema.py -v` → FAIL.
- [ ] **Step 3: Implement** `schema.py` (`copy.deepcopy` for defaults and the normalized result).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Add page document schema (format 1)"`

---

### Task 4: Workspace and history

**Files:**
- Create: `src/bancada/workspace.py`, `src/bancada/history.py`
- Test: `tests/test_workspace.py`, `tests/test_history.py`

**Interfaces:**
- Consumes: `write_json_atomic`, `now_iso`
- Produces:
  - `class History(path: Path)`: `append(author: str, action: str, slug: str | None = None, detail: dict | None = None) -> dict`, `read(limit: int = 100) -> list[dict]` (newest first, skips unparsable lines)
  - `class WorkspaceError(Exception)` with `.code` ∈ `{"not_empty", "not_directory", "newer_format", "corrupt_marker"}`
  - `MARKER = "bancada.json"`
  - `open_or_init(root: Path) -> Workspace`
  - `class Workspace`: attributes `root`, `boards`, `library`, `trash`, `history: History`

Actions used across the plan: `page.create`, `page.update`, `page.delete`, `attachment.add`. History lines: `{"ts", "author", "action", "slug", "detail"}`, appended with `open(..., "a", encoding="utf-8")`, one `json.dumps(..., ensure_ascii=False)` per line.

- [ ] **Step 1: Failing tests**

```python
def test_init_empty_or_missing(tmp_path):
    ws = open_or_init(tmp_path / "new")
    for rel in ["bancada.json", "boards", "library/datasheets", "library/cases", "mods", "history.jsonl"]:
        assert (ws.root / rel).exists()
    assert json.loads((ws.root / "bancada.json").read_text("utf-8"))["format"] == 1
def test_reopen_keeps_content(tmp_path): ...  # init, write boards/x/marker, reopen, marker still there
def test_refuses_non_empty_folder(tmp_path):
    (tmp_path / "photo.jpg").write_bytes(b"x")
    with pytest.raises(WorkspaceError) as e: open_or_init(tmp_path)
    assert e.value.code == "not_empty"
def test_refuses_newer_format(tmp_path): ...  # marker {"format": 2} -> "newer_format"
def test_corrupt_marker(tmp_path): ...       # marker "{" -> "corrupt_marker"
def test_file_path(tmp_path): ...            # path is a file -> "not_directory"
def test_history_roundtrip_and_skips_bad_lines(tmp_path):
    h = History(tmp_path / "h.jsonl"); h.append("user", "page.create", "a"); h.path.open("a").write("{bad\n"); h.append("user", "page.update", "a", {"changed": ["b_1"]})
    assert [e["action"] for e in h.read()] == ["page.update", "page.create"]
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Add workspace folder and history log"`

---

### Task 5: Markdown export

**Files:**
- Create: `src/bancada/markdown_export.py`
- Test: `tests/test_markdown_export.py`

**Interfaces:**
- Produces: `render_markdown(doc: dict) -> str`

Output: first line `<!-- Generated by Bancada from page.json. Edit in the app; changes here are overwritten. -->`, blank line, `# {title}`, blank line, then blocks separated by blank lines:
heading level n → `#` × (n+1) + text; text → text; note → `> **{author}:** {text}` (each line of text prefixed `> `); checklist → `- [x] text` / `- [ ] text`; table → GFM table, `|` escaped as `\|`, newlines in cells as `<br>`; image → `![caption](attachments/{file})`; attachment → `[{file}](attachments/{file})`; code → fence of backticks one longer than the longest backtick run inside (min 3) + lang; link → `[{slug}](../{slug}/page.md)`; unknown type → `*[{type} block]*`. File names in links are percent-encoded with `urllib.parse.quote`.

- [ ] **Step 1: Failing tests:** one test per block type asserting the exact lines above; `test_code_fence_longer_than_content` (text containing ```` ``` ```` uses ```` ```` ````); `test_table_pipe_escaped`; `test_unknown_block`; `test_note_multiline_quoted`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `uv run pytest -v` → all PASS.
- [ ] **Step 5: Commit** `"Add Markdown export of pages"`

---

### Task 6: Page store

**Files:**
- Create: `src/bancada/pages.py`
- Test: `tests/test_pages.py`

**Interfaces:**
- Consumes: `Workspace`, `slugify`, `is_slug`, `new_page_doc`, `validate_page_doc`, `InvalidDocument`, `write_json_atomic`, `write_atomic`, `render_markdown` (Task 5)
- Produces:
  - `class PageError(Exception)` with `.code` ∈ `{"not_found", "corrupt", "invalid", "has_children", "parent_not_found", "parent_cycle"}`
  - `class PageStore(ws: Workspace)`:
    - `list() -> list[dict]` → `{"slug", "title", "parent", "status", "updated", "error"}`; sorted by `title.casefold()`; a corrupt page appears with `title=slug`, `parent=None`, `error="corrupt"`
    - `create(title: str, parent: str | None = None, author: str = "user") -> tuple[str, dict]`
    - `load(slug: str) -> dict`
    - `save(slug: str, doc: dict, author: str = "user") -> dict` (returns the saved doc)
    - `delete(slug: str, author: str = "user") -> None`
    - `page_dir(slug: str) -> Path` (raises `not_found` if `not is_slug(slug)` or missing)

Behavior: `save` validates (`InvalidDocument` → `PageError("invalid")`), refuses to overwrite an existing `page.json` that does not parse/validate (`corrupt`), checks parent exists and walking parents never reaches `slug` (`parent_cycle`), sets `updated = now_iso()`, writes `page.json` then `page.md`, appends `page.update` with `detail={"changed": [...]}` listing block ids added, removed, or whose JSON differs. `create` appends `page.create`; slug taken = existing folder names. `delete` refuses when any page lists it as parent, moves the folder to `.trash/<slug>-<YYYYMMDDTHHMMSS>`, appends `page.delete`. Folders under `boards/` whose name is not a slug or that start with `.` are ignored by `list`.

- [ ] **Step 1: Failing tests**

```python
def test_create_list_load(store):
    slug, doc = store.create("JFL ME-05 WB V2")
    assert slug == "jfl-me-05-wb-v2" and store.load(slug)["title"] == "JFL ME-05 WB V2"
    assert [p["slug"] for p in store.list()] == [slug]
def test_save_roundtrip_and_history(store): ...  # add text block, save, load equal except updated; last history action page.update with changed == [block id]
def test_save_writes_page_md(store): ...        # boards/<slug>/page.md exists after save
def test_corrupt_page_listed_and_not_overwritten(store):
    slug, doc = store.create("A"); p = store.ws.boards / slug / "page.json"; p.write_text("{oops", "utf-8")
    assert store.list()[0]["error"] == "corrupt"
    with pytest.raises(PageError) as e: store.load(slug)
    assert e.value.code == "corrupt"
    with pytest.raises(PageError): store.save(slug, doc)
    assert p.read_text("utf-8") == "{oops"
def test_other_pages_still_work_with_one_corrupt(store): ...
def test_unknown_block_survives_save(store): ...  # mod block data identical after save+load
def test_parent_and_cycle(store): ...             # a parent of b ok; set a.parent=b -> parent_cycle; parent "zzz" -> parent_not_found
def test_delete_moves_to_trash_and_refuses_with_children(store): ...
def test_path_traversal_slug_rejected(store):
    for bad in ["../x", "..", "A", "a/b", "a\\b", ""]:
        with pytest.raises(PageError) as e: store.load(bad)
        assert e.value.code == "not_found"
def test_crash_during_save_keeps_previous(store, monkeypatch): ...  # os.replace raises -> load returns previous doc
def test_two_titles_same_slug(store): ...         # "JFL" twice -> jfl, jfl-2
```

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Add page store"`

---

### Task 7: Attachments

**Files:**
- Create: `src/bancada/attachments.py`
- Test: `tests/test_attachments.py`

**Interfaces:**
- Consumes: `PageStore`, `PageError`
- Produces:
  - `IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}`, `PREVIEW_MAX = 20 * 1024 * 1024`
  - `safe_file_name(name: str) -> str`
  - `add_attachment(store: PageStore, slug: str, source: Path, author: str = "user") -> dict` → `{"file", "kind": "image" | "file", "size"}`
  - `attachment_path(store: PageStore, slug: str, file: str) -> Path` (raises `PageError("not_found")`)
  - `attachment_data_url(store: PageStore, slug: str, file: str) -> str` (raises `PageError("not_image")` / `PageError("too_large")`)

Rules: `safe_file_name` keeps Unicode letters, replaces `<>:"/\|?*` and control chars with `_`, strips trailing dots/spaces, prefixes `_` to Windows reserved stems, caps at 120 chars keeping the extension, empty → `file`. Collision (case-insensitive) → `name (2).ext`, `name (3).ext`. Copy to a temp name in `attachments/` then `os.replace`. `attachment_path` accepts only a name equal to `safe_file_name(name)` that exists directly inside `attachments/`. Data URL MIME from extension (`image/png`, `image/jpeg`, `image/gif`, `image/webp`, `image/bmp`). Appends `attachment.add` with `detail={"file": name}`.

- [ ] **Step 1: Failing tests:** `test_add_image_copies_and_kind`; `test_same_name_twice_not_overwritten` (`foto.jpg`, `foto (2).jpg`, contents differ); `test_case_insensitive_collision` (`A.png` then `a.png` → `a (2).png`); `test_unicode_name_kept` (`placa ação.jpg`); `test_hostile_names` (`../../x.png` → `.._.._x.png` stays inside; `CON.txt` → `_CON.txt`; `<img onerror>.png` → no `<`/`>`); `test_attachment_path_rejects_traversal` (`..\\page.json`, `../page.json`); `test_data_url_png_prefix`; `test_data_url_rejects_non_image_and_too_large` (monkeypatch `PREVIEW_MAX` to 10).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Add page attachments"`

---

### Task 8: Settings and i18n

**Files:**
- Create: `src/bancada/settings.py`, `src/bancada/i18n.py`, `src/bancada/i18n/en.json`, `src/bancada/i18n/pt-BR.json`
- Test: `tests/test_settings.py`, `tests/test_i18n.py`

**Interfaces:**
- Produces:
  - `settings_dir() -> Path`; `@dataclass Settings(workspace: str | None = None, lang: str | None = None)`; `load_settings() -> Settings` (missing/corrupt file → defaults); `save_settings(s: Settings) -> None` (atomic)
  - `available_languages() -> list[str]` (from file names, `en` first); `default_language(locale_name: str | None) -> str` (`pt*` → `pt-BR`, else `en`); `load_strings(lang: str) -> dict[str, str]` (unknown lang → `en`; missing keys filled from `en`)

Initial keys (more are added by Tasks 11 and 13; values in both languages):
`app.title`, `error.internal`, `error.cancelled`, `error.no_workspace`, `error.not_empty`, `error.not_directory`, `error.newer_format`, `error.corrupt_marker`, `error.not_found`, `error.corrupt`, `error.invalid`, `error.has_children`, `error.parent_not_found`, `error.parent_cycle`, `error.not_image`, `error.too_large`.

- [ ] **Step 1: Failing tests**

```python
def test_same_keys_in_all_languages():
    keys = {l: set(load_raw(l)) for l in available_languages()}  # load_raw: json of the file itself
    assert all(k == keys["en"] for k in keys.values())
def test_every_js_key_exists():
    used = set(re.findall(r'\bt\("([a-z0-9_.]+)"', "".join(p.read_text("utf-8") for p in UI_DIR.glob("*.js"))))
    assert used <= set(load_strings("en"))
def test_every_error_code_has_string(): ...  # all codes of WorkspaceError, PageError, plus internal/cancelled/no_workspace
def test_default_language(): assert default_language("pt_BR") == "pt-BR" and default_language("en_US") == "en" and default_language(None) == "en"
def test_unknown_lang_falls_back(): assert load_strings("xx") == load_strings("en")
def test_settings_roundtrip_and_corrupt(tmp_path, monkeypatch): ...  # BANCADA_SETTINGS_DIR=tmp_path
```

`UI_DIR = Path(bancada.__file__).parent / "ui"`; the JS-key test passes trivially until Task 10 creates the folder.

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Add settings and translations"`

---

### Task 9: Bridge API

**Files:**
- Create: `src/bancada/api.py`
- Test: `tests/test_api.py`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `class Dialogs(Protocol)`: `pick_folder(self) -> str | None`, `pick_files(self) -> list[str]`, `reveal(self, path: Path) -> None`
  - `class Api(settings: Settings, dialogs: Dialogs)` — every public method returns a JSON-serializable dict, `{"ok": True, ...}` or `{"ok": False, "error": code}`. All instance attributes are underscore-prefixed (pywebview exposes public members to JS). Unexpected exceptions → `{"ok": False, "error": "internal"}` with the traceback printed to stderr.

| Method | Success payload |
|---|---|
| `state()` | `lang`, `languages`, `strings`, `workspace` (str or None), `workspace_error` (code or None), `block_defaults` (`{type: default_data(type)}`) |
| `set_language(lang: str)` | `lang`, `strings` (saves settings) |
| `choose_workspace()` | `workspace` (`cancelled` if dialog returns None; saves settings) |
| `pages()` | `pages` |
| `create_page(title: str, parent: str \| None = None)` | `slug`, `page` |
| `load_page(slug: str)` | `page` |
| `save_page(slug: str, page: dict)` | `updated` |
| `delete_page(slug: str)` | — |
| `add_attachments(slug: str)` | `files` (list from `add_attachment`) |
| `attachment_data(slug: str, file: str)` | `url` |
| `reveal_attachment(slug: str, file: str)` | — |

Startup: if `settings.workspace` is set, `open_or_init` it; failure keeps `workspace=None` and sets `workspace_error`. Page methods without a workspace → `no_workspace`. Initial language: `settings.lang` or `default_language(locale.getlocale()[0])`.

- [ ] **Step 1: Failing tests** with a `FakeDialogs` (fixed folder, fixed file list, records reveals) and `BANCADA_SETTINGS_DIR=tmp_path/"cfg"`:
`test_state_without_workspace`; `test_choose_workspace_saves_settings_and_reopens` (new `Api` instance sees it); `test_choose_cancelled`; `test_full_page_flow` (create → save with each default block type → load equal → pages lists it); `test_errors_are_codes_not_exceptions` (load `../x` → `not_found`; save invalid → `invalid`); `test_internal_error_is_contained` (monkeypatch `PageStore.list` to raise `RuntimeError` → `internal`); `test_no_public_attributes` (`[n for n in vars(api) if not n.startswith("_")] == []`); `test_results_are_json_serializable` (`json.dumps` of every method's result); `test_add_attachments_and_data_url`; `test_set_language_persists`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Add JS bridge API"`

---

### Task 10: Window, document builder and UI test harness

**Files:**
- Create: `src/bancada/window.py`, `src/bancada/__main__.py`, `src/bancada/ui/index.html`, `src/bancada/ui/app.css`, `src/bancada/ui/i18n.js`, `src/bancada/ui/api.js`, `src/bancada/ui/app.js`
- Create: `tests/ui/runner.py`, `tests/ui/harness.js`, `tests/ui/specs/boot.spec.js`, `tests/test_document.py`, `tests/test_ui.py`

**Interfaces:**
- Consumes: `Api`, `Dialogs`, `load_settings`
- Produces:
  - `UI_DIR: Path`; `SCRIPT_ORDER = ["i18n.js", "inline.js", "model.js", "api.js", "tree.js", "blocks.js", "editor.js", "app.js"]` (files not yet created are skipped)
  - `build_document(ui_dir: Path = UI_DIR, extra_scripts: Sequence[Path] = ()) -> str` — replaces `<!--STYLE-->` with `<style>` + `app.css` and `<!--SCRIPTS-->` with one `<script>` per file in order, then extras; raises `ValueError` if any inlined file contains `</script` or `</style`
  - `class PywebviewDialogs(Dialogs)` (folder dialog, multi-file open dialog, `explorer /select,<path>` on Windows / `xdg-open <dir>` elsewhere)
  - `run(debug: bool = False) -> None` → `webview.create_window("Bancada", html=build_document(), js_api=api, width=1280, height=800, min_size=(900, 600))`, `webview.start(http_server=False, debug=debug)`
  - `main() -> None` in `__main__.py`: `--debug` flag, or env `BANCADA_DEBUG=1`
  - JS: `Bancada.i18n.set(strings)`, `Bancada.i18n.t(key, vars) -> string` (`{name}` substitution, missing key returns the key); `Bancada.api.call(method, ...args) -> Promise<result>` (waits for `pywebviewready`; on `ok:false` shows `#toast` with `t("error." + code)` and resolves the result); `Bancada.app.boot() -> Promise<void>`, `Bancada.app.ready: Promise<void>`
  - Harness: `Bancada.Test.add(name, fn)`, `Bancada.Test.assert(cond, msg)`, `Bancada.Test.equal(a, b, msg)` (JSON deep compare), `Bancada.Test.run() -> Promise<{passed: string[], failed: {name, error}[]}>`

`index.html` head: `<meta charset="utf-8">`, and

```html
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; font-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'none'">
```

Body skeleton for this task: `#app` containing `#workspace-screen` (button `#choose-workspace`, text `t("workspace.intro")`) and `#main` (hidden until a workspace is open), `#toast`. Fonts: system stacks only (`"Segoe UI", system-ui, sans-serif`; `Consolas, ui-monospace, monospace`). Colors from the approved sketch: mask green `#1f5c4a`, copper `#a8611e`, agent blue `#3d5fa8`, Claude purple `#8a4fb0`, with the sketch's dark variants under `prefers-color-scheme: dark`.

New i18n keys: `workspace.intro`, `workspace.choose`.

`tests/ui/runner.py` (run as `python tests/ui/runner.py`): sets `BANCADA_SETTINGS_DIR` to a temp dir, opens a temp workspace through `Settings(workspace=...)`, uses a `FakeDialogs` whose `pick_files` returns a 1×1 PNG it writes to temp; `webview.create_window(..., html=build_document(extra_scripts=[harness.js, *specs]), js_api=api, hidden=True)`; `webview.start(func, http_server=False)` where `func` waits for load, `await Bancada.app.ready`, evaluates `Bancada.Test.run()`, then on Windows lists `netstat -ano -p TCP` lines in state `LISTENING` whose PID is `os.getpid()`; prints one JSON line `{"passed", "failed", "listening"}`, destroys the window, exits 0 if no failures and no listening sockets else 1. `tests/test_ui.py` runs it with `sys.executable`, timeout 90 s, `skipif(sys.platform != "win32")`, asserts exit 0 and prints the JSON on failure.

- [ ] **Step 1: Failing tests**

```python
def test_document_has_no_remote_urls():
    html = build_document()
    assert "http://" not in html and "https://" not in html and "//cdn" not in html
def test_document_has_csp_and_inlines(): ...      # contains "connect-src 'none'", no "<script src", no "<link"
def test_closing_tag_in_file_rejected(tmp_path): ...  # extra script containing "</script>" -> ValueError
def test_script_order(): ...                       # positions of marker strings from i18n.js < api.js < app.js
```

`boot.spec.js`: `t("app.title")` is non-empty; `document.title` set from it; `#main` visible (runner opened a workspace); `Bancada.api.call("pages")` resolves `ok:true`.

- [ ] **Step 2: Run** `uv run pytest tests/test_document.py tests/test_ui.py -v` → FAIL.
- [ ] **Step 3: Implement** Python side, HTML/CSS skeleton, `i18n.js`, `api.js`, `app.js` boot (state → strings → workspace screen or main). If `pythonnet` fails to load on Python 3.14, run `uv python pin 3.13` and `uv sync`, and note it in the README.
- [ ] **Step 4: Run** → PASS (UI JSON shows `"listening": []`).
- [ ] **Step 5: Manual check** `uv run bancada` opens the window; choosing an empty folder shows the main area.
- [ ] **Step 6: Commit** `"Add window, inlined document and UI test harness"`

---

### Task 11: App shell — tree, page header, modes, language

**Files:**
- Create: `src/bancada/ui/tree.js`, `tests/ui/specs/shell.spec.js`
- Modify: `src/bancada/ui/index.html`, `app.css`, `app.js`, `i18n/*.json`

**Interfaces:**
- Consumes: `Bancada.api.call`, `Bancada.i18n.t`
- Produces:
  - `Bancada.tree.render(container: Element, pages: Page[], current: string | null, handlers: {open(slug), create(parentSlug | null)}) -> void` — nested by `parent`; pages whose parent is missing appear at root; corrupt pages show `t("tree.corrupt")` and open an error panel instead of the editor
  - `Bancada.app.openPage(slug) -> Promise<void>`, `Bancada.app.refreshTree() -> Promise<void>`, `Bancada.app.current() -> {slug, page} | null`

Layout of `#main`:

```
┌ top bar: app title · [Organize | Bench(disabled)] · language select ┐
│ #tree (left, 240px)  │ #page: title (editable) · status · work type   │
│  + New page          │        · delete · save state ("Saved"/"Saving…")│
│  pages…              │        #blocks (Task 13)                        │
└──────────────────────┴─────────────────────────────────────────────────┘
```

Ids: `#mode-organize` (active), `#mode-bench` (`disabled`, `title=t("mode.bench_soon")`), `#lang-select`, `#new-page`, `#page-title` (`contenteditable="plaintext-only"`), `#page-status` (select of `STATUSES`), `#page-work` (select: unset, repair, reverse), `#page-delete`, `#save-state`, `#blocks`, `#page-error`. New page → `create_page(t("page.untitled"))`, opens it, focuses the title. Hover "+" on a tree item creates a child page. Delete asks with an in-page confirm bar (`#confirm`, buttons `#confirm-yes` / `#confirm-no`), never `window.confirm`. Changing the language calls `set_language`, re-renders all text. Every text from data is set with `textContent` or `value`, never `innerHTML`.

New i18n keys: `mode.organize`, `mode.bench`, `mode.bench_soon`, `tree.new_page`, `tree.new_child`, `tree.corrupt`, `page.untitled`, `page.status.analysis`, `page.status.resolved`, `page.status.paused`, `page.work.none`, `page.work.repair`, `page.work.reverse`, `page.delete`, `page.delete_confirm`, `page.corrupt_help`, `save.saved`, `save.saving`, `save.failed`, `confirm.yes`, `confirm.no`, `lang.en`, `lang.pt-BR`.

- [ ] **Step 1: Failing specs** in `shell.spec.js`: clicking `#new-page` adds a tree item and opens it; `#mode-bench.disabled === true`; switching `#lang-select` to `pt-BR` changes `#new-page` text to the pt-BR value and back; a page titled `<img src=x onerror=alert(1)>` (created via `Bancada.api.call`) shows in the tree with that exact `textContent` and no `img` element inside `#tree`; creating a child puts it under its parent; changing `#page-status` persists after `load_page`; delete with confirm removes it from the tree; a page whose `page.json` the runner pre-corrupted (runner creates `boards/broken/page.json` = `{oops`) shows `#page-error` and no `#blocks` editor.
- [ ] **Step 2: Run** `uv run pytest tests/test_ui.py -v` → FAIL.
- [ ] **Step 3: Implement.** Title and props changes save through the same debounced save as Task 13 (a minimal `save_page` call here; Task 13 replaces it with `Bancada.editor.flush`).
- [ ] **Step 4: Run** `uv run pytest -v` → PASS (includes the i18n key tests).
- [ ] **Step 5: Commit** `"Add app shell: tree, page header, modes, language"`

---

### Task 12: Inline formatting and block model (pure JS)

**Files:**
- Create: `src/bancada/ui/inline.js`, `src/bancada/ui/model.js`, `tests/ui/specs/inline.spec.js`, `tests/ui/specs/model.spec.js`

**Interfaces:**
- Produces:
  - `Bancada.inline.parse(text: string) -> {kind: "text" | "bold" | "italic" | "code", text: string}[]` — `**x**` bold, `*x*` italic, `` `x` `` code (no markers inside code), `\*` and `` \` `` escape, unmatched markers stay literal, adjacent text tokens merged
  - `Bancada.inline.render(text: string, parent: Element) -> void` — `strong` / `em` / `code` elements and text nodes, contents via `textContent` only
  - `Bancada.model.setDefaults(defaults: {[type]: object}) -> void` (from `state().block_defaults`)
  - `Bancada.model.newBlock(type: string, data?: object) -> Block` (id `b_` + 12 hex from `crypto.getRandomValues`, author `user`, timestamps `new Date().toISOString().slice(0, 19) + "Z"`, data = deep copy of defaults merged with `data`)
  - `Bancada.model.insertAfter(blocks, afterId | null, block) -> Block[]` (`null` = at start), `remove(blocks, id) -> Block[]`, `move(blocks, id, toIndex) -> Block[]`, `update(blocks, id, data) -> Block[]` (sets `updated`), `changeType(blocks, id, type) -> Block[]` (keeps `text` among heading/text/note/code; otherwise defaults) — all return new arrays, never mutate input
  - `TEXT_TYPES = ["heading", "text", "note", "code"]`

- [ ] **Step 1: Failing specs**

```js
equal(parse("a **b** c"), [{kind:"text",text:"a "},{kind:"bold",text:"b"},{kind:"text",text:" c"}]);
equal(parse("`**x**`"), [{kind:"code",text:"**x**"}]);
equal(parse("**open"), [{kind:"text",text:"**open"}]);
equal(parse("\\*lit\\*"), [{kind:"text",text:"*lit*"}]);
equal(parse("*i* and **b**").map(t => t.kind), ["italic","text","bold"]);
const el = document.createElement("div"); render("<img src=x onerror=alert(1)>", el);
assert(el.querySelector("img") === null && el.textContent === "<img src=x onerror=alert(1)>");
```

Model: `newBlock("table")` equals server defaults; ids unique over 1000 calls; `insertAfter` / `move` / `remove` positions; input arrays unchanged after each op; `changeType` text→heading keeps text and gets `level: 1`; text→checklist gets `items: []`.

- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Add inline formatting and block model"`

---

### Task 13: Block editor

**Files:**
- Create: `src/bancada/ui/blocks.js`, `src/bancada/ui/editor.js`, `tests/ui/specs/editor.spec.js`
- Modify: `src/bancada/ui/app.js`, `app.css`, `i18n/*.json`

**Interfaces:**
- Consumes: `Bancada.inline`, `Bancada.model`, `Bancada.api.call`, `Bancada.app.refreshTree`, `Bancada.app.openPage`
- Produces:
  - `Bancada.blocks.render(block, ctx) -> HTMLElement` where `ctx = {slug, pages, change(data), enter(), backspaceEmpty(), openPage(slug), imageUrl(file) -> Promise<string | null>, reveal(file), attach() -> Promise<{file, kind}[]>}`; root element has `data-id` and `data-type`
  - `Bancada.editor.open(container: Element, slug: string, page: object) -> void`, `Bancada.editor.flush() -> Promise<void>`, `Bancada.editor.page() -> object`
  - `SAVE_DELAY_MS = 500`

Per type:
- heading/text/note/code: `contenteditable="plaintext-only"`; heading/text/note show `inline.render` output when not focused and raw text while focused; code is monospace, raw always, with a `lang` input. Note gets class `author-<user|agent|claude|mod>` (copper / blue / purple / green border) and a small author label.
- checklist: items as checkbox + plaintext-only line; Enter adds an item below; Backspace on an empty item removes it.
- table: inputs per cell; buttons add/remove row and column (minimum 1×1).
- image: `img` with `src` from `ctx.imageUrl` (placeholder `t("block.image.missing")` when null), caption field, button to pick a file (`ctx.attach`, first image result).
- attachment: file name as text, buttons "show in folder" (`ctx.reveal`) and pick file.
- link: select of existing pages (by title); clicking the label opens it; missing target shows `t("block.link.missing")`.
- unknown type: read-only box `t("block.unknown", {type})`, never edited, kept as is.

Editing behavior: a `+` button and a drag handle on each block's left; drag-and-drop (HTML5) reorders via `model.move`; Enter at the end of a text/heading/note inserts a text block below and focuses it; Backspace in an empty text-type block removes it and focuses the previous one; typing `/` as the whole content of a text block opens `#slash-menu` listing `BLOCK_TYPES` by `t("block.type.<type>")`, arrow keys + Enter choose, Escape closes; choosing calls `model.changeType`. An empty page shows one empty text block (not saved until typed into). Every change schedules `save_page` after `SAVE_DELAY_MS`; opening another page or switching language calls `flush()` first; `#save-state` shows saving / saved / failed. The "add files" button on the page header (`#page-attach`) calls `add_attachments` and appends one image or attachment block per file.

New i18n keys: `block.type.heading`, `block.type.text`, `block.type.note`, `block.type.checklist`, `block.type.table`, `block.type.image`, `block.type.attachment`, `block.type.code`, `block.type.link`, `block.add`, `block.drag`, `block.image.missing`, `block.image.pick`, `block.caption`, `block.attachment.reveal`, `block.attachment.pick`, `block.link.choose`, `block.link.missing`, `block.unknown`, `block.code.lang`, `block.table.add_row`, `block.table.add_col`, `block.table.remove_row`, `block.table.remove_col`, `block.checklist.item`, `page.attach`, `author.user`, `author.agent`, `author.claude`, `author.mod`.

- [ ] **Step 1: Failing specs** in `editor.spec.js` (each creates a fresh page through the API and opens it):
  - every type in `BLOCK_TYPES` renders without throwing and has `data-type`;
  - typing `/` in the first block shows `#slash-menu`; choosing `checklist` turns it into a checklist;
  - Enter at the end of a text block creates a second block that has focus;
  - a note with text `<script>window.__x=1</script>**ok**` renders a `strong` with `ok`, no `script` element, and `window.__x` stays undefined;
  - a table cell edit, then `await Bancada.editor.flush()`, then `load_page` returns the new cell value;
  - moving block 2 above block 1 via `model.move` + re-render persists the order after flush;
  - a page saved through the API with an unknown `mod_capture` block shows the placeholder, then editing another block and flushing keeps the unknown block's `data` identical in `load_page`;
  - `#page-attach` (FakeDialogs returns the 1×1 PNG) adds an image block whose `img.src` starts with `data:image/png;base64,`;
  - after editing, opening another page and coming back shows the edit (flush on switch).
- [ ] **Step 2: Run** `uv run pytest tests/test_ui.py -v` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -v` → all PASS.
- [ ] **Step 5: Commit** `"Add block editor"`

---

### Task 14: README, data format spec and acceptance

**Files:**
- Create: `README.md`, `README.pt-BR.md`

**Interfaces:** none (documentation).

- [ ] **Step 1: Write `README.md`**: what Bancada is (generic wording, no personal data); install and run (`uv sync`, `uv run bancada`); tests (`uv run pytest`, UI harness needs Windows + WebView2); architecture (one process, inlined document, js_api bridge, why no server and no npm); **Data format 1** — the full folder layout, `bancada.json`, the `page.json` schema with every field and block type exactly as in Task 3, `history.jsonl` lines, `page.md` being generated, attachment naming rules — written as a language-neutral spec other implementations can follow; security (no port, CSP, text never parsed as HTML, atomic writes, what is not protected yet); module map explaining each Python and JS file (stands in for code comments); roadmap Parts 2–5 in one line each; license GPL-3.0.
- [ ] **Step 2: Write `README.pt-BR.md`** with the same content in Portuguese.
- [ ] **Step 3: Verify** `uv run pytest -v` → all PASS; `git grep -nE "^\s*(#|//)|/\*" -- "*.py" "*.js" "*.css"` returns no comment lines (regex literals in `inline.js` may match `/\*`; check those by eye; the `<!--STYLE-->` / `<!--SCRIPTS-->` markers in `index.html` are the only allowed HTML comments).
- [ ] **Step 4: Acceptance with Arthur** (spec: "pronto quando dá para criar a página da JFL, escrever, anexar fotos e reabrir tudo igual"): he runs `uv run bancada`, picks a new folder, creates "JFL ME-05 WB V2" with a child "Pinagem", writes heading, notes, a checklist and a table of the CON2 pins, attaches real photos, closes the app, reopens, and confirms everything is identical; he also opens `page.md` in a text editor.
- [ ] **Step 5: Commit** `"Add README and data format spec"`

---

## Self-Review

- **Spec coverage (Part 1 = window, tree, Notion blocks, Organize mode, data folder, history, i18n):** window → T10; tree → T11; blocks → T3, T12, T13; Organize mode + disabled Bench → T11; data folder → T1, T4, T6, T7; history → T4, T6, T7; i18n → T8, T11, T13; "pronto quando" → T14 Step 4. Security promises applicable to Part 1 (no port, nothing remote, atomic writes, data outside repo) → T1, T6, T10, `.gitignore`. Language-neutral data format → T3 + T14. Deferred by spec: special blocks, Bench mode, agent, MCP, MODs, library UI.
- **Type consistency:** `PageStore.create` returns `(slug, doc)`, Api wraps it as `{slug, page}`; `block_defaults` from `default_data` feeds `Bancada.model.setDefaults`; error codes in T4/T6/T7 match the i18n keys in T8.
- **Review Focus:** each of the five lines has a test in its owning task.
