"""The office and Brain pages: a poll changes only what changed, answers reach the drawer they are for, polls don't pile up."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import server, settings  # noqa: E402

# A small DOM that records its writes, a clock and a server the scenario drives. It runs a page's own script.
PAGE_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const { html, scenario, given } = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const writes = [];
const wrote = (node, what) => { if (node.isConnected) writes.push({ node, what }); };
const plain = s => s.replace(/&(amp|lt|gt|quot|nbsp|#39);/g, (_, e) => ({ amp: "&", lt: "<", gt: ">", quot: '"', nbsp: "\u00a0", "#39": "'" }[e]));
const VOID = new Set(["br", "img", "input", "link", "meta", "hr"]);

class Node {
  constructor(type, name) { this.nodeType = type; this.nodeName = name; this.childNodes = []; this.parentNode = null; }
  get isConnected() { return this === document || !!this.parentNode?.isConnected; }
  get parentElement() { return this.parentNode?.nodeType === 1 ? this.parentNode : null; }
  get firstChild() { return this.childNodes[0] || null; }
  get nextSibling() { return this.parentNode?.childNodes[this.parentNode.childNodes.indexOf(this) + 1] || null; }
  get nextElementSibling() { let n = this.nextSibling; while (n && n.nodeType !== 1) n = n.nextSibling; return n; }
  get textContent() { return this.nodeType === 1 ? this.childNodes.filter(c => c.nodeType !== 8).map(c => c.textContent).join("") : this.value; }
  set textContent(s) {
    if (this.nodeType !== 1) { this.nodeValue = s; return; }
    wrote(this, "text"); this.empty(); s = String(s ?? ""); if (s) this.put(textNode(s));
  }
  get nodeValue() { return this.nodeType === 1 ? null : this.value; }
  set nodeValue(s) { wrote(this, "text"); this.value = String(s ?? ""); }
  get data() { return this.value; }
  set data(s) { this.nodeValue = s; }
  empty() { for (const c of this.childNodes) c.parentNode = null; this.childNodes = []; }
  put(node, before = null) {
    if (node.parentNode) node.parentNode.childNodes.splice(node.parentNode.childNodes.indexOf(node), 1);
    this.childNodes.splice(before ? this.childNodes.indexOf(before) : this.childNodes.length, 0, node);
    node.parentNode = this;
  }
  insertBefore(node, before) { this.put(node, before); wrote(node, "insert"); return node; }
  appendChild(node) { return this.insertBefore(node, null); }
  append(...nodes) { nodes.forEach(n => this.appendChild(n)); }
  remove() { if (!this.parentNode) return; wrote(this, "remove"); this.parentNode.childNodes.splice(this.parentNode.childNodes.indexOf(this), 1); this.parentNode = null; }
  removeChild(node) { node.remove(); return node; }
  replaceChildren(...nodes) { wrote(this, "html"); this.empty(); this.append(...nodes); }
  isEqualNode(o) {
    return this.nodeName === o.nodeName && this.value === o.value && this.childNodes.length === o.childNodes.length
      && this.attrs?.size === o.attrs?.size && [...this.attrs || []].every(([k, v]) => o.attrs.get(k) === v)
      && this.childNodes.every((c, i) => c.isEqualNode(o.childNodes[i]));
  }
}
const textNode = s => { const n = new Node(3, "#text"); n.value = s; return n; };

class Element extends Node {
  constructor(tag, svg) {
    super(1, svg ? tag : tag.toUpperCase());
    this.svg = svg; this.attrs = new Map(); this.on = []; this.scrollTop = 0;
    this.offsetWidth = this.offsetHeight = this.clientWidth = this.clientHeight = this.scrollWidth = this.scrollHeight = 800;
    const el = this, kebab = k => "data-" + k.replace(/[A-Z]/g, c => "-" + c.toLowerCase());
    this.dataset = new Proxy({}, {
      get: (_, k) => typeof k === "string" ? el.attrs.get(kebab(k)) : undefined,
      set: (_, k, v) => { el.setAttribute(kebab(k), v); return true; },
      deleteProperty: (_, k) => { el.removeAttribute(kebab(k)); return true; },
      ownKeys: () => [...el.attrs.keys()].filter(k => k.startsWith("data-")).map(k => k.slice(5).replace(/-./g, c => c[1].toUpperCase())),
      getOwnPropertyDescriptor: (_, k) => el.attrs.has(kebab(k)) ? { value: el.attrs.get(kebab(k)), enumerable: true, configurable: true } : undefined,
    });
    const rules = () => new Map((el.attrs.get("style") || "").split(";").filter(r => r.includes(":")).map(r => [r.slice(0, r.indexOf(":")).trim(), r.slice(r.indexOf(":") + 1).trim()]));
    const setRule = (k, v) => { const r = rules(); v === "" ? r.delete(k) : r.set(k, String(v)); el.setAttribute("style", [...r].map(x => x.join(":")).join(";")); };
    this.style = new Proxy({ setProperty: setRule, getPropertyValue: k => rules().get(k) || "" }, {
      get: (t, k) => t[k] || rules().get(k) || "", set: (_, k, v) => { setRule(k, v); return true; },
    });
    this.classList = {
      get list() { return (el.attrs.get("class") || "").split(/\s+/).filter(Boolean); },
      [Symbol.iterator]() { return this.list[Symbol.iterator](); },
      contains(c) { return this.list.includes(c); },
      add(c) { el.setAttribute("class", [...new Set([...this.list, c])].join(" ")); },
      remove(c) { el.setAttribute("class", this.list.filter(x => x !== c).join(" ")); },
      toggle(c, yes = !this.contains(c)) { if (yes !== this.contains(c)) yes ? this.add(c) : this.remove(c); return yes; },
    };
  }
  get children() { return this.childNodes.filter(c => c.nodeType === 1); }
  get attributes() { return [...this.attrs].map(([name, value]) => ({ name, value })); }
  get id() { return this.attrs.get("id") || ""; } set id(v) { this.setAttribute("id", v); }
  get className() { return this.attrs.get("class") || ""; } set className(v) { this.setAttribute("class", v); }
  get hidden() { return this.attrs.has("hidden"); } set hidden(v) { this.toggleAttribute("hidden", v); }
  get open() { return this.attrs.has("open"); } set open(v) { this.toggleAttribute("open", v); }
  get offsetParent() { return document.body; }
  hasAttribute(k) { return this.attrs.has(k); }
  getAttribute(k) { return this.attrs.get(k) ?? null; }
  setAttribute(k, v) { wrote(this, "@" + k); const had = this.attrs.has(k); this.attrs.set(k, String(v)); if (k === "open" && !had) this.toggled(); }
  removeAttribute(k) { if (!this.attrs.has(k)) return; wrote(this, "@" + k); this.attrs.delete(k); if (k === "open") this.toggled(); }
  toggleAttribute(k, yes) { yes ? this.setAttribute(k, "") : this.removeAttribute(k); }
  toggled() { if (this.nodeName === "DETAILS") setImmediate(() => fire(this, "toggle", false)); }  // the browser reports it later, also for one drawn open
  set innerHTML(s) { wrote(this, "html"); this.empty(); parse(String(s), this); }
  cloneNode(deep) {
    const n = new Element(this.svg ? this.nodeName : this.nodeName.toLowerCase(), this.svg);
    n.attrs = new Map(this.attrs);
    if (deep) for (const c of this.childNodes) n.put(c.nodeType === 1 ? c.cloneNode(true) : textNode(c.value));
    return n;
  }
  matches(sel) { return sel.split(/,(?![^\[]*\])/).some(s => fits(this, steps(s.trim()), null)); }
  closest(sel) { let e = this; while (e && !e.matches(sel)) e = e.parentElement; return e; }
  querySelectorAll(sel) {
    const each = sel.split(/,(?![^\[]*\])/).map(s => steps(s.trim())), out = [];
    const walk = n => { for (const c of n.children) { if (each.some(s => fits(c, s, this))) out.push(c); walk(c); } };
    walk(this);
    return out;
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  addEventListener(type, f, opt) { this.on.push({ type, f, capture: opt === true || !!opt?.capture }); }
  getBoundingClientRect() { return { left: 0, top: 0, width: 100, height: 100 }; }
  getContext() { return new Proxy({}, { get: (t, k) => t[k] ?? (() => ({ width: 0 })), set: (t, k, v) => { t[k] = v; return true; } }); }
  scrollIntoView() {}
  focus() { document.activeElement = this; }
  click() { fire(this, "click"); }
}
const STEP = /\s*(>)\s*|(\s+)|((?::scope|[\w-]+|[#.][\w-]+|\[[\w-]+(?:="(?:[^"\\]|\\.)*")?\])+)/g;
const steps = sel => [...sel.matchAll(STEP)].filter(m => !m[2]).map(m => m[1] || [...m[3].matchAll(/:scope|[#.]?[\w-]+(?![^\[]*\])|\[[^\]]*?(?:"(?:[^"\\]|\\.)*")?\]/g)].map(x => x[0]));
function one(el, parts, scope) {
  return parts.every(p => {
    if (p === ":scope") return el === scope;
    if (p[0] === "#") return el.id === p.slice(1);
    if (p[0] === ".") return el.classList.contains(p.slice(1));
    if (p[0] !== "[") return el.nodeName.toLowerCase() === p.toLowerCase();
    const [, k, v] = p.match(/^\[([\w-]+)(?:="((?:[^"\\]|\\.)*)")?\]$/);
    return el.attrs.has(k) && (v === undefined || el.attrs.get(k) === v.replace(/\\(.)/g, "$1"));
  });
}
function fits(el, s, scope, i = s.length - 1) {
  if (!el || !one(el, s[i], scope)) return false;
  if (i === 0) return true;
  if (s[i - 1] === ">") return fits(el.parentElement, s, scope, i - 2);
  for (let p = el.parentElement; p; p = p.parentElement) if (fits(p, s, scope, i - 1)) return true;
  return false;
}
function parse(html, root) {
  let at = root;
  for (const [, comment, close, open, attrs, end, text] of html.matchAll(/(<!--[^]*?-->|<!doctype[^>]*>)|<\/([\w-]+)>|<([\w-]+)((?:\s+[^\s=>\/]+(?:=(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*(\/?)>|([^<]+)/gi)) {
    if (comment) continue;
    if (text !== undefined) at.put(textNode(plain(text)));
    else if (close) { while (at !== root && at.nodeName.toLowerCase() !== close.toLowerCase()) at = at.parentNode; if (at !== root) at = at.parentNode; }
    else {
      const el = new Element(open, open === "svg" || at.svg);
      at.put(el);
      for (const [, k, a, b, c] of attrs.matchAll(/([^\s=]+)(?:=(?:"([^"]*)"|'([^']*)'|(\S+)))?/g)) el.setAttribute(k, plain(a ?? b ?? c ?? ""));
      if (!end && !VOID.has(open)) at = el;
    }
  }
}

const document = new Element("document");
document.createElement = tag => new Element(tag);
document.hidden = !!given.hidden;
const [, body] = html.match(/<body>([^]*?)<script>/);
parse("<body>" + body + "</body>", document);
document.body = document.children[0];
document.activeElement = document.body;
const window = { on: [], parentNode: null, addEventListener: Element.prototype.addEventListener };

const errors = [];  // a listener that throws doesn't stop the page
function fire(target, type, bubbles = true, more = {}) {
  const path = [], e = { type, target, preventDefault() {}, stopPropagation() { this.stopped = true; }, clientX: 0, clientY: 0, ...more };
  for (let n = target; n; n = n.parentNode) path.push(n);
  if (path[path.length - 1] === document) path.push(window);
  const call = (n, capture) => n.on.filter(l => l.type === type && l.capture === capture).forEach(l => { try { if (!e.stopped) l.f.call(n, e); } catch (err) { errors.push(String(err)); } });
  [...path].reverse().forEach(n => { if (n !== target) call(n, true); });
  call(target, true);
  for (const n of bubbles ? path : [target]) {
    if (type === "click" && n.attrs?.has("onclick")) vm.runInContext(n.getAttribute("onclick"), page);
    call(n, false);
  }
}

// the clock moves only in pass()
let now = given.now * 1000, timers = [], frames = [], lastId = 0;
const later = (f, ms = 0, every) => { timers.push({ id: ++lastId, at: now + ms, f, every }); return lastId; };
const cancel = id => { timers = timers.filter(t => t.id !== id); };
const settle = async () => { for (let i = 0; i < 6; i++) { await new Promise(setImmediate); if (i < 3) frames.splice(0).forEach(f => f()); } };
async function pass(ms) {
  const end = now + ms;
  await settle();
  for (;;) {
    const next = timers.filter(t => t.at <= end).sort((a, b) => a.at - b.at || a.id - b.id)[0];
    if (!next) break;
    now = next.at;
    if (next.every) next.at += next.every; else cancel(next.id);
    next.f();
    await settle();
  }
  now = end;
}

// serve[path] answers at once: a value, or a function of the id asked for; undefined is a 404 and an Error a failed request.
// A path in held waits for answer() instead.
const requests = [], serve = {}, held = new Set();
const reply = data => ({ ok: data !== undefined, status: data === undefined ? 404 : 200, json: async () => structuredClone(data ?? null) });
function fetch(url, { signal, method } = {}) {
  const [path, query] = url.split("?"), id = [...new URLSearchParams(query).values()][0];
  if (method === "POST") return Promise.resolve(reply({}));
  return new Promise((ok, fail) => {
    const r = { path, id, at: now, ok: data => { r.open = false; data instanceof Error ? fail(data) : ok(reply(data)); }, open: true };
    requests.push(r);
    signal?.addEventListener("abort", () => { r.open = false; fail(new Error("aborted")); });
    if (!held.has(path)) r.ok(typeof serve[path] === "function" ? serve[path](id) : serve[path]);
  });
}
const asked = (path, id) => requests.filter(r => r.path === path && (id === undefined || r.id === id));
const answer = async (r, data) => { r.ok(data); await settle(); };

class PageDate extends Date { constructor(...a) { a.length ? super(...a) : super(now); } static now() { return now; } }
const page = Object.assign(window, {
  document, fetch, Date: PageDate, setTimeout: later, clearTimeout: cancel, setInterval: (f, ms) => later(f, ms, ms), clearInterval: cancel,
  requestAnimationFrame: f => { frames.push(f); return 0; }, performance: { now: () => now }, URLSearchParams, AbortController,
  AbortSignal: { timeout: ms => { const c = new AbortController(); later(() => c.abort(), ms); return c.signal; } },
  CSS: { escape: s => String(s).replace(/[^\w-]/g, "\\$&") }, getComputedStyle: el => el.style, innerWidth: 1200, innerHeight: 800,
  location: { hash: given.hash || "", pathname: "/", search: "" }, history: { state: null, replaceState() {} },
  localStorage: { getItem: () => null, setItem() {} }, console,
});
page.window = page;
vm.createContext(page);

const $ = (sel, el = document) => el.querySelector(sel), $$ = (sel, el = document) => el.querySelectorAll(sel);
const see = (sel, el) => $(sel, el)?.textContent.replace(/\s+/g, " ").trim() ?? null;
const click = async sel => { const el = typeof sel === "string" ? $(sel) : sel; if (el) fire(el, "click"); await settle(); };
const show = async yes => { document.hidden = !yes; fire(document, "visibilitychange"); await settle(); };
const label = n => n.nodeType === 1 ? `${n.nodeName.toLowerCase()}${n.id ? "#" + n.id : ""}.${n.className}` : "text in " + (n.parentNode ? label(n.parentNode) : "?");
// what was written to the page while f ran, without the ages that moved on
const during = async f => { writes.length = 0; await f(); return writes.filter(w => !/^\d+[smhd]( ago)?$/.test(w.node.textContent)).map(w => w.what + " " + label(w.node)); };
const start = async () => { vm.runInContext(html.split("<script>")[1].split("</script>")[0], page); await settle(); };

const steer = { $, $$, see, click, show, during, start, pass, serve, held, requests, asked, answer, fire, settle, errors, given };
new (Object.getPrototypeOf(async function () {}).constructor)(...Object.keys(steer), scenario)(...Object.values(steer))
  .then(out => fs.writeFileSync(process.argv[3], JSON.stringify(out)), e => { console.error(e); process.exit(1); });
"""

