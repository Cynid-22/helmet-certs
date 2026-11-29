import { FEEDBACK_FALLBACK_URL, FEEDBACK_FORM } from "./feedback.js";

const DATA_URL = "data/helmets.json";
const PAGE_SIZE = 100;
const SEARCH_DELAY_MS = 150;
const QUOTES_SHOWN = 3;
const SHARP_MAX = 5;
const VIEWS = ["helmets", "standards", "sources", "method", "accessibility"];
const SITE_TITLE = "Helmet Certification List and Safety Ratings: ECE, DOT, Snell, FIM | Helmet Certs";
const SITE_URL = "https://cynid-22.github.io/helmet-certs/";
const VIEW_PAGE_TITLES = {
  standards: "Helmet Safety Standards Compared: ECE vs DOT vs Snell vs FIM | Helmet Certs",
  sources: "Sources | Helmet Certs",
  method: "Method | Helmet Certs",
  accessibility: "Accessibility | Helmet Certs",
};
const NEW_TAB_NOTE = '<span class="visually-hidden"> (opens in a new tab)</span>';
const FORM_TAB_NOTE = NEW_TAB_NOTE;
const DISPLAY_SETTINGS = { text: "standard", mode: "system", contrast: "standard", motion: "system", links: "standard" };
const KIND_ORDER = ["regulatory", "voluntary", "racing"];
const KIND_NAMES = { regulatory: "Regulatory", voluntary: "Voluntary", racing: "Racing", "independent-rating": "Independent rating" };
const TYPE_NAMES = { "full-face": "Full face", modular: "Modular", "open-face": "Open face", "off-road": "Off-road", adventure: "Adventure" };
const REGION_NAMES = { EU: "Europe", US: "United States", VN: "Vietnam", TW: "Taiwan", IN: "India", TH: "Thailand", CN: "China", ID: "Indonesia" };
const COUNTRY_NAMES = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames(["en"], { type: "region" }) : null;
const FEATURE_NAMES = { pinlock_ready: "Pinlock-ready", eqrs: "E.Q.R.S. cheek-pad release", mips: "MIPS" };
const RETENTION_NAMES = { micrometric: "Micrometric ratchet", "double-d": "Double D-ring", other: "Other (magnetic or quick release)" };
const LABEL_NAMES = { "manufacturer-claimed": "Manufacturer claim", "official-listing": "Official list", "independent-rating": "Independent rating" };
const RATING_NAMES = { sharp: "SHARP", certimoov: "Certimoov" };
const NOT_STATED = "none";
const SHORTER_STANDARD_NAMES = { snell_cmr_2016: "Snell CMR2016", snell_cms_2016: "Snell CMS2016" };
const COPIED_LABEL_MS = 2000;
const WEIGHT_STEP_GRAMS = 50;
const SORT_KEYS = ["brand", "market", "type", "certs", "sharp", "weight"];
const DESCENDING_FIRST = new Set(["certs", "sharp"]);
const SORT_NAMES = { brand: "helmet", market: "market", type: "type", certs: "number of certifications", sharp: "SHARP rating", weight: "weight" };
const LIST_FACETS = ["cert", "type", "region", "feature", "brand"];

const SEP = "[\\s./_:-]*";
const CERT_MATCHERS = {
  dot: /\bDOT\b|FMVSS[\s.]*(?:No\.?\s*)?218/i,
  ece_22_05: new RegExp(`22${SEP}05`, "i"),
  ece_22_06: new RegExp(`22${SEP}06`, "i"),
  snell_m2020d: new RegExp(`M${SEP}2020${SEP}D|Snell`, "i"),
  snell_m2020r: new RegExp(`M${SEP}2020${SEP}R|Snell`, "i"),
  snell_m2025d: new RegExp(`M${SEP}2025${SEP}D|Snell`, "i"),
  snell_m2025r: new RegExp(`M${SEP}2025${SEP}R|Snell`, "i"),
  snell_cmr_2016: new RegExp(`CMR${SEP}2016`, "i"),
  snell_cms_2016: new RegExp(`CMS${SEP}2016`, "i"),
  fim_frhphe_01: new RegExp(`FRHPhe${SEP}01|FIM`, "i"),
  fim_frhphe_02: new RegExp(`FRHPhe${SEP}02|FIM`, "i"),
  fim_frhphe_02_circuit: new RegExp(`FRHPhe${SEP}02|FIM`, "i"),
  fim_frhphe_02_offroad: new RegExp(`FRHPhe${SEP}02|FIM`, "i"),
  is_4151: new RegExp(`IS${SEP}4151|\\bISI\\b`, "i"),
  gb_811: new RegExp(`GB${SEP}811`, "i"),
  ccc: /\bCCC\b|3C/i,
  cns_2396: new RegExp(`CNS(?:${SEP}2396)?`, "i"),
  jis_t_8133: new RegExp(`JIS(?:${SEP}T${SEP}8133)?`, "i"),
  jp_psc_sg: /SG規格|SGマーク|PSC/,
  qcvn_2: /QCVN(?:\s*0?2)?/i,
  qcvn_2_2021: /QCVN\s*0?2\s*:\s*2021(?:\/BKHCN)?/i,
  vn_cr_mark: /(?:tem|dấu|nhãn)\s+CR/i,
  tis_369: new RegExp(`TIS${SEP}369|มอก\\.?\\s*369`, "i"),
  tis_mark: /มอก\./,
  acu_gold: /ACU\s*Gold/i,
  pinlock_ready: /pinlock/i,
  mips: /\bMIPS\b/i,
  eqrs: /E\.?Q\.?R\.?S\.?|emergency/i,
};

const ICON_CHEVRON = '<svg class="toggle__icon" viewBox="0 0 16 16" fill="none" stroke-width="1.5" aria-hidden="true"><path d="M6 3.5 10.5 8 6 12.5"/></svg>';
const ICON_CLOSE = '<svg viewBox="0 0 12 12" fill="none" stroke-width="1.5" aria-hidden="true"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7"/></svg>';

const $ = (selector) => document.querySelector(selector);
const numberFormat = new Intl.NumberFormat("en-GB");

const escapeHtml = (text) =>
  String(text ?? "").replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);
const fold = (text) => String(text ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const capitalise = (text) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : text);

let data = null;
let helmets = [];
let helmetsById = new Map();
let standardsById = new Map();
let state = defaultState();
let searchTimer = 0;
let weightBounds = { min: 0, max: 0 };
const kindsShowingEmpty = new Set();

