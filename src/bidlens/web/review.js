// The officer's review screen: a grid of all bidders, and a workbench for one.
//
// Names and quotes come from bidders' files, so they are only ever added as text
// nodes. This file never builds HTML from a string.
//
// The screen changes at once on a click. Python is told, and answers with the page
// picture.

const states = new WeakMap();
const PHONE = "(max-width: 860px)";

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let state = states.get(parentElement);
  if (!state || state.run !== data.run) {
    parentElement.querySelector(".review")?.remove();
    const root = document.createElement("div");
    parentElement.appendChild(root);
    const chosen = data.chosen;
    state = {
      run: data.run,
      root,
      screen: chosen ? "bench" : "grid",
      place: chosen,
      only: null,
      drafts: {},
      zoom: false,
      seen: data.saved?.number ?? 0,
      saving: false,
      message: "",
      error: "",
      count: 0,
      page: "",
    };
    states.set(parentElement, state);
  }
  state.data = data;
  // The number makes two equal clicks two actions.
  state.send = (action) => setTriggerValue("action", { ...action, n: ++state.count });
  if ((data.saved?.number ?? 0) > state.seen) {
    state.seen = data.saved.number;
    decisionSaved(state, data.saved);
  }
  render(state);
}

// --- Small helpers ---

function h(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(options)) {
    if (name === "on") node.addEventListener(tag === "textarea" || tag === "input" ? "input" : "click", value);
    else if (value === true) node.setAttribute(name, "");
    else if (value !== false && value != null) node.setAttribute(name, value);
  }
  for (const child of children.flat(Infinity)) {
    if (child != null && child !== false) node.append(child); // a string becomes text
  }
  return node;
}

const bidder = (state) => state.data.bidders.find((b) => b.id === state.place.bidder);
const keyOf = (place) => `${place.bidder}|${place.finding}|${place.place}`;
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const isFlag = (finding) => finding.kind === "problem" || finding.kind === "look";

function toPhoneTop(state, selector) {
  if (!matchMedia(PHONE).matches) return;
  (selector ? state.root.querySelector(selector) : state.root)?.scrollIntoView();
}

function open(state, id, finding, place = 0) {
  const target = state.data.bidders.find((b) => b.id === id);
  const next = { bidder: id, finding: finding ?? target.start, place };
  const moved = state.screen === "grid" || state.place?.bidder !== id;
  if (moved) state.error = "";
  state.screen = "bench";
  state.place = next;
  state.send({ kind: "open", ...next });
  render(state);
  if (moved) {
    state.root.querySelector("h1")?.focus({ preventScroll: true });
    toPhoneTop(state);
  }
}

function toGrid(state) {
  state.screen = "grid";
  state.send({ kind: "grid" });
  render(state);
}

function decisionSaved(state, saved) {
  state.saving = false;
  state.error = saved.error;
  if (saved.error) return;
  const all = state.data.bidders;
  const at = all.findIndex((b) => b.id === saved.bidder);
  delete state.drafts[saved.bidder];
  state.message = `Decision recorded for ${all[at].short}.`;
  setTimeout(() => { state.message = ""; render(state); }, 5000);
  // The next bidder without a decision, starting after this one.
  const next = [...all.slice(at + 1), ...all.slice(0, at)].find((b) => !b.decisions.length);
  setTimeout(() => (next ? open(state, next.id) : toGrid(state)));
}

function render(state) {
  const { root } = state;
  const active = root.getRootNode().activeElement;
  const focused = root.contains(active) ? active.dataset?.key : null;
  const caret = focused && "selectionStart" in active ? [active.selectionStart, active.selectionEnd] : null;
  const scrolled = [...root.querySelectorAll("[data-scroll]")].map((n) => [n.dataset.scroll, n.scrollTop, n.scrollLeft]);

  root.className = `review ${state.screen}${state.data.demo ? " demo" : ""}`;
  root.replaceChildren(...(state.screen === "grid" ? grid(state) : bench(state)));
  root.append(h("p", { class: "toast", role: "status", hidden: !state.message }, state.message));

  for (const [name, top, left] of scrolled) {
    const node = root.querySelector(`[data-scroll="${CSS.escape(name)}"]`);
    if (node) { node.scrollTop = top; node.scrollLeft = left; }
  }
  if (focused) {
    const node = root.querySelector(`[data-key="${CSS.escape(focused)}"]`);
    node?.focus({ preventScroll: true });
    if (node && caret) node.setSelectionRange(...caret);
  }
  if (state.screen === "bench") showMarks(state);
}