NOW = 1_800_000_000
TOKENS = {"total": 5000, "input": 1000, "cacheWrite": 1000, "cacheRead": 2000, "output": 1000, "turns": 3, "cost": 1.5,
          "byModel": {"opus": 5000}, "model": "opus", "context": 900}


def run_of(key, agent, title, state="working", age=7200, kind="sub", events=("Reading a.py",)):
    """One transcript, as /api/detail answers it and as the state lists it."""
    return {"key": key, "kind": kind, "agentType": agent, "project": "shop", "title": title, "state": state, "current": f"{title} now",
            "mtime": NOW - age, "assignedBy": "Deniz (PM) · shop" if kind == "sub" else None, "reportStatus": None, "tokens": TOKENS,
            "events": [{"t": NOW - age - 60 * (len(events) - i), "kind": "read", "text": t} for i, t in enumerate(events)],
            "prompt": f"Please do {title}.", "report": ""}


def member(id, name, zone, *instances):
    return {"id": id, "name": name, "role": f"{name}'s role", "zone": zone, "color": "#22c55e", "duty": "Work.", "tokens": TOKENS,
            "knowledge": {"exists": True, "file": f"{id}.md", "lines": 9, "fieldNotes": 1, "header": "", "updated": NOW - 90000},
            "instances": list(instances), "active": len(instances)}