function defaultState() {
  return { view: "helmets", q: "", cert: new Set(), type: new Set(), region: new Set(), feature: new Set(), brand: new Set(), sharp: 0, minw: "", maxw: "", sort: "brand", dir: "asc", open: "", limit: PAGE_SIZE };
}

function defaultDirection(key) {
  return DESCENDING_FIRST.has(key) ? "desc" : "asc";
}

function readUrl() {
  const params = new URLSearchParams(location.search);
  const next = defaultState();
  next.view = VIEWS.includes(params.get("view")) ? params.get("view") : "helmets";
  next.q = params.get("q") ?? "";
  for (const facet of LIST_FACETS) {
    next[facet] = new Set((params.get(facet) ?? "").split(",").filter(Boolean));
  }
  next.sharp = Math.min(SHARP_MAX, Math.max(0, Number.parseInt(params.get("sharp") ?? "0", 10) || 0));
  next.minw = params.get("minw") ?? "";
  next.maxw = params.get("maxw") ?? "";
  next.sort = SORT_KEYS.includes(params.get("sort")) ? params.get("sort") : "brand";
  next.dir = ["asc", "desc"].includes(params.get("dir")) ? params.get("dir") : defaultDirection(next.sort);
  next.open = params.get("open") ?? "";
  state = next;
}

function writeUrl(push = false) {
  const params = new URLSearchParams();
  if (state.view !== "helmets") params.set("view", state.view);
  if (state.q) params.set("q", state.q);
  for (const facet of LIST_FACETS) {
    if (state[facet].size) params.set(facet, [...state[facet]].join(","));
  }
  if (state.sharp) params.set("sharp", String(state.sharp));
  if (state.minw) params.set("minw", state.minw);
  if (state.maxw) params.set("maxw", state.maxw);
  if (state.sort !== "brand") params.set("sort", state.sort);
  if (state.dir !== defaultDirection(state.sort)) params.set("dir", state.dir);
  if (state.open) params.set("open", state.open);
  const query = params.toString();
  const url = `${location.pathname}${query ? `?${query}` : ""}`;
  if (push) history.pushState(null, "", url);
  else history.replaceState(null, "", url);
}

function prepare(raw) {
  data = raw;
  for (const standard of raw.standards) standard.name = SHORTER_STANDARD_NAMES[standard.id] ?? standard.name;
  standardsById = new Map(raw.standards.map((standard) => [standard.id, standard]));
  helmets = raw.helmets.map((helmet) => {
    const certIds = new Set(helmet.certs.map(([id]) => id));
    const sharp = helmet.ratings.find(([id]) => id === "sharp");
    const weights = helmet.weight.map(([grams]) => Number.parseInt(grams, 10)).filter(Number.isFinite);
    const kindRank = (id) => KIND_ORDER.indexOf(standardsById.get(id)?.kind ?? "regulatory");
    return {
      ...helmet,
      certIds,
      sortedCerts: [...helmet.certs].sort((a, b) => kindRank(a[0]) - kindRank(b[0]) || a[0].localeCompare(b[0])),
      typeValue: helmet.type ? helmet.type[0] : NOT_STATED,
      regionValue: helmet.region ?? NOT_STATED,
      featureIds: new Set(helmet.features.map(([id]) => id)),
      sharpScore: sharp ? Number.parseFloat(sharp[1]) : null,
      grams: weights.length ? Math.min(...weights) : null,
      haystack: fold([helmet.brand, helmet.model, ...helmet.names].join(" ")),
    };
  });
  helmetsById = new Map(helmets.map((helmet) => [helmet.id, helmet]));
  const allGrams = helmets.map((helmet) => helmet.grams).filter((grams) => grams !== null);
  weightBounds = {
    min: Math.floor(Math.min(...allGrams) / WEIGHT_STEP_GRAMS) * WEIGHT_STEP_GRAMS,
    max: Math.ceil(Math.max(...allGrams) / WEIGHT_STEP_GRAMS) * WEIGHT_STEP_GRAMS,
  };
  for (const input of [$("#minw"), $("#maxw")]) {
    input.min = weightBounds.min;
    input.max = weightBounds.max;
    input.step = WEIGHT_STEP_GRAMS;
  }
}

function matches(helmet, skip = "") {
  if (state.q) {
    const words = fold(state.q).split(/\s+/).filter(Boolean);
    if (!words.every((word) => helmet.haystack.includes(word))) return false;
  }
  if (skip !== "cert") for (const id of state.cert) if (!helmet.certIds.has(id)) return false;
  if (skip !== "feature") for (const id of state.feature) if (!helmet.featureIds.has(id)) return false;
  if (skip !== "type" && state.type.size && !state.type.has(helmet.typeValue)) return false;
  if (skip !== "region" && state.region.size && !state.region.has(helmet.regionValue)) return false;
  if (skip !== "brand" && state.brand.size && !state.brand.has(helmet.brand)) return false;
  if (skip !== "sharp" && state.sharp && !(helmet.sharpScore >= state.sharp)) return false;
  const minGrams = Number.parseInt(state.minw, 10);
  const maxGrams = Number.parseInt(state.maxw, 10);
  if (Number.isFinite(minGrams) || Number.isFinite(maxGrams)) {
    if (helmet.grams === null) return false;
    if (Number.isFinite(minGrams) && helmet.grams < minGrams) return false;
    if (Number.isFinite(maxGrams) && helmet.grams > maxGrams) return false;
  }
  return true;
}

const SORT_VALUES = {
  brand: (helmet) => `${helmet.brand} ${helmet.model}`,
  market: (helmet) => (helmet.regionValue === NOT_STATED ? null : regionName(helmet.regionValue)),
  type: (helmet) => (helmet.typeValue === NOT_STATED ? null : typeName(helmet.typeValue)),
  certs: (helmet) => helmet.certs.length,
  sharp: (helmet) => helmet.sharpScore,
  weight: (helmet) => helmet.grams,
};

function byName(a, b) {
  return a.brand.localeCompare(b.brand) || a.model.localeCompare(b.model) || a.regionValue.localeCompare(b.regionValue);
}

function compareHelmets(a, b) {
  const valueOf = SORT_VALUES[state.sort];
  const first = valueOf(a);
  const second = valueOf(b);
  if (first === null || second === null) return (first === null) - (second === null) || byName(a, b);
  const order = typeof first === "string" ? first.localeCompare(second) : first - second;
  return (state.dir === "desc" ? -order : order) || byName(a, b);
}

