# Changelog

## Unreleased

- Bundled catalogue without distributed facts (spec v1.36): `build_catalogue_snapshot.py --verify --unpack-to`
  drops the `prebuilt_facts` table (with it a snapshot exceeds GitHub's 100 MB per file) and reports
  `prebuilt_facts_dropped`. A server whose catalogue has the same import as the published snapshot but not
  its facts (one seeded from such a bundle) takes that snapshot once for the facts.

## 0.7.0 (2026-12-03)

Distributed facts for claims, ehr and registry: the catalogue snapshot data-20261102 was rebuilt with
126,405 fact rows from 1,197 studies, and 0.7.0 takes that rebuild on its first daily update (spec v1.35),
so `find_facts` answers from stored facts without reading PDFs.


- Rebuilt snapshots (spec v1.35): a manifest records its database's `latest_import`; a server takes a
  snapshot of the date it already holds when that import is newer than its own, so the same exports rebuilt
  with new distributed facts (claims, ehr and registry) reach it. A manifest without the field changes nothing.
- OMOP concept ID tables (spec v1.34): under a heading whose text names a concept ID column, integers of five
  to nine digits count as codes, so DARWIN EU and other OMOP protocols get `code_table` rows (system mark
  `OMOP`). Stored locations of rule version 1 are built again on the next `find_facts` naming the study.
- Code table locations (spec v1.33): `find_facts` / `facts` take item kinds `code_table` (where a kept PDF
  lists codes or terms: heading, first and last page with no page limit, coding-system marks, a verbatim
  heading quote) and `section_map` (method, definition and appendix chapters with their pages). They are
  built from the parse alone (no LLM) when a protocol is retrieved, or on the first `find_facts` naming the
  study, stored with its protocol observation and returned only when asked for. The first client batch
  lists `code_tables` instead of `code_pages` and asks not to copy those tables but to write each
  condition's definition logic; pages a code table row covers are no longer noted as uncited.
- Code-list coverage (spec v1.32): the first client batch lists `code_pages` (pages listing eight or more
  distinct ATC/ICD codes) and asks for one `disease_definitions` fact per condition with every code; a saved
  analysis notes in `missing_information` the code pages no fact cites. Bookmarked appendices that list codes
  are read even when the body never cites them.
- A PDF of three or more pages with fewer than two pages of text (a scan with a typed approval page, a body
  redacted word by word) is `PDF_OCR_REQUIRED` instead of yielding an empty analysis.

## 0.6.0 (2026-11-21)

- Evidence store (spec v1.31): `find_facts` (MCP) and `facts` (CLI) read every saved analysis as one row per
  fact (study design, eligibility, index date, outcomes, data sources with their usage, disease definitions,
  missing information, ...) with page, section, quote and provenance, filtered by study, item kind, source
  type and text, without network. Callers answer from these rows before reading any PDF; the pending tools
  still run afterwards for the comparison export.
- Distributed facts: `export-facts` writes `prebuilt_facts` (values and quote positions with a hash, no quote
  text) and `scripts/build_catalogue_snapshot.py --facts-from` ships them in a snapshot. A user's own analysis
  wins over them; with the PDF of the same SHA-256 kept locally the quote is restored and verified, otherwise
  the row says the quote appears once the PDF is retrieved (`verified_at_build`). The database schema
  version stays 6.
- `prefetch-protocols --source-type <claims|ehr|registry>`: a user-run, resumable fetch of the latest
  protocol of every study of one source type. A rate limit widens the gap between studies to 60 seconds; a
  second one in a row pauses 15 minutes before retrying; three pauses in a row stop the run.
- `facts-site`: one self-contained, read-only HTML page of the facts (escaped, nothing loaded from
  elsewhere), generated locally and not published.
- A quote that writes whole a word the PDF breaks after its hyphen at a line end (`ICD-O-` / `3` quoted
  as `ICD-O-3`) is accepted: the comparison ignores whitespace right after a hyphen, on both sides. The
  workflow now says what the comparison does instead of "ignores whitespace" (spec v1.30, #106).

## 0.5.8 (2026-11-20)

- Quotes a caller saves (`cache_protocol_analysis` analysis and answer, `cache_protocol_answer`) with a null
  `evidence.section` get the section label derived from where the quote sits on its page, by the rule
  server-side extractions use; it stays null when no single section of the page holds the quote. A label the
  caller gives is kept. A configured LLM's question answers (`research_protocol`) are saved the same way, so
  their null labels (a quote moved to another page, a passage added for a data source name) are filled too
  (spec v1.27, #101).
- A tool call with an argument name the tool does not have (a misspelt `page_start` for `start_page`)
  is refused as a validation error instead of running with the default; every tool schema states
  `additionalProperties: false` (spec v1.28, #102).
- An empty `coverage_complete` call made after batches were served but none was cached is refused as
  `INCOMPLETE_EXTRACTION` (naming the first unread offset) when the protocol has more than one batch; it
  used to save the empty analysis. A whole analysis given in one call without cached batches is still
  accepted (spec v1.29).

## 0.5.7 (2026-11-20)

- Fixes from a review of the changes of PRs #81 to #98 (spec v1.26):
  - Caller-assisted extraction: a batch counts as far as it was served when it was cached, so serving an
    offset again with another `max_chars` no longer lets the merge pass with unread sections (or report
    read ones as missing). A `coverage_complete` call without the `question` whose answers the cached
    batches hold is refused (`INVALID_INPUT`) instead of dropping those answers. The analysis is saved
    before the answer, so a refused analysis leaves no answer behind. A repeated final call that carries
    only `missing_information` no longer replaces a saved analysis.
  - `analyze_protocol(force_refresh=true)` at offset 0 discards the study's unfinished batches, the
    provider's too: a server-side extraction that failed after its last batch no longer repeats the same
    error from the same batches.
  - Data source names no longer match across a `;`, a sentence end or another word of the name. The
    naming passage the server adds is looked for near any cited page, never exceeds a quote's 1000
    characters, and a fact with 8 quotes that leave the name out is told so.
  - `evidence[].server` marks written by a caller or a provider are dropped; only the server's own remain.
  - `research_protocol`: the first call after an exploration ended receives its result, also with
    `force=true` (a forced repeat used to discard it and start again); a call without `force` during a
    forced exploration joins it instead of returning the old answer. PDF work of an exploration no longer
    holds the event loop.
  - Questions that name a short section raise only its sibling sections (not its parent, its own
    subsections or background sections), and a section's length counts all its pages.
  - `cache_heading_translations` and `analyze_protocol` (its `force_refresh=true` at offset 0) are marked
    destructive. `cache_heading_translations` reports `reading_changed` and, when the translations
    changed, tells the caller to read the batches again from offset 0. The CLI `analyze` waits for a
    server-side extraction to end, as `ask` does (it returned `status=extracting`, and the extraction stopped
    with the process). An error that repeats after every batch was read tells the caller to use
    `force_refresh=true`. `compare_protocols` sends a last progress
    notification when every protocol is retrieved, and a failed notification no longer stops the tool. A
    tool call that raises is logged on stderr too.
  - Catalogue updates: closing the server no longer waits for an update in progress; work folders an
    interrupted update left behind are removed by a later one; redirects are checked before they are
    followed; a CSV imported after the snapshot was built is kept without downloading it; a manifest must
    name the snapshot it holds; unpacking stops at the size the manifest gives; a failed catalogue
    replacement is logged. `EMA_CATALOGUE_UPDATE=off` also hides `app_update_available`.
  - Development: the pre-push hook skips a push that only deletes a branch (it ran the checks for every
    push); scripts are run as `uv run scripts/<name>.py`; `scripts/check.py` names the failed step when a
    command is missing or no wheel was built; the extraction reference check uses the configured research
    budget and counts it as `research_protocol` does; a required value is a whole number or a code with
    its subcodes (`3` is not stated by `13`); `grade` closes its service.
- An answer to a question holds up to 60 facts (was 30), and the answers found batch by batch while a
  protocol is read are merged like the analysis: the same answer once, and over the limit taken in turn
  from every batch (spec v1.25). With `analyze_protocol(question=...)` readers found 34 to 57 answers in
  the four reference protocols; the first 30 were kept, and the code lists of the appendices, read last,
  were dropped.
- Grading an extraction against the reference (spec v1.24) checks values, not only mentions: an item can
  list the values its fact must state (an age, a period, a code), counted as `correct` and required by
  `minimum.answer_correct`; an exclusion criterion extracted as an inclusion criterion is `misplaced` and
  fails; facts that match no reference item are listed (`--verbose`). The reference gains 18 harder items
  (appendix code lists, thresholds in variable definitions, rows of the sensitivity-analysis table): 100
  items in all. Scripts and reference only; the server is unchanged.
- Merging the batches of an extraction (spec v1.23): list entries that say the same thing in several
  batches (a data source named in each chapter) become one entry with their quotes together, and a list
  still over its schema limit keeps entries taken in turn from every batch instead of the first batches'
  only. A source called both planned and used stays planned.
- `search_protocol_text` and `research_protocol` rank the neighbours of a short section named for the
  question right after it (`beside`): a four-line "Outcomes definition" whose definitions stand under
  "Exposure definition" no longer leaves them outside the passages returned. The outcome reference gains
  four such items (31 outcome items, 82 in all).
- An evidence `section` label retyped with single spaces is accepted (PDF headings keep runs of spaces);
  a repeated `coverage_complete` call with an empty analysis and no cached batch no longer replaces a saved
  analysis with an empty one (spec v1.22). Both were met by readers while the extraction reference was
  graded on this version.
- The extraction reference gains outcome definitions (spec v1.21): `tests/fixtures/extraction_gold/outcomes.json`,
  27 items of the same four protocols (the outcomes named, the registers and records they are identified
  from, codes, alternative definitions, what is left to the SAP). The reference is one file per topic;
  `scripts/extraction_eval.py`, the `gold` step of `scripts/check.py` and the monthly snapshot build read
  them all. `minimum.cohort_found` of a reference file is now `analysis_found`.
- Searching a protocol with a question (`research_protocol`, `search_protocol_text`) no longer counts the
  question's grammatical words (each, from, which, ...), matches one English word in its plain plural or
  singular too (outcome / Outcomes), weighs a word in a section title more, and returns a lower-ranked page
  of a hit's section beside that hit. The outcome reference found the outcome sections of two protocols
  outside the passages returned for an outcome question.
- Extraction is checked against a hand-read reference (spec v1.20): the eligibility criteria of four
  protocols, 51 items, in `tests/fixtures/extraction_gold/` (descriptions, pages and short locating
  patterns; no protocol text). `scripts/check.py` gains a `gold` step, so every push checks that each item
  is still found on its page, served to the reader, returned for the question and accepted as evidence;
  `scripts/build_catalogue_snapshot.py` runs the same reference on every monthly snapshot and says not to
  publish when it fails. `scripts/extraction_eval.py` also fetches the reference protocols, asks EMA
  whether they are still the latest, and grades a saved extraction (`grade`, `run`).
- `search_protocol_text` and `research_protocol` return the pages on which a matching section continues
  (`continues`; up to three pages either way, outside `limit`). The second half of a list of criteria on
  the next page, which holds none of the query's words, was missing from the passages for a question.
- Results record what produced them (spec v1.19): an analysis's `source`, and the `versions` of an answer
  and of a comparison, carry the application version, the catalogue snapshot date and the parser version;
  the comparison table ends with them. With catalogues now updating by themselves, a result that differs
  from last month's shows what changed. Saved results keep the versions they were made with.
- `catalogue_status` reports `app_version` and, when the daily look at GitHub saw a newer release,
  `app_update_available` with how to update. The server never replaces itself, and no extra request is made.
- The bundled catalogue follows the published snapshots: at an application release,
  `scripts/build_catalogue_snapshot.py --verify <dir> --unpack-to data/ema.sqlite3` replaces it with the
  latest verified snapshot, unless it already holds the exports of that snapshot's date (0.5.7 ships the
  database imported from the 2026-11-02 exports, the date of `data-20261102`). The database is no longer
  committed month by month (`docs/release.md`).

- Internal: the conditions of a search travel as one `SearchRequest` (in `storage.py`) instead of up to
  twelve positional arguments through `Repository.search` and the screening helpers; variations are made by
  name (`dataclasses.replace`). The MCP and CLI adapters call the service with keyword arguments, and the
  options of `search_studies` and `compare_protocols` are keyword-only. An unused helper (`_union`) is
  gone. Search and screening results are unchanged.

- Newer catalogues arrive without changing the pinned version (spec v1.18): at start, at most once a day and
  outside any tool call, the server looks for a newer catalogue snapshot in this project's GitHub releases
  (`data-YYYYMMDD`), verifies it (manifest, both SHA-256, schema, integrity) and replaces the catalogue
  tables; analyses, answers and PDFs are kept. `EMA_CATALOGUE_UPDATE=apply|check|off` (default `apply`);
  only the database seeded in the user data folder is updated automatically. `ema-rwe update-catalogue
  [--check] [--file --manifest]` updates any database, also from a hand-downloaded snapshot.
  `catalogue_status` reports `catalogue_snapshot` and `update`. The requests go to GitHub, never to EMA.

- CLI subcommands and MCP tools are checked against each other (spec v1.17): `tests/test_cli_mcp_parity.py`
  fails when a parameter, a required flag, a default, a choice list or a bound exists on one side only. The
  check found no missing argument; it aligned two bounds: `compare_protocols`, `research_protocol` and
  `cache_protocol_answer` now state the 2000-character question limit in their schemas (the core already
  refused longer ones), and `cache_protocol_analysis` refuses a longer question with the batch that carries
  it instead of at the final save.

- Every MCP tool has a title and the four MCP hints (read-only, destructive, idempotent, open world), so a
  client can tell which calls change or replace something and which reach EMA or the configured LLM
  (spec v1.16). Seven tools are read-only; six may replace stored data without keeping a copy (two of them,
  `cache_heading_translations` and `analyze_protocol`, marked so in spec v1.26).
- `compare_protocols` reports progress per study while it retrieves protocols, and a server-side
  `analyze_protocol` per finished batch, to calls that ask for progress. Tools and arguments are unchanged.

- `research_protocol` with a configured provider no longer holds one tool call until the answer is ready
  (about two minutes for a full-text answer, close to a client's tool timeout): after `LLM_WAIT_SECONDS` it
  returns `status=answering`, the exploration goes on in the server, and calling again with the same
  question joins it and collects the answer (spec v1.15). The CLI `ask` still waits to the end.

- Server-side extraction keeps each finished provider batch in the database (spec v1.14). After a failed
  batch or a server restart, the next `analyze_protocol` asks the provider only for the batches still
  missing; before, every batch was sent again. A failing batch no longer discards the batches running
  beside it. A saved batch is reused only for the same section texts, PDF, model, prompt and reading;
  `progress.reused` reports how many were.

- Development: `uv run scripts/check.py` runs every check a change must pass (the version written the
  same everywhere, `uv.lock`, ruff, pytest, the build and the wheel's contents); `.githooks/pre-push` runs it
  before each push once `git config core.hooksPath .githooks` is set. No hosted CI is used. Development tools
  moved from the `dev` extra to the `dev` dependency group, so `uv run pytest` works without `--extra dev`.

- A verbatim quote a caller gives on the wrong page is moved to the nearest page that holds it instead of
  refusing the batch (analyses and answers); a quote found on no page, or equally near on both sides, is
  still refused (spec v1.13).
- `evidence[].server` marks what the server did to an item: `source_name` for a passage it added because it
  writes the data source's name, `page` for a corrected page. The comparison table lists the page of a naming
  passage apart from the pages that state the definition. The field is optional: the extraction schema
  version and fingerprints are unchanged, and saved analyses read as before.
- The quote minimum (8 characters) and the limit of 8 quotes per fact are stated in the batch instruction
  and the schema descriptions; callers kept running into both.

- A PDF is parsed once per process: parsed pages are cached by the PDF's bytes, parser version and reading
  (the eight most recent; concurrent requests parse once). Every tool call of a caller extraction used to
  parse the PDF again; on four real protocols a call after the first went from about 1.5 s to 10-60 ms (spec v1.12).
- Section text handed to a reader (analysis batches, search, read, the server LLM) has runs of three or more
  spaces shortened to two: 5-18% fewer characters on those protocols, so fewer batches. Quotes copied from it
  verify as before; section splitting and the parser version are unchanged.
- Data source names are checked by their words, in order, case and punctuation aside, with up to three other
  words in between (a table breaks a name over lines). When the quotes leave the name out but the protocol's
  methods text writes it (a cited page first, else the nearest), the server adds the naming passage as a
  quote instead of refusing the batch; a name written nowhere outside the contents, references, background
  and checklists is refused with a message that names it. Whole words only: `HES` no longer matches
  inside another word.
- The MCP server logs one line per tool call to stderr (duration, response size, status, PDF parsing);
  `scripts/time_tools.py` times the tool calls of an extraction without an LLM.

- Internal: `service.py` is split by moving its code unchanged. `Service` keeps every method and signature;
  the bodies live in `catalogue.py`, `screening.py`, `protocols.py` and `extraction.py` (mixins of
  `Service`), the unmatched-query log in `unmatched.py`. No tool, schema or behaviour changes.

- Batches of a caller's unfinished extraction are kept in the database (`extraction_batches`, a user-side
  table outside the schema version) instead of server memory: a server restart, another process (each CLI
  call) or context compaction no longer loses them (spec v1.11).
- The final `cache_protocol_analysis(coverage_complete=true)` refuses to save while a batch was never read
  and cached (`INCOMPLETE_EXTRACTION`, naming the offset to read), and a `batch_offset` that no
  `analyze_protocol` response returned is refused (`INVALID_INPUT`). Before, a caller that miscounted the
  next offset saved an analysis that silently lacked those sections (2 of 8 trial runs did).
- One pass: `analyze_protocol(question=...)` lets the caller answer the question while it reads the
  batches; `cache_protocol_analysis` takes `question` and each batch's `answer`, and the final call saves
  the merged answer for `research_protocol` and comparisons (`answer_saved`). `compare_protocols` lists one
  pending tool per study instead of two (two remain with a configured server LLM). CLI: `analyze --question`,
  `cache-analysis --answer --question`. In a trial on real protocols it needed a fifth fewer tool calls and
  lost no reference item, but the caller's time did not measurably change; quoting by line number was
  tried and not adopted (`docs/validation.md`, 2026-11-19).

## 0.5.6 (2026-11-03)

- Imports read the protocol columns of the November 2026 Studies export ("Initial protocol file - URI",
  "Updated protocol file(s) - URI"). Before, a study imported from that export lost `protocol_listed`, so
  ranking could not tell studies with a protocol and `backfill-protocols` queued none.
- The bundled catalogue is the 2026-11-02 export (3,343 studies).

## 0.5.5 (2026-10-09)

- A typed export (`<date>_<claims|ehr|registry>_export-data.csv`) tags its studies by its file name on
  every import route: CLI `import-csv` (any path) and `import_catalogue_csv`/`import-all` (any import
  folder, not only `source_type/`). Before, `catalogue_status`, which reads the type from the file name,
  reported such a file's type as imported while no study carried the tag.
- `research_protocol`'s `exploration_limit_reached` returns the `reading` to pass to
  `cache_protocol_answer`; the comparison instruction says to pass the reading when caching.
- Question exploration keeps one reading (spec v1.10): `research_protocol` does the full-text pass, the
  first search it hands the caller, the provider loop's search/outline/read, evidence validation and the
  cache key under the translations it started with, so work read under other translations is never cached
  as the starting reading. Outline, search and read responses name their `source.reading`; a caller seeing
  another reading than `research_protocol` returned starts again (no tool rejects it: a change and change
  back the caller misses is a known limit).
- Class expansions return every omitted member (54 at most today) instead of 30.
- Import records are kept per content and kind (`<sha256>:<type>` for a typed export): byte-identical
  exports of different kinds, which overlapping types allow, no longer overwrite each other's record, so
  `catalogue_status` and snapshot manifests stay right. Schema unchanged.
- Medicine names relate as equivalent, broader, narrower or different (spec v1.9): a catalogue name
  without the strain or type the query gives (`influenza, live attenuated` for an H5N1 vaccine) becomes a
  category term, not a synonym. Class expansions list the EMA records left out because the catalogue names
  their code otherwise (`omitted_members`, every one, and `omitted_members_total`): 86 across all
  classes, mostly true members named differently from their ATC substance (recombinant factor VIII
  INNs, vaccine products), some EMA code errors; the caller adds those that belong to a requested class.
  A current product name without its `(previously ...)` note (Icandra, GoResp Digihaler, Vantavo) now
  resolves like the full name; a name shared by different ingredient sets is not used.
- Heading readings are consistent across server processes (spec v1.8): the language and heading
  translations of each PDF move from `<protocol_id>.headings` into the user database (`protocol_readings`;
  an existing `.headings` is adopted once). A translation change retires the PDF's analysis in the same
  transaction, and an analysis is saved only while the PDF is still read the way it was extracted
  (`source.reading`, checked in one write transaction; otherwise `READING_CONTEXT_CHANGED`), so another
  process sharing the database cannot save or serve an analysis read under old translations. Callers pass
  `reading` to `cache_protocol_analysis` (CLI `--reading`); English protocols may omit it, and analyses
  saved before readings were recorded stay cached for them.
  Comparisons check the reading too; question answers are explored and cached under one reading
  (`research_protocol` returns it, `cache_protocol_answer` takes it, CLI `cache-answer --reading`); a first
  language check never overwrites translations saved meanwhile.
- Catalogue snapshots (code/data versioning plan, stage 1): `scripts/build_catalogue_snapshot.py <YYYYMMDD>`
  builds a database from exactly the four exports of one refresh (full Studies plus claims, ehr and
  registry; a missing or duplicated kind stops it), keeps the committed database's protocol observations,
  compacts and checks it, and writes the database, its gzip and `manifest.json` (schema, SHA-256 before and
  after compression, export files and rows, observed and backfilled studies) for a `data-YYYYMMDD` GitHub
  release. `ema_rwe.snapshot.verify_snapshot` (CLI: `build_catalogue_snapshot.py --verify <folder>`) checks a
  downloaded snapshot against its manifest; a manifest without its checksums is `SNAPSHOT_INVALID`.
  Servers do not fetch snapshots yet (stage 2).
- Medicine names correspond by whole words, never by letters (spec v1.7): an EMA dictionary code joins the
  catalogue's name for it only when the words of one name, salts aside, contain the other's, and numbers
  both names give (types, valency) agree. A prodrug or conjugate named with a prefix stays another medicine
  (fosaprepitant no longer adds aprepitant; 29 such latent pairs, e.g. omeprazole and esomeprazole, are
  separated), while qualifiers and word order no longer block a join (human insulin (rDNA), HPV and
  hexavalent vaccines). Names split into ingredients only at separators outside brackets. Of 5,404
  catalogue and EMA names, 30 expansions change: 17 better, 12 neutral, 1 worse (the antiemetic class
  A04 no longer lists fosaprepitant, whose code the catalogue names aprepitant).
- `catalogue_status` judges freshness per export (spec v1.7): `status=current` needs the full Studies
  export and every imported source-type export within the TTL, so a fresh registry export no longer makes
  an old full export look current. `exports` gives each export's file, date and status,
  `missing_source_type_exports` the type exports never imported, and `snapshot_aligned=false` (exports of
  different dates) is flagged with `snapshot_note`; only an expired export or a missing full Studies export
  recommends a browser export (AGENTS allows one export). `age_seconds` is now the full export's age.
- Re-saving different heading translations also cancels the study's server-side extraction, running or
  finished but not collected, so a result read under the old translations is never saved or returned.
- The MCP instructions state the rules (workflow resource, asking for source type and countries above
  the screening limit, no silent subset, every pending tool, planned sources are not used, verbatim quotes
  with physical pages) within their first 512 characters, before the procedure.

## 0.5.4 (2026-10-06)

- Non-English protocols (spec v1.6): section roles are read from English translations of their headings, so
  background, reference, administrative and contents chapters are no longer read; sections whose
  translated heading names no role are still read, since the English signal words cannot read the text
  (15 local non-English protocols: 1.63M -> 1.54M characters read, no required passage lost). `analyze_protocol` checks the language once per PDF; the
  configured LLM translates the headings, otherwise it returns `status=needs_heading_translation` and the
  caller saves translations with the new tool `cache_heading_translations` (`{}` keeps reading every
  unrecognised section). Translations are stored beside the archived PDF (`.headings`) and also apply to
  the exploration tools; re-saving different translations discards that PDF's analysis and held batches.
  The CLI saves translations with `ema-rwe cache-headings <protocol_id> <file.json>`.
  Saved translations are part of the research-answer cache key, so an answer cached before translation
  is not reused afterwards; callers resolve `needs_heading_translation` before `research_protocol`.
- Release audit: the CLI gains `ema-rwe cache-answer <protocol_id> <question> <file.json>` (the CLI side of
  `cache_protocol_answer`). The `analyze_protocol` description and the comparison instruction name
  `needs_heading_translation` and `extracting`; `cache_heading_translations` returns `study_id`; a failed
  server-side heading translation says so; `refresh_drug_dictionary` notes that `salt_word_candidates`
  are for maintainers. Documentation drift found against the code was corrected (README_DEV, docs, spec
  v1.5/v1.6, `.env.example`, AGENTS.md).
- `ema-rwe import-all` and `ema-rwe merge-observations`, the commands that build the bundled database,
  end with `VACUUM` (the result reports `bytes_before`/`bytes_after`). On a copy of the current bundle:
  45.8 MB -> 43.1 MB, gzip 17.1 MB -> 12.1 MB. The committed database is compacted at its next rebuild.
- Salt words: choline, diolamine, meglumine, semisodium and anhydrous are counter-ion/hydrate words (a base
  name now finds e.g. Yselty, Orepaxam and Vyndaqel); words reviewed as other substances or product lines
  (disoproxil, pegol, ...) are listed separately. `refresh_drug_dictionary` reports unreviewed candidates
  as `salt_word_candidates`; additions stay a code-review decision.
- Protocol structure detection is generalised (spec v1.5, parser `structural-v24`; cached analyses and
  research answers are re-extracted):
  - Section roles drive three separate decisions. Contents, background, administrative, reference and
    checklist sections are not read; ethics, safety-reporting and dissemination chapters (`conduct`) and
    amendment chapters (`amendments`) are read, and the extraction prompt keeps superseded amendment
    conditions apart from current ones. A method quote is rejected only when it occurs solely in
    references, contents, background or checklist text. Each section records its `role_basis`.
    Unknown sections are read once the protocol body has started unless their chapter is background,
    administrative or references, and always when the English role words recognise few of a document's
    headings (another language or template). A section with few citation marks (years, et al, DOIs) is
    not treated as a reference list.
  - Section numbers are parsed alike for arabic and roman numbering (`II.4`); a single-level number is a
    heading when its title is in capitals or is an EMA PASS template chapter title (`13 References`).
    A first level above 30 or a jump far past the current chapter is a code or value, not a section.
    Unnumbered all-caps lines naming a method topic are headings; a number followed by a lower-case word,
    and an appendix line that reads as a sentence, are not.
  - Without bookmarks, a contents page marks where sections start (never chapters or roles, which can
    drift) once its printed-to-physical page offset is confirmed by at least three entries; otherwise a
    larger or bold line with the next chapter number is a chapter heading. Outline titles start sections, and text above them stays in the previous chapter.
    List-of-tables/figures bookmarks are ignored as navigation.
  - The ENCePP checklist range runs from its title or heading to the next appendix or chapter, and only
    when questions and Yes/No/N/A answer columns follow; a title merely listed in contents is kept as text
    with a warning.
  - `scripts/structure_eval.py` measures structure detection reproducibly (PDF hashes, parser version,
    denominators, a template-family dev/eval split and independent eval labels).
- Prompts no longer encode examples from individual verified studies: the stated-count rule covers any
  list (outcomes, endpoints, cohorts, analyses, definitions) instead of "two types of outcomes", the
  database rule asks for every database named for the study with its supported usage (an assessed one is
  a candidate) instead of naming abstract/feasibility sections, and the linkage rule drops the
  hospital-network example. The `COUNT_CLAIM` audit (it matched 2 of 433 local protocols) is removed.
  Translation instructions say non-English instead of Japanese; checklist and category examples are
  marked as illustrations. Cached analyses and research answers are re-extracted (fingerprint and
  explorer version change).
- Fixes from an external review:
  - A page without a text heading that starts a new bookmark chapter no longer inherits the previous
    page's heading (a methods chapter after `BACKGROUND` was read as background and its quotes rejected
    with `EVIDENCE_WRONG_SECTION`). A top-level bookmark chapter with a known role sets the parent
    context; appendix references are matched against the whole bookmark path, and `annexes` counts as
    an appendix title.
  - A quote must have 8 characters once whitespace is collapsed: a blank quote normalized to an empty
    string and was "found" on every page.
  - Server-side extraction tasks are keyed by study and fingerprint: a protocol that changes during
    extraction cancels the old task instead of returning or saving the old PDF's result.
  - Facts beyond the schema limits when batches are merged, and `missing_information` overflow, are
    reported with counts in `missing_information` instead of being dropped silently.
  - A catalogue ATC name matches an EMA medicine only when every ingredient on each side corresponds to
    one on the other (`metformin` no longer matches empagliflozin + metformin).
  - The first copy of the bundled data goes through a temporary file and a rename, so an interrupted or
    concurrent first start cannot leave a truncated database that later starts skip.

## 0.5.3 (2026-10-03)

- A `get_study` refresh keeps an exported study's source-type tags (an empty set means `others`); only a
  study known solely from its detail page takes the page's F8.7 values.
- The CLI `search` searches every study by default, as MCP does (`--darwin-only` restricts it;
  `--all-studies` is accepted and ignored). The CLI takes the MCP arguments it lacked: `analyze --detail`,
  `cache-analysis --batch-offset`, `comparison --detail`, `outline --limit --detail`,
  `pdf-search --limit --max-chars`, `pdf-read --max-chars`.

## 0.5.2 (2026-10-03)

- The caller procedure `docs/mcp-workflow.md` ships in the wheel and is served as the MCP resource
  `ema-rwe://docs/mcp-workflow`; the server `instructions` point to it, so clients installed with
  `uvx` can read it without a checkout.
- Tool schemas state the ranges the server already enforced (`get_protocol_outline`,
  `search_protocol_text`, `read_protocol_text`); `compare_protocols`/`search_studies` descriptions,
  the `needs_narrowing` next action and CLI help match the actual ranking, narrowing and defaults.
- Documentation brought in line with the implementation: medicine matching and expansion, backfill,
  concept blocks, ranking, narrowing (`facets.conditions` is not a filter), analogous reruns, protocol
  version selection, cache TTLs, server-side extraction conditions, `.env.example` LLM defaults (empty
  integer values failed at startup) and the Codex sample (Playwright disabled until configured).

## 0.5.1 (2026-10-03)

- The backfill also records, from a PASS information table's medicine fields, the catalogue's own class
  names and the ATC codes written there (a code split across a line is rejoined; 'code (name)' fields
  give each code to the name after it); a code with no known name is kept under the catalogue's name for
  it or as the code. Codes in the protocol body are not used: they also define exclusions, outcomes and
  covariates. Recorded codes are indexed with the medicine names.
- Names followed by receptor/inhibitor/antagonist/agonist/block… ('angiotensin II receptor blockers')
  are not taken as that medicine; text matches skip a study's acronym ('SONATA study') and measured
  substances ('fractional exhaled nitric oxide'); '™'/'℠' no longer stick to a name ('VIZAMYL™').
- Observations carry `exposure_rules` (per-source extraction version); a bundle extracted with newer
  rules replaces that source's entries in existing user databases. The bundled database now fills 215
  of the 712 studies without medicines (76 from PASS tables).

## 0.5.0 (2026-10-02)

- Facts learnt by retrieving a protocol (whether it exists, its text layer, medicines filled from it)
  are kept in a `protocol_observations` table apart from the catalogue, so re-imports and bundle
  refreshes no longer erase them. A study whose retrieval found a protocol is not held back for an
  export without a protocol location; one whose retrieval found none ranks last. Database schema 6.
- `ema-rwe backfill-protocols` fills the medicines of studies whose export lists none: names written in
  their title, description or objective, and the 'Active substance' / 'Medicinal product' fields of
  their protocol's PASS information table (one study at a time, rate-limited, resumable, stops at a
  rate limit or outage; `--reextract` re-reads kept protocols offline; the one exception to fetching
  protocols for selected studies only). The bundled database ships the backfill (names, ATC codes and
  pages only: 209 of the 712 studies without medicines) and fills missing fields of existing user
  observations. `ema-rwe merge-observations` builds the bundle from a backfill run.
- A permanent HTTP error (4xx other than 408/429) is reported as `EMA_HTTP_ERROR`, not
  `EMA_UNAVAILABLE`.
- Analogous concepts are screened and ranked like concept candidates, excluding studies that match the
  requested concept in any column and skipping blank terms; matched terms are reported as written, and
  those built from an ATC class are labelled `catalogue_atc`; the broader concept falls back to the 3rd
  ATC level.
- Salted ingredient names in the EMA dictionary (dabigatran etexilate, enoxaparin sodium) are found by
  their base name under whole-term matching; the salt words are those observed in the data.

## 0.4.0 (2026-10-02)

- Medicine search is keyed on names (spec v1.0, v1.1). `compare_protocols` resolves each medicine query
  through the catalogue's own `(ATC code) name` entries and the EMA medicines dictionary: an ingredient
  adds its 4th-level ATC class as category terms, a class (catalogue class name or 3rd/4th-level code)
  adds the names of its members, and the response reports what was added in `medicine_expansion`. An EMA
  record's ATC code is never a catalogue search key. Each query is matched as one whole medicine name
  (trailing salt words aside); a combination resolves only to the whole ingredient set.
- Ranking puts studies whose export lists no protocol (`protocol_listed=false`) after listed ones, and a
  study whose downloaded protocol has no text layer (`protocol_text_layer=none`) last. No candidate is
  removed. The bundled catalogue DB records `protocol_listed`.
- A medicine with no study offers its ATC class and the class members the catalogue records as analogous
  concepts when the caller passes its 5th-level code.
- Fix: retrieving a protocol no longer erases the catalogue's medicines, conditions, outcomes and
  objective from the study (the detail pages do not carry them).
- The caller instructions ask for EU and US product names, abbreviations and spelling variants.
- Database schema 5 (the two new study fields). 0.4.0 upgrades a version-4 database in place; an older
  server sharing the same data directory then stops with "Database schema is newer than this server
  supports" and must be updated.

## 0.3.3 (2026-10-01)

- `NOTICE` states the source of the bundled EMA data (catalogue DB, medicines dictionary, a test HTML
  excerpt) with © EMA, the access month and the applicable EMA legal notices, and that the MIT License
  covers the source code only. It ships in the wheel (`dist-info/licenses/NOTICE`) and the sdist.
- The repository is renamed to `ema-rwe-mcp`; the old `rwd-catalogue-mcp` URLs redirect.
- The gold-set pools (`tests/fixtures/gold/pool/`), which quote catalogue records, are no longer
  tracked.

## 0.3.2 (2026-10-01)

- Bundled catalogue rebuilt from the 2026-10-01 official exports alone: 3,314 Non-interventional
  studies; claims 819, ehr 916, registry 559, untagged 1,511. Wheel installs refresh their catalogue
  tables on start, keeping cached analyses and answers.

## 0.3.1 (2026-09-28)

- Wheel installs (`uvx`) refresh the catalogue tables of the user's database when a newer package
  bundles a newer catalogue import, in place and in one transaction. Cached analyses and answers are
  untouched; a database the user imported a newer CSV into is kept.

## 0.3.0 (2026-09-28)

Search-logic release. Candidate lists are longer (65 → 144 studies on average in the gold set) but
ranked, so narrow them or pick from the top.

- `compare_protocols` screens concept `blocks` (`{role, queries, category_terms}`, AND-ed) in every
  catalogue column and ranks candidates without cutting any: specific matches before category-only
  ones, role-column matches first, secondary-use data before surveys, then fused BM25 rank
  (`rank_features`). `category_terms` add umbrella names (ICD-10 block, MACE/AESI, ATC group).
  `check_protocols=N` checks the Study documents of the top N candidates and ranks studies without a
  protocol last. On the gold set (provisional labels): relative recall 0.858 → 0.965, relevant studies
  in the top 5 3.60 → 4.10.

## 0.2.1 (2026-09-28)

Bug-fix release. Search-logic changes from the retrieval survey
(`docs/research/202609281003_search_logic.md`) are planned for 0.3.

- `compare_protocols` keeps every query variant as one phrase, however long; only `search_studies`
  still splits free text of five or more content words into single words. A five-word ICD-10 title no
  longer matches on "drug" or "disease" alone (1,212 → 54 candidates in the ILD example).
- NEAR distance grows with phrase length (`max(3, words - 1)`), and a query's own distance counts the
  stop words it drops, so long names and ICD-10 titles such as "Malignant neoplasm of bronchus and
  lung" match their own text.

## 0.2.0 (2026-09-27)

Breaking: no disease dictionary ships or loads by default. Clients that relied on the bundled
Japanese disease dictionary must translate questions themselves (the MCP now tells them how) or place
a dictionary in `data/dictionaries/`.

- The MCP client translates Japanese questions, exploring synonyms based on ICD-10 as
  `plan_study_search.client_expansion` instructs; `needs_client_translation` is returned for every
  Japanese question without a matching user-dictionary concept. The same ICD-10 guidance drives the
  server LLM planner (`use_llm=true`).
- Optional user dictionaries load from `data/dictionaries/*.json` or `EMA_TERMINOLOGY_PATH` (file or
  folder); `catalogue_status.dictionaries` lists them. The former `data/terminology.json` is now the
  format example `data/terminology.example.json`, without WHO ICD-10 titles and not loaded by default.
  The EMA medicines dictionary still ships and loads by default.
- Search rows report `match_basis`, `matched_terms` and `matched_term_sources` (query, caller, llm,
  vocabulary, `dictionary:<file>`, ema_medicines).
- Zero hits return `analogous_fallback`: analogous concepts (broader/sibling/associated) with counts,
  or `concept_filtered_out` when filters removed existing concept studies. `match_scope="analogous"` and
  `analogous_terms` (MCP and CLI `--match-scope` / `--analogous`) screen those studies, labelled
  "類縁概念での一致" in the comparison table's first row.
- The broad clinical groups (diabetes, bleeding, cancer) are removed, so 「1型糖尿病」 no longer
  returns every diabetes study. The unmatched-query log is written only while a dictionary is configured.

## 0.1.1 (2026-09-26)

- `catalogue_status` reports `studies_total` (the whole local catalogue) and labels the per-export `count`,
  so callers no longer quote a single export's row count as the catalogue size.

## 0.1.0 (2026-09-26) — first public release

Evidence-backed MCP server for finding EMA Catalogue non-interventional studies and extracting
study design, cohort, disease/outcome definitions and data sources from the latest protocol PDF,
with physical page numbers and verbatim quotes.

- Install without cloning: `uvx --from git+https://github.com/parfait0707/rwd-catalogue-mcp ema-rwe-mcp`;
  the catalogue snapshot (2026-09-13), the EMA medicines dictionary and the Japanese terminology
  dictionary ship inside the wheel and are copied to the user data directory on first start.
- Two extraction modes: client-assisted (no extra API key; batch checkpoints survive context
  compaction; Claude Code delegates reading to a cheaper subagent) and server-side extraction through
  any LiteLLM provider (parallel batches, polling, verbatim-quote pruning and repair).
- Bookmark-guided reading: chapters from the PDF outline are read first, appendices only when
  referenced or when they hold code lists; PDFs without bookmarks fall back to heading detection.
- Extraction schema 0.3 with a `cohort` block (inclusion/exclusion criteria, index date, baseline,
  follow-up, design-schema pages and time windows) and deterministic audits recorded in
  `missing_information` (redactions, stated-count mismatches, catalogue sources not found,
  unquoted terms).
- Compact tool responses with server-side budgets; `detail=full` returns the whole payload.
- Japanese question support: disease, drug (EMA INN/product/ATC) and code expansion.

Internal history before this release used version numbers 0.1–0.7; see `docs/spec/` and
`docs/validation.md` for the evidence behind each step.
