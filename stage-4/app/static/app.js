// Dossier: the browser screens. Plain JavaScript, no build step; reads only the public API.
"use strict";

(() => {
  const FIELDS = ["legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total"];
  const FIELD_LABELS = {
    legal_name: "Legal name", hq_city: "Headquarters", ceo: "Chief executive",
    founded_year: "Founded", headcount_range: "Headcount", funding_total: "Total funding",
  };
  const TITLES = ["cfo", "coo", "cto"];
  const TITLE_LABELS = { cfo: "Chief Financial Officer", coo: "Chief Operating Officer", cto: "Chief Technology Officer" };
  const HISTORY_FIELDS = [...FIELDS, "executives", "investors"];
  const HISTORY_LABELS = { ...FIELD_LABELS, executives: "Executives", investors: "Investors" };
  const ENTRY_LABELS = { initial: "Initial", change: "Change", correction: "Correction" };
  const STATUS_LABELS = { known: "Known", unknown: "Unknown", contested: "Contested" };
  const STATE_HINTS = {
    building: "Research in progress. This page updates by itself.",
    ready: "Research complete.",
    failed: "The last research run failed. The fields below are from the last run that completed.",
  };
  const KIND_LABELS = { own: "Company site", filing: "Filing registry", news: "News report", aggregator: "Aggregator" };
  const PROVIDER_LABELS = { nimble: "Nimble", tavily: "Tavily", kernel: "Kernel", browserbase: "Browserbase" };
  const REQUEST_TIMEOUT_MS = 10000;
  const POLL_MS = 1000;
  const PAGE_LIMIT = 200;
  const CONCURRENT_READS = 4;

  // --- session ----------------------------------------------------------------------------------------

  const session = {
    get token() { return localStorage.getItem("dossier.token"); },
    get name() { return localStorage.getItem("dossier.name") || ""; },
    save(token, name) { localStorage.setItem("dossier.token", token); localStorage.setItem("dossier.name", name); },
    clear() { localStorage.removeItem("dossier.token"); localStorage.removeItem("dossier.name"); },
  };

  function currentPath() { return location.pathname + location.search; }

  function goToLogin() {
    session.clear();
    location.assign("/login?next=" + encodeURIComponent(currentPath()));
  }

  function safeNext(raw) {
    return raw && raw.startsWith("/") && !raw.startsWith("//") ? raw : "/";
  }

  // --- DOM helpers ------------------------------------------------------------------------------------

  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (name === "testid") node.setAttribute("data-testid", value);
      else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else if (name === "class") node.className = value;
      else node.setAttribute(name, value === true ? "" : String(value));
    }
    append(node, children);
    return node;
  }

  function append(node, children) {
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
  }

  function replace(node, ...children) {
    node.replaceChildren();
    append(node, children);
  }

  function main() { return document.getElementById("main"); }

  function setTitle(text) { document.title = text ? `${text} · Dossier` : "Dossier"; }

  // --- values -----------------------------------------------------------------------------------------

  const LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;

  function normaliseDomain(raw) {
    let domain = String(raw).trim().toLowerCase();
    if (domain.endsWith(".")) domain = domain.slice(0, -1);
    if (domain.startsWith("www.")) domain = domain.slice(4);
    const labels = domain.split(".");
    if (domain.length > 253 || labels.length < 2 || !labels.every((l) => LABEL.test(l))) return null;
    return domain;
  }

  function dataValue(value) {
    return value === null || value === undefined ? "" : String(value);
  }

  const MONEY = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
  const COUNT = new Intl.NumberFormat("en-US");

  function formatValue(field, value) {
    if (value === null || value === undefined) return "";
    if (field === "funding_total") return MONEY.format(value);
    if (field === "headcount_range") {
      const top = /^(\d+)\+$/.exec(value);
      if (top) return `${COUNT.format(Number(top[1]))}+ employees`;
      const range = /^(\d+)-(\d+)$/.exec(value);
      return range ? `${COUNT.format(Number(range[1]))}-${COUNT.format(Number(range[2]))} employees` : value;
    }
    if (field === "founded_year") return String(value);
    return String(value);
  }

  const DATE_TIME = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });
  const DATE = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" });

  function formatMoment(iso) {
    const moment = new Date(iso);
    return Number.isNaN(moment.getTime()) ? iso : `${DATE_TIME.format(moment)} UTC`;
  }

  function formatDate(iso) {
    const moment = new Date(iso);
    return Number.isNaN(moment.getTime()) ? iso : DATE.format(moment);
  }

  // "True from 1 Sept 2025 · Learned 1 Mar 2026, 09:00 UTC", or nothing for a field with no value.
  function timesLine(data) {
    if (data.value === null || data.value === undefined) return null;
    return h("p", { class: "times" },
      h("span", {}, "True from ", data.true_from ? formatDate(data.true_from) : h("span", { class: "muted" }, "no date given")),
      h("span", { class: "dot", "aria-hidden": "true" }, " · "),
      h("span", {}, "Learned ", data.learned_at ? formatMoment(data.learned_at) : h("span", { class: "muted" }, "unknown")));
  }

  // "2 independent origins: a.test, b.test · Corroborated · Two or more origins since 1 Mar 2026, 09:00 UTC", or
  // nothing for a field with no value. "Since" counts every build since the value was selected, so it can be set
  // while this build alone has one origin (stage-4.md "Origins").
  function originsLine(data) {
    if (data.value === null || data.value === undefined) return null;
    const origins = data.origins || [];
    const since = data.corroborated_since;
    return h("p", { class: "origins", "data-corroborated": data.corroborated ? "true" : "false" },
      h("span", {}, `${origins.length} independent ${origins.length === 1 ? "origin" : "origins"}: `,
        h("span", { class: "origin-list" }, origins.join(", "))),
      h("span", { class: "dot", "aria-hidden": "true" }, " · "),
      data.corroborated ? h("span", { class: "pill pill-corroborated" }, "Corroborated")
        : h("span", { class: "muted" }, "Not corroborated"),
      since ? h("span", {}, h("span", { class: "dot", "aria-hidden": "true" }, " · "),
        `Two or more origins since ${formatMoment(since)}`) : null);
  }

  function formatHistoryValue(field, value) {
    if (value === null || value === undefined) return "No value";
    if (field === "executives") return value.map((m) => `${TITLE_LABELS[m.title] || m.title}: ${m.name}`).join("; ");
    if (field === "investors") return value.join("; ");
    return formatValue(field, value);
  }

  function formatUnits(units) { return `${COUNT.format(units)} ${units === 1 ? "unit" : "units"}`; }

  function sourceLabel(url) {
    try {
      const parsed = new URL(url);
      return parsed.host + (parsed.pathname === "/" ? "" : parsed.pathname);
    } catch (_) {
      return url;
    }
  }

  function randomKey() {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  // --- API --------------------------------------------------------------------------------------------

  // Every answer is {outcome, status, data}: outcome "ok" (2xx), "refused" (4xx from the service) or
  // "unknown" (no answer, a timeout, or a 5xx, which the service never sends).
  async function api(method, path, { body, key } = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    const headers = { Accept: "application/json" };
    if (session.token) headers.Authorization = `Bearer ${session.token}`;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (key) headers["Idempotency-Key"] = key;
    try {
      const response = await fetch(path, {
        method, headers, signal: controller.signal, cache: "no-store",
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      let data = null;
      try { data = await response.json(); } catch (_) { data = null; }
      if (response.status >= 500) return { outcome: "unknown", status: response.status, data };
      if (response.status === 401 && path !== "/auth/login") {
        goToLogin();
        return { outcome: "refused", status: 401, data };
      }
      return { outcome: response.ok ? "ok" : "refused", status: response.status, data };
    } catch (_) {
      return { outcome: "unknown", status: 0, data: null };
    } finally {
      clearTimeout(timer);
    }
  }

  function errorMessage(answer, fallback) {
    const error = answer.data && answer.data.error;
    if (!error) return fallback;
    if (error.code === "validation_failed" && /domain/.test(error.message)) {
      return "That is not a domain we can research. Enter a host name such as acme-robotics.test, without https:// or a path.";
    }
    return error.message ? error.message.charAt(0).toUpperCase() + error.message.slice(1) + "." : fallback;
  }

  // Reads apply only when no later-issued read has been applied (latest read wins, D-53).
  function latestReads() {
    let issued = 0;
    let applied = 0;
    return {
      issue() { issued += 1; return issued; },
      accept(seq) { if (seq <= applied) return false; applied = seq; return true; },
    };
  }

  // A write whose outcome is unknown keeps its key, and is retried with it when the body is the same (D-51).
  function pendingWrite() {
    let pending = null;
    return {
      keyFor(body) {
        const text = JSON.stringify(body);
        if (!pending || pending.body !== text) pending = { body: text, key: randomKey() };
        return pending.key;
      },
      settle() { pending = null; },
    };
  }

  async function readAllDossiers(query) {
    const dossiers = [];
    for (let offset = 0; ; offset += PAGE_LIMIT) {
      const params = new URLSearchParams({ limit: String(PAGE_LIMIT), offset: String(offset) });
      if (query) params.set("q", query);
      const answer = await api("GET", `/dossiers?${params}`);
      if (answer.outcome !== "ok") return { outcome: answer.outcome, dossiers };
      dossiers.push(...answer.data.dossiers);
      if (!answer.data.has_more) return { outcome: "ok", dossiers };
    }
  }

  // --- shared pieces ----------------------------------------------------------------------------------

  function renderNav() {
    const nav = document.getElementById("nav");
    if (session.token) {
      replace(nav,
        h("a", { href: "/", class: "nav-link", "aria-current": location.pathname === "/" ? "page" : null }, "Dossiers"),
        h("a", { href: "/contested", class: "nav-link",
          "aria-current": location.pathname === "/contested" ? "page" : null }, "Contested"),
        h("span", { class: "nav-user", testid: "current-user" }, h("span", { class: "nav-user-label" }, "Signed in as "),
          session.name),
        h("button", { type: "button", class: "button button-quiet", testid: "logout-button",
          onclick: () => { session.clear(); location.assign("/login"); } }, "Log out"));
    } else {
      replace(nav,
        h("a", { href: "/login", class: "nav-link" }, "Log in"),
        h("a", { href: "/signup", class: "nav-link" }, "Sign up"));
    }
  }

  function notice(kind, testid, title, text) {
    return h("div", { class: `notice notice-${kind}`, testid, role: kind === "error" ? "alert" : "status" },
      h("strong", { class: "notice-title" }, title), " ", text);
  }

  function statusPill(status) {
    return h("span", { class: `pill pill-${status}` }, STATUS_LABELS[status] || status);
  }

  function statePill(state, attrs) {
    return h("span", { class: `pill state state-${state}`, ...attrs }, state);
  }

  function loading(text) { return h("p", { class: "loading", role: "status" }, text); }

  // --- signup and login -------------------------------------------------------------------------------

  function authScreen(mode) {
    const signup = mode === "signup";
    setTitle(signup ? "Sign up" : "Log in");
    const next = safeNext(new URLSearchParams(location.search).get("next"));
    const errorSlot = h("div", { class: "slot" });
    const button = h("button", { type: "submit", class: "button button-primary button-wide",
      testid: signup ? "signup-submit" : "login-submit" }, signup ? "Create account" : "Log in");

    const field = (id, label, type, autocomplete, hint) => h("div", { class: "form-row" },
      h("label", { for: id }, label),
      h("input", { id, name: id, type, autocomplete, required: true, testid: id.replace("auth-", mode + "-") }),
      hint ? h("p", { class: "hint" }, hint) : null);

    const form = h("form", { class: "card auth-card", novalidate: true },
      h("h1", {}, signup ? "Create your account" : "Welcome back"),
      h("p", { class: "lede" }, signup ? "Researchers share one set of dossiers." : "Log in to read and research dossiers."),
      signup ? field("auth-display-name", "Display name", "text", "name") : null,
      field("auth-email", "Email", "email", "email"),
      field("auth-password", "Password", "password", signup ? "new-password" : "current-password",
        signup ? "At least 8 characters." : null),
      errorSlot, button,
      h("p", { class: "switch" }, signup ? "Already have an account? " : "New here? ",
        h("a", { href: (signup ? "/login" : "/signup") + (next !== "/" ? `?next=${encodeURIComponent(next)}` : "") },
          signup ? "Log in" : "Create an account")));

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const value = (id) => form.querySelector(`#${id}`).value;
      const body = { email: value("auth-email"), password: value("auth-password") };
      if (signup) body.display_name = value("auth-display-name");
      button.disabled = true;
      button.textContent = signup ? "Creating account…" : "Logging in…";
      const answer = await api("POST", signup ? "/auth/signup" : "/auth/login", { body });
      button.disabled = false;
      button.textContent = signup ? "Create account" : "Log in";
      if (answer.outcome === "ok") {
        session.save(answer.data.token, answer.data.display_name);
        location.assign(next);
        return;
      }
      const message = answer.outcome === "unknown" ? "The service did not answer. Try again."
        : answer.status === 401 ? "Wrong email or password."
          : errorMessage(answer, "That did not work. Check the fields and try again.");
      replace(errorSlot, h("p", { class: "notice notice-error", role: "alert", testid: "auth-error" }, message));
    });
    replace(main(), h("div", { class: "auth-wrap" }, form));
  }

  // --- the dossier list -------------------------------------------------------------------------------

  function listScreen() {
    setTitle("Dossiers");
    const reads = latestReads();
    const research = pendingWrite();
    const feedback = h("div", { class: "slot", "aria-live": "polite" });
    const input = h("input", { id: "research-domain", type: "text", inputmode: "url", autocomplete: "off",
      spellcheck: "false", placeholder: "acme-robotics.test", testid: "research-domain", required: true });
    const submit = h("button", { type: "submit", class: "button button-primary", testid: "research-submit" }, "Research");
    const search = h("input", { id: "dossier-search", type: "search", autocomplete: "off",
      placeholder: "Domain or legal name", testid: "dossier-search" });
    const results = h("div", { class: "list-wrap" }, loading("Loading dossiers…"));

    const form = h("form", { class: "card research-card", novalidate: true },
      h("h1", {}, "Research a company"),
      h("p", { class: "lede" }, "Enter a company's web domain. Dossier reads its pages and the web around it, and keeps every value with its sources."),
      h("div", { class: "research-row" },
        h("div", { class: "form-row grow" }, h("label", { for: "research-domain" }, "Company domain"), input),
        submit),
      feedback);

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const body = { domain: input.value };
      const key = research.keyFor(body);
      submit.disabled = true;
      submit.textContent = "Researching…";
      replace(feedback, h("p", { class: "loading", role: "status" }, "Sending the research request…"));
      const answer = await api("POST", "/dossiers", { body, key });
      submit.disabled = false;
      submit.textContent = "Research";
      if (answer.outcome === "ok") {
        research.settle();
        replace(feedback);
        location.assign(`/dossiers/${answer.data.domain}`);
        return;
      }
      if (answer.outcome === "refused") {
        research.settle();
        replace(feedback, notice("error", "research-error", "Not started.", errorMessage(answer, "The request was refused.")));
        return;
      }
      replace(feedback, notice("uncertain", "research-uncertain", "Outcome unknown.",
        "We could not confirm whether the request reached the service. Press Research again to retry safely: the same request is sent, and it never starts a second build."));
    });

    async function load() {
      const seq = reads.issue();
      const query = search.value.trim();
      const answer = await readAllDossiers(query);
      if (!reads.accept(seq)) return;
      if (answer.outcome !== "ok") {
        replace(results, h("p", { class: "notice notice-error", role: "alert" },
          "The dossiers could not be loaded. ", h("button", { type: "button", class: "link-button", onclick: load }, "Try again")));
        return;
      }
      const dossiers = answer.dossiers.slice().sort((a, b) => (a.domain < b.domain ? -1 : a.domain > b.domain ? 1 : 0));
      if (!dossiers.length) {
        replace(results, h("div", { class: "empty", testid: "empty-dossiers" },
          h("p", { class: "empty-title" }, query ? `No dossier matches “${query}”.` : "No dossiers yet."),
          h("p", {}, query ? "Try another domain or legal name, or research the company above." :
            "Research a company above to start its dossier.")));
        return;
      }
      replace(results, h("div", { class: "dossier-list", role: "list", testid: "dossier-list" },
        dossiers.map((d) => h("a", { href: `/dossiers/${d.domain}`, class: "dossier-item", role: "listitem",
          testid: `dossier-item-${d.domain}`, "data-state": d.state },
        h("span", { class: "item-main" },
          h("span", { class: "item-domain" }, d.domain),
          h("span", { class: d.legal_name ? "item-name" : "item-name muted" }, d.legal_name || "Legal name not known yet")),
        h("span", { class: "item-meta" },
          statePill(d.state),
          h("span", { class: "muted" }, d.researched_at ? `Researched ${formatMoment(d.researched_at)}` : "Not researched yet"))))));
    }

    let debounce = null;
    search.addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(load, 200); });

    replace(main(), form,
      h("section", { class: "card", "aria-labelledby": "dossiers-heading" },
        h("div", { class: "section-head" },
          h("h2", { id: "dossiers-heading" }, "Dossiers"),
          h("div", { class: "form-row search-row" }, h("label", { for: "dossier-search" }, "Search"), search)),
        results));
    load();
  }

  // --- one dossier ------------------------------------------------------------------------------------

  function citationItem(field, citation, index) {
    return h("li", { class: "citation", testid: `citation-${field}-${index + 1}`, "data-provider": citation.provider },
      h("blockquote", { class: "excerpt" }, `“${citation.excerpt}”`),
      h("p", { class: "source" },
        h("a", { href: citation.url, rel: "noopener noreferrer", target: "_blank" }, sourceLabel(citation.url)),
        h("span", { class: "muted" }, ` · served by ${PROVIDER_LABELS[citation.provider] || citation.provider}`)));
  }

  function fieldCard(domain, field, data) {
    const contested = data.status === "contested";
    const distinct = new Set((data.candidates || []).map((c) => JSON.stringify(c.value))).size;
    return h("article", { class: `field field-${data.status}`, testid: `field-${field}`, "data-status": data.status },
      h("header", { class: "field-head" },
        h("h3", { class: "field-label" }, FIELD_LABELS[field]),
        statusPill(data.status)),
      data.value !== null && data.value !== undefined
        ? h("p", { class: "field-value", testid: `field-value-${field}`, "data-value": dataValue(data.value),
          title: field === "funding_total" ? `${data.value} US dollars` : null }, formatValue(field, data.value))
        : h("p", { class: "field-value field-value-empty" }, "Not known"),
      timesLine(data),
      originsLine(data),
      contested ? h("p", { class: "contested-marker", testid: `field-contested-${field}` },
        `Sources disagree: ${distinct} different values. `,
        h("a", { href: `/dossiers/${domain}/evidence#evidence-${field}` }, "Compare the evidence")) : null,
      data.citations.length
        ? h("ol", { class: "citations", testid: `field-citations-${field}`, "aria-label": `Sources for ${FIELD_LABELS[field]}` },
          data.citations.map((c, i) => citationItem(field, c, i)))
        : h("div", { class: "citations citations-empty", testid: `field-citations-${field}` },
          h("p", { class: "muted" }, "No page we read states this.")));
  }

  function plainCitation(citation) {
    return h("li", { class: "citation", "data-provider": citation.provider },
      h("blockquote", { class: "excerpt" }, `“${citation.excerpt}”`),
      h("p", { class: "source" },
        h("a", { href: citation.url, rel: "noopener noreferrer", target: "_blank" }, sourceLabel(citation.url)),
        h("span", { class: "muted" }, ` · served by ${PROVIDER_LABELS[citation.provider] || citation.provider}`)));
  }

  // Executives: a labelled list, one entry per title with a selected person (no stage-2 testids, D-74).
  function executivesCard(data) {
    const byTitle = new Map((data.value || []).map((m) => [m.title, m.name]));
    const members = TITLES.filter((t) => byTitle.has(t));
    const citationsOf = (title) => (data.candidates || [])
      .filter((c) => c.title === title && c.value === byTitle.get(title))
      .map((c) => ({ url: c.url, excerpt: c.excerpt, provider: c.provider }));
    return h("article", { class: `field field-wide field-${data.status}`, "data-field": "executives", "data-status": data.status,
      "aria-labelledby": "executives-heading" },
    h("header", { class: "field-head" },
      h("h3", { class: "field-label", id: "executives-heading" }, "Executives"),
      statusPill(data.status)),
    members.length ? h("dl", { class: "executives" }, members.map((title) => h("div", { class: "executive" },
      h("dt", {}, TITLE_LABELS[title]),
      h("dd", {},
        h("p", { class: "executive-name" }, byTitle.get(title)),
        h("ul", { class: "citations", "aria-label": `Sources for ${TITLE_LABELS[title]}` },
          citationsOf(title).map(plainCitation))))))
      : h("p", { class: "field-value field-value-empty" }, "No executive known"),
    data.status === "contested" ? h("p", { class: "contested-marker" },
      "Sources name different people for a title. ", h("a", { href: "#executives-evidence" }, "See all candidates")) : null,
    timesLine(data),
    originsLine(data),
    allCandidates("executives", data, (c) => `${TITLE_LABELS[c.title] || c.title}: ${c.value}`));
  }

  // Every candidate of a field listed by person or investor, with its page, kind and origin.
  function allCandidates(field, data, label) {
    const candidates = data.candidates || [];
    if (!candidates.length) return null;
    return h("details", { class: "exec-evidence", id: `${field}-evidence` },
      h("summary", {}, `All ${candidates.length} ${candidates.length === 1 ? "candidate" : "candidates"}`),
      h("ul", { class: "exec-candidates" }, candidates.map((c) => h("li", { class: c.selected ? "selected" : null },
        h("strong", {}, label(c)), c.selected ? " (selected)" : "",
        h("span", { class: "muted" }, ` — ${sourceLabel(c.url)}, ${c.kind ? KIND_LABELS[c.kind] || c.kind : "no kind"}, origin ${c.origin}`)))));
  }

  // Investors: a labelled list of the members, each with its sources (no stage-2 testids, D-96).
  function investorsCard(data) {
    const members = data.value || [];
    const citationsOf = (name) => (data.candidates || []).filter((c) => c.value === name)
      .map((c) => ({ url: c.url, excerpt: c.excerpt, provider: c.provider }));
    return h("article", { class: `field field-wide field-${data.status}`, "data-field": "investors", "data-status": data.status,
      "aria-labelledby": "investors-heading" },
    h("header", { class: "field-head" },
      h("h3", { class: "field-label", id: "investors-heading" }, "Investors"),
      statusPill(data.status)),
    members.length ? h("ul", { class: "investors" }, members.map((name) => h("li", { class: "investor" },
      h("p", { class: "investor-name" }, name),
      h("ul", { class: "citations", "aria-label": `Sources for ${name}` }, citationsOf(name).map(plainCitation)))))
      : h("p", { class: "field-value field-value-empty" }, "No investor known"),
    timesLine(data),
    originsLine(data),
    allCandidates("investors", data, (c) => c.value));
  }

  function historySection(history) {
    return h("section", { class: "card history", "aria-labelledby": "history-heading" },
      h("h2", { id: "history-heading" }, "History"),
      h("p", { class: "lede" }, "Every change to a selected value, oldest first. A correction replaces a value with one the sources say held from the same date or earlier."),
      h("div", { class: "history-fields" }, HISTORY_FIELDS.map((field) => {
        const entries = history.fields[field] || [];
        return h("section", { class: "history-field", "aria-labelledby": `history-${field}` },
          h("h3", { id: `history-${field}` }, HISTORY_LABELS[field]),
          entries.length ? h("ol", { class: "history-entries" }, entries.map((e) => h("li", { class: `entry entry-${e.type}` },
            h("span", { class: `pill pill-entry-${e.type}` }, ENTRY_LABELS[e.type] || e.type),
            h("span", { class: "entry-value" }, formatHistoryValue(field, e.value)),
            h("span", { class: "entry-times muted" },
              e.true_from ? `true from ${formatDate(e.true_from)}` : "no true-from date",
              ` · learned ${formatMoment(e.learned_at)}`))))
            : h("p", { class: "muted" }, "No value yet."));
      })));
  }

  function dossierScreen(domain) {
    setTitle(domain || "Dossier");
    const reads = latestReads();
    const refresh = pendingWrite();
    let pollTimer = null;
    let lastState = null;

    const header = h("div", { class: "dossier-head" });
    const feedback = h("div", { class: "slot", "aria-live": "polite" });
    const body = h("div", { class: "dossier-body" }, loading("Loading the dossier…"));
    const refreshButton = h("button", { type: "button", class: "button button-primary", testid: "dossier-refresh" }, "Refresh research");
    const reloadButton = h("button", { type: "button", class: "button button-secondary", testid: "dossier-reload" }, "Reload");
    const actions = h("div", { class: "actions" }, refreshButton, reloadButton,
      h("a", { class: "button button-secondary", href: `/dossiers/${domain}/evidence`, testid: "dossier-evidence-link" }, "All evidence"));

    function schedulePoll() {
      clearTimeout(pollTimer);
      pollTimer = setTimeout(read, POLL_MS);
    }

    function show(dossier, history) {
      lastState = dossier.state;
      replace(header,
        h("div", { class: "title-row" },
          h("h1", { class: "domain", testid: "dossier-domain" }, dossier.domain),
          statePill(dossier.state, { testid: "dossier-state" })),
        h("p", { class: "meta" },
          dossier.researched_at ? h("span", { testid: "dossier-researched-at" }, `Researched ${formatMoment(dossier.researched_at)}`)
            : h("span", { class: "muted" }, "Not researched yet"),
          h("span", { class: "dot", "aria-hidden": "true" }, " · "),
          h("span", { testid: "dossier-spent", "data-units": String(dossier.spent_units) },
            `${formatUnits(dossier.spent_units)} spent`)));
      const banner = h("p", { class: `banner banner-${dossier.state}`, role: "status" }, STATE_HINTS[dossier.state]);
      replace(body, dossier.state === "ready" ? null : banner,
        h("div", { class: "fields" }, FIELDS.map((f) => fieldCard(dossier.domain, f, dossier.fields[f])),
          dossier.fields.executives ? executivesCard(dossier.fields.executives) : null,
          dossier.fields.investors ? investorsCard(dossier.fields.investors) : null),
        history ? historySection(history) : null);
      refreshButton.disabled = false;
    }

    function notFound() {
      lastState = null;
      replace(header, h("div", { class: "title-row" }, h("h1", { class: "domain" }, domain || "Unknown domain")));
      replace(body, h("div", { class: "empty", testid: "dossier-not-found" },
        h("p", { class: "empty-title" }, domain ? `There is no dossier for ${domain} yet.` : "That is not a domain we can research."),
        h("p", {}, h("a", { href: "/" }, "Research a company"), " from the dossier list.")));
      refreshButton.disabled = true;
    }

    async function read() {
      clearTimeout(pollTimer);
      if (!domain) { notFound(); return; }
      const seq = reads.issue();
      const [answer, history] = await Promise.all([api("GET", `/dossiers/${domain}`), api("GET", `/dossiers/${domain}/history`)]);
      if (!reads.accept(seq)) return;
      if (answer.outcome === "ok") {
        show(answer.data, history.outcome === "ok" ? history.data : null);
        if (answer.data.state === "building") schedulePoll();
      } else if (answer.status === 404) {
        notFound();
      } else if (answer.outcome === "unknown") {
        replace(feedback, h("p", { class: "notice notice-error", role: "alert" },
          "The dossier could not be read just now. Press Reload to try again."));
        if (lastState === "building") schedulePoll();
      }
    }

    reloadButton.addEventListener("click", () => { replace(feedback); read(); });

    refreshButton.addEventListener("click", async () => {
      const key = refresh.keyFor({});
      refreshButton.disabled = true;
      refreshButton.textContent = "Starting…";
      const answer = await api("POST", `/dossiers/${domain}/refresh`, { body: {}, key });
      refreshButton.textContent = "Refresh research";
      refreshButton.disabled = false;
      if (answer.outcome === "ok") {
        refresh.settle();
        replace(feedback);
        await read();
        return;
      }
      if (answer.outcome === "refused") {
        refresh.settle();
        replace(feedback, notice("error", "refresh-error", "Not refreshed.", errorMessage(answer, "The refresh was refused.")));
        return;
      }
      replace(feedback, notice("uncertain", "refresh-uncertain", "Outcome unknown.",
        "We could not confirm whether the refresh reached the service. Press Refresh research again to retry safely: it never starts a second build."));
    });

    replace(main(),
      h("p", { class: "crumbs" }, h("a", { href: "/" }, "← All dossiers")),
      h("section", { class: "card" }, header, actions, feedback),
      body);
    read();
  }

  // --- evidence ---------------------------------------------------------------------------------------

  function candidateItem(field, candidate, index) {
    return h("li", {
      class: `candidate${candidate.selected ? " candidate-selected" : ""}`, testid: `candidate-${field}-${index + 1}`,
      "data-value": dataValue(candidate.value), "data-provider": candidate.provider, "data-kind": candidate.kind || "",
      "data-url": candidate.url, "data-published-at": candidate.published_at || "",
      "data-selected": candidate.selected ? "true" : "false",
    },
    h("div", { class: "candidate-head" },
      h("span", { class: "candidate-value" }, formatValue(field, candidate.value)),
      candidate.selected ? h("span", { class: "pill pill-selected" }, "Selected") : null),
    h("blockquote", { class: "excerpt" }, `“${candidate.excerpt}”`),
    h("dl", { class: "facts" },
      h("div", {}, h("dt", {}, "Source"), h("dd", {},
        h("a", { href: candidate.url, rel: "noopener noreferrer", target: "_blank" }, sourceLabel(candidate.url)))),
      h("div", {}, h("dt", {}, "Page kind"), h("dd", {}, candidate.kind ? KIND_LABELS[candidate.kind] || candidate.kind : "Imported (no kind)")),
      h("div", {}, h("dt", {}, "Origin"), h("dd", { "data-origin": candidate.origin || "" }, candidate.origin || "Unknown")),
      h("div", {}, h("dt", {}, "Published"), h("dd", {}, candidate.published_at ? formatDate(candidate.published_at) : "No publication date")),
      h("div", {}, h("dt", {}, "Served by"), h("dd", {}, PROVIDER_LABELS[candidate.provider] || candidate.provider)),
      h("div", {}, h("dt", {}, "Retrieved"), h("dd", {}, candidate.retrieved_at ? formatMoment(candidate.retrieved_at) : "Unknown")),
      h("div", {}, h("dt", {}, "True from"), h("dd", {}, candidate.true_from ? formatDate(candidate.true_from) : "No date given")),
      h("div", {}, h("dt", {}, "Learned"), h("dd", {}, candidate.learned_at ? formatMoment(candidate.learned_at) : "Unknown"))));
  }

  function evidenceScreen(domain) {
    setTitle(domain ? `Evidence for ${domain}` : "Evidence");
    const reads = latestReads();
    const body = h("div", {}, loading("Loading the evidence…"));

    async function read() {
      if (!domain) {
        replace(body, h("div", { class: "empty", testid: "dossier-not-found" },
          h("p", { class: "empty-title" }, "That is not a domain we can research.")));
        return;
      }
      const seq = reads.issue();
      const answer = await api("GET", `/dossiers/${domain}`);
      if (!reads.accept(seq)) return;
      if (answer.status === 404) {
        replace(body, h("div", { class: "empty", testid: "dossier-not-found" },
          h("p", { class: "empty-title" }, `There is no dossier for ${domain} yet.`),
          h("p", {}, h("a", { href: "/" }, "Research a company"), " from the dossier list.")));
        return;
      }
      if (answer.outcome !== "ok") {
        replace(body, h("p", { class: "notice notice-error", role: "alert" }, "The evidence could not be loaded. ",
          h("button", { type: "button", class: "link-button", onclick: read }, "Try again")));
        return;
      }
      const dossier = answer.data;
      replace(body, dossier.state === "building" ? h("p", { class: "banner banner-building", role: "status" },
        "Research in progress. These are the candidates of the last completed run.") : null,
      FIELDS.map((field) => {
        const data = dossier.fields[field];
        return h("section", { class: "card evidence-field", id: `evidence-${field}`, "aria-labelledby": `heading-${field}` },
          h("header", { class: "field-head" },
            h("h2", { id: `heading-${field}` }, FIELD_LABELS[field]),
            statusPill(data.status),
            h("span", { class: "muted count" }, `${data.candidates.length} ${data.candidates.length === 1 ? "candidate" : "candidates"}`)),
          h("ol", { class: "candidates", testid: `evidence-${field}` },
            data.candidates.length ? data.candidates.map((c, i) => candidateItem(field, c, i))
              : h("li", { class: "empty-inline", testid: `evidence-empty-${field}` }, "No page we read states a value for this field.")));
      }));
    }

    replace(main(),
      h("p", { class: "crumbs" }, h("a", { href: domain ? `/dossiers/${domain}` : "/" }, domain ? `← Dossier for ${domain}` : "← All dossiers")),
      h("section", { class: "card" },
        h("h1", {}, "Evidence", domain ? h("span", { class: "muted" }, ` for ${domain}`) : null),
        h("p", { class: "lede" }, "Every value a page supports, ranked by the selection rule: company sites and filings first, then news, then aggregators; the most recent first; the first one is selected.")),
      body);
    read();
  }

  // --- contested fields -------------------------------------------------------------------------------

  async function readEach(domains) {
    const found = new Map();
    let next = 0;
    let failed = false;
    async function worker() {
      while (next < domains.length) {
        const domain = domains[next];
        next += 1;
        const answer = await api("GET", `/dossiers/${domain}`);
        if (answer.outcome === "ok") found.set(domain, answer.data);
        else if (answer.status !== 404) failed = true;
      }
    }
    await Promise.all(Array.from({ length: Math.min(CONCURRENT_READS, domains.length) }, worker));
    return { found, failed };
  }

  function contestedScreen() {
    setTitle("Contested fields");
    const reads = latestReads();
    const body = h("div", {}, loading("Loading contested fields…"));

    async function read() {
      const seq = reads.issue();
      const listed = await readAllDossiers("");
      const each = listed.outcome === "ok" ? await readEach(listed.dossiers.map((d) => d.domain)) : null;
      if (!reads.accept(seq)) return;
      if (!each || each.failed) {
        replace(body, h("p", { class: "notice notice-error", role: "alert" }, "Some dossiers could not be loaded. ",
          h("button", { type: "button", class: "link-button", onclick: read }, "Try again")));
        return;
      }
      const items = [];
      for (const domain of Array.from(each.found.keys()).sort()) {
        const dossier = each.found.get(domain);
        for (const field of FIELDS) {
          const data = dossier.fields[field];
          if (data.status !== "contested") continue;
          const values = [];
          const seen = new Set();
          for (const c of data.candidates) {
            const keyText = JSON.stringify(c.value);
            if (!seen.has(keyText)) { seen.add(keyText); values.push(c.value); }
          }
          items.push(h("a", { href: `/dossiers/${domain}/evidence`, class: "contested-item", role: "listitem",
            testid: `contested-item-${domain}-${field}`, "data-value": dataValue(data.value) },
          h("span", { class: "item-main" },
            h("span", { class: "item-domain" }, domain),
            h("span", { class: "item-field" }, FIELD_LABELS[field], " ", h("code", {}, field))),
          h("span", { class: "values" }, values.map((v) => h("span", {
            class: `value-chip${JSON.stringify(v) === JSON.stringify(data.value) ? " value-chip-selected" : ""}`,
          }, formatValue(field, v), JSON.stringify(v) === JSON.stringify(data.value) ? h("span", { class: "chip-note" }, " selected") : null)))));
        }
      }
      replace(body, items.length ? h("div", { class: "contested-list", role: "list", testid: "contested-list" }, items)
        : h("div", { class: "empty", testid: "empty-contested" },
          h("p", { class: "empty-title" }, "No field is contested."),
          h("p", {}, "When sources disagree about a field, it appears here.")));
    }

    replace(main(), h("section", { class: "card" },
      h("h1", {}, "Contested fields"),
      h("p", { class: "lede" }, "Fields whose sources disagree, across every dossier. Open one to compare its evidence."),
      body));
    read();
  }

  // --- routing ----------------------------------------------------------------------------------------

  function route() {
    const path = location.pathname.replace(/\/+$/, "") || "/";
    if (path === "/signup") return authScreen("signup");
    if (path === "/login") return authScreen("login");
    if (!session.token) { goToLogin(); return null; }
    if (path === "/") return listScreen();
    if (path === "/contested") return contestedScreen();
    const match = /^\/dossiers\/([^/]+)(\/evidence)?$/.exec(path);
    if (match) {
      let raw = match[1];
      try { raw = decodeURIComponent(raw); } catch (_) { /* keep it as written */ }
      const domain = normaliseDomain(raw);
      if (domain && domain !== match[1]) {
        history.replaceState(null, "", `/dossiers/${domain}${match[2] || ""}${location.search}${location.hash}`);
      }
      return match[2] ? evidenceScreen(domain) : dossierScreen(domain);
    }
    replace(main(), h("div", { class: "card empty" }, h("h1", {}, "Page not found"), h("p", {}, h("a", { href: "/" }, "Go to the dossier list"))));
    return null;
  }

  renderNav();
  route();
})();