// --- The grid ---

const MARKS = {
  problem: ["✕", "problem found"],
  look: ["!", "needs a closer look"],
  passed: ["✓", "passed"],
  skipped: ["–", "did not apply"],
};

function grid(state) {
  const { tender, columns, bidders } = state.data;
  const done = bidders.filter((b) => b.decisions.length).length;
  const shown = bidders.filter((b) => !state.only || b.verdict === state.only);
  const results = [...new Map(bidders.map((b) => [b.verdict, b.result]))];
  return [
    h("header", { class: "head" },
      h("div", {},
        h("button", { class: "link back", "data-key": "home", on: () => state.send({ kind: "home" }) }, "← Check another tender"),
        h("h1", { tabindex: -1 }, tender.item),
        h("p", { class: "muted" }, tender.about)),
      h("div", { class: "filters", role: "group", "aria-label": "Show" },
        [[null, "All"], ...results].map(([verdict, name]) => {
          const count = verdict ? bidders.filter((b) => b.verdict === verdict).length : bidders.length;
          return h("button", {
            "aria-pressed": String(state.only === verdict),
            "data-key": `only-${verdict}`,
            on: () => { state.only = verdict; render(state); },
          }, verdict && h("span", { class: `dot ${verdict}` }), `${name} (${count})`);
        }))),
    ...tender.problems.map((p) => h("p", { class: "warning" }, `Check the tender yourself. ${p}`)),
    h("div", { class: "split" },
      h("div", { class: "table", "data-scroll": "table" },
        h("table", {},
          h("caption", { class: "hide" }, "Every bidder against every check"),
          h("thead", {}, h("tr", {},
            h("th", { scope: "col", class: "who" }, "Bidder"),
            columns.map(([, name]) => h("th", { scope: "col", class: "check" }, h("span", {}, name))),
            h("th", { scope: "col", class: "decided" }, "Your decision"))),
          h("tbody", {}, shown.map((b) => row(state, b, columns))))),
      h("aside", {},
        h("section", {},
          h("h2", {}, `${done} of ${bidders.length} decided`),
          bar(done, bidders.length),
          h("p", { class: "muted" }, "Open a bidder to see the proof and record your decision.")),
        h("section", {},
          h("h2", {}, "What the tender asks for"),
          rows(tender.rules),
          h("details", { "data-key": "sources" },
            h("summary", {}, "Where the tender says so"),
            quotes(tender.sources))))),
  ];
}

function row(state, b, columns) {
  const last = b.decisions.at(-1);
  const name = h("th", { scope: "row", class: "who" },
    h("button", { "data-key": `row-${b.id}`, title: b.name, on: () => open(state, b.id) },
      h("span", { class: `dot ${b.verdict}` }), h("span", {}, b.short),
      h("span", { class: "hide" }, `, ${b.result}`)));
  const cells = b.error
    ? [h("td", { class: "failed", colspan: columns.length },
        h("button", { "data-key": `failed-${b.id}`, on: () => open(state, b.id) }, b.error))]
    : columns.map(([id, check]) => {
        const kind = b.cells[id] ?? "skipped";
        const [mark, meaning] = MARKS[kind];
        const at = b.findings.findIndex((f) => f.id === id && f.kind === kind);
        const label = h("span", { class: "phone" }, check);
        const inside = [h("span", { "aria-hidden": "true" }, mark), h("span", { class: "hide" }, `${check}: ${meaning}`), label];
        return h("td", { class: kind }, kind === "problem" || kind === "look"
          ? h("button", { "data-key": `${b.id}-${id}`, title: `${check}: ${meaning}`, on: () => open(state, b.id, at) }, inside)
          : h("div", {}, inside));
      });
  return h("tr", {}, name, cells, h("td", { class: "decided" }, last ? last.choice : h("span", { class: "muted" }, "Not yet")));
}

const bar = (done, total) =>
  h("div", { class: "bar", "aria-hidden": "true" }, h("i", { style: `width:${(100 * done) / total}%` }));
const rows = (pairs) => h("dl", {}, pairs.map(([name, value]) => [h("dt", {}, name), h("dd", {}, value)]));