function facetCounts(facet, valuesOf) {
  const counts = new Map();
  for (const helmet of helmets) {
    if (!matches(helmet, facet)) continue;
    for (const value of valuesOf(helmet)) counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  return counts;
}

function standardName(id) {
  return standardsById.get(id)?.name ?? id;
}

function shortName(id) {
  return standardName(id).replace(/\s*\(.*\)$/, "");
}

function chip(id) {
  const kind = standardsById.get(id)?.kind ?? "regulatory";
  const title = `${standardName(id)}, ${KIND_NAMES[kind].toLowerCase()}`;
  return `<span class="chip chip--${escapeHtml(kind)}" title="${escapeHtml(title)}">${escapeHtml(shortName(id))}</span>`;
}

function stars(score) {
  if (score === null) return '<span class="none">Not rated</span>';
  const whole = Math.round(score);
  return `<span class="stars" role="img" aria-label="${score} of ${SHARP_MAX} stars">${"★".repeat(whole)}<span class="stars__off">${"☆".repeat(SHARP_MAX - whole)}</span></span>`;
}

function typeName(value) {
  return value === NOT_STATED ? "Unstated" : (TYPE_NAMES[value] ?? capitalise(value));
}

function regionName(value) {
  if (value === NOT_STATED) return "Unstated";
  return REGION_NAMES[value] ?? countryName(value);
}

function countryName(code) {
  try {
    return COUNTRY_NAMES?.of(code) ?? code;
  } catch {
    return code;
  }
}

function keyHtml(facet, value, label, count, title = label) {
  const checked = state[facet].has(value);
  const empty = !count && !checked;
  const total = numberFormat.format(count ?? 0);
  return `<label class="opt${empty ? " opt--empty" : ""}" title="${escapeHtml(title)}"><input class="opt__input" type="checkbox" name="${facet}" value="${escapeHtml(value)}"${checked ? " checked" : ""}><span class="opt__label">${escapeHtml(label)}</span><span class="opt__count" aria-hidden="true">${total}</span><span class="visually-hidden">, ${total} ${count === 1 ? "helmet" : "helmets"}</span></label>`;
}

function optionHtml(facet, value, label, count) {
  const checked = state[facet].has(value);
  const empty = !count && !checked;
  return `<label class="option${empty ? " option--empty" : ""}"><input type="checkbox" name="${facet}" value="${escapeHtml(value)}"${checked ? " checked" : ""}><span class="option__label">${escapeHtml(label)}</span><span class="option__count">${numberFormat.format(count ?? 0)}</span></label>`;
}

function renderFacets() {
  const certCounts = facetCounts("cert", (helmet) => helmet.certIds);
  const presentCerts = new Set(helmets.flatMap((helmet) => [...helmet.certIds]));
  $("#facet-cert").innerHTML = KIND_ORDER.map((kind) => {
    const ids = data.standards.filter((standard) => standard.kind === kind && presentCerts.has(standard.id)).map((standard) => standard.id);
    if (!ids.length) return "";
    return `<div><p class="facet__group-title"><span class="chip chip--${kind} chip--swatch" aria-hidden="true"></span>${KIND_NAMES[kind]}</p><div class="keys">${ids.map((id) => keyHtml("cert", id, shortName(id), certCounts.get(id), standardName(id))).join("")}</div></div>`;
  }).join("");

  const typeCounts = facetCounts("type", (helmet) => [helmet.typeValue]);
  $("#facet-type").innerHTML = [...Object.keys(TYPE_NAMES), NOT_STATED].map((value) => keyHtml("type", value, typeName(value), typeCounts.get(value))).join("");

  const regionCounts = facetCounts("region", (helmet) => [helmet.regionValue]);
  const regions = [...new Set(helmets.map((helmet) => helmet.regionValue))].sort((a, b) => (a === NOT_STATED) - (b === NOT_STATED) || regionName(a).localeCompare(regionName(b)));
  $("#facet-region").innerHTML = regions.map((value) => keyHtml("region", value, regionName(value), regionCounts.get(value))).join("");

  const featureCounts = facetCounts("feature", (helmet) => helmet.featureIds);
  $("#facet-feature").innerHTML = Object.keys(FEATURE_NAMES).map((value) => keyHtml("feature", value, FEATURE_NAMES[value], featureCounts.get(value))).join("");

  const sharpCounts = facetCounts("sharp", (helmet) => (helmet.sharpScore === null ? [] : [helmet.sharpScore]));
  $("#facet-sharp").innerHTML = Array.from({ length: SHARP_MAX + 1 }, (_, minimum) => {
    const label = minimum === 0 ? "Any" : String(minimum);
    const count = minimum === 0 ? null : [...sharpCounts].filter(([score]) => score >= minimum).reduce((sum, [, n]) => sum + n, 0);
    const name = minimum === 0 ? "Any rating" : `${minimum} or more stars, ${count} helmets`;
    return `<button type="button" class="tray__key" role="radio" aria-checked="${state.sharp === minimum}" aria-label="${name}" data-sharp="${minimum}" tabindex="${state.sharp === minimum ? 0 : -1}">${label}</button>`;
  }).join("");

  renderBrands();
}

function renderBrands() {
  const brandCounts = facetCounts("brand", (helmet) => [helmet.brand]);
  const needle = fold($("#brand-find").value);
  const brands = [...new Set(helmets.map((helmet) => helmet.brand))].sort((a, b) => a.localeCompare(b));
  const shown = brands.filter((brand) => state.brand.has(brand) || fold(brand).includes(needle));
  $("#facet-brand").innerHTML = shown.length
    ? shown.map((brand) => optionHtml("brand", brand, brand, brandCounts.get(brand))).join("")
    : '<p class="facet__note">No brand by that name.</p>';
  $("#brand-picked").textContent = state.brand.size ? `${state.brand.size} picked` : "";
}

function activeFilters() {
  const items = [];
  if (state.q) items.push({ facet: "q", value: state.q, kind: "Search", label: `“${state.q}”` });
  for (const id of state.cert) items.push({ facet: "cert", value: id, kind: "Mark", label: shortName(id) });
  if (state.sharp) items.push({ facet: "sharp", value: state.sharp, kind: "SHARP", label: `${state.sharp}+ stars` });
  for (const value of state.type) items.push({ facet: "type", value, kind: "Type", label: typeName(value) });
  for (const value of state.region) items.push({ facet: "region", value, kind: "Market", label: regionName(value) });
  for (const value of state.feature) items.push({ facet: "feature", value, kind: "Feature", label: FEATURE_NAMES[value] ?? value });
  if (state.minw || state.maxw) items.push({ facet: "weight", value: "", kind: "Weight", label: weightLabel() });
  for (const value of state.brand) items.push({ facet: "brand", value, kind: "Brand", label: value });
  return items;
}

function grams(value) {
  return `${numberFormat.format(Number(value))}\u00a0g`;
}

function weightLabel() {
  if (state.minw && state.maxw) return `${grams(state.minw)} to ${grams(state.maxw)}`;
  if (state.minw) return `${grams(state.minw)} or more`;
  if (state.maxw) return `${grams(state.maxw)} or less`;
  return "Any";
}

function renderWeight() {
  const low = Number(state.minw || weightBounds.min);
  const high = Number(state.maxw || weightBounds.max);
  const span = weightBounds.max - weightBounds.min || 1;
  $("#minw").value = low;
  $("#maxw").value = high;
  $("#minw").setAttribute("aria-valuetext", grams(low));
  $("#maxw").setAttribute("aria-valuetext", grams(high));
  const fill = $("#weight-fill");
  fill.style.setProperty("--low", `${((low - weightBounds.min) / span) * 100}%`);
  fill.style.setProperty("--high", `${((high - weightBounds.min) / span) * 100}%`);
  $("#weight-value").textContent = weightLabel();
}

function renderSortHeadings() {
  for (const heading of document.querySelectorAll("[data-sort-col]")) {
    const active = heading.dataset.sortCol === state.sort;
    if (active) heading.setAttribute("aria-sort", state.dir === "asc" ? "ascending" : "descending");
    else heading.removeAttribute("aria-sort");
    const button = heading.querySelector(".sort");
    const next = active ? (state.dir === "asc" ? "descending" : "ascending") : (defaultDirection(heading.dataset.sortCol) === "asc" ? "ascending" : "descending");
    button.setAttribute("aria-label", `${button.textContent}, sort by ${SORT_NAMES[heading.dataset.sortCol]} ${next}`);
  }
}

function renderActive() {
  const items = activeFilters();
  $("#active-filters").innerHTML = items
    .map((item) => `<button type="button" class="remove" data-facet="${item.facet}" data-value="${escapeHtml(item.value)}" aria-label="Remove filter ${escapeHtml(item.kind)} ${escapeHtml(item.label)}"><span class="remove__kind">${escapeHtml(item.kind)}</span> ${escapeHtml(item.label)}${ICON_CLOSE}</button>`)
    .join("");
  $("#filter-total").textContent = items.length ? `(${items.length})` : "";
  $("#clear-filters").disabled = !items.length;
}

function rowHtml(helmet) {
  const open = state.open === helmet.id;
  const aka = helmet.names.length ? `<span class="toggle__aka">Also ${escapeHtml(helmet.names.join(", "))}</span>` : "";
  const marks = helmet.sortedCerts.length ? `<div class="marks">${helmet.sortedCerts.map(([id]) => chip(id)).join("")}</div>` : '<span class="none">None found</span>';
  const weight = helmet.grams === null ? '<span class="none">Not stated</span>' : `<span class="measure">${numberFormat.format(helmet.grams)}&nbsp;g</span>`;
  const row = `<tr class="row${open ? " is-open" : ""}">
    <td><button type="button" class="toggle" aria-expanded="${open}" aria-controls="detail-${escapeHtml(helmet.id)}" data-open="${escapeHtml(helmet.id)}">${ICON_CHEVRON}<span><span class="toggle__brand">${escapeHtml(helmet.brand)}</span><span class="toggle__model">${escapeHtml(helmet.model)}</span>${aka}</span></button></td>
    <td data-label="Market">${escapeHtml(regionName(helmet.regionValue))}</td>
    <td data-label="Type">${escapeHtml(typeName(helmet.typeValue))}</td>
    <td data-label="Certifications found" class="col-certs-cell">${marks}</td>
    <td data-label="SHARP">${stars(helmet.sharpScore)}</td>
    <td data-label="Weight" class="num">${weight}</td>
  </tr>`;
  return open ? row + detailHtml(helmet) : row;
}

function highlight(snippet, matcher) {
  const match = matcher ? snippet.match(matcher) : null;
  if (!match || match.index === undefined) return escapeHtml(snippet);
  const end = match.index + match[0].length;
  return `${escapeHtml(snippet.slice(0, match.index))}<mark>${escapeHtml(match[0])}</mark>${escapeHtml(snippet.slice(end))}`;
}

function pageMeta(evidenceIndex) {
  const [sourceId, url, , detail, verifiedAt, label, snapshot] = data.evidence[evidenceIndex];
  const source = data.sources[sourceId];
  return `<a href="${escapeHtml(url)}" rel="noopener noreferrer" target="_blank">${escapeHtml(source?.name ?? sourceId)}${NEW_TAB_NOTE}</a>
      <span class="quote__label">${escapeHtml(LABEL_NAMES[label] ?? label)}</span>
      <span>Verified <time class="mono" datetime="${escapeHtml(verifiedAt)}">${escapeHtml(verifiedAt)}</time></span>
      ${snapshot ? `<span>Snapshot <span class="mono">${escapeHtml(snapshot)}</span></span>` : ""}
      ${detail ? `<span>${escapeHtml(capitalise(detail))}</span>` : ""}`;
}

function quoteHtml(evidenceIndexes, matcher) {
  const [first, ...others] = evidenceIndexes;
  const snippet = data.evidence[first][2];
  const samePages = others.length
    ? `<details class="quote__others"><summary>Same sentence on ${others.length} more ${others.length === 1 ? "page" : "pages"}</summary><ul>${others
        .map((index) => `<li class="quote__meta">${pageMeta(index)}</li>`)
        .join("")}</ul></details>`
    : "";
  return `<li class="quote">
    <p class="quote__text">“${highlight(snippet, matcher)}”</p>
    <p class="quote__meta">${pageMeta(first)}</p>
    ${samePages}
  </li>`;
}

function groupBySnippet(evidenceIndexes) {
  const groups = new Map();
  for (const index of evidenceIndexes) {
    const snippet = data.evidence[index][2];
    groups.set(snippet, [...(groups.get(snippet) ?? []), index]);
  }
  return [...groups.values()];
}

function claimHtml(whatHtml, evidenceIndexes, matcher, claimKey) {
  const groups = groupBySnippet(evidenceIndexes);
  const expanded = expandedClaims.has(claimKey);
  const shown = expanded ? groups : groups.slice(0, QUOTES_SHOWN);
  const hidden = groups.length - shown.length;
  const more = hidden > 0 ? `<li><button type="button" class="key key--small" data-more="${escapeHtml(claimKey)}">Show ${hidden} more ${hidden === 1 ? "quote" : "quotes"}</button></li>` : "";
  return `<div class="claim"><div class="claim__what">${whatHtml}</div><ul class="claim__quotes">${shown.map((group) => quoteHtml(group, matcher)).join("")}${more}</ul></div>`;
}

const expandedClaims = new Set();

function ledgerGroup(title, claims) {
  if (!claims.length) return "";
  return `<div class="ledger__group"><h4 class="ledger__group-title">${title}</h4>${claims.join("")}</div>`;
}

function detailHtml(helmet) {
  const key = (part) => `${helmet.id}:${part}`;
  const fullName = `${helmet.brand} ${helmet.model}`;
  const official = helmet.official
    ? `<div class="detail__official">
        <a class="key key--primary" href="${escapeHtml(helmet.official.url)}" rel="noopener noreferrer" target="_blank">${helmet.official.kind === "product" ? "Open the official page" : "Open the maker&rsquo;s site"}<span class="visually-hidden"> (opens in a new tab)</span></a>
        <span class="detail__official-url">${escapeHtml(helmet.official.url.replace(/^https?:\/\/(www\.)?/, ""))}</span>
      </div>`
    : "";
  const certClaims = helmet.sortedCerts.map(([id, evidence]) =>
    claimHtml(`${chip(id)}${standardName(id) !== shortName(id) ? `<span class="claim__full">${escapeHtml(standardName(id))}</span>` : ""}`, evidence, CERT_MATCHERS[id], key(id)),
  );
  const ratingClaims = helmet.ratings.map(([id, score, evidence]) => {
    const scoreMatcher = new RegExp(`${score.replace(".", "\\.")}\\s*(?:Star|/|out)`, "i");
    return claimHtml(`${escapeHtml(RATING_NAMES[id] ?? id)} <span class="claim__value">${escapeHtml(score)} of ${SHARP_MAX}</span>`, evidence, scoreMatcher, key(id));
  });
  const featureClaims = helmet.features.map(([id, evidence]) => claimHtml(escapeHtml(FEATURE_NAMES[id] ?? id), evidence, CERT_MATCHERS[id], key(id)));
  const specClaims = [
    ...helmet.weight.map(([grams, evidence]) => claimHtml(`Weight <span class="claim__value">${numberFormat.format(Number(grams))}&nbsp;g</span>`, evidence, null, key(`w${grams}`))),
    ...helmet.shell.map(([value, evidence]) => claimHtml(`Shell: ${escapeHtml(capitalise(value))}`, evidence, null, key(`s${value}`))),
    ...helmet.retention.map(([value, evidence]) => claimHtml(`Strap: ${escapeHtml(RETENTION_NAMES[value] ?? value)}`, evidence, null, key(`r${value}`))),
    ...helmet.sizes.map(([value, evidence]) => claimHtml(`Sizes: ${escapeHtml(value.replaceAll(",", ", "))}`, evidence, null, key(`z${value}`))),
    ...(helmet.type ? [claimHtml(`Type: ${escapeHtml(typeName(helmet.type[0]))}`, helmet.type[1], null, key("type"))] : []),
  ];

  const equivalents = helmet.equivalents
    .map(([id, model, region]) => `<li><a href="?open=${encodeURIComponent(id)}" data-jump="${escapeHtml(id)}">${escapeHtml(model)}, ${escapeHtml(regionName(region ?? NOT_STATED))}</a></li>`)
    .join("");
  const urls = helmet.urls.map((url) => `<li><a href="${escapeHtml(url)}" rel="noopener noreferrer" target="_blank">${escapeHtml(url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""))}${NEW_TAB_NOTE}</a></li>`).join("");
  const specs = [
    ["Shell", helmet.shell.map(([value]) => capitalise(value)).join(", ")],
    ["Strap", helmet.retention.map(([value]) => RETENTION_NAMES[value] ?? value).join(", ")],
    ["Sizes", helmet.sizes.map(([value]) => value.replaceAll(",", ", ")).join("; ")],
    ["Features", helmet.features.map(([id]) => FEATURE_NAMES[id] ?? id).join(", ")],
    ["Last verified", helmet.verified],
  ]
    .filter(([, value]) => value)
    .map(([term, value]) => `<div><dt>${term}</dt><dd>${escapeHtml(value)}</dd></div>`)
    .join("");

  return `<tr class="detail" id="detail-${escapeHtml(helmet.id)}"><td colspan="6"><div class="detail__inner">
    <div class="detail__head">
      <div class="detail__name">
        <h3 class="detail__title" id="name-${escapeHtml(helmet.id)}">${escapeHtml(fullName)}</h3>
        <div class="detail__meta">
          <span>${escapeHtml(regionName(helmet.regionValue))} market</span>
          <span>${escapeHtml(typeName(helmet.typeValue))}</span>
          <button type="button" class="key key--small" data-copy="${escapeHtml(fullName)}">Copy name</button>
          <a class="key key--small" href="${escapeHtml(feedbackUrl("wrong", helmet))}" target="_blank" rel="noopener noreferrer">Report wrong information${FORM_TAB_NOTE}</a>
          <span class="visually-hidden" role="status" data-copy-status></span>
        </div>
      </div>
      ${official}
    </div>
    <dl class="specs">
      ${specs}
      ${equivalents ? `<div><dt>Same name in other markets</dt><dd><ul class="specs__list">${equivalents}</ul></dd></div>` : ""}
      ${urls ? `<div><dt>Maker&rsquo;s page</dt><dd><ul class="specs__list">${urls}</ul></dd></div>` : ""}
    </dl>
    <section class="ledger" aria-label="Evidence for ${escapeHtml(helmet.brand)} ${escapeHtml(helmet.model)}">
      <div class="ledger__head"><h3 class="ledger__title">Where each claim was read</h3><span class="ledger__id">${escapeHtml(helmet.id)}</span></div>
      ${ledgerGroup("Certifications", certClaims)}
      ${ledgerGroup("Ratings", ratingClaims)}
      ${ledgerGroup("Features", featureClaims)}
      ${ledgerGroup("Specs", specClaims)}
      ${certClaims.length || ratingClaims.length || featureClaims.length || specClaims.length ? "" : '<div class="ledger__group"><p class="ledger__group-title">No claims with quotes for this helmet yet.</p></div>'}
    </section>
  </div></td></tr>`;
}

function renderHelmets() {
  const results = helmets.filter((helmet) => matches(helmet)).sort(compareHelmets);
  if (state.open) {
    const openIndex = results.findIndex((helmet) => helmet.id === state.open);
    if (openIndex >= state.limit) state.limit = Math.ceil((openIndex + 1) / PAGE_SIZE) * PAGE_SIZE;
  }
  const shown = results.slice(0, state.limit);
  $("#helmet-rows").innerHTML = shown.map(rowHtml).join("");
  $("#helmet-table").hidden = !results.length;
  $("#empty-state").hidden = Boolean(results.length);
  const remaining = results.length - shown.length;
  const more = $("#show-more");
  more.hidden = remaining <= 0;
  more.textContent = `Show the next ${Math.min(PAGE_SIZE, remaining)}`;
  const total = numberFormat.format(helmets.length);
  $("#result-count").textContent =
    results.length === helmets.length
      ? `${total} helmets, showing ${numberFormat.format(shown.length)}`
      : `${numberFormat.format(results.length)} of ${total} helmets match, showing ${numberFormat.format(shown.length)}`;
  renderSortHeadings();
  renderWeight();
  $("#q").value !== state.q && ($("#q").value = state.q);
  renderFacets();
  renderActive();
}

function standardRow(standard, count, most) {
  const filterable = standard.kind !== "independent-rating" && count;
  const name = filterable ? `<a href="?cert=${encodeURIComponent(standard.id)}" data-filter-cert="${escapeHtml(standard.id)}">${escapeHtml(standard.name)}</a>` : escapeHtml(standard.name);
  return `<tr class="${count ? "" : "is-zero"}">
    <td>${name}</td>
    <td data-label="Region">${escapeHtml(standard.region)}</td>
    <td data-label="Helmets"><div class="meter"><span class="num">${numberFormat.format(count)}</span><span class="meter__bar" aria-hidden="true"><span class="meter__fill" style="transform: scaleX(${count / most})"></span></span></div></td>
  </tr>`;
}

function renderStandards() {
  const counts = new Map();
  for (const helmet of helmets) for (const id of helmet.certIds) counts.set(id, (counts.get(id) ?? 0) + 1);
  for (const helmet of helmets) for (const [id] of helmet.ratings) counts.set(id, (counts.get(id) ?? 0) + 1);
  const most = Math.max(...counts.values());
  const kinds = [...KIND_ORDER, "independent-rating"];
  $("#standards-body").innerHTML = kinds
    .map((kind) => {
      const standards = data.standards
        .filter((standard) => standard.kind === kind)
        .sort((a, b) => (counts.get(b.id) ?? 0) - (counts.get(a.id) ?? 0) || a.name.localeCompare(b.name));
      const empty = standards.filter((standard) => !counts.get(standard.id));
      const showingEmpty = kindsShowingEmpty.has(kind);
      const shown = showingEmpty ? standards : standards.filter((standard) => counts.get(standard.id));
      const rows = shown.map((standard) => standardRow(standard, counts.get(standard.id) ?? 0, most)).join("");
      const noneListed = shown.length ? "" : `<tr><td colspan="3" class="none">No helmet in this database lists a ${KIND_NAMES[kind].toLowerCase()} standard yet.</td></tr>`;
      const toggle = empty.length
        ? `<button type="button" class="key key--small standards__toggle" data-empty-kind="${kind}" aria-expanded="${showingEmpty}" aria-controls="standards-${kind}">${showingEmpty ? "Hide" : "Show"} ${empty.length} ${empty.length === 1 ? "standard" : "standards"} with no helmets</button>`
        : "";
      return `<div class="standards__section"><table class="table-plain"><caption>${KIND_NAMES[kind]}</caption><thead><tr><th scope="col" class="col-standard">Standard</th><th scope="col">Region</th><th scope="col" class="col-count">Helmets in this database</th></tr></thead><tbody id="standards-${kind}">${rows}${noneListed}</tbody></table>${toggle}</div>`;
    })
    .join("");
}

function renderSources() {
  const stats = new Map();
  data.evidence.forEach(([sourceId, , , , verifiedAt]) => {
    const entry = stats.get(sourceId) ?? { quotes: 0, helmets: new Set(), latest: "" };
    entry.quotes += 1;
    if (verifiedAt > entry.latest) entry.latest = verifiedAt;
    stats.set(sourceId, entry);
  });
  for (const helmet of helmets) {
    const indexes = [...helmet.certs, ...helmet.features].flatMap(([, evidence]) => evidence).concat(helmet.ratings.flatMap(([, , evidence]) => evidence));
    for (const index of indexes) stats.get(data.evidence[index][0])?.helmets.add(helmet.id);
  }
  const row = ([sourceId, entry]) => `<tr>
    <td>${escapeHtml(data.sources[sourceId]?.name ?? sourceId)}</td>
    <td data-label="Site" class="mono">${escapeHtml(data.sources[sourceId]?.host ?? "")}</td>
    <td data-label="Helmets with a claim" class="num">${numberFormat.format(entry.helmets.size)}</td>
    <td data-label="Quotes kept" class="num">${numberFormat.format(entry.quotes)}</td>
    <td data-label="Last read" class="mono">${escapeHtml(entry.latest)}</td>
  </tr>`;
  const table = (caption, entries) =>
    `<table class="table-plain"><caption>${caption}</caption><thead><tr><th scope="col" class="col-standard">Source</th><th scope="col">Site</th><th scope="col" class="num">Helmets with a claim</th><th scope="col" class="num">Quotes kept</th><th scope="col">Last read</th></tr></thead><tbody>${entries.map(row).join("")}</tbody></table>`;
  const all = [...stats].sort((a, b) => b[1].helmets.size - a[1].helmets.size);
  $("#sources-body").innerHTML =
    table("Test bodies and published lists", all.filter(([id]) => !id.startsWith("maker-"))) + table("Manufacturer websites", all.filter(([id]) => id.startsWith("maker-")));
}

function renderStats() {
  const generated = $("#generated-on");
  generated.textContent = data.generated_on;
  generated.dateTime = data.generated_on;
}

function helmetLabel(helmet) {
  return `${helmet.brand} ${helmet.model} (${regionName(helmet.regionValue)}, id ${helmet.id})`;
}

function helmetPage(helmet) {
  return helmet ? `${location.origin}${location.pathname}?open=${encodeURIComponent(helmet.id)}` : location.href;
}

function fallbackFeedbackUrl(issue, helmet) {
  const url = new URL(FEEDBACK_FALLBACK_URL);
  const subject = helmet ? `${FEEDBACK_FORM.issues[issue]}: ${helmet.brand} ${helmet.model}` : FEEDBACK_FORM.issues[issue];
  const lines = [
    helmet ? `Helmet: ${helmetLabel(helmet)}` : "Helmet:",
    `Page: ${helmetPage(helmet)}`,
    "",
    "What should it say, and where did you see it?",
    "",
    "Link to a source:",
  ];
  url.searchParams.set("title", subject);
  url.searchParams.set("body", lines.join("\n"));
  return url.toString();
}

function feedbackUrl(issue, helmet = null) {
  if (!FEEDBACK_FORM.url) return fallbackFeedbackUrl(issue, helmet);
  const url = new URL(FEEDBACK_FORM.url);
  url.searchParams.set("usp", "pp_url");
  const { fields } = FEEDBACK_FORM;
  if (fields.issue) url.searchParams.set(fields.issue, FEEDBACK_FORM.issues[issue]);
  if (fields.helmet && helmet) url.searchParams.set(fields.helmet, helmetLabel(helmet));
  if (fields.page) url.searchParams.set(fields.page, helmetPage(helmet));
  return url.toString();
}

function renderFeedbackLinks() {
  for (const link of document.querySelectorAll("[data-feedback]")) {
    link.hidden = false;
    link.href = feedbackUrl(link.dataset.feedback);
  }
}

let countedView = null;

function countVisit() {
  if (state.view === countedView || !window.goatcounter?.count) return;
  countedView = state.view;
  window.goatcounter.count({ path: state.view === "helmets" ? "/helmet-certs/" : `/helmet-certs/?view=${state.view}`, title: document.title });
}

function renderView() {
  for (const panel of document.querySelectorAll("[data-view-panel]")) panel.hidden = panel.dataset.viewPanel !== state.view;
  document.title = VIEW_PAGE_TITLES[state.view] ?? SITE_TITLE;
  countVisit();
  document.querySelector('link[rel="canonical"]')?.setAttribute("href", state.view === "helmets" ? SITE_URL : `${SITE_URL}?view=${state.view}`);
  for (const link of document.querySelectorAll("[data-view]")) {
    if (link.dataset.view === state.view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (!data) return;
  if (state.view === "helmets") renderHelmets();
  if (state.view === "standards") renderStandards();
  if (state.view === "sources") renderSources();
}

function update({ push = false, resetLimit = true } = {}) {
  if (resetLimit) state.limit = PAGE_SIZE;
  const active = document.activeElement;
  const focusSelector = active?.matches?.('input[type="checkbox"]') ? `input[name="${active.name}"][value="${CSS.escape(active.value)}"]` : null;
  const brandScroll = $("#facet-brand").scrollTop;
  writeUrl(push);
  renderView();
  $("#facet-brand").scrollTop = brandScroll;
  if (focusSelector) document.querySelector(focusSelector)?.focus({ preventScroll: true });
}

function clearFilters() {
  const keep = { view: state.view, sort: state.sort, dir: state.dir };
  state = { ...defaultState(), ...keep };
  $("#brand-find").value = "";
  update();
}

function setFiltersOpen(open) {
  const panel = $("#filters");
  panel.classList.toggle("is-open", open);
  if (open) {
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-modal", "true");
  } else {
    panel.removeAttribute("role");
    panel.removeAttribute("aria-modal");
  }
  $("#filters-backdrop").hidden = !open;
  $("#open-filters").setAttribute("aria-expanded", String(open));
  for (const region of [$(".results"), $(".topbar"), $(".intro"), $(".footer")]) region.inert = open;
  if (open) $("#q").focus({ preventScroll: true });
  else $("#open-filters").focus({ preventScroll: true });
}

function bindEvents() {
  const form = $("#filter-form");
  form.addEventListener("submit", (event) => event.preventDefault());
  form.addEventListener("change", (event) => {
    const input = event.target;
    if (input.type !== "checkbox") return;
    const set = state[input.name];
    if (input.checked) set.add(input.value);
    else set.delete(input.value);
    update();
  });
  $("#q").addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.q = event.target.value.trim();
      update();
    }, SEARCH_DELAY_MS);
  });
  for (const input of [$("#minw"), $("#maxw")]) {
    input.addEventListener("input", () => {
      let low = Number($("#minw").value);
      let high = Number($("#maxw").value);
      if (low > high) {
        if (input.id === "minw") low = high;
        else high = low;
      }
      state.minw = low > weightBounds.min ? String(low) : "";
      state.maxw = high < weightBounds.max ? String(high) : "";
      renderWeight();
      clearTimeout(searchTimer);
      searchTimer = setTimeout(update, SEARCH_DELAY_MS);
    });
  }
  document.querySelector("#helmet-table thead").addEventListener("click", (event) => {
    const button = event.target.closest("[data-sort]");
    if (!button) return;
    const key = button.dataset.sort;
    state.dir = state.sort === key ? (state.dir === "asc" ? "desc" : "asc") : defaultDirection(key);
    state.sort = key;
    update();
    $(`[data-sort="${key}"]`)?.focus({ preventScroll: true });
  });
  $("#brand-find").addEventListener("input", renderBrands);
  $("#facet-sharp").addEventListener("click", (event) => {
    const key = event.target.closest("[data-sharp]");
    if (!key) return;
    state.sharp = Number(key.dataset.sharp);
    update();
    $(`[data-sharp="${state.sharp}"]`)?.focus();
  });
  $("#facet-sharp").addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    state.sharp = (state.sharp + step + SHARP_MAX + 1) % (SHARP_MAX + 1);
    update();
    $(`[data-sharp="${state.sharp}"]`)?.focus();
  });
  $("#active-filters").addEventListener("click", (event) => {
    const button = event.target.closest(".remove");
    if (!button) return;
    const { facet, value } = button.dataset;
    if (facet === "q") state.q = "";
    else if (facet === "sharp") state.sharp = 0;
    else if (facet === "weight") {
      state.minw = "";
      state.maxw = "";
    }
    else state[facet].delete(value);
    update();
    ($("#active-filters .remove") ?? $("#result-count")).focus?.();
  });
  for (const button of [$("#clear-filters"), $("#empty-clear")]) button.addEventListener("click", clearFilters);
  $("#show-more").addEventListener("click", () => {
    state.limit += PAGE_SIZE;
    renderHelmets();
  });
  $("#helmet-rows").addEventListener("click", (event) => {
    const toggle = event.target.closest("[data-open]");
    if (toggle) {
      state.open = state.open === toggle.dataset.open ? "" : toggle.dataset.open;
      update({ resetLimit: false });
      $(`[data-open="${CSS.escape(toggle.dataset.open)}"]`)?.focus({ preventScroll: true });
      return;
    }
    const more = event.target.closest("[data-more]");
    if (more) {
      expandedClaims.add(more.dataset.more);
      renderHelmets();
      return;
    }
    const copy = event.target.closest("[data-copy]");
    if (copy) {
      copyName(copy);
      return;
    }
    const jump = event.target.closest("[data-jump]");
    if (jump) {
      event.preventDefault();
      jumpTo(jump.dataset.jump);
    }
  });
  document.addEventListener("click", (event) => {
    const tab = event.target.closest("[data-view]");
    if (tab && !event.metaKey && !event.ctrlKey) {
      event.preventDefault();
      if ($("#display-settings").open) $("#display-settings").close();
      state.view = tab.dataset.view;
      update({ push: true, resetLimit: false });
      const heading = state.view === "helmets" ? $("#intro-title") : $(`#${state.view}-title`);
      heading?.setAttribute("tabindex", "-1");
      heading?.focus({ preventScroll: true });
      scrollTo({ top: 0 });
      return;
    }
    const certLink = event.target.closest("[data-filter-cert]");
    if (certLink && !event.metaKey && !event.ctrlKey) {
      event.preventDefault();
      state = { ...defaultState(), cert: new Set([certLink.dataset.filterCert]) };
      update({ push: true });
      scrollTo({ top: 0 });
    }
  });
  $("#open-filters").addEventListener("click", () => setFiltersOpen(true));
  $("#close-filters").addEventListener("click", () => setFiltersOpen(false));
  $("#filters-backdrop").addEventListener("click", () => setFiltersOpen(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && $("#filters").classList.contains("is-open")) setFiltersOpen(false);
  });
  $("#retry-load").addEventListener("click", load);
  $("#standards-body").addEventListener("click", (event) => {
    const toggle = event.target.closest("[data-empty-kind]");
    if (!toggle) return;
    const kind = toggle.dataset.emptyKind;
    if (kindsShowingEmpty.has(kind)) kindsShowingEmpty.delete(kind);
    else kindsShowingEmpty.add(kind);
    renderStandards();
    $(`[data-empty-kind="${kind}"]`)?.focus({ preventScroll: true });
  });
  $("#open-display").addEventListener("click", () => {
    renderDisplaySettings();
    $("#display-settings").showModal();
  });
  $("#display-settings").addEventListener("change", (event) => {
    if (event.target.type === "radio") setDisplaySetting(event.target.name, event.target.value);
  });
  $("#display-settings").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) event.currentTarget.close();
  });
  $("#display-settings").addEventListener("close", () => {
    const focused = document.activeElement;
    if (!focused || focused === document.body || $("#display-settings").contains(focused)) $("#open-display").focus({ preventScroll: true });
  });
  $("#reset-display").addEventListener("click", () => {
    for (const [name, value] of Object.entries(DISPLAY_SETTINGS)) setDisplaySetting(name, value);
  });
  $("#mode-toggle").addEventListener("click", toggleMode);
  darkQuery.addEventListener("change", renderModeToggle);
  addEventListener("popstate", () => {
    readUrl();
    renderView();
  });
}