def assignment(id, agent, sub, description, column="progress"):
    return {"id": id, "agent": agent, "description": description, "assignedBy": "Deniz (PM) · shop", "byPm": True, "t": NOW - 7200,
            "state": "working", "column": column, "reportStatus": None, "model": "opus", "modelRequested": None, "modelReason": "",
            "tokens": TOKENS, "subKey": sub, "current": f"{description} now"}


def feed_line(n, key="/p/b1", who="backend"):
    return {"t": NOW - 7200 + n, "kind": "read", "text": f"line {n}", "who": who, "project": "shop", "key": key}


def pm_task(id, title):
    return {"id": id, "title": title, "status": "open", "hasBoard": True, "hasEpisode": False, "t": NOW - 7200, "tokens": TOKENS,
            "agents": [{"agent": "backend", "runs": 1, "total": 5000}]}


def office():
    """What the office's server answers, by path; /api/detail, /api/task and /api/task/routes by id."""
    b1, b2 = run_of("/p/b1", "backend", "Cart"), run_of("/p/b2", "backend", "Login", "done", 9000)
    others = [run_of("/p/pm", "pm", "Shop", kind="main"), run_of("/p/q1", "qa", "Checks", "thinking")]
    helpers = [run_of("/p/h1", "Explore", "Find it"), run_of("/p/h2", "Plan", "Plan it")]
    sessions = [run_of("/p/s1", "claude", "One", kind="main"), run_of("/p/s2", "claude", "Two", "waiting", kind="main")]
    state = {
        "windowHours": 12, "tokens": {"all": TOKENS, "team": TOKENS}, "helpers": None, "ui": settings._clean({})["ui"],
        "members": [member("pm", "Deniz", "pm", others[0]), member("backend", "Emre", "eng", b1, b2), member("qa", "Ada", "qa", others[1])],
        "contractors": helpers, "sessions": sessions,
        "tasks": [assignment("a1", "backend", "/p/b1", "Cart"), assignment("a2", "qa", "/p/q1", "Checks"), assignment("a3", "backend", "/p/b2", "Login", "done")],
        "feed": [feed_line(2), feed_line(1, "/p/q1", "qa")], "boards": [{"status": "open"}], "pmTasks": [pm_task("T-1", "First"), pm_task("T-2", "Second")],
    }
    usage = {"tokens": TOKENS, "agents": [{"agent": "backend", "runs": 2, "tokens": TOKENS}],
             "runs": [{"key": k, "agent": "backend", "lead": False, "description": d, "t": NOW - 7200, "state": st, "reportStatus": rs, "tokens": TOKENS}
                      for k, d, st, rs in (("/p/b1", "Cart", "working", None), ("/p/b2", "Login", "done", "done"))]}
    tasks = {i: {"id": i, "title": t, "status": "open", "hasBoard": True, "hasEpisode": False, "usage": usage, "episode": "",
                 "board": {"brief": f"Brief of {i}", "contract": "", "handoffs": {}, "log": "started"}} for i, t in (("T-1", "First"), ("T-2", "Second"))}
    steps = [{"t": NOW - 7000, "kind": "read", "area": "api", "path": "api/a.py", "text": "Reading a.py"},
             {"t": NOW - 6900, "kind": "edit", "area": "web", "path": "web/b.ts", "text": "Editing b.ts"}]
    route = {"agent": "backend", "lead": False, "description": "Cart", "files": 2, "counts": {"read": 1, "edit": 1}, "start": NOW - 7000,
             "end": NOW - 6900, "steps": steps, "model": "opus", "truncated": 0}
    routes = {"runs": [{**route, "key": "/p/b1"}, {**route, "key": "/p/b2", "description": "Login"}],
              "files": [{"area": s["area"], "path": s["path"], "agents": {"backend": {s["kind"]: 1}}} for s in steps]}
    return {"/api/state": state, "/api/detail": {t["key"]: t for t in [b1, b2, *others, *helpers, *sessions]},
            "/api/task": tasks, "/api/task/routes": {"T-1": routes}}


