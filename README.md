# helmet-certs

Scraper and data pipeline for a motorcycle helmet certification database. Every fact is stored as a claim with its source URL, the exact text it came from, and the date it was last verified.

## Pipeline

```
discover -> fetch -> snapshots/ -> extract -> data/claims/*.jsonl -> build -> data/helmets.json
                                                                          -> data/changelog.md
                                                                          -> data/review/*.json
```

- **discover** asks each source for its page list: a fixed list, a sitemap (with each page's last-modified date), or list pages with pagination. The list is saved under `snapshots/discovery/` so extraction can run offline.
- **fetch** downloads each page (plain HTTP, or a headless browser for JavaScript sites), checks robots.txt (a 401/403 robots.txt means stay out), waits at least 3 seconds between requests to the same host (more if a site is configured slower), backs off on HTTP 429, and stores the page compressed under `snapshots/`, keyed by content hash. Pages whose sitemap date has not changed since the last fetch are not downloaded again. Some sites stamp every sitemap entry with the current time, so their pages always look changed; to retry only the pages that have never been saved, add `--missing-only`. Snapshots stay local and are gitignored.
  Sources are fetched in parallel, one worker per source (`--workers N` to limit). Requests to the same site are still spaced out, so parallelism only helps across different sites.
- **extract** turns snapshots into claims without touching the network. A claim whose snippet is not found in the page's visible text or image alt text is rejected. Pages that are not helmets are skipped. If a page fails, its previous claims are carried forward; if more than 5% of a source's pages fail, or its claim count drops by more than 30%, the previous claims file is kept.
- **build** merges claims into helmet rows by (brand, model, region), using the files in `data/overrides/`. It writes `data/helmets.json`, adds a section to `data/changelog.md` when helmets, certifications or ratings change, and writes review files: `merge_candidates.json` (similar model names) and `conflicts.json` (sources that disagree).

## Sources

| Source id | Site | Gives | Method |
|---|---|---|---|
| `fim` | frhp.org | FRHPhe-01, FRHPhe-02 circuit and off-road homologation | Headless browser; three list pages |
| `sharp` | sharp.dft.gov.uk | SHARP star rating; standard, weight, sizes, type, retention, shell, features (manufacturer-supplied) | Helmet sitemap, one page per helmet |
| `snell` | smf.org | Snell M2025D/R, M2020D/R, CMR2016, CMS2016 with certified sizes | Six static list pages |
| `certimoov` | certimoov.com | Certimoov score out of 5, type, test year | List pagination, one page per helmet |
| `maker-*` | Manufacturer sites in `config/manufacturers.json` | Manufacturer-claimed certifications, features, weight, shell, retention | Generic bot, see below |
| `research` | Single product pages on official brand sites, listed in `data/research/leads.jsonl` | The same fields, checked page by page | Leads found by search, see below |

FIM homologation is taken only from the three FIM lists. Manufacturer pages that mention FRHPhe-01 or FRHPhe-02 still produce claims in `data/claims/`, but the build ignores them, because the lists name the discipline and only list helmets that are actually homologated. FIM entry names often carry a version note (`PISTA GP RR (Standard Version ECE 22-06)`, `X-Fifteen 02`); these are matched to the maker's helmet in `data/overrides/model_aliases.json`, and a row known only from a list shows the alias's main name. SHARP and Certimoov also name helmets their own way (a paint scheme such as `RPHA11-Benspies`, a size such as `STREAM-II-M`), so the same file joins those names to the maker's row; a row shows the alias's main name whenever a source for that region uses it. Model names compare Roman numerals as digits (`IS Max II` is `IS MAX 2`).

MOTOCAP (motocap.com.au, which publishes the Australian CRASH helmet ratings) is not scraped: its server refuses all non-browser requests, including robots.txt.

## Manufacturer bot

Every manufacturer site is one entry in `config/manufacturers.json`; no code is needed to add a brand.

| Field | Meaning |
|---|---|
| `id`, `brand`, `market` | Source id becomes `maker-<id>`; market (e.g. `US`, `EU`) is recorded on each certification claim |
| `sitemaps` | Sitemap or sitemap index URLs; `sitemap_child_include` limits which child sitemaps are followed |
| `listing_pages` | Pages whose links list the products, for sites without a sitemap |
| `product_url_include` / `product_url_exclude` | Regexes that decide which URLs are product pages |
| `collapse_slug_variants` | Drop pages like `rf-1500-burnside` when `rf-1500` exists (colourway pages) |
| `url_group_pattern`, `url_group_limit` | Keep only the first N product URLs per group, where the group is the first capture of the regex (for example the model code in the URL). Cuts one-page-per-colour shops down to one page per model |
| `content_selector`, `exclude_selectors` | Where on the page to read (default `main`), and parts to ignore such as related products |
| `model_selector`, `model_strip_patterns` | Where the model name is (default `h1`) and regexes to clean it; the brand prefix is removed automatically |
| `model_extract_pattern` | One regex applied after cleaning; its first group becomes the model. Used on colour-per-page shops to cut a colour or graphic name down to the model (for example a list of the brand's model lines) |
| `model_lines` | Plain list of the brand's model names (for example `["AX9", "K1 S", "K3"]`). A page heading that starts with a listed name becomes that model, so colour and graphic names are dropped. Longest name wins. Prefer this over `model_extract_pattern` |
| `render` | Use the headless browser |
| `min_interval_seconds` | Slower crawl for sites that rate-limit |
| `enabled`, `note` | Set `enabled` to `false` to keep an entry but skip it; `note` says why |

Sitemaps are always fetched without the headless browser, even when `render` is true for the product pages.

A page becomes claims only when it names a model, is not an accessory, and states at least one recognised certification. Everything it yields is labelled `manufacturer-claimed`.

Recognised certifications (`src/helmet_scraper/certifications.py`): DOT/FMVSS 218, ECE 22.05 and 22.06, Snell M2020/M2025 (with D/R variants) and youth CMR/CMS 2016, FIM FRHPhe-01/02, ACU Gold, BS 6658, JIS T 8133, AS/NZS 1698, IS 4151 / ISI (India), GB 811 and the CCC mark (China), CNS 2396 (Taiwan), KS G 7001 (Korea), TIS 369 / มอก. 369 (Thailand), QCVN 2:2008 and 2:2021 and the CR conformity mark (Vietnam), SNI 1811 (Indonesia), MS 1 (Malaysia), SS 9 (Singapore), SANS 20022 / VC 8028 and SANS 1397 (South Africa), NBR 7471 (Brazil). Names are found inside Chinese, Thai or Vietnamese text too (`符合GB811-2022`), but not inside longer Latin words (`DOTA` is not DOT).

Model names in Chinese or Thai script are kept as written (`model_native` on each claim, `native_names` on the helmet row) and the `model` is romanized: pinyin for Chinese (`野马 YM-829` becomes `Yema YM-829`), Royal Thai General System for Thai. Rows are identified and merged by the romanized name, so a site that already writes its models in Latin letters merges with one that writes them in Thai. Japanese and Korean names are kept but not romanized yet.

### Model names on colour-per-page sites

Some shops publish one page per colour, so the heading is `AX9 STEPPA MATT CARBON/GREY/SAND` and every colour would become its own helmet. No AI is needed to handle this:

1. `helmet-scraper models --source maker-<id>` reads the saved pages and prints the distinct model names. For a site without `model_lines` it also prints a draft list grouped by first word, with groups that need a human look marked `REVIEW`.
2. Edit the draft (drop colour words, keep real models separate) and paste it into the entry as `model_lines`.
3. After every `extract`, the log shows `WARNING not in model_lines` for any name the list does not cover, so a new model line shows up by itself. Add it to the list and re-run `extract`.

The extract step also warns (`WARNING possible boilerplate`) when the same long quote is used as the evidence for a certification on many pages, which usually means a site-wide notice or menu (like a US-law banner) is being read as a product statement. Exclude it with `exclude_selectors`.

To add a brand: find its sitemap (usually listed in `/robots.txt`) or a page that links to every helmet, write the entry, then run `helmet-scraper run --source maker-<id>` and read the SKIPPED lines to tune the include pattern and selectors.

## Research leads

Some brands have no sitemap the bot can use, block crawling, or are only known from SHARP, Snell or the FIM lists. For these, single product pages can be added as leads: a URL on an official brand site plus the values someone (a person or a search agent) read there. A lead is never trusted on its own. The `research` source fetches the page like any other and keeps a value only when the page itself shows it:

- The page's title or main heading must name the model.
- Header, footer, navigation and sidebars are ignored.
- Each value must be found again by the same parsers the bot uses: certifications anywhere in the page text, weight, shell material and retention next to their label, helmet type in the heading. A quote given with the lead is used to find the value when the label is not in English, but the quote must be on the page and must contain the value.
- What passes becomes `manufacturer-claimed` claims under the brand site's source id (`maker-<site id>`), with the snippet, snapshot hash and date, so it merges with the bot's claims. What does not pass is listed in `data/review/research_unverified.json`.

Official sites are the entries in `config/manufacturers.json` plus `config/research_sites.json` (`id`, `brand`, `market`, `domains`, and optionally `render`, `min_interval_seconds`, and `heading_selector` for a site whose `h1` is its logo rather than the product name, for example `"title"`). A lead on any other host is refused.

A lead may carry only a URL and a model name; the source then reads the page with the same parsers as the manufacturer bot and keeps what it finds. `helmet-scraper research probe URL ...` prints a page's heading, title and the values the parsers find without saving anything, `--links` adds the page's links on the same site, `--text` adds the page text that quotes are matched against, and a sitemap URL lists its pages. Search agents use it to read pages the same way the pipeline will.

```
helmet-scraper research tasks KIND       # JSON task files for search agents, KIND is one of:
                                         #   gaps     helmets with no official page and missing fields
                                         #   quotes   helmets with an official page whose missing fields the parsers did not read
                                         #   weights  helmets with an FIM or Snell mark and no weight
                                         #   catalog  official sites on file, with the models already stored for each
                                         #   discover country groups (--groups FILE), with the brands already covered
helmet-scraper research targets FILE     # match a list of models ([{brand, model}]) to the database: rows per market,
                                         # their stored values and missing fields, as task files
helmet-scraper research add FILE ...     # check findings files and save them as leads
helmet-scraper run --source research     # fetch, verify, build and export the site data
```

A findings file has `sites` (proposed official sites: `brand`, `market`, `domains`) and `leads` (`url`, `brand`, `model`, `market` or a `helmet_id` from a task, and any of `certifications`, `weight_grams`, `shell_material`, `retention`, `helmet_type`, `features`, `quotes`). A proposed site is added only when its domain contains the brand name; others are printed for a person to check and add by hand. Racing homologation is never taken from a lead. A findings file may also carry `disputes`: a stored value that an official page contradicts, with the page's own wording. They are not applied; `research add` writes them to a file (`--disputes`) for a person to check. It may also carry `parser_notes`: wording on a site that names a value the parsers do not recognise yet, written to a file (`--parser-notes`) so the parsers can be extended and every page of that site re-read.

`research tasks` records every helmet and site it hands out in a ledger (`--attempted`), so the next run hands out only new work; `--include-attempted` hands it out again, `--max-per-brand` and `--max-tasks` limit the batch.

PDF files on an official site (spec sheets, technical data sheets) are read like pages: their first lines count as the heading, the rest as the page text, and the evidence keeps the PDF's own hash.

## Regions and market versions

A helmet sold in several markets can carry different certifications, so each market version is its own row (`shoei-neotec-3-us`, `shoei-neotec-3-eu`).

- **Region of a claim:** manufacturer sites take it from their `market` (`US`, `EU`; `UK`, `DE`, `FR` and similar map to `EU`; any other country code, such as `IN`, `TH`, `VN`, `ZA`, is its own region; `Global` means no region). SHARP and Certimoov are `EU`, Snell is `US`. FIM is not tied to a region, so its claims attach to every regional row with the same name, or form a row of their own if none exists.
- **Links between market versions:** rows with the same name in different markets are linked automatically (`equivalents` in `data/helmets.json`). Helmets sold under different names, such as Shoei X-Fifteen (US) and X-SPR Pro (EU), are linked by hand in `data/overrides/equivalent_models.json`: `[{"brand": "Shoei", "models": ["X-Fifteen", "X-SPR Pro"], "note": "..."}]`. Each row keeps its own certifications.

## Merge review

After resolving claims into helmets, every pair of similar model names is classified by rules:

1. **Same source, separate entries means different helmets.** Two names on the same FIM or Snell list page, or on separate SHARP, Certimoov or manufacturer pages, are different helmets.
2. **Model codes.** If the names differ in a number or code letter (11 vs 12, X vs X2, CK-6 vs CK-6K) they are different helmets. If they differ only by a label like `FIM Racing #N` they are the same helmet.
3. **Shared product page.** The same product URL on two helmets means the same helmet (ignored if more than two helmets share it).

Conflicting rules go to a human. Planned: rule 4, contradicting facts (type, weight, standards) as a further signal.

```bash
helmet-scraper review
helmet-scraper review --apply
```

`review` writes `data/review/merge_auto.json` (decided pairs with reasons) and `data/review/merge_candidates.json` (pairs that need a human). `review --apply` saves the decisions to `data/overrides/` (entries marked `"auto": true`) and rebuilds `data/helmets.json`; decided pairs never come back. `run` applies automatically. Merging helmets removes their old ids, so the build asks for a review of removals once.

## Setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m playwright install chromium
```

## Usage

```bash
.venv/Scripts/helmet-scraper run
.venv/Scripts/helmet-scraper fetch --source sharp
.venv/Scripts/helmet-scraper fetch --source maker-nolan-eu --missing-only
.venv/Scripts/helmet-scraper extract
.venv/Scripts/helmet-scraper build
.venv/Scripts/python -m pytest
```

Exit codes: `0` ok, `1` a source failed, `2` the build removed helmets, certifications or ratings and needs review.

Every log line starts with the date and time. Press Ctrl+C once to stop: each site finishes its current page (this can take up to about two minutes on slow sites), everything is saved, and the command exits. Press Ctrl+C a second time to quit at once. Pages already downloaded are kept either way, and all data files are written atomically, so an interruption never leaves a half-written file. After stopping, run `helmet-scraper extract` and `helmet-scraper review --apply`.

Set `HELMET_SCRAPER_CONTACT` to a URL or email to add it to the scraper's User-Agent.

## Website

`docs/` is a static site (plain HTML, CSS and JavaScript, no build step) for searching the helmets and reading the quote behind each claim. It loads `docs/data/helmets.json`, a compact copy of `data/helmets.json` in which each quote is stored once and referenced by index. `build`, `review` and `run` rewrite it; to write it on its own:

```bash
.venv/Scripts/helmet-scraper site
python -m http.server 8765 --directory docs
```

Then open `http://localhost:8765`. Filters, the sort order and the open helmet live in the URL, so any view can be shared as a link. To publish, set GitHub Pages to deploy from the `master` branch, `/docs` folder.

### Feedback form

The "Report wrong information", "Suggest a missing helmet" and "Report a problem" buttons open one Google Form once `docs/feedback.js` has its address. Until then they open a pre-filled GitHub issue on this repository. To set up the form:

1. Create a Google Form with these questions: **What is this about?** (multiple choice with exactly these three options: `Wrong or outdated information`, `A helmet is missing`, `Problem with the website`), **Which helmet? Brand, model and market, for example Arai RX-7V, Europe** (short answer), **Which page on the Helmet certs site were you on? (filled in for you when you use a report button)** (short answer), **What should it say, and where did you see it?** (paragraph), **Link to a source** (short answer, optional), **Email, if you want a reply** (short answer, optional).
2. In the form's menu choose **Get pre-filled link**, type any text into the helmet and page questions, pick an option for the first question, and copy the link.
3. In `docs/feedback.js`, set `url` to the part of that link before `?` (it ends in `/viewform`), and set `fields.issue`, `fields.helmet` and `fields.page` to the matching `entry.NNNNNNN` names from the link.

The buttons then pre-fill the helmet's name, market and id and a link back to it.

### Accessibility

The site targets WCAG 2.2 AA: keyboard use throughout, screen reader labels and announced result counts, AA contrast in light, dark and high-contrast modes, reflow at 320 px, and an Accessibility menu in the top bar for text size, colours, contrast, motion and link underlines. The accessibility statement is at `?view=accessibility`.

## Overrides

- `brand_aliases.json`: display name mapped to the other spellings sources use. Company words such as "Helmet", "Ltd.", "Inc." and "Co." are ignored automatically.
- `model_aliases.json`: `[{"brand", "model", "aliases": [...]}]` for models that sources name differently.
- `distinct_models.json`: `[{"brand", "models": [a, b]}]` for pairs reviewed as different helmets, so they stop appearing in `merge_candidates.json`.

## Adding a central source

Create a class in `src/helmet_scraper/sources/` with a `source_id`, a `discover(fetch_text)` method returning `FetchTarget`s, and an `extract(snapshot, html)` method returning claims (raise `NotAHelmetPage` to skip a page). Register it in `sources/__init__.py`. Write tests against a hand-made fixture page in `tests/fixtures/`, not a copy of the real page.