const darkQuery = matchMedia("(prefers-color-scheme: dark)");

function currentMode() {
  return document.documentElement.dataset.mode ?? (darkQuery.matches ? "dark" : "light");
}

function renderModeToggle() {
  const dark = currentMode() === "dark";
  const toggle = $("#mode-toggle");
  toggle.setAttribute("aria-pressed", String(dark));
  toggle.textContent = dark ? "Light mode" : "Dark mode";
}

function toggleMode() {
  setDisplaySetting("mode", currentMode() === "dark" ? "light" : "dark");
}

function setDisplaySetting(name, value) {
  const root = document.documentElement;
  const isDefault = value === DISPLAY_SETTINGS[name];
  root.classList.add("is-switching");
  if (isDefault) delete root.dataset[name];
  else root.dataset[name] = value;
  void root.offsetHeight;
  setTimeout(() => root.classList.remove("is-switching"));
  try {
    if (isDefault) localStorage.removeItem(name);
    else localStorage.setItem(name, value);
  } catch {}
  renderModeToggle();
  renderDisplaySettings();
}

function renderDisplaySettings() {
  for (const name of Object.keys(DISPLAY_SETTINGS)) {
    const current = document.documentElement.dataset[name] ?? DISPLAY_SETTINGS[name];
    const input = document.querySelector(`#display-settings input[name="${name}"][value="${current}"]`);
    if (input) input.checked = true;
  }
}