def brain():
    """What the Brain's server answers, by path."""
    def node(id, type, **info):
        return {"id": id, "type": type, "label": id, "weight": 1, "info": info}

    def agent(key, id, name, state="working"):
        return {"key": key, "agent": id, "name": name, "color": "#22c55e", "state": state, "current": f"{name} now", "title": f"{name}'s task",
                "mtime": NOW - 7200, "touched": ["file:api/a.py"],
                "steps": [{"t": NOW - 7200 + n, "tool": "Read", "kind": "read", "text": f"step {n}", "ids": ["file:api/a.py"]} for n in (1, 2)]}

    graph = {"nodes": [node("agent:backend", "agent", color="#22c55e", role="", duty=""), node("file:api/a.py", "file", repo="api", rel="a.py", path="a.py")],
             "edges": [], "sources": {"windowDays": 30}, "tree": [{"id": "group:team", "type": "group", "label": "Team", "children": []}]}
    live = {"agents": [agent("/p/b1", "backend", "Emre"), agent("/p/q1", "qa", "Ada")], "extra": []}
    return {"/api/brain": graph, "/api/brain/live": live, "/api/brain/task": {**live, "task": {"id": "T-1", "title": "First", "status": "open"}}}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class PageTest(unittest.TestCase):
    page = None

    def run_page(self, scenario, answers, **given):
        """Run the page's script and then the scenario (the body of an async function, see `steer`); what it returns."""
        with open(os.path.join(server.HERE, "static", self.page), encoding="utf-8") as f:
            html = f.read()
        serving = """
            for (const [path, data] of Object.entries(given.answers))
              serve[path] = ["/api/detail", "/api/task", "/api/task/routes"].includes(path) ? id => data[id] : data;
            """
        data = {"html": html, "scenario": serving + scenario, "given": {"now": NOW, "answers": answers, **given}}
        with tempfile.TemporaryDirectory() as tmp:
            paths = [os.path.join(tmp, n) for n in ("harness.js", "in.json", "out.json")]
            for path, text in zip(paths, (PAGE_HARNESS, json.dumps(data))):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
            done = subprocess.run(["node", *paths], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stderr)
            with open(paths[2], encoding="utf-8") as f:
                return json.load(f)


CLASSIC = "await click('.viewtoggle [data-v=\"classic\"]');"
DRAWERS = {  # how to open each kind of drawer, and what it then says
    "member": ("await click('.iso-plate[data-key=\"backend\"]');", "Emre Working"),
    "helper": ("await click('.iso-plate[data-key=\"/p/h1\"]');", "Scout Working"),
    "session": ("await click('.iso-plate[data-key=\"/p/s2\"]');", "Claude Needs you"),
    "task": ("await click('.bcard[data-id=\"T-1\"]');", "First"),
    "task routes": ("await click('.bcard[data-id=\"T-1\"] [data-act=\"routes\"]');", "First"),
}


