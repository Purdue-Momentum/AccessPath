# Pipeline rework: why the accessible output was garbage, and what we changed

Living log, updated as each step lands. Newest entries go at the top of the
[Change log](#change-log). If you only read one section, read
[Decision](#decision).

**Owners:** Ethan (with Claude Code). Hank is working on a separate branch on
the "text-only Markdown" idea; see [Working with Hank's branch](#working-with-hanks-branch).

---

## The problem

Uploading `22.pdf` (Lecture 22, RSA Assumption, 14 Beamer slides) produced an
accessible HTML page that was unusable:

- the AI's own instructions appeared in the page ("Split this Markdown chunk
  into text, code, equation and table nodes…", `lecture_context`, `schema_version`)
- 45 lines that were just a quote mark, 290 lines of one or two characters
- sentences chopped into fake tables, then "read as sentences" into nonsense
- math flattened (`x^e` → `xe`, `Z*_N` → `Z∗` / `N` on separate lines)
- the protocol diagram on slide 5 missing entirely
- all 123 review pieces had page = unknown; all 41 "equations" had confidence 0

## Root causes (with evidence)

Investigated 2026-12-02 by dumping each pipeline stage for `22.pdf`
(Markdown from convert, assets from extract, nodes from the AI, final HTML)
and comparing against renders of the original slides.

| # | Cause | Where | Evidence |
|---|---|---|---|
| 1 | **The PDF converter shreds slides.** MarkItDown (pdfminer + table detection) guesses tables from word positions; slide layouts fool it. | `uploads/tasks.py` `convert_source_file` | Slide 4's three bullets became `\| Earlier, \| we have seen how \| to generate \|…`. Slide 9's real table became nonsense columns. No page markers, so every node has page = null. Footer "RSAAssumption" repeated per slide. |
| 2 | **Math needs the picture.** Superscripts/subscripts are positional; plain text loses them even without table detection. | text extraction in general | Words-only (pdfminer) output of slide 4 still reads `x e`, `Z∗` newline `N`, `Pn`. |
| 3 | **Diagrams are never extracted.** Beamer draws diagrams, boxes and table rules as vector shapes. Extract only looks for embedded raster images. | `uploads/tasks.py` `parse_pdf` → `page.get_images()` | 0 assets for the whole deck (slides have 0 images, 20–119 vector drawings each). The vision model was never called. |
| 4 | **The AI only sees broken text.** It never sees the slide, so it can't recover layout, math or diagrams. | `pipeline/drafting.py` `draft_document` | Equations returned with confidence 0. |
| 5 | **Instructions and slide content are sent as one string.** With garbled input the model echoed its instructions as content. | `pipeline/drafting.py` `_messages` | Nodes 13–16 of `22.pdf` were prompt text; nodes 17–29 were `“`. |
| 6 | **No quality gate.** Junk pieces flow straight to review and export. | drafting → review → export | 1-char nodes, `------` separator rows, leaked prompts all exported. |
| 7 | **Our own table "repair" made it look worse.** Added 2026-11-30 so ragged tables wouldn't fail the whole document; on fake tables it promoted garbage rows to headers and kept `---` separator rows. | `pipeline/drafting.py` `repair_tables` (uncommitted) | "Table 1 read as sentences: We also. we have seen how: saw how to efficiently…" |

## Options considered

| Option | Fixes fake tables | Fixes math | Fixes diagrams | Fixes real tables | Notes |
|---|---|---|---|---|---|
| A. Keep MarkItDown as is | ✗ | ✗ | ✗ | ✗ | Current state. |
| B. MarkItDown / pdfminer **words only** (Hank's idea) | ✓ | ✗ | ✗ | ✗ | Tested on slides 4–5: sentences readable, math still `x e`, diagram arrows and direction lost. |
| C. **Slide image + words-only text → vision model**, one call per page | ✓ | ✓ | ✓ | mostly | Prototype on slides 4, 5, 9 with `gemma4:26b-a4b`: slide 4 perfect (`$x^e$`, `$Z^*_N$`), slide 5 diagram described with every message in order, slide 9 correct numbers but returned as lines instead of one table (prompt/schema fix). |

## Decision

**Send the AI the page, not a broken transcription of it.** For PDFs, each page
is rendered as an image and sent to the vision model together with its
words-only text layer (Hank's idea, used as an input). The image is the source of
truth for layout, math, tables and diagrams; the text keeps spelling and symbols
exact and discourages invented words.

Routing by file type (revised 2026-12-02 after checking each converter):

| File | Path | Why |
|---|---|---|
| PDF, page with drawings/images/math | Page image + text layer → vision model | Layout, math and diagrams exist only in the picture. |
| PDF, plain-prose page | Text layer → text model | Cheaper and faster; nothing visual to lose. |
| PowerPoint slide, text/tables/charts/pictures only | MarkItDown (+ vision for each picture) | PowerPoint stores real tables, charts and slide numbers; MarkItDown reads them correctly. |
| PowerPoint slide with equations or drawn-shape diagrams/SmartArt | Rendered slide image + MarkItDown text → vision model | MarkItDown has no PowerPoint equation support; our extract only finds pictures, not shapes and arrows. |
| Word | MarkItDown (+ vision for each picture) | MarkItDown converts Word equations to LaTeX and keeps real tables. |
| Image upload | Vision model, one node | Already works. |

Tradeoffs accepted: more vision calls (measured per page by the comparison
script before we commit to defaults); a model can still misread, which the text
layer, confidence, automatic flags and human review guard against.

## Full fix plan

Every issue found so far, grouped by area. Each item: what's wrong → the fix →
files → done when. Order of work is in [Order of work](#order-of-work).

### S. Security (from Hank's review, verified)

- **S1 Stored XSS via "View original"** (high). Uploaded HTML/SVG is served
  inline on the app's origin; an HTML file renamed `.pdf` runs inside the review
  page iframe. → Serve inline only `application/pdf` and raster images,
  everything else as a download `application/octet-stream`; add
  `Content-Security-Policy: default-src 'none'; … sandbox`; decide the review
  iframe from `detected_type`, not the filename. Also add `sandbox` to the export
  file CSP. Files: `uploads/views.py` `DocumentOriginal`, `exports/views.py`
  `ExportFile`, `frontend/src/pages/ReviewEditor.jsx`. Done when: an uploaded
  `.html` (also renamed `.pdf`) downloads instead of rendering; PDF preview still
  works; tests cover both.
- **S2 No server-side upload limits.** `MAX_UPLOAD_BYTES` is unused; any type is
  accepted; whole files are read into memory; a bad 3rd file leaves files 1–2
  half-saved. → Check size and extension + sniffed type against an allowlist
  for every file before saving any; hash and upload in chunks. Files:
  `uploads/views.py` `UploadFiles`. Done when: oversized → 413, wrong type → 400,
  nothing partially saved; tests.
- **S3 Production settings.** `DEBUG` defaults to true, `SECRET_KEY` has a public
  default, no secure-cookie/HTTPS settings. → `DEBUG` default false, no default
  secret outside dev, `SESSION/CSRF_COOKIE_SECURE`, SSL redirect, HSTS behind
  env vars. Files: `config/settings.py`, `.env.example`. Done when: `.env` with
  `DJANGO_DEBUG=true` runs locally unchanged; prod defaults are safe.
- **S4 Hardening** `class_key` rejects `.`/`..`/slashes in parts; use RFC 5987
  filenames in `presign_download`. **S5 Cleanup** remove the unused Anthropic
  settings, `.env.example` block and `anthropic` requirement.

### C. Conversion and extraction (what the AI receives)

- **C1 PDFs become page images + text layer.** Extract renders each page (PNG,
  ~150 dpi) and saves it plus the page's words-only text; pages are classified
  "visual" (drawings/images/math glyphs) or "plain prose". Files:
  `uploads/tasks.py` (`extract_source_file`, new `pdf_pages`), assets format in
  `ParsedDocument.assets` (new kind `page`). Done when: `22.pdf` yields 14 page
  assets with text and correct visual/plain flags.
- **C2 Strip slide chrome.** Lines repeated on most pages ("RSAAssumption"
  footer, page numbers, Beamer navigation) are removed from the text hint.
- **C3 PowerPoint visual slides.** Render slides (LibreOffice → PDF → page
  images) and route slides with equations or drawn shapes/SmartArt/connectors
  through the vision path; keep MarkItDown for plain slides. Files:
  `uploads/tasks.py` `parse_pptx`. Done when: a test deck's equation and
  arrow diagram come out right.
- **C4 Word.** Keep MarkItDown (handles equations and tables); verify images
  via the existing LibreOffice → PDF route. Done when: a test `.docx` with an
  equation, table and image converts correctly.
- **C5 Scanned PDFs** (no text layer) work through the vision path with an
  empty hint. Done when: a scanned page produces text nodes.

### A. AI step

- **A1 Per-page drafting.** One AI call per page (vision for visual pages, text
  model for plain ones), page number on every node. Files: `pipeline/drafting.py`
  `draft_document`, `pipeline/processing.py`.
- **A2 Separate instructions from content.** System + instruction message, then
  a separate data message with the image; reject any node that echoes the
  instructions. Files: `pipeline/drafting.py` `_messages`, `pipeline/prompts.py`
  (new prompt version).
- **A3 Tighter output rules.** Real grids must be `table` nodes; headings use
  real levels (no `heading_level` 5/6 on table rows); slide titles are text,
  not tables/graphs; inline math in LaTeX. Prompt + validation in
  `pipeline/contract.py`.
- **A3b Give the AI the accessibility writing rules.** Today every AI call gets
  only the short `SYSTEM` rule list in `pipeline/prompts.py`; the project's
  rulebook (`backend/docs/accessibility-rules.md`) is used only by the export
  code and never reaches the AI. Add its content-writing rubric to the
  instructions (new prompt version):
  - alt text under 150 characters, never starting "image of" / "picture of";
  - descriptions say why the picture is in the lecture, using the lecture's
    AI context (`ta_context`);
  - graphs: type, both axes with units, range, trend, key points, takeaway;
  - tables: header row, units in headers, one fact per cell, a caption
    (`extra.caption`), `row_headers` when the first column labels rows;
  - equations: LaTeX that `latex2mathml` converts (no `\SI` and similar).
  Page-level rules (headings, language, contrast, MathML/table markup, focus)
  stay in the export code; the AI doesn't need them. Files:
  `pipeline/prompts.py`. Done when: the prompt includes the rubric and the
  golden-set output scores ≥ 1 on every rubric line.
- **A4 Replace `repair_tables`** (cause #7): drop `---` separator rows; a table
  that's still malformed is retried once, then kept as text and flagged — never
  promoted rows to headers.
- **A5 Keep:** split-and-retry on cut-off replies, renumbering node ids (both
  from 2026-11-30, committed with tests).
- **A6 Parallel pages.** Pages run concurrently (Celery group within the
  existing Purdue rate limiter) instead of one long sequential run.
- **A7 One bad page doesn't fail the file.** A page that fails after retries
  becomes a flagged "couldn't convert page N" node; the rest of the document
  still goes to review.
- **A8 Regenerate sees the slide.** `draft_revision` gets the page image for
  page-based nodes (today it only gets an image for picture assets).
- **A9 Diagrams get a picture in the HTML.** Graph/image nodes from a page
  carry a crop (model box, validated) or the full page image, so export shows
  the figure plus its description, not the description alone.

### Q. Quality gate (before humans see it)

- **Q1 Junk filter:** drop empty, 1–2 character, quote-only and separator-only
  nodes.
- **Q1b Check the accessibility rules right after drafting**, not only at
  export. Today `apps/exports/checks.py` catches some of these only when someone
  publishes, and others never. After the AI drafts, run the same checks per
  node and flag failures with a plain reason for the reviewer: alt text missing
  or over 150 characters, alt text starting "image of"/"picture of", graph with
  no long description, LaTeX that `latex2mathml` can't convert, table without a
  header row or with uneven rows. Reuse the export checks so drafting and export
  agree. Files: `pipeline/processing.py` (after nodes are created),
  `exports/checks.py` (shared check functions), review flags. Done when: a node
  that would break or weaken the export is flagged in review with the reason,
  and publishing never fails on a rule a reviewer wasn't told about. **Q2 Auto-flag** low-confidence nodes (e.g. < 0.4) with the reason so
  reviewers start there. **Q3 Document health:** if junk/flags exceed a
  threshold, the document shows "needs attention" instead of "ready".
- **Q4 Tables and headings a student can use (done):** every table has a plain-words
  description of its layout (what the rows and columns hold, never the conclusion; see the
  2026-12-03 fairness note); a row that lost its label is realigned and flagged; math in cells, labels and
  prose renders as math; wide, short tables are turned to read top to bottom; a slide title
  stuck to its first sentence is split; slide footers copied by the model are dropped; a page
  that ends up with no pieces keeps its text as a piece flagged for review.

### R. Review and publishing

- **R1 Slide next to its pieces** in the review editor (page image + pieces for
  that page, page by page).
- **R2 Approve a page at a time** (approve every piece on page 5 at once) for the
  TA step and the professor step, keeping per-piece audit entries; no
  approve-everything-unseen button.
- **R3 "Published" state.** A finished export moves its nodes to `exported`
  (today nothing does, so documents stay "Approved").
- **R4 Retry button** for failed documents (re-run processing on the stored
  original) instead of re-uploading.

### P. Progress

- **P1 Real AI progress:** `progress_done/total` on the AI job, weighted bar
  (convert+extract 10%, AI 90%), "slide 6 of 14 · about 2 min left", per-page
  entries in Live activity. Files: `uploads/models.py` (+migration),
  `pipeline/processing.py`, `uploads/services.py`, `DraftProgress.jsx`.
- **P1b What the AI is doing (done):** a Live activity line per finished page ("Page 7 done:
  title, 1 text, 1 table"), plus a start line and a line for any page the AI couldn't read.

### T. Testing and measurement

- **T1 Comparison script** (`backend/scripts/compare_pipeline.py`): runs a
  pipeline variant on a file, writes the HTML and a score (leaked prompt, junk
  nodes, math that parses, table sanity, page coverage, seconds per page).
- **T2 Golden set:** `22.pdf`, a prose PDF, a scanned page, a `.pptx` with an
  equation and arrow diagram, a `.docx` with equation/table/image.
- **T3 CI without the AI:** recorded model replies for the golden set so the
  pipeline is tested in CI; the live script is run by hand.

### D. Data, docs and housekeeping

- **D1 Clean up local data:** the three failed `22.pdf` copies and the
  unreviewed Lecture 22 export (all 164 pieces were approved without review on
  2026-11-30 to preview the HTML).
- **D2 `seed_demo` stores a real PDF** so "View original" works on the demo.
- **D3 Keep this file and the Obsidian record current** (change log per step).
- **D4 Branch hygiene:** commit the 2026-11-30 fixes we keep (split-and-retry,
  renumbering, clearer failure messages); coordinate with Hank's branch (below).

### L. Product gaps (not pipeline, later)

Upload page "context" and "options" aren't sent (send context as lecture AI
context); edit/archive a course; Purdue email verification; "Remember me" does
nothing; deployment (real S3 bucket, production server, S3 settings).

## Order of work

| When | Items | Why this order |
|---|---|---|
| Tonight, first | S1, S2 | Small, and S1 is serious. |
| Tonight | T1 (+ `22.pdf` in T2) | Measure before changing the pipeline, so every later step is judged on numbers. |
| Tonight | C1, C2, A1, A2, A3, A3b, A4, Q1 | The core fix for PDFs, with the accessibility rules in the prompt. |
| Tonight, if time | R1, P1 (done) | Makes the result reviewable and the wait visible. |
| Done tonight (pulled forward) | A6, A7 | Parallel pages; one bad page doesn't fail the file. |
| Next session | A6, A7, A8, A9, Q1b, Q2, Q3, R2, R3, R4, C3, C4, C5, rest of T2, T3 | Robustness, PowerPoint/Word visuals, review speed. |
| Before any deployment | S3, S4, S5, L deployment items | Only matter once it's online. |
| Ongoing | D1–D4 | |

## Working with Hank's branch

Both efforts touch `backend/apps/uploads/tasks.py` and
`backend/apps/pipeline/drafting.py`. To avoid fighting over the same code:
Hank owns the words-only text extraction in the convert step; we build page
images and the per-page vision calls that use his text as an input. The
comparison script settles disagreements with numbers.

## Security review status (Hank's report, verified against this checkout)

| Finding | Verdict | Status |
|---|---|---|
| Stored XSS via `/documents/{id}/original` (HTML/SVG served inline; HTML renamed `.pdf` runs in the review page iframe) | Confirmed, high | Plan item S1 |
| No upload size limit or file-type allowlist on the server (`MAX_UPLOAD_BYTES` unused) | Confirmed, medium | Plan item S2 |
| Insecure defaults (`DEBUG`, `SECRET_KEY`, secure-cookie/HTTPS settings) | Partly; matters on deploy | Plan item S3 |
| `class_key` path traversal | Not confirmed (Django strips paths) | Plan item S4 (hardening) |
| Leftover Anthropic settings | Confirmed, informational | Plan item S5 |

---

## Change log

### 2026-12-03: The fairness rule covers every description, not only tables

Images, graphs and diagrams get AI-written alt text and long descriptions too, which a TA and the
professor edit or approve. So the table rule above applies to them as well. A sighted student
sees a graph's axes, values and rising curve, but not an explanation of what it proves unless the
slide gives one.

- New first rule in `prompts.ACCESSIBILITY_RUBRIC` (prompts `purdue-process-v5`,
  `purdue-revise-v3`). It applies to every piece the AI writes, page drafts and reviewer-requested
  revisions alike. Give a student who can't see the figure exactly what a sighted student sees, no
  more: no answers, conclusions, interpretations or explanations the slide doesn't state.
  Visible things are fine.
- "Purposeful (why the picture is in this lecture)" is now "focused": the lecture context is used
  to choose which visible parts to describe, not to explain them.
- Graphs: the visible trend and key points as before, but a takeaway only if the slide or its
  caption states it.
- `backend/docs/accessibility-rules.md` has the same changes, plus rule 7 "Fair" for reviewers,
  with the slide 10 example.

Equations and code are copied exactly, so this rule doesn't change them. Not re-run yet: the next
upload uses v5.

### 2026-12-03: Table descriptions describe the layout, not the answer (fairness)

Question from the team: does a table description give the students who get it an advantage?
The description itself is fair. A sighted student sees a table's layout at a glance, while a
screen-reader user hears up to 120 numbers one cell at a time, and every student gets the same
export page. But the v3 prompt asked for "what the table shows for this lecture", which invites
conclusions. Slide 10 says "We can now verify from the table that x³ is a bijection": the student
is meant to check that, and a description that says it gives away the answer a sighted student
has to work out.

Prompt `purdue-process-v4`: `extra.summary` is 1–2 sentences on what each row and column holds,
its units and its range. It contains no conclusions, patterns, answers or explanations the slide
doesn't state itself, and no list of the cells. Reviewers still approve every description and
can cut anything that says too much.

Not re-run yet: the next upload of a deck with tables will show the new descriptions. The
Lecture 22 v3 drafts keep their old ones until regenerated.

### 2026-12-03: Q4 (tables, headings, nothing left out) and P1b (what the AI is doing)

Found by comparing the Lecture 22 export with the original slides, slide by slide. Nothing was
missing, but the tables were hard or impossible to use:

- **"Table 2 read as sentences" only repeated the cells** ("x^{2}. 1: 1; 2: 4; ..."). Tables now
  have an optional `extra.summary` (schema `nodes.schema.json`, `CONTRACT.md`). The prompt asks for
  1–3 sentences on what the rows and columns are and what the table shows, naming them by what they
  hold rather than by position. The export shows it above the table as "About table N:" and links it
  with `aria-describedby`. A table with no summary gives an export warning.
- **Table 1 was shifted one column.** The model dropped the "x²" label, and `clean_nodes` padded
  the row at the end, so every value sat under the wrong number. A row that is one cell short in a
  labelled table (`x | 1 | 2 | 4 ...`) now has its values put back under the right columns, with
  the label left blank and confidence set to 0.3 for review. The prompt now says every row starts
  with its label.
- **Math in tables showed three different ways:** `x^{2}`, x², or "x2" copied from the flattened
  text layer. The export now renders LaTeX in cells even without `$`. The prompt asks for `$...$`
  in cells, with superscripts read from the picture. Raw LaTeX in prose (`x^{3} is a bijection`)
  and `<sup>` in descriptions also become math (`_wrap_bare_latex`).
- **21-column tables** scrolled sideways and read 21 cells per row aloud. A table with more than
  8 columns, at most half as many rows, labelled rows and number column headings is turned at
  export: one row per x ("x = 2: x² = 4; x⁴ = 16"). The description then notes that the original's
  rows are shown as columns.
- **Headings joined to sentences** ("Working Example We add a row ..."). The prompt now says a
  heading holds only the title, and that labelled boxes start with "**Theorem.**". New
  `tidy_page_nodes` splits a heading at the slide title (the first line of the page's text layer),
  turns a plain-text copy of the title into the heading, and drops text pieces that are only slide
  chrome (page assets now carry their `chrome` lines).
- **"Quick Summary" read aloud as "Q u i c k S u m m a r y":** an "equation" that is only words,
  or that contains `$` (prose with inline math), is now text.
- **A page could vanish:** in one run, slide 14's picture call failed twice, the text model's reply
  was all filtered out, and the page came back empty without a word. A page with text that ends
  up with no pieces now keeps its text as a zero-confidence piece for review.
- **`\times` eaten in descriptions** ("N=pimesq"): the JSON-escape repair now covers
  `long_description` and `summary`.
- The contract validator (`contract._check`, `_decode`) now honours a schema's `required` list
  instead of requiring every property. Only table `summary` is optional, so nothing else changes.

**P1b, progress screen:** P1 (2026-12-02) replaced the jump to 67% with a real page count. Live
activity now also says what the AI did: "The AI is reading 14 pages, 6 at a time", then
"Page 7 done: title, 1 text, 1 table" as each page finishes, or "Page 14: the AI couldn't read it,
so it is marked for you to check". `ProcessingJob.activity` (JSON, migration
`uploads/0004_processingjob_activity`) holds the lines. `draft_document` takes an
`activity(note)` callback, and `/documents/<id>/audit` returns the lines as `ai_progress` events.

Prompt version `purdue-process-v3`. Lecture 22 re-run three times:
- **Run 1:** all 5 tables described and turned, headings split, footers gone. Slide 14's title and
  sentences came back as equations; that is fixed.
- **Run 2:** slide 14 empty, the case described above; that is fixed.
- **Run 3:** 43 pieces, 14/14 pages, 5/5 tables described, 0 junk, 0 export warnings, accessibility
  check clean, 192 s.

Still for a reviewer: the AI wrote "modulo 32" in one table description (should be 33).

Tests: 16 new ones, covering activity lines, page notes, heading split, footer drop, missing row
labels, bare LaTeX, word-only equations, title promotion, empty-page placeholder, description
escapes, table summary, cell math and table turning. One older test was made independent of which
parallel page answers first. 340 pass.

### 2026-12-02: P1 (real AI progress) and R1 (slide next to its pieces) done

**P1, progress page:** the bar used to jump to 67% after the 1-second steps and then sit for
minutes while the AI worked.
- `ProcessingJob` has two new fields, `progress_done` / `progress_total` (migration
  `uploads/0003_processingjob_progress`). `draft_document` takes a `progress(done, total)` callback,
  called as each unit of AI work finishes (a PDF page, a text chunk or an image; pages finish in
  parallel, so it is thread-safe). `processing.process` writes it to the AI job.
- `services.progress` weights the bar by how long each stage takes: convert 5%, extract 5%, AI 90%
  in proportion to pages done. It shows 99% at most until the file is really done.
- `GET /documents/<id>/status` has a new `ai` field: `{done, total, seconds_left}`, with
  seconds_left = average time per page so far × pages left (null until the first page is done).
- The progress page shows "Starting on 14 pages…", then "5 of 14 pages done · about 2 min left".
  It says "5 of 14" rather than "page 5" because pages finish out of order.
- Not done: per-page entries in Live activity (the count is enough for now).

**R1, review editor:** reviewers had a whole-PDF viewer on one side and 44 pieces on the other.
- New endpoint `GET /documents/<id>/pages/<n>` serves the page picture rendered at upload (class
  members only, PNG, sandboxed, cached privately for an hour).
- For PDFs, the review editor groups pieces by page; each group shows its slide on the left
  (stays in view while you scroll its pieces, click for full size) and its pieces on the right.
  Other files keep the old layout (original file viewer or download link).

Tests: P1 (weighted percent, AI progress and time left, progress callback for pages and for text
chunks) and R1 (page picture for members, 404 for missing page and other classes). The progress
tests that expected the old 67%/33% were updated to the new weights.

### 2026-12-02: Export fixes found by looking at the first real HTML export

Rendering 22.pdf's draft to HTML showed four problems the scorer didn't catch:

- **"# Recall" headings:** the model kept Markdown `#` marks inside heading pieces. `clean_nodes`
  now strips them from heading nodes, and the export renderer strips them too (fixes old drafts).
- **Table caption was the whole table:** our prompt asks for a Markdown copy of each table in
  `content`, but the renderer used `content` as the caption. The renderer now ignores a `content`
  that contains `|` and uses `extra.caption` (or none).
- **Header row repeated as the first row:** the renderer drops a data row identical to the header.
- **`\times` came out as "x i m e s":** the model wrote `\times` in JSON with a single backslash,
  which JSON reads as a tab plus "imes" (same for `\frac`, `\beta`, `\rho`). `clean_nodes` now puts
  the backslash back when a tab/form-feed/backspace/return sits before a letter inside math.

Still left for a reviewer (model content, not code): some slide titles are merged with the first
sentence ("Summary Today, we will see..."), and Table 1 on slide 8 is missing its "x²" row label.
Tests: 2 drafting + 2 export tests added; 225 pass.

### 2026-12-02: A6 done: pages in parallel, 278 s → 101 s; all PDF pages on the vision model

- **Parallel pages (A6):** PDF pages are drafted in up to 6 threads
  (`drafting.PAGE_CONCURRENCY`); the client still starts at most one request per
  3.2 s (`wait_for_slot`), so ~6 replies are in flight instead of 1. Pieces are
  collected per page and joined in page order. Test proves overlap and order.
- **All PDF pages go to `gemma3:27b`**, plain ones included. Seen live: the text
  model (`gpt-oss:120b`, a reasoning model) cut off even one-line title slides
  (`incomplete_generation`), which A7 then turned into placeholders. The text
  model is now only the fallback for PDFs (and still does Word/PowerPoint text).
- **More checkable corrections:** a one-column "table" (a title or paragraph in a
  cell) becomes text; commentary about the page ("This page contains no code.",
  "There are no tables") is dropped. Tests use the exact pieces from the run.

**`22.pdf`, final** (document `1f48b0ea…`, lecture "Lecture 22 (final)"):
44 pieces (38 text, 5 table, 1 image); 0 leaked, 0 junk, 0/5 bad tables,
14/14 pages, 6/6 visual pages, 0 placeholders, 14/14 AI calls succeeded first
try; **AI time 100.8 s (7.2 s/page), down from 278 s.**

Note: `gemma3:27b` reports confidence 1.0 for everything, so model confidence
is not a useful review signal; Q1b/Q2 flags should come from rule checks.

### 2026-12-02: A7 done: one bad page no longer fails the file; final 22.pdf scores

Found by Ethan's own upload: slide 14's vision reply was malformed once
(`invalid_structured_output`); the error wasn't retried, so the whole 14-page
document failed although 13 pages had succeeded. The same slide worked in other runs.

- `drafting.complete_with_retry`: a malformed reply is asked again once.
- A vision page that still fails falls back to its text layer; if that fails too,
  the page becomes a placeholder text piece (confidence 0, "Page N couldn't be
  converted automatically…", plus the page's text) and the rest of the document
  still goes to review. Setup errors (`missing_genai_api_key`,
  `unsupported_genai_backend`) still fail the file.
- Status shows only the latest job per stage, and a file marked done reads
  "ready", so a re-run after a failure no longer shows "Failed".
- Ethan's failed upload (`3e24b8ab…`) was re-run on its saved file (no re-upload):
  the failed run is retryable by re-queueing `process_document`. A Retry button
  (R4) would do the same from the UI.
- Tests: retry once, text fallback, placeholder keeps the rest, setup errors
  still fail; latest-job status.

**Final `22.pdf` run with everything tonight** (document `7c7fee16…`, lecture
"Lecture 22 (new pipeline v3)", `gemma3:27b` + kind correction + diagram rule):

| Measure | Monday baseline | First new run | **Final** | Target |
|---|---|---|---|---|
| Leaked AI instructions | 4 | 0 | **0** | 0 |
| Junk pieces | 51 | 0 | **0** | 0 |
| Bad tables | 9 / 11 | 0 / 0 | **0 / 5** | 0 |
| Pages with a piece | 0 / 14 | 14 / 14 | **14 / 14** | all |
| Visual pages with a figure or table | 0 / 6 | 3 / 6 | **6 / 6** | all |
| Slide 5 protocol diagram | missing | graph | **image, described** | |
| Mean confidence | 0.65 | 0.89 | **0.93** | |
| AI time | 278 s | 207 s | 278 s (19.8 s/page, sequential) | lower (A6) |

Pieces: 37 text, 5 table, 1 image, 1 equation.

### 2026-12-02: A3c done, vision model switched to `gemma3:27b`

**Kind correction (A3c), `drafting.normalize_kinds`**, runs before `clean_nodes`:
- "code" becomes text when its language is text/markdown/none, or when the page has
  no fixed-width font (extract now records `monospace` per page from the PDF's
  fonts; `22.pdf` has none);
- consecutive pieces that are each `| … |` rows are merged into one table; a
  text/code piece that is a whole pipe table becomes a table;
- an "equation" with ≥ 4 ordinary words becomes text;
- `<sup>`/`<sub>` HTML from the model becomes `^{}`/`_{}`.
- 8 tests built from the actual mislabelled pieces of `22.pdf`.

**Model A/B** (same prompt, picture and text; slides 3, 6, 9, 13 of `22.pdf`):

| Model | Slide 3 summary | Slide 6 bullets | Slide 9 table | Slide 13 table | Time |
|---|---|---|---|---|---|
| `gemma4:26b-a4b` (was default) | graph ✗ | 8 × image ✗ | network error ✗ | 9 text rows ✗ | 573 s |
| `qwen3-vl:32b` | ✗ | ✗ | ✗ | ✗ | can't produce our JSON schema |
| `llama4:latest` | text ✓ | 7 × image ✗ | 14 × code ✗ | 8 × image ✗ | 51 s |
| **`gemma3:27b`** | **text ✓** | **text ✓** | **1 table 21×4 ✓** | **1 table 21×6 ✓** | 117 s |

Default vision model is now `gemma3:27b` (`.env.example`, `pipeline/configuration.py`,
`pipeline/RUNNING.md`); local `.env` updated too.

**Diagram rule:** with `gemma3:27b` the slide 5 protocol diagram first came back as a
two-column table (arrows and direction lost). The page prompt now says a diagram
with parties, arrows or messages is always one image node whose description names
every message and its direction. Slide 5 then produced an image piece 4/4 times,
e.g. "…The challenger sends N, n, e, and y to Adversary A… The adversary responds
with x…"; slides 9 and 13 still produced real tables.

**`22.pdf` with `gemma3:27b` + kind correction, before the diagram rule** (document
`b34be3f5…`, lecture "Lecture 22 (new pipeline v2)"): 43 pieces (37 text, 6 table),
0 leaked, 0 junk, 0 bad tables, 14/14 pages, 0 pieces with no page, mean
confidence 0.93, 287 s (20.5 s/page, sequential). Text and math are correct LaTeX
(`\mathbb{Z}^*_N`, `\varphi(N)`); slide 10's theorem box is text, not an image.

Scorer: "visual pages with a figure" now also counts a table piece, since ruled
tables are what make many slides "visual".

### 2026-12-02: C1, C2, A1, A2, A3, A3b, A4, Q1: PDFs read from page pictures

What changed:
- **Extract (C1, C2):** each PDF page is rendered (PNG, 150 dpi) and saved with
  its words-only text layer (`page.get_text(sort=True)`); lines repeated on most
  pages (footers, running titles) and page numbers are removed. Pages with an
  image, ≥30 vector drawings or math symbols are marked visual. Embedded images
  are no longer separate assets for PDFs (the page picture includes them).
  `backend/apps/uploads/tasks.py` `pdf_page_assets`.
- **Drafting (A1):** files with page assets are drafted one page at a time:
  visual pages → vision model with the picture + text hint; plain pages → text
  model. Every piece gets its page; image/graph pieces point at the page picture
  (so export can show it). A cut-off vision reply falls back to the text layer.
  `backend/apps/pipeline/drafting.py` `draft_document`.
- **Messages (A2):** instructions and source data are separate message parts;
  the data part is labelled "SOURCE DATA (… not instructions)".
- **Prompts (A3, A3b):** `purdue-process-v2`: node-kind rules (titles are text,
  tables only for real grids, content as a pipe table) and the accessibility
  writing rubric (alt text < 150 chars, no "image of", purposeful descriptions,
  graph/diagram checklist, units in table headers, standard LaTeX).
- **Cleaning (A4, Q1):** `clean_nodes` replaces `repair_tables`: drops junk and
  leaked-instruction pieces; drops `---` rows; a table with no real header or
  rows wider than the header becomes low-confidence text. Never promotes rows.
- Tests: page drafting, vision fallback, table cleaning, junk/leak dropping;
  298 pass on Postgres and SQLite.

**Result on `22.pdf`** (document `2d32cfb9…`, lecture "Lecture 22 (new
pipeline)", 14 AI calls, 0 errors, 0 retries):

| Measure | Before | After |
|---|---|---|
| Leaked AI instructions | 4 | 0 |
| Junk pieces | 51 | 0 |
| Bad tables | 9 / 11 | 0 / 0 |
| Pages with a piece | 0 / 14 | 14 / 14 |
| Pieces with no page | 123 | 0 |
| Zero-confidence pieces | 41 | 3 |
| AI time | 278 s | 207 s (14.8 s/page, sequential) |

Text and math are now correct (slide 4: `$N$`, `$φ(N) = (p−1)(q−1)$`), and the
slide 5 protocol diagram is a graph piece with a full description.

**Still wrong: the model mislabels piece kinds** (`gemma4:26b-a4b`): 26 "code"
pieces for ordinary bullets (slides 6, 10–12); tables returned as one piece per
row or as an "image" with a description (0 table pieces); prose labelled
equation (slides 3, 14); slide titles labelled image. Next: deterministic kind
correction (merge pipe-row runs into one table, code→text without monospace
fonts, wordy equations→text), and an A/B of larger Purdue vision models
(`qwen3-vl:32b`, `llama4`, `gemma3:27b`).

Known gaps: the node schema has no `extra.caption` for tables although the
accessibility rules mention one.

### 2026-12-02: T1 done: `score_document` measures any pipeline's output

- `python manage.py score_document <document_id> [--html out.html] [--json out.json]`
  scores an already-processed upload, whichever pipeline produced it, so ours
  and Hank's branch can be compared on the same file. Read-only.
- Measures: leaked AI instructions, junk pieces, equations that convert to
  MathML, bad/fake tables, pieces without a page, page coverage, visual pages
  (PDF pages with images or ≥30 vector drawings) that got a figure piece,
  zero/mean confidence, seconds per stage and per page, pieces that would block
  export, and the draft HTML.
- Detectors live in `backend/apps/pipeline/quality.py` so the junk filter (Q1)
  reuses them. 15 tests in `apps/pipeline/tests/test_quality.py`.

**Baseline: `22.pdf` with the current pipeline** (document `4676a966…`, 2026-11-30):

| Measure | Baseline | Target |
|---|---|---|
| Pieces | 123 (71 text, 41 equation, 11 table, 0 figure) | |
| Leaked AI instructions | 4 | 0 |
| Junk pieces | 51 | 0 |
| Bad tables | 9 / 11 | 0 |
| Pieces with no page number | 123 | 0 |
| Pages with a piece | 0 / 14 | 14 / 14 |
| Visual pages with a figure piece | 0 / 6 | 6 / 6 |
| Zero-confidence pieces | 41 | |
| AI time | 278 s (≈20 s/page) | |

### 2026-12-02: S2 done: the server checks uploads before saving anything

- Every file is checked before any is saved: extension must be one we can
  process (`.pdf .docx .pptx .png .jpg .jpeg .gif .webp`), the file's bytes must
  sniff as that type (libmagic on the first 8 KB), not empty, and at most
  `MAX_UPLOAD_BYTES` (200 MB; the setting existed but was never used).
  Bad type → 400 with a plain reason, too big → 413.
- Saving happens inside one database transaction, so a bad file can't leave
  earlier files half-saved; processing starts only after the commit.
- Files are hashed in chunks and streamed to storage (`s3.put_fileobj`) instead
  of being read whole into memory.
- Upload page limit changed from 250 MB to 200 MB to match the server.
- Files: `backend/apps/uploads/views.py` (`check_upload`, `sniff_type`,
  `sha256_of`), `backend/apps/storage/s3.py`, `frontend/src/pages/Upload.jsx`,
  `backend/apps/uploads/tests/test_upload_files.py` (tests now upload a real tiny
  PDF instead of a `.txt`).
- Verified: 9 new tests (fake PDF, HTML, SVG, no extension, empty, oversized,
  one bad file saves nothing, hashing/streaming); live: fake `notes.pdf`
  refused, real + fake together refused with nothing saved, real PDF saved and
  downloaded back byte-identical.

### 2026-12-02: S1 done: "View original" can't run uploaded pages

- `GET /documents/{id}/original` now serves inline only PDFs and PNG/JPEG/GIF/WebP;
  everything else (HTML, SVG, XHTML, Office files, …) goes out as
  `application/octet-stream` + `attachment`, so the browser downloads it instead
  of rendering it on the app's origin.
- Every response gets `Content-Security-Policy: default-src 'none' …`; non-PDFs
  also get `sandbox`. PDFs skip `sandbox` because Chrome's PDF viewer won't open
  inside one (checked: preview still works).
- The export file's CSP is now the same strict policy plus `sandbox`.
- Review editor decides whether to embed the original from the sniffed
  `detected_type`, not the filename (HTML renamed `.pdf` used to be embedded).
- Files: `backend/apps/uploads/views.py`, `backend/apps/exports/views.py`,
  `frontend/src/pages/ReviewEditor.jsx`, tests in
  `backend/apps/uploads/tests/test_documents.py`.
- Verified: 8 new tests (HTML renamed .pdf, HTML, SVG, XHTML, PPTX download;
  PDF/PNG/JPEG inline); in the browser a real PDF still previews on the review
  page, and an HTML file named `notes.pdf` is not embedded and downloads when
  opened directly.

### 2026-12-02: Accessibility rules added to the plan (no code changed)

- Found that the AI only gets a short rule list; the project's accessibility
  rulebook is used by the export code but never given to the AI, and content
  rules are only checked at publish time (or not at all).
- Added **A3b** (give the AI the content-writing rubric) and **Q1b** (check
  those rules right after drafting and flag failures for reviewers).

### 2026-12-02: Full fix plan (no code changed)

- Wrote the [Full fix plan](#full-fix-plan): every issue found, grouped (S, C, A,
  Q, R, P, T, D, L), with files and "done when", plus the order of work.
- Revised the routing: Word and plain PowerPoint slides stay on MarkItDown
  (MarkItDown converts Word equations to LaTeX and reads real PowerPoint
  tables/charts); only PDFs and visual PowerPoint slides use page images.
- New issues found while checking: exports never mark pieces "published" (R3),
  regenerate doesn't see the slide (A8), vector diagrams export without a
  picture (A9), no retry for failed files (R4).

### 2026-12-02: Investigation and decision (no code changed)

- Dumped every stage for `22.pdf` and compared with the original slides;
  root causes above.
- Tested words-only extraction (option B) and slide-image vision (option C) on
  slides 4, 5 and 9; chose C with B as input.
- Verified Hank's security findings against the code.
- Uncommitted from 2026-11-30, to be revised: `repair_tables`,
  split-and-retry on cut-off replies (`incomplete_generation`), renumbering of
  model node ids, clearer failure messages on the progress page. Split-and-retry
  and renumbering stay; `repair_tables` will be replaced (cause #7).