async function copyName(button) {
  const status = button.parentElement.querySelector("[data-copy-status]");
  try {
    await navigator.clipboard.writeText(button.dataset.copy);
    button.textContent = "Copied";
    status.textContent = `Copied ${button.dataset.copy}`;
  } catch {
    const title = button.closest(".detail__head").querySelector(".detail__title");
    getSelection().selectAllChildren(title);
    button.textContent = "Press Ctrl+C";
    status.textContent = "Name selected; press Ctrl+C to copy it";
  }
  setTimeout(() => {
    button.textContent = "Copy name";
    status.textContent = "";
  }, COPIED_LABEL_MS);
}

function jumpTo(id) {
  state = { ...defaultState(), open: id };
  update({ push: true });
  revealOpenRow();
}

function revealOpenRow() {
  if (!state.open) return;
  const toggle = $(`[data-open="${CSS.escape(state.open)}"]`);
  toggle?.scrollIntoView({ block: "center" });
  toggle?.focus({ preventScroll: true });
}

async function load() {
  $("#error-state").hidden = true;
  $("#helmet-table").hidden = false;
  $("#retry-load").setAttribute("aria-busy", "true");
  try {
    const response = await fetch(DATA_URL);
    if (!response.ok) throw new Error(`The server answered ${response.status} for ${DATA_URL}.`);
    prepare(await response.json());
    if (state.brand.size) $("#brand-facet").open = true;
    renderStats();
    renderView();
    revealOpenRow();
  } catch (error) {
    $("#helmet-table").hidden = true;
    $("#result-count").textContent = "No helmets loaded";
    $("#error-detail").textContent = `${error.message} Reload the page, or open the raw file at ${DATA_URL}.`;
    $("#error-state").hidden = false;
  } finally {
    $("#retry-load").removeAttribute("aria-busy");
  }
}

readUrl();
renderModeToggle();
renderFeedbackLinks();
bindEvents();
renderView();
document.getElementById("visit-counter")?.addEventListener("load", countVisit);
load();