class OfficePageTest(PageTest):
    page = "index.html"

    def test_the_same_data_writes_nothing(self):
        for name, (opened, title) in DRAWERS.items():
            for view in ("", CLASSIC):
                with self.subTest(drawer=name, classic=bool(view)):
                    out = self.run_page(f"""
                        await start(); {opened} {view} await pass(1500);
                        const before = asked("/api/state").length, details = asked("/api/detail").length;
                        const wrote = await during(() => pass(6000));
                        return {{ wrote, title: see("#d-head h2"), polls: asked("/api/state").length - before, details: [details, asked("/api/detail").length] }};
                        """, office())
                    self.assertEqual((out["title"], out["wrote"]), (title, []))
                    self.assertGreaterEqual(out["polls"], 3)
                    self.assertEqual(out["details"], [0, 0] if "task" in name else [1, 1])

    def test_ages_count_while_the_data_stays_the_same(self):
        state = office()
        state["/api/state"]["members"][1]["instances"][0]["mtime"] = state["/api/detail"]["/p/b1"]["mtime"] = NOW - 5
        for t in (state["/api/state"]["tasks"][0], state["/api/state"]["pmTasks"][0]):
            t["t"] = NOW - 5
        out = self.run_page(f"""
            await start(); {DRAWERS["member"][0]} {CLASSIC}
            const ages = () => ["#d-body", ".tcard", ".bcard", '.desk[data-id="backend"] .meta'].map(s => (see(s).match(/\\d+[smhd] ago/g) || []).join());
            const drawer = $("#d-body").children[0], before = ages();
            await pass(30000);
            return [before, ages(), drawer === $("#d-body").children[0]];
            """, state)
        self.assertEqual(out, [["1d ago,5s ago", "5s ago", "5s ago", "5s ago"], ["1d ago,35s ago", "35s ago", "35s ago", "35s ago"], True])

    def test_a_card_keeps_its_age_in_the_line_of_text(self):
        """.top is a flex row: as an item of its own the age would be spaced and wrapped apart from the text."""
        out = self.run_page("""await start(); return [$$(".tcard .top > time").length, $$(".tcard .top").map(t => t.textContent.trim())];""", office())
        self.assertEqual(out, [0, ["Emre · Deniz (PM) → 2h ago running", "Ada · Deniz (PM) → 2h ago running", "Emre · Deniz (PM) → 2h ago"]])

    def test_an_activity_line_leaves_the_other_sections(self):
        state = office()
        more = copy.deepcopy(state)
        run = more["/api/detail"]["/p/b1"]  # the state lists the same object
        run["events"].append({"t": NOW, "kind": "edit", "text": "Editing b.py"})
        run.update(mtime=NOW, report="All done.")
        out = self.run_page(f"""
            await start(); {DRAWERS["member"][0]}
            const piece = title => $$("#d-body .sec").find(s => see("h4", s)?.includes(title));
            const text = title => $(".pre", piece(title)).childNodes[0], line = () => $$("#d-body .tl li").find(l => see(".tx", l) === "Reading a.py");
            const before = [text("Assignment"), piece("Activity"), line(), $("#d-body .inst button")];
            for (const [path, data] of Object.entries(given.more)) serve[path] = path === "/api/detail" ? id => data[id] : data;
            const wrote = await during(() => pass(1500));
            const after = [text("Assignment"), piece("Activity"), line(), $("#d-body .inst button")];
            return {{ same: before.map((n, i) => n === after[i]), moved: wrote.filter(w => /^insert (li|button)/.test(w)),
                      lines: $$("#d-body .tl .tx").map(l => l.textContent), report: see(".pre", piece("Report")), details: asked("/api/detail").length }};
            """, state, more=more)
        self.assertEqual(out, {"same": [True] * 4, "moved": ["insert li.k-edit"], "lines": ["Editing b.py", "Reading a.py"], "report": "All done.", "details": 2})

    def test_a_card_or_line_never_becomes_another(self):
        state = office()["/api/state"]
        state["feed"] = [feed_line(n) for n in range(100, 0, -1)]  # as many as the panel shows
        state["pmTasks"].append(pm_task("T-3", "Third"))
        after = copy.deepcopy(state)
        after["feed"].insert(0, feed_line(101))
        after["tasks"][0]["current"] = "Something else"
        del after["tasks"][1]
        after["sessions"][0]["title"] = "Renamed"
        after["pmTasks"].append({**after["pmTasks"].pop(0), "status": "closed"})
        out = self.run_page(f"""
            await start(); {CLASSIC}
            const all = () => Object.fromEntries(["#p-feed", "#p-board", "#p-boards", "#z-sessions"].map(p =>
              [p, $$(".feed-item, .tcard, .bcard, .sess-card", $(p)).map(n => [n, see(".tx", n) || see(".d", n) || n.dataset.key])]));
            const before = all();
            serve["/api/state"] = given.after;
            const wrote = await during(() => pass(1500)), now = all(), out = {{}};
            for (const p in now) {{
              const was = new Map(before[p]), is = new Map(now[p]);
              out[p] = {{ kept: now[p].filter(([n, item]) => was.get(n) === item).length, total: now[p].length, turned: now[p].filter(([n, item]) => was.has(n) && was.get(n) !== item).length }};
            }}
            out.inserted = wrote.filter(w => /^insert (?!text)/.test(w));
            out.order = now["#p-boards"].map(x => x[1]);
            return out;
            """, {**office(), "/api/state": state}, after=after)
        self.assertEqual(out, {
            "#p-feed": {"kept": 99, "total": 100, "turned": 0}, "#p-board": {"kept": 2, "total": 2, "turned": 0},
            "#p-boards": {"kept": 3, "total": 3, "turned": 0}, "#z-sessions": {"kept": 2, "total": 2, "turned": 0},
            "inserted": ["insert div.bcard", "insert div.feed-item"], "order": ["Second", "Third", "First"]})

    def test_a_click_opens_what_it_is_on_once(self):
        out = self.run_page(f"""
            await start(); await pass(4500);
            const out = [], open = async sel => {{ const n = asked("/api/detail").length; await click(sel); out.push([see("#d-head h2"), asked("/api/detail").length - n]); }};
            await open('.tcard[data-agent="qa"] .d'); await open(".feed-item .tx"); await open('.iso-desk[data-key="/p/h2"]');
            {CLASSIC} await open(".sess-card .t"); await open('.desk[data-id="pm"] .name');
            await click(".bcard .d"); await open('.run[data-key="/p/b2"] .s');
            out.push(see("#d-body .inst .on"));
            await click(".bcard .d"); await open(".run .chip.run"); out.push(see("#d-body .inst .on"));
            return out;
            """, office())
        self.assertEqual(out, [["Ada Thinking", 1], ["backend Working", 1], ["Archie Working", 1], ["Claude Working", 1], ["Deniz Working", 1], ["Emre Done", 1], "Done · Login",
                               ["Emre Working", 1], "Working · Cart"])

    def test_a_click_in_routes_that_are_no_longer_open_does_nothing(self):
        ways = {"closed": 'await click("#d-head .x");', "an agent opened": "held.add('/api/detail'); await click('.iso-plate[data-key=\"backend\"]');",
                "another task opened": "held.add('/api/task'); await click('.bcard[data-id=\"T-2\"]');"}
        for name, leave in ways.items():
            with self.subTest(name):
                out = self.run_page(f"""
                    await start(); {DRAWERS["task routes"][0]} {leave} requests.length = 0;
                    const wrote = await during(async () => {{ for (const sel of [".rs", ".fr", '.areas [data-a="api"]']) await click("#d-body " + sel); }});
                    return {{ wrote, errors, asked: requests.length, title: see("#d-head h2") }};
                    """, office())
                self.assertEqual(out, {"wrote": [], "errors": [], "asked": 0, "title": "First"})

    def test_the_drawer_shows_the_one_opened_last(self):
        """Each case: what is clicked, and the order the requests are answered in."""
        emre, ada, close = '.iso-plate[data-key="backend"]', '.iso-plate[data-key="qa"]', "#d-head .x"
        cases = {"another agent": ([emre, ada], [1, 0], "Checks now"), "another run": ([emre, '.inst [data-k="/p/b2"]'], [1, 0], "Login now"),
                 "the same one again": ([emre, ada, emre], [2, 1, 0], "Cart now")}
        for name, (clicks, order, shows) in cases.items():
            with self.subTest(name):
                out = self.run_page("""
                    await start(); if (given.clicks[1].startsWith(".inst")) await click(given.clicks[0]);
                    held.add("/api/detail"); requests.length = 0;
                    for (const c of given.clicks) await click(c);
                    const sent = asked("/api/detail");
                    await answer(sent[given.order[0]], given.answers["/api/detail"][sent[given.order[0]].id]);
                    const wrote = await during(async () => { for (const i of given.order.slice(1)) await answer(sent[i], { ...given.answers["/api/detail"][sent[i].id], current: "late" }); });
                    return { status: see("#d-body"), wrote };
                    """, office(), clicks=clicks, order=order)
                self.assertIn(shows, out["status"])
                self.assertEqual(out["wrote"], [])
        out = self.run_page("""
            await start(); held.add("/api/detail");
            await click(given.emre); await click(given.ada); await answer(asked("/api/detail")[1], given.answers["/api/detail"]["/p/q1"]);
            await click(given.emre); await click(given.close);
            return { wrote: await during(() => answer(asked("/api/detail")[2], given.answers["/api/detail"]["/p/b1"])), open: $("#drawer").classList.contains("open") };
            """, office(), emre=emre, ada=ada, close=close)
        self.assertEqual(out, {"wrote": [], "open": False})

    def test_a_late_task_answer_does_not_overwrite_a_newer_one(self):
        out = self.run_page("""
            await start(); held.add("/api/task"); await click('.bcard[data-id="T-1"]'); await pass(5000);
            const task = title => ({ ...given.answers["/api/task"]["T-1"], title }), titles = [];
            for (const [i, r] of [...asked("/api/task")].reverse().entries()) { await answer(r, task(i ? "old" : "new")); titles.push(see("#d-head h2")); }
            await click('.bcard[data-id="T-2"]'); await answer(asked("/api/task", "T-1").pop(), task("other task"));
            return [titles.pop(), see("#d-head h2")];
            """, office())
        self.assertEqual(out, ["new", "new"])

    def test_detail_is_asked_again_only_when_needed(self):
        out = self.run_page(f"""
            await start(); const n = () => asked("/api/detail").length, out = {{}}, state = given.answers["/api/state"];
            held.add("/api/detail"); {DRAWERS["member"][0]} await pass(4000);
            out.slow = n(); await answer(asked("/api/detail")[0], given.answers["/api/detail"]["/p/b1"]); out.shown = see("#d-head h2");
            held.clear(); await pass(4500); out.unchanged = n() - out.slow;
            const change = async f => {{ const s = structuredClone(state), was = n(); f(s.members[1].instances[0], s); serve["/api/state"] = s; await pass(6000); return n() - was; }};
            out.newer = await change(i => {{ i.mtime += 9; }}); out.state = await change(i => {{ i.mtime += 9; i.state = "idle"; }});
            out.others = await change((i, s) => {{ i.mtime += 9; i.state = "idle"; s.members[2].instances[0].mtime += 9; }});
            await click('.inst [data-k="/p/b2"]');
            out.gone = await change((i, s) => {{ s.members[1].instances.pop(); }}); out.goneShown = see("#d-body").includes("Login now");
            return out;
            """, office())
        self.assertEqual(out, {"slow": 1, "shown": "Emre Working", "unchanged": 0, "newer": 1, "state": 1, "others": 0, "gone": 4, "goneShown": True})

    def test_a_failed_detail_is_asked_again(self):
        out = self.run_page(f"""
            const good = serve["/api/detail"], details = () => asked("/api/detail").length;
            await start(); serve["/api/detail"] = () => new Error("reset"); {DRAWERS["member"][0]}
            await pass(1500); const failed = details(); serve["/api/detail"] = good; await pass(1500);
            const shown = see("#d-body").includes("Cart now"); await pass(4500);
            const s = structuredClone(given.answers["/api/state"]); s.members[1].instances[0].mtime += 9; serve["/api/state"] = s;
            serve["/api/detail"] = () => new Error("reset"); await pass(1500);
            return {{ failed, shown, once: details(), kept: see("#d-body").includes("Cart now") }};
            """, office())
        self.assertEqual(out, {"failed": 2, "shown": True, "once": 4, "kept": True})

    def test_local_state_redraws_at_once(self):
        out = self.run_page(f"""
            await start(); const out = {{}};
            {DRAWERS["member"][0]} out.selected = $$("#iso-ov .sel").map(n => n.dataset.key);
            const tab = $('.inst [data-k="/p/b2"]'); await click(tab);
            out.instance = [see("#d-body .inst .on"), see("#d-head h2"), tab === $("#d-body .inst .on")];
            {DRAWERS["task"][0]} out.overview = !!$("#d-body .agtab"); held.add("/api/task");
            await click('#d-body .dtabs [data-v="routes"]'); out.routes = [!!$("#d-body .agtab"), $$("#d-body details.route").map(d => d.open)];
            await click($$("#d-body .rs")[1]); out.run = $$("#d-body details.route").map(d => d.open);
            await click('#d-body .areas [data-a="api"]'); out.area = $$("#d-body .fr").map(f => f.dataset.p);
            await click("#d-body .fr"); out.file = [see("#d-body .fchip-on"), $$("#d-body .rail li").length];
            await click("#d-body .clr"); out.cleared = $$("#d-body .rail li").length;
            $$("#d-body details.route").forEach(d => {{ d.open = false; }}); held.clear(); await pass(20000); out.closed = $$("#d-body details.route").map(d => d.open);
            const s = structuredClone(given.answers["/api/state"]); s.helpers = {{ agents: {{ Explore: ["Finder", "Looks", "#94a3b8"] }} }}; s.ui.tabs.feed = false;
            serve["/api/state"] = s; await pass(1500);
            out.settings = [see('.iso-plate[data-key="/p/h1"]'), $('.tab[data-p="feed"]').parentElement.style.display];
            return out;
            """, office())
        self.assertEqual(out, {
            "selected": ["backend"], "instance": ["Done · Login", "Emre Done", True], "overview": True, "routes": [False, [True, False]], "run": [True, True],
            "area": ["api/a.py"], "file": ["a.py ✕", 2], "cleared": 4, "closed": [False, False], "settings": ["Finder", "none"]})

    def test_a_failed_routes_request_is_asked_again(self):
        out = self.run_page(f"""
            const good = serve["/api/task/routes"]; serve["/api/task/routes"] = () => new Error("reset");
            await start(); {DRAWERS["task routes"][0]} serve["/api/task/routes"] = good; await pass(1500);
            return $$("#d-body details.route").length;
            """, office())
        self.assertEqual(out, 2)

    def test_a_task_without_routes_says_so_each_time(self):
        out = self.run_page("""
            await start(); await click('.bcard[data-id="T-2"]'); const said = [];
            for (let i = 0; i < 2; i++) {
              await click('#d-body [data-v="routes"]'); said.push(see("#d-body .box")); await click('#d-body [data-v="overview"]');
            }
            return said;
            """, office())
        self.assertEqual(out, ["No tool steps recorded for this task."] * 2)

    def test_swapping_order_does_not_rebuild_the_floor(self):
        out = self.run_page("""
            await start(); const plates = () => $$("#iso-ov .iso-plate"), before = [$("#iso-svg").childNodes[0], ...plates()];
            const s = structuredClone(given.answers["/api/state"]); s.sessions.reverse(); s.contractors.reverse(); s.sessions[0].project = "bar"; s.sessions[1].project = "foo";
            serve["/api/state"] = s; await pass(1500);
            const kept = [$("#iso-svg").childNodes[0], ...plates()].every((n, i) => n === before[i]), shows = [];
            for (const key of ["/p/s1", "/p/s2", "/p/h1", "/p/h2"]) {
              const plate = $(`.iso-plate[data-key="${key}"]`); await click(plate);
              shows.push([see("b", plate), plate.classList.contains("s-waiting"), see("#d-body").match(/Please do ([^.]*)/)[1]]);
            }
            return { kept, shows };
            """, office())
        self.assertEqual(out, {"kept": True, "shows": [["foo", False, "One"], ["bar", True, "Two"], ["Scout", False, "Find it"], ["Archie", False, "Plan it"]]})

    def test_polls_follow_each_other(self):
        out = self.run_page("""
            held.add("/api/state"); await start(); const polls = asked("/api/state"), n = () => asked("/api/state").length;
            await pass(10000); const waiting = n();
            held.clear(); await answer(polls[0], given.answers["/api/state"]); const drawn = see("#n-board");
            await pass(1400); const soon = n(); await pass(100); const next = n(); await pass(15000);
            return { waiting, drawn, soon, next, later: n() };
            """, office())
        self.assertEqual(out, {"waiting": 1, "drawn": "2", "soon": 1, "next": 2, "later": 12})

    def test_a_hidden_tab_does_not_poll(self):
        out = self.run_page(f"""
            await start(); {DRAWERS["task"][0]} await show(false); const n = () => requests.filter(r => r.path === "/api/state").length, before = requests.length;
            await pass(60000); const hidden = requests.length - before, was = n();
            await show(true); const back = n() - was;
            for (let i = 0; i < 5; i++) {{ await show(false); await show(true); }}
            held.add("/api/state"); await pass(1500); await show(false); await show(true); held.clear();
            await answer(asked("/api/state").pop(), given.answers["/api/state"]);
            const start2 = n(); await pass(15000);
            return {{ hidden, back, chain: n() - start2 }};
            """, office())
        self.assertEqual(out, {"hidden": 0, "back": 1, "chain": 10})

    def test_a_tab_opened_in_the_background_loads(self):
        links = {"#open=backend": "Emre Working", "#open=task:T-1&view=routes": "First"}
        for link, title in links.items():
            with self.subTest(link):
                out = self.run_page("""
                    await start(); const first = [see("#d-head h2"), $$("#d-body details.route").length, see("#n-board")];
                    await pass(9000); return [...first, asked("/api/state").length];
                    """, office(), hidden=True, hash=link)
                self.assertEqual(out, [title, 2 if "task" in link else 0, "2", 1])
        self.assertTrue(self.run_page("await start(); return $('#p-feed').classList.contains('on');", office(), hidden=True, hash="#tab=feed"))

    def test_a_request_without_an_answer_does_not_end_polling(self):
        out = self.run_page(f"""
            await start(); {DRAWERS["member"][0]} const sign = () => [see("#live span"), $("#live").classList.contains("stale")], out = [sign()];
            held.add("/api/state"); held.add("/api/detail"); await pass(60000); out.push(sign());
            held.clear(); await pass(60000); out.push(sign());
            serve["/api/state"] = () => new Error("refused"); await pass(9000); out.push(sign());
            return out;
            """, office())
        gone = ["disconnected — is aiset running?", True]
        self.assertEqual(out, [["live", False], gone, ["live", False], gone])