function quotes(list, place = null) {
  const shown = place ? list.filter((q) => q.place === place) : list;
  let last = "";
  return h("dl", { class: "quotes" }, shown.map((q) => {
    const head = q.place !== last && h("dt", {}, q.place);
    last = q.place;
    return [head, h("dd", {}, q.printed ? `“${q.text}”` : q.text)];
  }));
}

// --- The workbench ---

function bench(state) {
  const b = bidder(state);
  return [rail(state), stage(state, b), side(state, b)];
}

function rail(state) {
  const { bidders, tender } = state.data;
  const done = bidders.filter((b) => b.decisions.length).length;
  return h("nav", { class: "rail", "aria-label": "Bidders" },
    h("button", { class: "all", "data-key": "all", on: () => toGrid(state) }, "← All bidders"),
    h("p", { class: "item" }, tender.item),
    h("ul", { "data-scroll": "rail" }, bidders.map((b) =>
      h("li", {}, h("button", {
        "aria-current": b.id === state.place.bidder ? "true" : null,
        "data-key": `rail-${b.id}`, title: b.name, on: () => open(state, b.id),
      }, h("span", { class: `dot ${b.verdict}` }), h("span", { class: "name" }, b.short),
         h("span", { class: "hide" }, `, ${b.result}`),
         h("span", { class: "tag" }, b.decisions.length ? "Decided" : b.flags || ""))))),
    h("footer", {}, `${done} of ${bidders.length} decided`, bar(done, bidders.length),
      h("p", {}, "Every company and document here is invented.")));
}

function stage(state, b) {
  const { data, place } = state;
  const finding = b.findings[place.finding];
  const at = data.bidders.indexOf(b);
  const step = (label, to, text) => h("button", {
    class: "step", "aria-label": label, "data-key": label, disabled: !to, on: () => open(state, to.id),
  }, text);
  const ready = data.page && keyOf(data.page) === keyOf(place);
  let body;
  if (!finding?.pages.length) {
    body = h("div", { class: "nopage" },
      h("h2", {}, data.uploaded ? "The uploaded files are deleted" : "No page to show for this finding"),
      h("p", { class: "muted" }, data.uploaded
        ? "BidLens deletes uploads as soon as the check finishes. These are the words it relied on."
        : "It doesn't come from a page in the bidder's documents. This is what BidLens relied on."),
      finding && quotes(finding.quotes));
  } else if (ready) {
    body = h("img", { src: data.page.src, alt: `${finding.pages[place.place]}, with the proof marked in yellow` });
  } else {
    body = h("p", { class: "loading", role: "status" }, "Opening the page.");
  }
  return h("main", { class: "stage" },
    h("header", {},
      h("div", { class: "title" }, h("h1", { tabindex: -1 }, b.name),
        h("p", {}, h("span", { class: `dot ${b.verdict}` }), b.result)),
      h("div", { class: "steps" }, h("span", { class: "muted" }, `${at + 1} of ${data.bidders.length}`),
        step("Previous bidder", data.bidders[at - 1], "‹"), step("Next bidder", data.bidders[at + 1], "›"))),
    finding?.pages.length > 0 && h("div", { class: "tabs" },
      h("div", { role: "group", "aria-label": "Document pages" }, finding.pages.map((name, n) => h("button", {
        "aria-pressed": String(n === place.place), "data-key": `page-${n}`,
        on: () => open(state, b.id, place.finding, n),
      }, name))),
      h("button", { class: "zoom", "aria-pressed": String(state.zoom), "data-key": "zoom",
        on: () => { state.zoom = !state.zoom; state.page = ""; render(state); } }, state.zoom ? "Fit the page" : "Zoom in")),
    h("div", { class: `paper${state.zoom ? " zoomed" : ""}`, "data-scroll": "paper", tabindex: 0, role: "region", "aria-label": "Document" },
      ready && finding?.pages.length > 0 && !data.page.marks &&
        h("p", { class: "warning" }, "BidLens couldn't mark the words on this page. Look for the quote."),
      body));
}

function showMarks(state) {
  // Only when another page opens, so typing a reason doesn't move the document.
  const image = state.root.querySelector(".paper img");
  if (!image) return;
  const key = keyOf(state.place) + state.zoom;
  if (state.page === key) return;
  state.page = key;
  const move = () => {
    const paper = image.closest(".paper");
    const [top, bottom] = state.data.page?.marks ?? [0, 0];
    const middle = ((top + bottom) / 2) * image.clientHeight;
    paper.scrollTop = bottom ? middle - paper.clientHeight / 2 : 0;
  };
  image.complete && image.naturalHeight ? move() : image.addEventListener("load", move);
}