class BrainPageTest(PageTest):
    page = "brain.html"

    def test_the_same_data_writes_nothing(self):
        for link in ("", "#task=T-1"):
            with self.subTest(link):
                out = self.run_page("""
                    await start(); await pass(3000); const polls = () => requests.length, before = polls();
                    const wrote = await during(() => pass(given.hash ? 10000 : 6000));
                    return { wrote, polls: polls() - before, agents: $$("#live-list .la").length, head: see("#live .lh b") + " " + see("#live-n") };
                    """, brain(), hash=link)
                self.assertEqual((out["wrote"], out["agents"], out["head"]), ([], 2, "🧭 Task routes First exit" if link else "Live 2 agents working"))
                self.assertGreaterEqual(out["polls"], 0 if link else 3)

    def test_a_changed_agent_leaves_the_others(self):
        live = brain()["/api/brain/live"]
        after = copy.deepcopy(live)
        after["agents"][0].update(state="done", current="")
        after["agents"][0]["steps"].append({"t": NOW, "tool": "Edit", "kind": "edit", "text": "step 3", "ids": ["file:api/a.py"]})
        after["agents"].reverse()
        out = self.run_page("""
            await start(); await pass(3000);
            const all = () => Object.fromEntries($$("#live-list .la").map(n => [n.dataset.k, [n, $(".btn", n), ...$$(".steps a", n).slice(-2)]]));
            const before = all(); serve["/api/brain/live"] = given.after;
            const wrote = await during(() => pass(1500)), now = all();
            return { kept: Object.keys(before).map(k => before[k].map((n, i) => n === now[k][i])), inserted: wrote.filter(w => /^insert (div|a)\\./.test(w)),
                     order: Object.keys(now), steps: $$('.la[data-k="/p/b1"] .tx').map(n => n.textContent), head: see("#live-n") };
            """, brain(), after=after)
        self.assertEqual(out, {"kept": [[True] * 4] * 2, "inserted": ["insert a.last", "insert div.la s-done "], "order": ["/p/q1", "/p/b1"],
                               "steps": ["step 3", "step 2", "step 1"], "head": "1 agent working"})

    def test_ages_follow_and_the_open_agent(self):
        out = self.run_page("""
            await start(); await pass(3000); const out = {}, la = $('.la[data-k="/p/q1"]'), on = () => [la.classList.contains("open"), see(".btn", la), $(".btn", la).classList.contains("on")];
            const age = () => see(".steps .tm"); out.age = [age()]; await pass(60000); out.age.push(age());
            await click($(".ar b", la)); out.open = on(); await click($(".btn", la)); out.follow = on(); await pass(3000); out.later = on();
            await click($(".steps a", la)); out.step = [on()[2], see("#detail h3")]; await click($(".ar b", la)); out.closed = on();
            return out;
            """, {**brain(), "/api/brain/live": {**brain()["/api/brain/live"], "agents": [
                {**a, "steps": [{**s, "t": NOW - 30} for s in a["steps"]]} for a in brain()["/api/brain/live"]["agents"]]}})
        self.assertEqual(out, {"age": ["33s", "1m"], "open": [True, "Follow", False], "follow": [True, "Following", True], "later": [True, "Following", True],
                               "step": [False, "file:api/a.py file"], "closed": [False, "Follow", False]})

    def test_polls_follow_each_other_and_stop_while_hidden(self):
        out = self.run_page("""
            const paths = ["/api/brain", "/api/brain/live"], n = () => paths.map(p => asked(p).length), out = {};
            const since = async f => { const was = n(); await f(); return n().map((x, i) => x - was[i]); };
            await start(); await pass(3000); paths.forEach(p => held.add(p));
            out.waiting = await since(() => pass(29000)); out.unanswered = (await since(() => pass(60000))).map(x => x > 0 && x < 4);
            held.clear(); await pass(60000); out.running = await since(() => pass(30000));
            await show(false); out.hidden = await since(() => pass(60000)); out.back = await since(() => show(true));
            for (let i = 0; i < 5; i++) { await show(false); await show(true); }
            out.chain = await since(() => pass(30000));
            return out;
            """, brain())
        self.assertEqual(out, {"waiting": [1, 1], "unanswered": [True, True], "running": [2, 20], "hidden": [0, 0], "back": [1, 1], "chain": [2, 20]})

    def test_a_tab_opened_in_the_background_loads(self):
        for link, follows in (("#live=qa", True), ("#task=T-1", False)):
            with self.subTest(link):
                out = self.run_page("""
                    await start(); await pass(9000);
                    return [$$("#live-list .la").length, $('.la[data-k="/p/q1"] .btn')?.classList.contains("on"), requests.length];
                    """, brain(), hidden=True, hash=link)
                self.assertEqual(out, [2, follows, 2])

    def test_a_longer_window_is_not_overwritten_by_the_shorter_one(self):
        out = self.run_page("""
            await start(); await pass(3000); held.add("/api/brain/live"); await pass(1500);
            $("#since").value = "86400"; fire($("#since"), "change"); await settle();
            const all = given.answers["/api/brain/live"]; await answer(asked("/api/brain/live", "86400")[0], all);
            await answer(asked("/api/brain/live", "1800").pop(), { ...all, agents: [] });
            return $$("#live-list .la").length;
            """, brain())
        self.assertEqual(out, 2)


if __name__ == "__main__":
    unittest.main()