function side(state, b) {
  const numbered = b.findings.map((finding, n) => ({ finding, n }));
  const flags = numbered.filter(({ finding }) => isFlag(finding));
  const group = (kind) => numbered.filter(({ finding }) => finding.kind === kind);
  const more = (title, list) => list.length > 0 && h("details", {
    "data-key": title, open: list.some(({ n }) => n === state.place.finding) || state[title],
  }, h("summary", { on: () => { state[title] = !state[title]; } }, `${title} (${list.length})`), list.map((f) => card(state, b, f)));
  return h("section", { class: "side", "aria-label": "Findings and decision" },
    h("div", { class: "findings", "data-scroll": `side-${b.id}` },
      b.trap && h("p", { class: "trap" }, h("b", {}, "The trap in this sample. "), b.trap),
      b.error && h("p", { class: "warning" }, b.error),
      h("h2", {}, flags.length ? plural(flags.length, "finding") : "Every check passed"),
      flags.map((f) => card(state, b, f)),
      more("Passed", group("passed")),
      more("Didn't apply", group("skipped")),
      h("details", { "data-key": "files", open: state.files },
        h("summary", { on: () => { state.files = !state.files; } }, "How each file was read"),
        rows(b.files),
        b.lookups.length > 0 && [h("h3", {}, "Extra lookups"), h("p", {}, b.conclusion), rows(b.lookups)])),
    decision(state, b));
}

function card(state, b, { finding, n }) {
  const on = n === state.place.finding;
  return h("div", { class: `card ${finding.kind}${on ? " on" : ""}` },
    h("button", {
      "aria-pressed": String(on), "data-key": `finding-${n}`,
      on: () => { open(state, b.id, n); toPhoneTop(state, ".stage"); },
    }, h("b", {}, h("span", { "aria-hidden": "true", class: "mark" }, MARKS[finding.kind][0]), finding.name),
      h("span", {}, finding.message)),
    on && finding.pages.length > 0 && quotes(finding.quotes));
}

function decision(state, b) {
  const { data } = state;
  const draft = (state.drafts[b.id] ??= { choice: "", reason: "", name: "" });
  const save = () => {
    state.saving = true;
    state.error = "";
    state.send({ kind: "record", bidder: b.id, ...draft });
    render(state);
  };
  const left = data.bidders.some((x) => x.id !== b.id && !x.decisions.length);
  return h("div", { class: "decision" },
    h("h2", {}, "Your decision"),
    b.decisions.map((d) => h("div", { class: "past" }, h("b", {}, d.choice), h("p", {}, d.reason),
      h("p", { class: "muted" }, `Recorded${d.by ? ` by ${d.by}` : ""} on ${d.when}`))),
    b.decisions.length > 0 && h("p", { class: "muted" }, "A new decision is added below the earlier one. Nothing is erased."),
    h("div", { class: "choices", role: "radiogroup", "aria-label": "Decision" }, data.choices.map((choice) =>
      h("button", { type: "button", role: "radio", "aria-checked": String(draft.choice === choice), "data-key": `choice-${choice}`,
        on: () => { draft.choice = choice; state.error = ""; render(state); } }, choice))),
    h("label", {}, "Reason",
      textBox("textarea", { rows: 2, maxlength: 1000, "data-key": "reason", placeholder: "An auditor may read this later" }, draft, "reason")),
    data.demo
      ? h("p", { class: "muted small" }, "This is a public demo, so please don't type personal details. Decisions are erased when it restarts.")
      : h("label", {}, "Your name or initials (optional)", textBox("input", { maxlength: 60, "data-key": "name" }, draft, "name")),
    state.error && h("p", { class: "error", role: "alert" }, state.error),
    h("button", { type: "button", class: "primary", "data-key": "record", disabled: state.saving, on: save },
      state.saving ? "Recording" : left ? "Record and open the next bidder" : "Record decision"));
}

function textBox(tag, options, draft, field) {
  const node = h(tag, {
    ...options,
    on: (event) => {
      draft[field] = event.target.value;
      node.getRootNode().querySelector(".error")?.remove(); // it may be fixed now
    },
  });
  node.value = draft[field];
  return node;
}
