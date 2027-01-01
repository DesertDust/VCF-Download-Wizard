/* VCF Download Wizard - front-end (c) ICTBIT. Proprietary.
   Start: pick a task (Download / Export as zip / Set up repository) -> pick a server -> task steps.
   Expert tools live behind one menu. Vanilla JS, no external dependencies, DOM built with createElement only. */
"use strict";

// ================================================================== utils
const BROADCOM_LINKS = {
  download: "https://support.broadcom.com/group/ecx/productdownloads?subfamily=VMware%20Cloud%20Foundation",
  docs: "https://techdocs.broadcom.com/us/en/vmware-cis/vcf/vcf-9-0-and-later/9-1/lifecycle-management/binary-management-for-vmware-cloud-foundation/download-bundles-to-an-offline-depot.html",
  registration: "https://vcf.broadcom.com/",
};
const $ = (sel, root = document) => root.querySelector(sel);
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;               // CSSOM - allowed by the strict CSP
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}
const main = () => $("#main");
// Element.append() renders null as the text "null": make conditional children (cond ? el : null) safe everywhere
const _append = Element.prototype.append;
Element.prototype.append = function (...nodes) { return _append.apply(this, nodes.flat(Infinity).filter(n => n !== null && n !== undefined && n !== false)); };
function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

async function api(method, path, body, opts = {}) {
  const init = { method, headers: { "X-Wizard": "1" }, credentials: "same-origin" };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch (_) { data = null; }
  if (!r.ok) {
    if (r.status === 401 && !opts.quiet401) { state.session = null; renderChrome(); }
    const err = new Error((data && data.detail) ? (typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail)) : r.statusText);
    err.status = r.status; err.data = data; throw err;
  }
  return data;
}

let toastTimer;
function toast(msg, isErr = false) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast" + (isErr ? " err" : ""); t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), isErr ? 9000 : 4000);
}
async function busy(btn, fn, label = "Working…") {
  const kids = [...btn.childNodes]; btn.disabled = true; clear(btn).append(h("span", { class: "spinner" }), " " + label);
  try { return await fn(); }
  catch (e) { toast(e.message, true); throw e; }
  finally { btn.disabled = false; clear(btn).append(...kids); }
}
const quiet = (p) => p.catch(() => {});
function copy(text) { navigator.clipboard.writeText(text).then(() => toast("Copied to clipboard")); }
function fmtKB(kb) {
  const u = ["KB", "MB", "GB", "TB"]; let v = kb, i = 0;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v < 10 && i ? 1 : 0)} ${u[i]}`;
}
const fmtBytes = (b) => fmtKB(b / 1024);
function sizeToGB(s) {
  const m = /([\d.]+)\s*(K|M|G|T)i?B/i.exec(s || ""); if (!m) return 0;
  return parseFloat(m[1]) * ({ K: 1 / 1048576, M: 1 / 1024, G: 1, T: 1024 })[m[2].toUpperCase()];
}
function field(label, input, hint) {
  return h("div", { class: "field" }, h("label", {}, label), input, hint ? h("div", { class: "hint" }, hint) : null);
}
function card(...kids) { return h("div", { class: "card" }, ...kids); }
// version strings newest first: 9.1.10.0 > 9.1.2.0 > 9.1.2 > 9.0.1.0
function cmpVersionDesc(a, b) {
  const pa = String(a).split(/[.\-+]/), pb = String(b).split(/[.\-+]/);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const x = pa[i], y = pb[i];
    if (x === undefined) return 1;
    if (y === undefined) return -1;
    const nx = /^\d+$/.test(x), ny = /^\d+$/.test(y);
    const d = nx && ny ? (+y) - (+x) : String(y).localeCompare(String(x));
    if (d) return d;
  }
  return 0;
}
const sortVersions = (xs) => [...new Set(xs)].sort(cmpVersionDesc);
// Dropdown with checkboxes. options: [{value, label?, note?}] (shown in the given order).
// Returns the element; el.value() -> selected values in option order, el.setOptions(opts, selected).
function multiDropdown({ options = [], selected = [], placeholder = "Pick…", label = "", onChange = () => {}, quick = [] }) {
  let opts = options; let sel = new Set(selected);
  if (typeof onChange !== "function") onChange = () => {};
  const summaryText = h("span", { class: "mdrop-text" });
  const summary = h("summary", { "aria-label": label }, summaryText, h("span", { class: "mdrop-caret" }, "▾"));
  const list = h("div", { class: "mdrop-list", role: "listbox", "aria-multiselectable": "true" });
  const tools = h("div", { class: "mdrop-tools" });
  const el = h("details", { class: "mdrop" }, summary, h("div", { class: "mdrop-panel" }, tools, list));
  const ordered = () => opts.map(o => o.value).filter(v => sel.has(v));
  function text() {
    const v = ordered();
    summaryText.textContent = !opts.length ? placeholder : !v.length ? placeholder
      : v.length <= 3 ? v.join(", ") : `${v.slice(0, 2).join(", ")} +${v.length - 2} more`;
    summaryText.classList.toggle("muted", !v.length);
  }
  function draw() {
    clear(list);
    opts.forEach(o => {
      const cb = h("input", { type: "checkbox", value: o.value, checked: sel.has(o.value) });
      cb.addEventListener("change", () => { cb.checked ? sel.add(o.value) : sel.delete(o.value); text(); onChange(ordered()); });
      list.append(h("label", { class: "mdrop-opt" + (sel.has(o.value) ? " on" : "") }, cb, h("span", {}, o.label || o.value), o.note ? h("span", { class: "badge muted-badge" }, o.note) : null));
    });
    list.querySelectorAll("input").forEach(cb => cb.addEventListener("change", () => cb.parentElement.classList.toggle("on", cb.checked)));
    text();
  }
  clear(tools);
  [...quick, { label: "None", pick: () => [] }].forEach(q => {
    const b = h("button", { type: "button", class: "btn small ghost" }, q.label);
    b.addEventListener("click", (e) => { e.preventDefault(); sel = new Set(q.pick(opts.map(o => o.value))); draw(); onChange(ordered()); });
    tools.append(b);
  });
  document.addEventListener("click", (e) => { if (el.open && !el.contains(e.target)) el.open = false; });
  el.addEventListener("keydown", (e) => { if (e.key === "Escape") { el.open = false; summary.focus(); } });
  el.value = () => ordered();
  el.setOptions = (o, s) => { opts = o; if (s) sel = new Set(s); sel = new Set([...sel].filter(v => opts.some(x => x.value === v))); draw(); };
  draw();
  return el;
}
function alertBox(kind, ...kids) { return h("div", { class: "alert " + kind }, ...kids); }
function hintBox(hint, output) {
  return alertBox("err", h("b", { class: "t" }, hint ? hint.title : "Something went wrong"),
    hint ? h("div", {}, hint.fix) : null,
    output ? h("details", { class: "raw" }, h("summary", {}, "Show details"), h("pre", { class: "out" }, output)) : null);
}
function choiceCards(name, options, value, onChange, { multi = false } = {}) {
  const wrap = h("div", { class: "choices", role: multi ? "group" : "radiogroup" });
  const sel = new Set(multi ? (value || []) : [value]);
  const cards = options.map(o => {
    const inp = h("input", { type: multi ? "checkbox" : "radio", name, value: o.value, checked: sel.has(o.value) });
    const c = h("label", { class: "choice" + (sel.has(o.value) ? " on" : "") }, inp, h("b", {}, o.title), o.text ? h("span", {}, o.text) : null);
    inp.addEventListener("change", () => {
      if (multi) { inp.checked ? sel.add(o.value) : sel.delete(o.value); c.classList.toggle("on", inp.checked); onChange([...sel]); }
      else { cards.forEach(x => x.classList.remove("on")); c.classList.add("on"); onChange(o.value); }
    });
    return c;
  });
  wrap.append(...cards);
  return wrap;
}
function segmented(options, value, onChange) {
  const wrap = h("div", { class: "segmented" });
  const btns = options.map(o => h("button", { type: "button", class: o === value ? "on" : "", onclick: () => {
    btns.forEach(b => b.classList.remove("on")); btns[options.indexOf(o)].classList.add("on"); onChange(o); } }, o));
  wrap.append(...btns); return wrap;
}
function more(summary, ...kids) { return h("details", { class: "more" }, h("summary", {}, summary), h("div", { class: "inner" }, ...kids)); }
const today = () => new Date().toISOString().slice(0, 10).replace(/-/g, "");

// ================================================================== state
const state = { session: null, meta: null, env: null, pollers: [], releases: null, ui: {}, mode: localStorage.getItem("vcfw.mode") || null };
function stopPollers() { state.pollers.forEach(clearInterval); state.pollers = []; }
const S = () => state.session || {};
const settings = () => (state.session && state.session.settings) || {};
let uiTimer, uiPending = {};
function saveUi(patch) {
  state.ui = { ...state.ui, ...patch };
  if (!state.session) return;
  uiPending = { ...uiPending, ...patch };
  clearTimeout(uiTimer);
  uiTimer = setTimeout(() => { const p = uiPending; uiPending = {}; quiet(api("PUT", "/api/ui-state", p)); }, 300);
}
function setMode(m) { state.mode = m; localStorage.setItem("vcfw.mode", m); saveUi({ mode: m }); }

// ================================================================== tasks + steps
const TASKS = {
  download: { title: "Download VCF binaries", ico: "⬇", where: "On the server with internet access",
    text: "Get VCF installation, upgrade, ESX and metadata files from Broadcom with the VCF Download Tool." },
  export: { title: "Export as a zip", ico: "📦", where: "On the server with the downloads",
    text: "Pack the downloaded depot (e.g. /var/www/html) into one zip to carry into the air-gapped site." },
  repo: { title: "Set up an offline repository", ico: "🗄", where: "On the air-gapped server",
    text: "Import the zip, install and configure Apache, and publish the depot for VCF Installer / Operations." },
};
const COMMON = [
  { id: "start", title: "Task", done: () => !!state.mode },
  { id: "server", title: "Server", done: () => !!state.session, needs: ["start"] },
];
const MODE_STEPS = {
  download: [
    { id: "tool", title: "Download tool", done: () => !!S().tool, needs: ["server"] },
    { id: "access", title: "Broadcom access", done: () => !!(S().credential && S().credential.set), needs: ["tool"] },
    { id: "folder", title: "Download folder", done: () => !!settings().depot_store, needs: ["tool"] },
    { id: "choose", title: "Choose downloads", done: () => !!state.ui.job_download, needs: ["access", "folder"] },
    { id: "progress", title: "Progress", done: () => false, needs: ["server"] },
  ],
  export: [
    { id: "export", title: "What to export", done: () => !!state.ui.job_export, needs: ["server"] },
    { id: "exportrun", title: "Export", done: () => false, needs: ["export"] },
  ],
  repo: [
    { id: "source", title: "Depot files", done: () => !!(state.ui.repo_source && state.ui.repo_source.ready), needs: ["server"] },
    { id: "webserver", title: "Web server", done: () => !!state.ui.job_repo, needs: ["source"] },
    { id: "publish", title: "Publish", done: () => !!(settings().repo && settings().repo.applied), needs: ["webserver"] },
  ],
};
const STEPS = () => [...COMMON, ...(MODE_STEPS[state.mode] || [])];
const stepById = (id) => STEPS().find(s => s.id === id);
function lockedReason(step) {
  for (const n of step.needs || []) { const d = stepById(n); if (d && !d.done()) return `Complete "${d.title}" first`; }
  return null;
}
function firstOpenStep() {
  if (!state.mode) return "start";
  if (!state.session) return "server";
  const ms = MODE_STEPS[state.mode];
  for (const st of ms) if (!st.done() && !["progress", "exportrun", "publish"].includes(st.id)) return st.id;
  return ms[ms.length - 1].id;
}
function go(id) { if ((location.hash || "").slice(1) === id) route(); else location.hash = id; }

function renderStepper(current) {
  const ol = h("ol");
  STEPS().forEach((st, i) => {
    const lock = lockedReason(st);
    const done = st.done() && st.id !== current;
    const cls = [done ? "done" : "", st.id === current ? "current" : "", lock ? "locked" : ""].join(" ");
    const a = h("a", { href: "#" + st.id, title: lock || st.title, "aria-current": st.id === current ? "step" : null,
      onclick: (e) => { e.preventDefault(); if (lock) return toast(lock, true); go(st.id); } },
      h("span", { class: "n" }, done ? "✓" : String(i + 1)), h("span", { class: "lbl" }, st.title));
    ol.append(h("li", { class: cls }, a));
  });
  clear($("#stepper")).append(ol);
  const cur = ol.querySelector("li.current");
  if (cur && $("#stepper").scrollWidth > $("#stepper").clientWidth) cur.scrollIntoView({ block: "nearest", inline: "center" });
  const tb = $("#taskbar");
  tb.hidden = !state.mode || current === "start";
  if (state.mode) clear(tb).append(h("span", { class: "pill" }, TASKS[state.mode].ico, " ", h("b", {}, TASKS[state.mode].title),
    " · ", h("button", { class: "btn link small-text", onclick: () => go("start") }, "change task")));
}
function renderChrome() {
  const s = state.session;
  $("#conn .dot").className = "dot " + (s ? "on" : "off");
  $("#conn-text").textContent = s ? (s.label ? `${s.label} · ` : "") + `${s.username}@${s.host}` : "Not connected";
  $("#logout").hidden = !s;
  $("#expert").hidden = !s;
  $("#storage-link").hidden = !s;
  $("#inventory-link").hidden = !s;
}
function page(stepId, title, lead, ...content) {
  const m = clear(main()); m.classList.remove("wide");
  const all = STEPS(); const idx = all.findIndex(s => s.id === stepId);
  m.append(h("div", { class: "eyebrow" }, `Step ${idx + 1} of ${all.length}`), h("h1", {}, title),
    lead ? h("p", { class: "lead" }, lead) : null, ...content);
  return m;
}
function footer({ back, primary, secondary } = {}) {
  const f = h("div", { class: "wfooter" });
  f.append(back ? h("button", { class: "btn ghost", onclick: () => go(back) }, "← Back") : h("span"));
  f.append(h("span", { class: "spacer" }));
  if (secondary) f.append(secondary);
  if (primary) f.append(primary);
  return f;
}
function nextBtn(label, to, disabledReason) {
  const b = h("button", { class: "btn big", disabled: !!disabledReason, title: disabledReason || "" }, label);
  b.addEventListener("click", () => go(to));
  return b;
}

// ================================================================== router
window.addEventListener("hashchange", route);
function route() {
  stopPollers();
  $("#expert").open = false;
  const hash = (location.hash || "").slice(1);
  if (hash.startsWith("x/") && EXPERT[hash.slice(2)]) {
    if (!state.session) { location.hash = "server"; return; }
    renderStepper(null);
    EXPERT[hash.slice(2)]();
    return;
  }
  let id = stepById(hash) ? hash : firstOpenStep();
  if (lockedReason(stepById(id))) id = firstOpenStep();
  if (hash !== id) history.replaceState(null, "", "#" + id);
  renderStepper(id);
  VIEWS[id]();
  window.scrollTo(0, 0);
}

// ================================================================== step: task
function viewStart() {
  const m = clear(main()); m.classList.remove("wide");
  m.append(h("div", { class: "eyebrow" }, "Welcome"), h("h1", {}, "What do you want to do?"),
    h("p", { class: "lead" }, "Pick a task. You can come back here any time with “change task”."));
  const tasks = h("div", { class: "tasks" });
  for (const [k, t] of Object.entries(TASKS)) {
    tasks.append(h("button", { class: "task" + (state.mode === k ? " on" : ""), onclick: () => { setMode(k); go(state.session ? firstOpenStep() : "server"); } },
      h("span", { class: "ico" }, t.ico), h("b", {}, t.title), h("span", {}, t.text), h("span", { class: "where" }, t.where)));
  }
  m.append(tasks,
    h("div", { class: "flow" }, h("b", {}, "Air-gapped sites:"), "Download", h("span", { class: "arrow" }, "→"), "Export as a zip",
      h("span", { class: "arrow" }, "→"), "carry the zip in", h("span", { class: "arrow" }, "→"), "Set up an offline repository"));
}

// ================================================================== step: server
async function viewServer() {
  const t = TASKS[state.mode];
  const m = page("server", "Which server?", `${t.where}. The wizard connects to it over SSH.`);
  if (state.session) {
    const s = state.session;
    m.append(h("div", { class: "card ok" },
      h("div", { class: "card-title" }, h("span", { class: "tick" }, "✓"), s.label || `${s.username}@${s.host}`),
      s.label ? h("div", { class: "mono small-text" }, `${s.username}@${s.host}`) : null,
      state.env ? h("dl", { class: "kv" }, h("dt", {}, "System"), h("dd", {}, state.env.OS || ""), h("dt", {}, "Host name"), h("dd", {}, state.env.HOSTNAME || "")) : null,
      h("button", { class: "btn ghost small", onclick: switchServer }, "Switch to another server")),
      footer({ back: "start", primary: nextBtn("Continue →", firstOpenStep()) }));
    return;
  }
  let servers = [];
  try { servers = (await api("GET", "/api/profiles")).profiles || []; } catch (_) {}
  const box = h("div");
  const list = h("div", { class: "servers" });
  let selected = state.pickServer !== undefined ? state.pickServer : (servers[0] ? servers[0].id : "new");
  function draw() {
    clear(list);
    servers.forEach(p => {
      const meta = [p.summary && p.summary.repo_url ? "Repository " + p.summary.repo_url : null,
        p.summary && p.summary.depot_store ? "Downloads in " + p.summary.depot_store : null,
        p.has_credential ? "activation code saved" : null].filter(Boolean).join(" · ");
      list.append(h("button", { class: "server" + (selected === p.id ? " on" : ""), onclick: () => { selected = p.id; state.pickServer = p.id; draw(); } },
        h("span", { class: "name" }, p.label || p.host), h("span", { class: "addr" }, `${p.username}@${p.host}${p.port !== 22 ? ":" + p.port : ""}`),
        meta ? h("span", { class: "meta" }, meta) : null));
    });
    list.append(h("button", { class: "server add" + (selected === "new" ? " on" : ""), onclick: () => { selected = "new"; state.pickServer = "new"; draw(); } }, "+ Add a server"));
    renderForm();
  }
  function renderForm() {
    const p = servers.find(x => x.id === selected);
    clear(box).append(connectForm(p, () => { servers = servers.filter(x => x.id !== p.id); selected = servers[0] ? servers[0].id : "new"; draw(); }));
  }
  m.append(servers.length ? h("h2", {}, "Saved servers") : null, list, box);
  draw();
}
async function switchServer() {
  await api("DELETE", "/api/session").catch(() => {});
  state.session = null; state.env = null; state.releases = null; state.pickServer = undefined;
  renderChrome(); go("server");
}
function connectForm(profile, onForget) {
  const wrap = h("div");
  const host = h("input", { placeholder: "e.g. 10.60.7.247", value: profile ? profile.host : "", autocomplete: "off" });
  const user = h("input", { placeholder: "e.g. ubuntu", value: profile ? profile.username : "", autocomplete: "username" });
  const label = h("input", { placeholder: "e.g. Online download VM", value: profile ? (profile.label || "") : "", maxlength: "80" });
  const port = h("input", { type: "number", value: profile ? String(profile.port) : "22" });
  const pass = h("input", { type: "password", autocomplete: "current-password", placeholder: "password for this server" });
  const useKey = h("input", { type: "checkbox" });
  const key = h("textarea", { placeholder: "-----BEGIN OPENSSH PRIVATE KEY-----", hidden: true });
  const pph = h("input", { type: "password", placeholder: "key passphrase (optional)", hidden: true, autocomplete: "off" });
  const passField = field("Password", pass);
  useKey.addEventListener("change", () => { key.hidden = pph.hidden = !useKey.checked; passField.hidden = useKey.checked; });
  const useSudo = h("input", { type: "checkbox", checked: true });
  const fpBox = h("div");
  let confirmedFp = null;
  const connectBtn = h("button", { class: "btn big" }, "Connect");
  async function doConnect() {
    const target = { host: host.value.trim(), port: +port.value || 22, username: user.value.trim() };
    if (!target.host || !target.username) throw new Error("Enter the server address and user name");
    if (!useKey.checked && !pass.value) throw new Error("Enter the password");
    const scan = await api("POST", "/api/ssh/scan", { host: target.host, port: target.port });
    const known = profile && profile.host === target.host && profile.port === target.port ? profile.fingerprint : null;
    if (scan.fingerprint !== known && scan.fingerprint !== confirmedFp) {
      const ok = h("input", { type: "checkbox" });
      ok.addEventListener("change", () => { confirmedFp = ok.checked ? scan.fingerprint : null; if (ok.checked) connectBtn.click(); });
      clear(fpBox).append(alertBox(known ? "err" : "info",
        h("b", { class: "t" }, known ? "Warning: this server's identity changed" : "First connection to this server"),
        h("div", {}, known ? "The SSH host key is different from last time. Only continue if the server was reinstalled." :
          "Confirm this is your server's SSH key fingerprint. The wizard remembers it and won't ask again."),
        h("div", { class: "cmdline" }, `${scan.type}  ${scan.fingerprint}`),
        h("label", { class: "check" }, ok, known ? "I trust the new key — connect" : "Yes, this is my server — connect")));
      throw new Error(known ? "The server's host key changed — confirm below" : "Confirm the server fingerprint below");
    }
    const body = { ...target, fingerprint: scan.fingerprint, use_password_for_sudo: useSudo.checked };
    if (useKey.checked) { body.private_key = key.value; body.key_passphrase = pph.value || null; } else body.password = pass.value;
    const r = await api("POST", "/api/session", body);
    pass.value = key.value = pph.value = "";
    if ((label.value.trim() || null) !== ((profile && profile.label) || null)) {
      await quiet(api("PUT", `/api/profiles/${encodeURIComponent(r.profile_id)}/label`, { label: label.value.trim() || null }));
    }
    r.label = label.value.trim() || null;
    state.env = r.env; state.session = r; state.ui = r.ui || {}; state.pickServer = undefined;
    if (state.mode) saveUi({ mode: state.mode });
    renderChrome(); toast("Connected to " + target.host);
    go(firstOpenStep());
  }
  connectBtn.addEventListener("click", () => quiet(busy(connectBtn, doConnect, "Connecting…")));
  [pass, host, user].forEach(i => i.addEventListener("keydown", e => { if (e.key === "Enter") connectBtn.click(); }));
  const advanced = more("More options (port, SSH key, sudo)",
    h("div", { class: "row" }, h("div", { class: "field small" }, h("label", {}, "SSH port"), port)),
    h("label", { class: "check" }, useKey, h("span", {}, "Log in with an SSH private key instead of a password")), key, pph,
    h("label", { class: "check" }, useSudo, h("span", {}, "Let the wizard use this password for sudo during this session (needed to write to /var/www or install Apache)")));
  if (profile) {
    const forget = h("button", { class: "btn link small-text" }, "Forget this server");
    forget.addEventListener("click", async () => {
      if (!confirm(`Forget ${profile.username}@${profile.host} and its saved settings?`)) return;
      await api("DELETE", `/api/profiles/${encodeURIComponent(profile.id)}`); toast("Server forgotten"); onForget();
    });
    wrap.append(h("div", { class: "card focus" },
      h("div", { class: "card-title" }, profile.label || profile.host, h("span", { class: "mono muted small-text" }, `${profile.username}@${profile.host}`)),
      h("div", { class: "row" }, passField, field("Name (optional)", label)), fpBox,
      h("div", { class: "secure" }, "🔒 The password only opens the SSH connection — it is never stored."), forget),
      advanced, footer({ back: "start", primary: connectBtn }));
    setTimeout(() => pass.focus(), 0);
  } else {
    wrap.append(h("div", { class: "card" }, h("h2", {}, "Add a server"),
      h("div", { class: "row" }, field("Server address", host, "IP address or host name"), field("User name", user)),
      h("div", { class: "row" }, passField, field("Name (optional)", label, "Helps you tell servers apart")), fpBox,
      h("div", { class: "secure" }, "🔒 The password only opens the SSH connection — it is never stored.")),
      advanced, footer({ back: "start", primary: connectBtn }));
    setTimeout(() => host.focus(), 0);
  }
  return wrap;
}

// ================================================================== download: tool
async function viewTool() {
  const s = S(); const st = settings();
  const m = page("tool", "Set up the VCF Download Tool",
    "Broadcom's command-line tool does the actual downloading. Show the wizard where it is (or upload it) and answer its one-time privacy question.");
  const toolBox = h("div"); m.append(toolBox);
  function renderFound() {
    clear(toolBox).append(h("div", { class: "card ok" },
      h("div", { class: "card-title" }, h("span", { class: "tick" }, "✓"), `VCF Download Tool ${S().tool.version || ""} is ready`),
      h("dl", { class: "kv" }, h("dt", {}, "Folder"), h("dd", {}, S().tool.root)),
      h("button", { class: "btn link small-text", onclick: renderChooser }, "Use a different tool")));
  }
  function renderChooser() {
    const how = state.toolHow || "vm";
    const body = h("div");
    clear(toolBox).append(card(h("h2", {}, "Where is the tool?"),
      choiceCards("toolhow", [
        { value: "vm", title: "It's already on the server", text: "Pick its folder or the .tar.gz file" },
        { value: "upload", title: "Upload it from this computer", text: "Send the .tar.gz to the server" },
        { value: "get", title: "I don't have it yet", text: "Download it from Broadcom first" },
      ], how, (v) => { state.toolHow = v; renderHow(v); }), body));
    function renderHow(v) {
      clear(body);
      if (v === "vm") body.append(...toolOnVm());
      if (v === "upload") body.append(...toolUpload());
      if (v === "get") body.append(...toolGet());
    }
    renderHow(how);
  }
  function selectTool(r, msg) {
    state.session.tool = r.tool;
    state.session.settings = { ...settings(), tool_folder: r.tool.root };
    renderChrome(); toast(msg + " " + (r.tool.version || "")); viewTool(); renderStepper("tool");
  }
  const isArchive = (p) => /\.(tar\.gz|tgz)$/i.test(p || "");
  function toolOnVm() {
    const folder = h("input", { placeholder: "/home/ubuntu/vcf-download-tool-9.1.x", value: st.tool_folder || "" });
    const use = h("button", { class: "btn" }, "Use this");
    const res = h("div");
    const onChange = (p) => { use.textContent = isArchive(p) ? "Extract & use" : "Use this"; };
    folder.addEventListener("input", () => onChange(folder.value));
    const picker = folderPicker(folder, { onChange, fileMatch: /\.(tar\.gz|tgz)$/ });
    use.addEventListener("click", () => quiet(busy(use, async () => {
      clear(res);
      try { selectTool(await api("POST", "/api/tool/locate", { folder: folder.value }), isArchive(folder.value) ? "Extracted tool" : "Found tool"); }
      catch (e) {
        res.append(alertBox("err", e.message));
        ((e.data && e.data.tarballs) || []).forEach(t => {
          const b = h("button", { class: "btn small" }, "Extract " + t.split("/").pop());
          b.addEventListener("click", () => quiet(busy(b, async () => selectTool(await api("POST", "/api/tool/extract", { tarball: t, dest: t.replace(/\/[^/]+$/, "") }), "Extracted tool"))));
          res.append(h("div", { class: "row" }, b));
        });
        throw e;
      }
    }, "Checking…")));
    return [h("div", { class: "row" }, field("Tool folder or archive on the server", folder, "The extracted folder, its bin/ folder, or the vcf-download-tool-….tar.gz"), picker.button, use), picker.box, res];
  }
  function toolUpload() {
    const dirOf = (p) => (isArchive(p) || /\/vcf-download-tool(-[^/]+)?\/?$/.test(p)) ? (p.replace(/\/+$/, "").replace(/\/[^/]+$/, "") || "/") : p.replace(/\/+$/, "") || "/";
    // NB: accept=".tar.gz" greys the file out in many OS dialogs (they match the last extension only)
    const file = h("input", { type: "file", accept: ".gz,.tgz,application/gzip,application/x-gzip,application/x-compressed-tar" });
    file.addEventListener("change", () => { const f = file.files[0]; if (f && !isArchive(f.name)) { toast(f.name + " is not a .tar.gz / .tgz archive", true); file.value = ""; } });
    const dest = h("input", { value: st.tool_folder ? dirOf(st.tool_folder) : "/home/" + s.username });
    const picker = folderPicker(dest, { dirsOnly: true });
    const prog = h("div", { class: "progress", hidden: true }, h("div"));
    const up = h("button", { class: "btn" }, "Upload & set up");
    up.addEventListener("click", () => {
      if (!file.files[0]) return toast("Choose the vcf-download-tool .tar.gz first", true);
      const fd = new FormData(); fd.append("dest", dest.value); fd.append("file", file.files[0]);
      const xhr = new XMLHttpRequest(); xhr.open("POST", "/api/tool/upload"); xhr.setRequestHeader("X-Wizard", "1");
      prog.hidden = false; up.disabled = true;
      xhr.upload.onprogress = (e) => { if (e.lengthComputable) prog.firstChild.style.width = (100 * e.loaded / e.total) + "%"; };
      xhr.onload = async () => {
        up.disabled = false;
        if (xhr.status !== 200) return toast("Upload failed: " + xhr.responseText, true);
        const r = JSON.parse(xhr.responseText); toast("Uploaded — extracting…");
        try { selectTool(await api("POST", "/api/tool/extract", { tarball: r.path, dest: dest.value }), "Tool ready"); } catch (e) { toast(e.message, true); }
      };
      xhr.onerror = () => { up.disabled = false; toast("Upload failed", true); };
      xhr.send(fd);
    });
    return [h("div", { class: "row" }, field("Archive on this computer", file), field("Put it in this server folder", dest), picker.button), picker.box, prog,
      h("div", { class: "row" }, up)];
  }
  function toolGet() {
    return [h("ol", { class: "steps" },
      h("li", {}, "Sign in to the Broadcom Support Portal and open ", h("b", {}, "My Downloads → VMware Cloud Foundation"), "."),
      h("li", {}, "Click your VCF version (9.1.1 or later), then ", h("b", {}, "Drivers & Tools"), "."),
      h("li", {}, "Download ", h("b", {}, "VCF download tool"), " (vcf-download-tool-<version>.tar.gz), then choose ", h("b", {}, "Upload it from this computer"), " above.")),
      h("div", { class: "row" },
        h("a", { class: "btn", href: BROADCOM_LINKS.download, target: "_blank", rel: "noopener noreferrer" }, "Open Broadcom downloads ↗"),
        h("a", { class: "btn ghost", href: BROADCOM_LINKS.docs, target: "_blank", rel: "noopener noreferrer" }, "Broadcom instructions ↗"))];
  }
  if (s.tool) renderFound(); else renderChooser();
  const ceipNote = h("div", { class: "secure" });
  async function saveCeip(v) {
    if (S().tool) await api("POST", "/api/tool/ceip", { value: v });
    else await api("PUT", "/api/settings", { ceip: v });
    state.session.settings = { ...settings(), ceip: v };
    ceipNote.textContent = "✓ Saved — the tool won't ask again.";
  }
  m.append(card(h("h2", {}, "Share usage data with Broadcom (CEIP)?"),
    h("p", { class: "muted small-text" }, "The tool asks this the first time it runs. Your answer is saved so downloads never stop on this question."),
    choiceCards("ceip", [
      { value: "DISABLE", title: "No, don't share", text: "Recommended for private and air-gapped sites" },
      { value: "ENABLE", title: "Yes, join CEIP", text: "Sends anonymous usage data to Broadcom" },
    ], st.ceip || "DISABLE", (v) => quiet(saveCeip(v).catch(e => toast(e.message, true)))), ceipNote));
  const cont = h("button", { class: "btn big", disabled: !s.tool, title: s.tool ? "" : "Set up the tool first" }, "Continue →");
  cont.addEventListener("click", () => quiet(busy(cont, async () => { if (!settings().ceip) await saveCeip("DISABLE"); go("access"); })));
  m.append(footer({ back: "server", primary: cont }));
}

// ================================================================== download: Broadcom access
async function viewAccess() {
  const s = S();
  const m = page("access", "Give the wizard access to Broadcom downloads",
    "Broadcom identifies this download tool by a Software Depot ID. You register the ID once on vcf.broadcom.com and get an activation code back.");
  const cred = s.credential || {};
  if (cred.set && !state.replaceCode) {
    const res = h("div");
    const check = h("button", { class: "btn ghost" }, "Check it with Broadcom");
    check.addEventListener("click", () => quiet(busy(check, async () => {
      const r = await api("POST", "/api/auth/verify");
      clear(res).append(r.ok ? alertBox("ok", h("b", { class: "t" }, "✓ Broadcom accepted the activation code")) : hintBox(r.hint, r.output));
    }, "Checking…")));
    const forget = h("button", { class: "btn danger" }, "Forget code");
    forget.addEventListener("click", () => quiet(busy(forget, async () => {
      if (!confirm("Remove the saved activation code from this server?")) return;
      await api("DELETE", "/api/auth/credentials"); state.session.credential = { set: false }; viewAccess(); renderStepper("access");
    })));
    m.append(h("div", { class: "card ok" },
      h("div", { class: "card-title" }, h("span", { class: "tick" }, "✓"), cred.kind === "token" ? "Download token is set" : "Activation code is set"),
      h("p", { class: "muted small-text" }, cred.remembered ? "Saved encrypted on this server — you won't need to enter it again." : "Kept for this session only."),
      h("div", { class: "row" }, check, h("button", { class: "btn ghost", onclick: () => { state.replaceCode = true; viewAccess(); } }, "Replace code"), forget),
      res), footer({ back: "tool", primary: nextBtn("Continue →", "folder") }));
    return;
  }
  const regLink = h("div", { class: "row" }, h("a", { class: "btn ghost", href: BROADCOM_LINKS.registration, target: "_blank", rel: "noopener noreferrer" }, "Open vcf.broadcom.com ↗"));
  const idBox = h("div", {}, h("p", { class: "muted" }, h("span", { class: "spinner" }), " Getting the Software Depot ID from the tool…"));
  async function loadId() {
    try {
      if (!state.session.depot_id || !state.registerUrl) {
        const r = await api("POST", "/api/auth/depot-id");
        state.session.depot_id = r.depot_id; state.depotIdOut = r.output; state.depotIdHint = r.hint; state.registerUrl = r.registration_url;
      }
      const id = state.session.depot_id;
      clear(idBox).append(id ? h("div", { class: "big-id" }, h("span", {}, id), h("button", { class: "btn small", onclick: () => copy(id) }, "Copy")) :
        hintBox(state.depotIdHint, state.depotIdOut));
      if (id && state.registerUrl && /register/.test(state.registerUrl)) {
        clear(regLink).append(h("a", { class: "btn", href: state.registerUrl, target: "_blank", rel: "noopener noreferrer" }, "Register this ID on Broadcom ↗"),
          h("span", { class: "muted small-text", style: "align-self:center" }, "opens the registration page with the ID filled in"));
      }
    } catch (e) { clear(idBox).append(hintBox(e.data && e.data.hint, e.message)); }
  }
  const val = h("input", { type: "password", autocomplete: "off", placeholder: "Paste the activation code" });
  const remember = h("input", { type: "checkbox", checked: true });
  const isToken = h("input", { type: "checkbox" });
  const res = h("div");
  const save = h("button", { class: "btn big" }, "Save & check");
  save.addEventListener("click", () => quiet(busy(save, async () => {
    if (!val.value.trim()) throw new Error("Paste the activation code first");
    const kind = isToken.checked ? "token" : "activation";
    const r = await api("POST", "/api/auth/credentials", { kind, value: val.value.trim(), remember: remember.checked });
    state.session.credential = { set: true, kind, remembered: r.remembered };
    const v = await api("POST", "/api/auth/verify");
    if (!v.ok) {
      if (!v.hint || /activation code|token/i.test(v.hint.title)) { await api("DELETE", "/api/auth/credentials"); state.session.credential = { set: false }; }
      clear(res).append(hintBox(v.hint, v.output)); renderStepper("access"); return;
    }
    val.value = ""; state.replaceCode = false; toast("✓ Broadcom accepted the activation code"); go("folder");
  }, "Checking with Broadcom…")));
  val.addEventListener("keydown", e => { if (e.key === "Enter") save.click(); });
  m.append(
    card(h("div", { class: "sub" }, h("span", { class: "num" }, "1"), h("div", { class: "body" }, h("h2", {}, "Your Software Depot ID"), idBox))),
    card(h("div", { class: "sub" }, h("span", { class: "num" }, "2"), h("div", { class: "body" },
      h("h2", {}, "Register it on vcf.broadcom.com"),
      h("ol", { class: "steps" },
        h("li", {}, "Open vcf.broadcom.com and sign in."),
        h("li", {}, "Top-left: select the tenant / Site ID that holds your VCF entitlement."),
        h("li", {}, "Go to ", h("b", {}, "Software Depot Registrations → New Registration"), " and paste the ID above."),
        h("li", {}, "Copy the ", h("b", {}, "activation code"), " it shows you.")), regLink))),
    card(h("div", { class: "sub" }, h("span", { class: "num" }, "3"), h("div", { class: "body" },
      h("h2", {}, "Paste the activation code"), field("Activation code", val),
      h("label", { class: "check" }, remember, h("span", {}, "Remember it on this server (encrypted) so I don't have to paste it again")),
      more("I have a legacy download token instead", h("label", { class: "check" }, isToken, h("span", {}, "This is a download token (VCF 5.x style). ESX and artifact downloads still need an activation code."))),
      res))),
    footer({ back: "tool", primary: save }));
  loadId();
}

// ================================================================== download: folder
async function viewFolder() {
  const s = S(); const st = settings();
  const m = page("folder", "Where should the downloads go?",
    "A folder on this server. /var/www/html works best: you can export it as a zip later, and an Apache repository serves it as-is. VCF binaries are large — plan for several hundred GB.");
  const path = h("input", { value: st.depot_store || "/var/www/html" });
  const space = storageWidget(path.value);
  const picker = folderPicker(path, { dirsOnly: true, onChange: (v) => space.setPath(v) });
  path.addEventListener("input", () => space.setPath(path.value));
  const usage = h("div");
  async function showUsage() {
    clear(usage);
    if (!settings().depot_store) return;
    try {
      const u = await api("GET", "/api/depot/usage");
      if (!u.exists) return usage.append(alertBox("warn", "The folder does not exist yet — it will be created."));
      usage.append(h("p", { class: "muted small-text" }, `Already downloaded here: ${fmtKB(u.total_kb)}`));
    } catch (e) { usage.append(alertBox("err", e.message)); }
  }
  const ps = h("input", { value: st.proxy_server || "", placeholder: "proxy.example.com:3128" });
  const phttps = h("input", { type: "checkbox", checked: !!st.proxy_https });
  const pu = h("input", { value: st.proxy_user || "" });
  const pp = h("input", { type: "password", autocomplete: "off", placeholder: s.proxy_password_in_memory ? "(set — leave empty to keep)" : "only if the proxy needs a login" });
  const pBtn = h("button", { class: "btn ghost" }, "Save proxy");
  pBtn.addEventListener("click", () => quiet(busy(pBtn, async () => {
    const body = { proxy_server: ps.value.trim(), proxy_https: phttps.checked, proxy_user: pu.value.trim() };
    if (pp.value) body.proxy_password = pp.value;
    const r = await api("PUT", "/api/settings", body); pp.value = "";
    Object.assign(state.session.settings, body); delete state.session.settings.proxy_password;
    state.session.proxy_password_in_memory = r.proxy_password_in_memory; toast("Proxy saved");
  })));
  const ca = h("textarea", { placeholder: "-----BEGIN CERTIFICATE-----" });
  const caOut = h("div");
  const caBtn = h("button", { class: "btn ghost" }, "Trust this certificate");
  caBtn.addEventListener("click", () => quiet(busy(caBtn, async () => {
    const r = await api("POST", "/api/proxy/ca", { pem: ca.value, alias: "vcfw-proxy-ca" });
    clear(caOut).append(r.rc === 0 ? alertBox("ok", "✓ Certificate trusted by the tool") : hintBox(null, r.output));
  })));
  const proxy = more("This server needs a proxy to reach the internet",
    h("div", { class: "row" }, field("Proxy server (host:port)", ps), field("Proxy user", pu), field("Proxy password", pp, "Kept for this session only")),
    h("label", { class: "check" }, phttps, h("span", {}, "The proxy itself uses HTTPS")), h("div", { class: "row" }, pBtn),
    h("h3", {}, "Proxy that inspects HTTPS?"), h("p", { class: "muted small-text" }, "Paste its CA certificate so the tool trusts it."), ca, h("div", { class: "row" }, caBtn), caOut);
  if (st.proxy_server) proxy.open = true;
  const cont = h("button", { class: "btn big" }, "Use this folder →");
  cont.addEventListener("click", () => quiet(busy(cont, async () => {
    const p = path.value.trim();
    if (!p.startsWith("/")) throw new Error("Enter a full path, starting with /");
    await api("POST", "/api/depot/create", { path: p });
    state.session.settings.depot_store = p; go("choose");
  }, "Preparing folder…")));
  m.append(card(h("div", { class: "row" }, field("Download folder on the server", path, "Created for you (with sudo if needed) and owned by your SSH user"), picker.button),
    picker.box, usage), space, proxy, footer({ back: "access", primary: cont }));
  showUsage();
}

// ================================================================== download: choose (multi-select + inventory)
const ARTIFACT_SOLUTIONS = ["kubernetes", "vkr", "private_ai"];   // only in `artifacts list`
const KINDS = [
  { value: "install", title: "VCF installation files", text: "Everything the VCF Installer needs for a new deployment", list: "binaries" },
  { value: "upgrade", title: "Upgrade files", text: "Bundles to upgrade an existing VCF", list: "binaries" },
  { value: "artifacts", title: "Workload artifacts", text: "Supervisor, VKS, VCF services & CLI (9.1.1+)", list: "artifacts" },
  { value: "esx", title: "ESX patches & drivers", text: "Replaces UMDS for vSphere Lifecycle Manager" },
  { value: "metadata", title: "Metadata", text: "Release & compatibility data (already part of install/upgrade)" },
];
async function loadReleases() {
  if (state.releases) return state.releases;
  try {
    const r = await api("GET", "/api/releases");
    state.releases = sortVersions(r.versions || []);
    if (!state.releases.length) { state.releasesHint = r.hint; const x = state.releases; state.releases = null; return x; }   // retry next time
  } catch (e) { state.releasesHint = { title: e.message }; return []; }
  return state.releases;
}
async function loadInventory() {
  try { state.inventory = await api("GET", "/api/depot/inventory"); } catch (_) { state.inventory = null; }
  return state.inventory;
}
function isDownloaded(row, inv) {
  if (!inv || !inv.exists) return false;
  if (inv.downloaded_ids.includes(row._id)) return true;
  const comp = inv.components.find(c => c.name === row._component);
  const build = ((row._version || "").match(/(\d{6,})$/) || [])[1];
  return !!(comp && build && comp.files.some(f => f.includes(build)));
}
// licences + solutions (server: app/vcfdt/solutions.py, from Broadcom's Bill of Materials)
async function loadSolutions() {
  if (!state.solcat) { try { state.solcat = await api("GET", "/api/solutions"); } catch (_) { state.solcat = { licences: [], solutions: [], components: {}, prefixes: [] }; } }
  return state.solcat;
}
function classify(component) {
  const cat = state.solcat || { components: {}, prefixes: [] };
  const c = String(component || "").trim().toUpperCase();
  if (cat.components[c]) return cat.components[c];
  const p = cat.prefixes.filter(x => c.startsWith(x.prefix)).sort((a, b) => b.prefix.length - a.prefix.length)[0];
  return p ? { solution: p.solution, licence: p.licence } : { solution: "other", licence: "vcf" };
}
function ownedLicences(keys) {   // licence keys the user has -> licence classes they cover (vcf covers vvf)
  const cat = state.solcat || { licences: [] };
  return new Set(cat.licences.filter(l => keys.includes(l.key)).flatMap(l => l.covers));
}
function licenceLabel(lic) {
  if (lic === "vvf") return "VCF & VVF";
  if (lic === "vcf") return "VCF";
  const l = ((state.solcat || {}).licences || []).find(x => x.key === lic);
  return "Add-on: " + (l ? l.short : lic);
}
function isUnavailable(id, inv) { return !!(inv && inv.unavailable_ids && inv.unavailable_ids.includes(id)); }
function isUnlicensed(id, inv) { return !!(inv && inv.unlicensed_ids && inv.unlicensed_ids.includes(id)); }
function inventoryCard(inv) {
  if (!inv || !inv.exists) return card(h("div", { class: "card-title" }, "Already downloaded"), h("p", { class: "muted" }, "Nothing yet — the download folder is empty."));
  const rows = inv.components.map(c => h("tr", {}, h("td", {}, c.name), h("td", {}, String(c.files.length)), h("td", {}, fmtBytes(c.bytes)),
    h("td", { class: "muted small-text" }, c.files.slice(0, 3).join(", ") + (c.files.length > 3 ? ` … (+${c.files.length - 3})` : ""))));
  inv.sections.forEach(sct => rows.push(h("tr", {}, h("td", {}, sct.path), h("td", { class: "muted" }, "—"), h("td", {}, fmtKB(sct.kb)), h("td", {}))));
  return h("details", { class: "more", open: state.openInventory || null, ontoggle: (e) => { state.openInventory = e.target.open; } },
    h("summary", {}, `Already downloaded: ${fmtKB(inv.total_kb)} in ${inv.store} · ${inv.components.length} component${inv.components.length === 1 ? "" : "s"}`),
    h("div", { class: "inner" }, h("p", {}, h("a", { href: "#x/inventory" }, "Open the inventory and clean up old packages →")), rows.length ? h("div", { class: "table-wrap" }, h("table", { class: "data" },
      h("thead", {}, h("tr", {}, h("th", {}, "Component / folder"), h("th", {}, "Files"), h("th", {}, "Size"), h("th", {}, "Examples"))), h("tbody", {}, rows))) :
      h("p", { class: "muted" }, "Nothing yet.")));
}
async function viewChoose() {
  const m = page("choose", "What do you want to download?",
    "Tick everything you need — the wizard downloads it all in one go. Items you already have are marked and skipped.");
  const saved = state.ui.downloads2 || {};
  const licences0 = saved.licences || [saved.sku === "VVF" ? "vvf" : "vcf"];
  const sel = { kinds: saved.kinds || ["install"], sku: (licences0.includes("vvf") ? "VVF" : "VCF"), version: saved.version || "", auto: saved.auto !== false, esxForce: false,
    licences: licences0, solutions: saved.solutions2 || ["platform", "operations", "networks", "automation", "kubernetes", "vkr", "private_ai", "avi", "dsm", "recovery", "other"] };
  // a row is listed/downloaded when the licence covers it AND its solution is ticked
  const inLicence = (x) => ownedLicences(sel.licences).has(x._lic);
  const inSol = (x) => inLicence(x) && sel.solutions.includes(x._sol);
  const invBox = h("div"); m.append(invBox);
  loadInventory().then(inv => clear(invBox).append(inventoryCard(inv)));
  // versions: several at once (e.g. the one you run + the one you upgrade to), newest first
  sel.versions = saved.versions || (saved.version ? [saved.version] : []);
  const verSel = multiDropdown({ label: "Versions", placeholder: "Loading versions from Broadcom…",
    quick: [{ label: "Newest", pick: (all) => all.slice(0, 1) }, { label: "Newest of each minor", pick: (all) => {
      const seen = new Set(); return all.filter(v => { const k = v.split(".").slice(0, 2).join("."); return seen.has(k) ? false : seen.add(k); }); } }],
    onChange: (v) => { sel.versions = v; persist(); } });
  const verTxt = h("input", { placeholder: "e.g. 9.1.2.0, 9.1.1.0", value: sel.versions.join(", "), hidden: true, "aria-label": "Versions" });
  const verList = () => verTxt.hidden ? verSel.value() : sortVersions(verTxt.value.split(/[\s,;]+/).filter(Boolean));
  const verNote = h("div", { class: "hint" });
  function fillVersions() {
    clear(verNote); verSel.hidden = false; verTxt.hidden = true;
    verSel.setOptions([], []); verSel.querySelector(".mdrop-text").textContent = "Loading versions from Broadcom…";
    return loadReleases().then(list => {
      if (!list.length) {
        verSel.hidden = true; verTxt.hidden = false;
        const retry = h("button", { type: "button", class: "btn small ghost" }, "Try again");
        retry.addEventListener("click", () => fillVersions());
        const why = state.releasesHint && (state.releasesHint.title || state.releasesHint.text);
        verNote.append(`Could not get the version list from Broadcom${why ? ": " + why : ""}. Type the versions, or `, retry);
        return;
      }
      const pick = sel.versions.filter(v => list.includes(v));
      verSel.setOptions(list.map((v, i) => ({ value: v, note: i === 0 ? "newest" : "" })), pick.length ? pick : [list[0]]);
      sel.versions = verSel.value(); persist();
    });
  }
  fillVersions();
  const autoCb = h("input", { type: "checkbox", checked: sel.auto });
  const autoRow = h("label", { class: "check" }, autoCb, h("span", {}, h("b", {}, "Installation: only what the VCF Installer needs"), h("br"), h("span", { class: "muted small-text" }, "Recommended. Optional components can be added later.")));
  const productRow = h("div", { class: "row" }, field("Versions", h("div", {}, verSel, verTxt, verNote), "Tick several to get e.g. the release you run and the one you upgrade to. Packages shared by them are listed once."));
  const lists = h("div");
  const summary = h("div");
  const results = {};   // kind -> { rows, selected:Set }
  const showBtn = h("button", { class: "btn" }, "Show what's available");
  const dlBtn = h("button", { class: "btn big", disabled: true }, "Download");
  const needsList = () => sel.kinds.some(k => KINDS.find(x => x.value === k).list);
  function persist() { saveUi({ downloads2: { kinds: sel.kinds, sku: sel.sku, versions: verList(), auto: autoCb.checked, licences: sel.licences, solutions2: sel.solutions } }); }
  function refreshShape() {
    autoRow.hidden = !sel.kinds.includes("install");
    productRow.hidden = showBtn.hidden = !needsList();
    for (const k of Object.keys(results)) if (!sel.kinds.includes(k)) { delete results[k]; }
    drawLists(); updateSummary();
  }
  // free space where the downloads go (for "does it fit?")
  let space = null;
  api("GET", "/api/system/storage?paths=" + encodeURIComponent(settings().depot_store || "/")).then(rep => {
    const mount = rep.paths[settings().depot_store] || "/";
    space = rep.filesystems.find(x => x.mount === mount) || null; updateSummary();
  }).catch(() => {});
  const GiB = 1024 ** 3;
  function sizePlan() {
    const rows = []; let gb = 0, ready = true, unknown = []; const counted = new Set(); let skippedN = 0, skippedGb = 0;
    for (const k of sel.kinds) {
      const kd = KINDS.find(x => x.value === k);
      if (!kd.list) { unknown.push(kd.title); continue; }
      const r = results[k];
      if (!r) { ready = false; continue; }
      const picked = r.rows.filter(x => inSol(x) && r.selected.has(x._id));
      let kgb = 0, dup = 0;
      picked.forEach(x => { if (!counted.has(x._id)) { counted.add(x._id); kgb += sizeToGB(x._size); } else dup++; });
      gb += kgb;
      if (picked.length) rows.push({ title: kd.title, n: picked.length, gb: kgb, dup });
    }
    const skipped = new Map();      // already in the folder and not ticked anywhere (counted once)
    for (const k of sel.kinds) {
      const r = results[k]; if (!r || !r.rows) continue;
      r.rows.filter(x => inSol(x) && x._have && !counted.has(x._id)).forEach(x => skipped.set(x._id, sizeToGB(x._size)));
    }
    skippedN = skipped.size; skippedGb = [...skipped.values()].reduce((a, b) => a + b, 0);
    return { rows, gb, ready, unknown, skippedN, skippedGb, any: rows.length + unknown.length > 0 };
  }
  function updateSummary() {
    const p = sizePlan();
    clear(summary);
    if (!sel.kinds.length) { dlBtn.disabled = true; clear(dlBtn).append("Tick something to download"); return; }
    if (!p.ready) { dlBtn.disabled = true; clear(dlBtn).append("Show the lists first"); return; }
    dlBtn.disabled = !p.any;
    clear(dlBtn).append(p.any ? "Download all" + (p.gb ? ` (${p.gb.toFixed(1)} GB)` : "") : "Nothing selected");
    if (!p.any) return;
    const free = space ? space.avail / GiB : null;
    const fits = free === null || p.gb <= free - 1;
    const tb = h("tbody");
    p.rows.forEach(r => tb.append(h("tr", {}, h("td", {}, r.title), h("td", { class: "muted" }, `${r.n} item${r.n === 1 ? "" : "s"}`),
      h("td", { class: "amt" }, r.dup === r.n ? h("span", { class: "muted" }, "included above") : `${r.gb.toFixed(1)} GB`,
        r.dup && r.dup < r.n ? h("span", { class: "muted small-text" }, ` (+${r.dup} included above)`) : null))));
    p.unknown.forEach(t => tb.append(h("tr", {}, h("td", {}, t), h("td", { class: "muted" }, "—"),
      h("td", { class: "amt muted", title: "Broadcom does not publish this size in advance; the tool reports it while downloading" }, "size not known yet"))));
    if (p.skippedN) tb.append(h("tr", { class: "skip" }, h("td", {}, "Already downloaded — skipped"), h("td", { class: "muted" }, `${p.skippedN} item${p.skippedN === 1 ? "" : "s"}`),
      h("td", { class: "amt muted" }, `−${p.skippedGb.toFixed(1)} GB`)));
    tb.append(h("tr", { class: "total" }, h("td", {}, h("b", {}, "Total download")), h("td", {}), h("td", { class: "amt" }, h("b", {}, p.gb ? `${p.gb.toFixed(1)} GB` : "—"),
      p.unknown.length && p.gb ? h("span", { class: "muted small-text" }, " + " + p.unknown.length + " unknown") : null)));
    const exp = space && space.expandable > 0 && !space.blocked;
    summary.append(h("div", { class: "sizecard" + (fits ? "" : " nofit") },
      h("h3", { style: "margin-top:0" }, "How big is this download?"),
      h("table", { class: "sizes" }, tb),
      space ? h("div", { class: "fit" },
        usageBar(space.used + p.gb * GiB, space.size),
        fits ? h("div", {}, h("b", { class: "ok-text" }, "✓ Fits. "), `${free.toFixed(1)} GB free in ${space.mount}; about ${(free - p.gb).toFixed(1)} GB left afterwards.`)
          : h("div", {}, h("b", { class: "err-text" }, "✗ Not enough space. "), `Needs ${p.gb.toFixed(1)} GB, but only ${free.toFixed(1)} GB is free in ${space.mount}. `,
            exp ? h("a", { href: "#folder" }, `Expand the disk (+${fmtBytes(space.expandable)} available)`) : "Enlarge the disk in vSphere", " or ",
            h("a", { href: "#x/inventory" }, "clean up old packages"), ".")) : null));
  }
  function drawLists() {
    clear(lists);
    for (const k of sel.kinds) {
      const kd = KINDS.find(x => x.value === k); const r = results[k];
      if (!kd.list || !r) continue;
      if (r.error) { lists.append(h("h3", {}, kd.title), hintBox(r.error.hint, r.error.output)); continue; }
      if (r.failedVersions && r.failedVersions.length) lists.append(alertBox("warn", `${kd.title}: Broadcom did not answer for ${r.failedVersions.join(", ")} — those versions are missing below. Press “Show what's available” to try again.`));
      if (!r.rows.length) { lists.append(h("h3", {}, kd.title), alertBox("info", "Nothing available for these versions and product.")); continue; }
      const mine = r.rows.filter(inSol);
      const notLic = r.rows.filter(x => !inLicence(x)).length, unticked = r.rows.length - mine.length - notLic;
      const hiddenNote = notLic || unticked ? h("span", { class: "muted small-text" }, " (hidden: " +
        [notLic ? `${notLic} not in your licence` : "", unticked ? `${unticked} in solutions you did not tick` : ""].filter(Boolean).join(", ") + ")") : null;
      if (!mine.length) { lists.append(h("h3", {}, kd.title, hiddenNote), alertBox("info", "Nothing here for the solutions you picked.")); continue; }
      const have = mine.filter(x => x._have).length;
      const nolic = mine.filter(x => !x._have && isUnlicensed(x._id, state.inventory)).length;
      const una = mine.filter(x => !x._have && isUnavailable(x._id, state.inventory)).length;
      const keep = new Set(mine.map(x => x._id));
      const table = { ...r.table, rows: r.table.rows.filter(row => keep.has(row[r.idKey])) };
      lists.append(h("h3", {}, `${kd.title} — ${mine.length} available` + (have ? `, ${have} already downloaded` : "") + (nolic ? `, ${nolic} Licensing Missing` : "") + (una ? `, ${una} not published by Broadcom` : ""), hiddenNote),
        renderTable(table, { selectable: true, idCol: r.idKey, preselect: [...r.selected].filter(i => keep.has(i)),
          rowClass: (row) => isDownloaded({ _id: row[r.idKey], _component: row[r.compKey], _version: row[r.verKey] }, state.inventory) ? "have" : (isUnlicensed(row[r.idKey], state.inventory) ? "nolicense" : isUnavailable(row[r.idKey], state.inventory) ? "unavailable" : ""),
          extraCol: { title: "", cell: (row) => isDownloaded({ _id: row[r.idKey], _component: row[r.compKey], _version: row[r.verKey] }, state.inventory) ? h("span", { class: "badge have" }, "✓ Downloaded")
            : isUnlicensed(row[r.idKey], state.inventory) ? h("span", { class: "badge nolicense", title: "Broadcom refused this package to your activation code on the last try" }, "Licensing Missing")
            : isUnavailable(row[r.idKey], state.inventory) ? h("span", { class: "badge unavailable", title: "Last try: Broadcom's registry did not have this image (MANIFEST_UNKNOWN). Tick to try again." }, "Not published by Broadcom") : "" },
          onSelect: (ids) => { r.selected = new Set([...[...r.selected].filter(i => !keep.has(i)), ...ids]); updateSummary(); } }));
    }
    drawSolutionCounts();
  }
  showBtn.addEventListener("click", () => quiet(busy(showBtn, async () => {
    persist();
    const versions = verList();
    if (!versions.length && !verTxt.hidden) { toast("Tick at least one version"); return; }
    await Promise.all([loadInventory(), loadSolutions()]); clear(invBox).append(inventoryCard(state.inventory));
    for (const k of sel.kinds) {
      const kd = KINDS.find(x => x.value === k);
      if (!kd.list) continue;
      // one list per version, merged: a package shared by several versions is listed once, with all of them
      const t = { columns: [], rows: [] }; const errs = []; const seen = new Map();
      for (const version of (versions.length ? versions : [""])) {
        const values = { sku: curBaseNow().toUpperCase() };
        if (version) values["vcf-version"] = version;
        if (kd.list === "binaries") { values.type = k === "upgrade" ? "UPGRADE" : "INSTALL"; if (k === "install" && autoCb.checked) values["automated-install"] = true; }
        const r = await api("POST", "/api/run", { command: kd.list + " list", values });
        if (r.rc !== 0) { errs.push({ version, hint: r.hint, output: r.output }); continue; }
        const tv = r.table || { columns: [], rows: [] };
        if (!t.columns.length) t.columns = tv.columns.slice();
        const idc = tv.columns.find(c => /^(bundle\s*)?id$/i.test(c)) || tv.columns.find(c => /id/i.test(c));
        tv.rows.forEach(row => {
          const key = idc ? row[idc] : JSON.stringify(row);
          if (seen.has(key)) { const o = seen.get(key); if (version && !o._rels.includes(version)) o._rels.push(version); return; }
          const o = { ...row, _rels: version ? [version] : [] }; seen.set(key, o); t.rows.push(o);
        });
      }
      if (errs.length && !t.rows.length) { results[k] = { rows: [], selected: new Set(), error: { hint: errs[0].hint, output: errs.map(e => `[${e.version}] ` + (e.output || "")).join("\n") } }; continue; }
      if (versions.length > 1) {
        t.columns.push("Release");
        t.rows.forEach(x => { x.Release = sortVersions(x._rels).join(", "); });
      }
      const idKey = t.columns.find(c => /^(bundle\s*)?id$/i.test(c)) || t.columns.find(c => /id/i.test(c));
      const compKey = t.columns.find(c => /^component$/i.test(c)) || t.columns.find(c => /component|name/i.test(c));
      const verKey = t.columns.find(c => /^version$/i.test(c));
      const sizeKey = t.columns.find(c => /size/i.test(c));
      const solName = (k2) => (((state.solcat || {}).solutions || []).find(s => s.key === k2) || {}).short || k2;
      if (!t.columns.includes("Solution")) { t.columns = t.columns.slice(); t.columns.splice(Math.max(0, t.columns.indexOf(compKey)), 0, "Solution"); t.columns.push("Licence"); }
      t.rows.forEach(x => { const c = classify(x[compKey]); x.Solution = solName(c.solution); x.Licence = licenceLabel(c.licence); });
      const rows = t.rows.map(x => { const c = classify(x[compKey]); return { _id: x[idKey], _component: x[compKey], _version: x[verKey], _size: sizeKey ? x[sizeKey] : "", _sol: c.solution, _lic: c.licence }; });
      rows.forEach(x => { x._have = isDownloaded(x, state.inventory); });
      // not preselected: already downloaded, or refused last time for lack of licence (tick to try again)
      results[k] = { failedVersions: errs.map(e => e.version), table: t, rows, idKey, compKey, verKey, selected: new Set(rows.filter(x => x._id && !x._have && !isUnlicensed(x._id, state.inventory) && !isUnavailable(x._id, state.inventory)).map(x => x._id)) };
    }
    drawLists(); updateSummary();
  }, "Asking Broadcom…")));
  dlBtn.addEventListener("click", () => quiet(busy(dlBtn, async () => {
    persist();
    const items = [];
    for (const k of sel.kinds) {
      const kd = KINDS.find(x => x.value === k);
      if (kd.list) { const r = results[k]; const ids = r.rows.filter(x => inSol(x) && r.selected.has(x._id)).map(x => x._id); if (ids.length) items.push({ type: kd.list, ids }); }
      else if (k === "esx") items.push({ type: "esx", force: esxForce.checked });
      else items.push({ type: "metadata" });
    }
    // merge binaries from install + upgrade into one step (one tool run)
    const merged = []; const byType = {};
    for (const it of items) {
      if (it.ids && byType[it.type]) byType[it.type].ids = [...new Set([...byType[it.type].ids, ...it.ids])];
      else { const c = { ...it }; if (it.ids) byType[it.type] = c; merged.push(c); }
    }
    const p = sizePlan();
    if (space && p.gb > space.avail / GiB - 1 &&
        !confirm(`This download needs about ${p.gb.toFixed(1)} GB but only ${(space.avail / GiB).toFixed(1)} GB is free. It will fail when the disk is full.\n\nStart anyway?`)) return;
    const r = await api("POST", "/api/downloads/batch", { items: merged, expected_bytes: p.gb ? Math.round(p.gb * GiB) : null });
    saveUi({ job_download: r.job_id }); go("progress");
  }, "Starting…")));
  const esxForce = h("input", { type: "checkbox" });
  const esxOpts = more("ESX options", h("label", { class: "check" }, esxForce, h("span", {}, "Start ESX from scratch (delete existing ESX content in the download folder first)")),
    h("p", { class: "muted small-text" }, "To skip ESX platforms you don't use (6.7, DPU, Arm), use Expert tools → All tool commands → esx configuration."));
  // ---- licences + solutions
  const licBox = h("div"); const solBox = h("div"); const solHint = h("div"); const solCounts = {};
  const solLicences = () => {   // solution -> licence classes of its components
    const m = {}; const cat = state.solcat || { components: {}, prefixes: [] };
    Object.values(cat.components).concat(cat.prefixes).forEach(x => { (m[x.solution] = m[x.solution] || new Set()).add(x.licence); });
    Object.values(results).flatMap(r => r.rows || []).forEach(x => { (m[x._sol] = m[x._sol] || new Set()).add(x._lic); });
    return m;
  };
  function solState(key) {    // "ok" | "partly" | reason why it is not in the licence
    const owned = ownedLicences(sel.licences); const lics = [...(solLicences()[key] || new Set(["vcf"]))];
    if (lics.every(l => owned.has(l))) return "ok";
    if (lics.some(l => owned.has(l))) return "partly";
    const addon = ((state.solcat || {}).licences || []).find(l => !l.base && lics.includes(l.key));
    return addon ? `Tick the ${addon.short} add-on above` : "Needs VCF";
  }
  function drawLicences() {
    clear(licBox);
    const cat = state.solcat || { licences: [] };
    const base = cat.licences.filter(l => l.base); const addons = cat.licences.filter(l => !l.base);
    const curBase = sel.licences.find(k => base.some(b => b.key === k)) || "vcf";
    licBox.append(
      choiceCards("licbase", base.map(l => ({ value: l.key, title: l.title, text: l.text })), curBase, (v) => {
        sel.licences = [v, ...sel.licences.filter(k => !base.some(b => b.key === k))]; sel.sku = v.toUpperCase();
        persist(); drawSolutions(); drawLists(); updateSummary();
        if (Object.keys(results).length) toast("Product changed — press “Show what's available” to reload the lists");
      }),
      h("h3", {}, "Add-ons you own"),
      choiceCards("licaddon", addons.map(l => ({ value: l.key, title: l.title, text: l.text })), sel.licences.filter(k => addons.some(a => a.key === k)), (v) => {
        sel.licences = [curBaseNow(), ...v];
        // a newly owned add-on: also tick its solution
        v.forEach(k => { if (!sel.solutions.includes(k)) sel.solutions.push(k); });
        persist(); drawSolutions(); drawLists(); updateSummary();
      }, { multi: true }));
  }
  const curBaseNow = () => sel.licences.find(k => k === "vcf" || k === "vvf") || "vcf";
  function drawSolutionCounts() {
    const owned = ownedLicences(sel.licences);
    for (const [key, el] of Object.entries(solCounts)) {
      clear(el);
      if (!Object.keys(results).length) continue;
      const rows = Object.values(results).flatMap(r => r.rows || []).filter(x => x._sol === key && owned.has(x._lic));
      const uniq = (xs) => new Set(xs.map(x => x._id)).size;
      const n = uniq(rows), have = uniq(rows.filter(x => x._have));
      const nolic = uniq(rows.filter(x => !x._have && isUnlicensed(x._id, state.inventory)));
      const una = uniq(rows.filter(x => !x._have && isUnavailable(x._id, state.inventory)));
      el.append(n ? `${n} package${n === 1 ? "" : "s"}` + (have ? ` · ${have} downloaded` : "") : "nothing in these lists",
        nolic ? h("span", { class: "badge nolicense" }, `${nolic} Licensing Missing`) : null,
        una ? h("span", { class: "badge unavailable" }, `${una} not published`) : null);
    }
    clear(solHint);
    const chosen = ((state.solcat || {}).solutions || []).filter(s => sel.solutions.includes(s.key) && solState(s.key) !== "Needs VCF" && !String(solState(s.key)).startsWith("Tick"));
    const needArt = chosen.filter(s => ARTIFACT_SOLUTIONS.includes(s.key));
    if (needArt.length && !sel.kinds.includes("artifacts")) {
      const add = h("button", { class: "btn small" }, "Add workload artifacts");
      add.addEventListener("click", () => { sel.kinds = [...sel.kinds, "artifacts"]; persist(); redrawKinds(); refreshShape(); drawSolutionCounts(); });
      solHint.append(alertBox("info", `${needArt.map(s => s.short).join(", ")} ${needArt.length === 1 ? "comes" : "come"} from “Workload artifacts”. `, add));
    }
    if (sel.licences.includes("avi") && sel.solutions.includes("avi") && sel.kinds.includes("install") && autoCb.checked)
      solHint.append(alertBox("info", "Avi Load Balancer is not part of “only what the VCF Installer needs”. Untick that option to list it."));
  }
  function drawSolutions() {
    clear(solBox);
    const wrap = h("div", { class: "choices sol" });
    ((state.solcat || {}).solutions || []).forEach(s => {
      const st = solState(s.key); const allowed = st === "ok" || st === "partly";
      const inp = h("input", { type: "checkbox", checked: allowed && sel.solutions.includes(s.key), disabled: !allowed });
      const cnt = h("span", { class: "solcount small-text" }); solCounts[s.key] = cnt;
      const note = !allowed ? h("span", { class: "badge muted-badge" }, st) : st === "partly" ? h("span", { class: "small-text muted" }, "Partly in your licence — the rest is hidden") : null;
      const c = h("label", { class: "choice" + (inp.checked ? " on" : "") + (allowed ? "" : " off") }, inp, h("b", {}, s.title), h("span", {}, s.text), note, cnt);
      inp.addEventListener("change", () => {
        sel.solutions = inp.checked ? [...new Set([...sel.solutions, s.key])] : sel.solutions.filter(x => x !== s.key);
        c.classList.toggle("on", inp.checked); persist(); drawLists(); updateSummary();
      });
      wrap.append(c);
    });
    const quick = (label, fn) => { const b = h("button", { class: "btn small ghost" }, label);
      b.addEventListener("click", () => { sel.solutions = fn(); persist(); drawSolutions(); drawLists(); updateSummary(); }); return b; };
    const all = () => ((state.solcat || {}).solutions || []).map(s => s.key);
    solBox.append(h("div", { class: "row" },
      quick("Everything in my licence", all),
      quick("Without Kubernetes releases", () => all().filter(k => k !== "vkr")),
      quick("Only what the platform needs", () => ["platform", "operations", "other"])), wrap, solHint);
    drawSolutionCounts();
  }
  loadSolutions().then(() => { drawLicences(); drawSolutions(); });
  autoCb.addEventListener("change", () => { persist(); drawSolutionCounts(); });
  const kindsBox = h("div");
  function redrawKinds() {
    clear(kindsBox).append(choiceCards("kinds", KINDS, sel.kinds, (v) => { sel.kinds = v; persist(); refreshShape(); esxOpts.hidden = !v.includes("esx"); drawSolutionCounts(); }, { multi: true }));
    esxOpts.hidden = !sel.kinds.includes("esx");
  }
  m.append(
    card(h("h2", {}, "1. Tick what you need"),
      kindsBox, esxOpts),
    card(h("h2", {}, "2. Your licence"),
      h("p", { class: "muted" }, "What your Broadcom activation code is entitled to. Packages outside it are not listed."), licBox),
    card(h("h2", {}, "3. Solutions to download"),
      h("p", { class: "muted" }, "Within your licence, tick what you actually use. Only those packages are listed, counted and downloaded."),
      solBox),
    card(h("h2", {}, "4. Versions"), productRow, autoRow, h("div", { class: "row" }, showBtn),
      h("p", { class: "muted small-text", hidden: needsList() || null }, "ESX patches and metadata don't need a version.")),
    lists, summary, footer({ back: "folder", primary: dlBtn }));
  redrawKinds();
  refreshShape();
}

// ================================================================== generic job progress
function jobPanel(jid, { title, onDone, transfer = false } = {}) {
  const pctEl = h("span", { class: "pct" }, ""); const stEl = h("span", { class: "badge" });
  const bar = h("div", { class: "progress indeterminate" }, h("div"));
  const act = h("div", { class: "activity" }, "Starting…");
  const elapsed = h("span", { class: "muted small-text" });
  const result = h("div"); const pre = h("pre", { class: "out tall" });
  const cancel = h("button", { class: "btn danger small" }, "Cancel");
  cancel.addEventListener("click", async () => { if (confirm("Cancel this job? Files already written are kept.")) { await api("POST", `/api/jobs/${jid}/cancel`); toast("Cancel requested"); } });
  const titleEl = h("h2", { style: "margin:0" }, title || "Working");
  const xfer = h("div", { class: "xfer", hidden: true });
  let xferPrev = null, xferRate = null;
  async function xferTick(final = false) {
    try {
      const t = await api("GET", `/api/jobs/${jid}/transfer`);
      if (xferPrev && t.now > xferPrev.now) {
        const r = Math.max(0, (t.done_bytes - xferPrev.done) / (t.now - xferPrev.now));
        xferRate = xferRate === null ? r : 0.7 * xferRate + 0.3 * r;          // smoothed speed
      }
      xferPrev = { done: t.done_bytes, now: t.now };
      const parts = [];
      parts.push(h("b", {}, fmtBytes(t.done_bytes)), t.expected_bytes ? ` of about ${fmtBytes(t.expected_bytes)} downloaded` : " downloaded");
      if (!final && xferRate > 1024) {
        parts.push(` · ${fmtBytes(xferRate)}/s`);
        if (t.expected_bytes && t.expected_bytes > t.done_bytes) {
          const s = (t.expected_bytes - t.done_bytes) / xferRate;
          parts.push(` · about ${s >= 3600 ? Math.floor(s / 3600) + " h " : ""}${Math.max(1, Math.round(s % 3600 / 60))} min left`);
        }
      }
      parts.push(h("span", { class: "muted" }, ` · ${fmtBytes(t.free_bytes)} free on disk`));
      clear(xfer).append(...parts); xfer.hidden = false;
      if (t.expected_bytes && t.free_bytes < Math.max(0, t.expected_bytes - t.done_bytes) && !final) {
        xfer.append(h("div", { class: "err-text" }, "⚠ The rest of the download will not fit on the disk."));
      }
    } catch (_) { /* no size info for this job */ }
  }
  if (transfer) { xferTick(); state.pollers.push(setInterval(xferTick, 6000)); }
  const box = h("div", { class: "card focus" },
    h("div", { class: "row center", style: "justify-content:space-between" }, titleEl, stEl),
    h("div", { class: "bigstat" }, pctEl, elapsed), bar, xfer, act, h("div", { class: "row" }, cancel), result,
    h("details", { class: "raw" }, h("summary", {}, "Show details (log)"), pre));
  let offset = 0;
  async function tick() {
    try {
      const s = await api("GET", `/api/jobs/${jid}`);
      const lg = await api("GET", `/api/jobs/${jid}/log?offset=${offset}`);
      if (lg.data) { pre.append(lg.data); offset = lg.next_offset; pre.scrollTop = pre.scrollHeight; }
      const text = pre.textContent;
      const pcts = [...text.matchAll(/(\d{1,3}(?:\.\d+)?)\s?%/g)];
      const lines = text.split(/\r?\n|\r/).map(x => x.trim()).filter(x => x && !/^[$#] /.test(x) && !/^\*+/.test(x) && !/^-----/.test(x) && !/^[A-Za-z0-9+/=]{40,}$/.test(x));
      if (lines.length) act.textContent = lines[lines.length - 1];
      const step = [...text.matchAll(/===== (Step \d+ of \d+)/g)].pop();
      if (step) titleEl.textContent = `${title || "Working"} — ${step[1]}`;
      const running = s.state === "running" || s.state === "starting";
      stEl.className = "badge " + s.state;
      stEl.textContent = { running: "Running", starting: "Starting", succeeded: "Done", failed: "Failed", cancelled: "Cancelled", lost: "Interrupted" }[s.state] || s.state;
      if (pcts.length) { bar.classList.remove("indeterminate"); const p = Math.min(100, parseFloat(pcts[pcts.length - 1][1])); bar.firstChild.style.width = p + "%"; pctEl.textContent = Math.round(p) + "%"; }
      const begin = s.started ? Date.parse(s.started) : Date.now();
      const end = s.finished ? Date.parse(s.finished) : Date.now();
      const secs = Math.max(0, Math.round((end - begin) / 1000));
      elapsed.textContent = isNaN(secs) ? "" : (running ? "running for " : "took ") + (secs >= 3600 ? `${Math.floor(secs / 3600)} h ` : "") + (secs >= 60 ? `${Math.floor(secs % 3600 / 60)} min ` : "") + `${secs % 60} s`;
      cancel.hidden = !running;
      if (!running) {
        stopPollers();
        bar.classList.remove("indeterminate");
        if (s.state === "succeeded") { bar.firstChild.style.width = "100%"; pctEl.textContent = "100%"; }
        if (s.licensing_missing && s.licensing_missing.length) result.append(licensingCard(s.licensing_missing));
        if (s.unavailable && s.unavailable.length) result.append(unavailableCard(s.unavailable));
        if (s.state === "failed" && s.failed_packages && s.failed_packages.length) result.append(packagesCard(s.failed_packages));
        if (s.state === "failed" && s.failed_steps && s.failed_steps.length && !(s.failed_packages && s.failed_packages.length))
          result.append(alertBox("warn", h("b", { class: "t" }, `Part ${s.failed_steps.join(", ")} did not run or did not finish`),
            "Older Wizard versions stopped the whole job at the first failing part. Start those parts again from Choose downloads — what is already on disk is skipped."));
        if (s.state !== "succeeded") result.append(hintBox(s.hint || { title: s.state === "cancelled" ? "Cancelled" : "This did not finish",
          fix: "Open the log below to see what happened, fix the cause and try again." }, null));
        if (transfer) xferTick(true);
        if (onDone) onDone(s, text, result);
      }
    } catch (e) { stopPollers(); toast(e.message, true); }
  }
  tick().then(() => { if (!cancel.hidden) state.pollers.push(setInterval(tick, 2000)); });
  return box;
}
// Packages Broadcom does not license to this activation code: not an error, shown as "Licensing Missing"
function pkgRows(list, badge) {
  return h("div", { class: "table-wrap" }, h("table", { class: "data" },
    h("thead", {}, h("tr", {}, h("th", {}, "Package"), h("th", {}, "Component"), h("th", {}, "Version"), h("th", {}, "Type"), h("th", {}, ""))),
    h("tbody", {}, list.map(p => h("tr", { title: p.id || "" }, h("td", {}, p.name || p.component), h("td", { class: "muted small-text" }, p.component),
      h("td", {}, p.version), h("td", { class: "muted" }, p.type || ""), h("td", {}, badge()))))));
}
function licensingCard(list) {
  return h("div", { class: "alert warn" },
    h("b", { class: "t" }, `Licensing Missing — ${list.length} package${list.length === 1 ? "" : "s"}`),
    h("p", {}, "Broadcom did not give these to your activation code (entitlement not included in your licence). This is not a download error: everything else was downloaded. ",
      "To get them, add the entitlement to your Broadcom account (or use an activation code that has it) and download them again."),
    pkgRows(list, () => h("span", { class: "badge nolicense" }, "Licensing Missing")));
}
function unavailableCard(list) {
  return h("div", { class: "alert info" },
    h("b", { class: "t" }, `Not published by Broadcom — ${list.length} package${list.length === 1 ? "" : "s"}`),
    h("p", {}, "Broadcom's registry answered MANIFEST_UNKNOWN: the image listed in the release is not there (not published yet, or moved). ",
      "This is not a licence refusal and nothing on this server can fix it. Try again later; if it persists, open a Broadcom support case."),
    pkgRows(list, () => h("span", { class: "badge unavailable" }, "Not published")));
}
function packagesCard(list) {
  return h("div", { class: "alert err" }, h("b", { class: "t" }, `Failed — ${list.length} package${list.length === 1 ? "" : "s"}`),
    h("p", {}, "These failed for another reason (not licensing). Open the log below for the cause."),
    pkgRows(list, () => h("span", { class: "badge failed" }, "Failed")));
}
async function pickJob(key, prefix) {
  let jobs = [];
  try { jobs = (await api("GET", "/api/jobs")).jobs; } catch (_) {}
  const mine = jobs.filter(j => prefix.test(j.key || ""));
  const id = state.ui[key] && jobs.some(j => j.id === state.ui[key]) ? state.ui[key] : (mine[0] && mine[0].id);
  return { id, job: jobs.find(j => j.id === id), others: mine.filter(j => j.id !== id) };
}
function historyBox(others, key) {
  if (!others.length) return null;
  return more(`Earlier runs (${others.length})`, jobsTable(others, (jid) => { saveUi({ [key]: jid }); route(); }));
}

// ================================================================== download: progress
async function viewProgress() {
  const m = page("progress", "Download progress", "Downloads run on the server — you can close this page and come back later.");
  const { id, job, others } = await pickJob("job_download", /download|binaries|artifacts|esx|metadata/);
  if (!id) { m.append(card(h("p", {}, "Nothing is downloading yet.")), footer({ back: "choose", primary: nextBtn("Choose downloads →", "choose") })); return; }
  const after = h("div");
  m.append(jobPanel(id, { title: job ? job.title : "Download", transfer: !!(job && job.store), onDone: (s, _t, result) => {
    if (s.state === "succeeded") result.prepend(alertBox("ok", h("b", { class: "t" }, "✓ Download complete"), `Saved in ${settings().depot_store || "the download folder"}.`,
      s.done_with_notes ? ` ${[s.licensing_missing.length ? `${s.licensing_missing.length} Licensing Missing` : "", s.unavailable.length ? `${s.unavailable.length} not published by Broadcom` : ""].filter(Boolean).join(", ")} — see below. Nothing to fix on this server.` : ""));
    state.inventory = null;
    clear(after).append(footer({ back: "choose",
      secondary: h("button", { class: "btn ghost", onclick: () => go("choose") }, s.state === "succeeded" ? "Download more" : "Try again"),
      primary: s.state === "succeeded" ? h("button", { class: "btn big", onclick: () => { setMode("export"); go("export"); } }, "Export as a zip →") : null }));
  } }), after, historyBox(others, "job_download"));
}

// ================================================================== export
async function viewExport() {
  const s = S(); const ex = settings().export || {};
  const m = page("export", "Export the depot as a zip",
    "Packs the folder into one .zip you can carry into the air-gapped site (USB disk, scp, …). On the other side, choose “Set up an offline repository”.");
  const src = h("input", { value: ex.source || settings().depot_store || "/var/www/html" });
  const srcPicker = folderPicker(src, { dirsOnly: true });
  const dest = h("input", { value: ex.dest || `/home/${s.username}/vcf-depot-${today()}.zip` });
  const destDir = h("input", { hidden: true });
  const destPicker = folderPicker(destDir, { dirsOnly: true, onChange: (d) => { const name = (dest.value.split("/").pop() || `vcf-depot-${today()}.zip`); dest.value = d.replace(/\/$/, "") + "/" + name; space.setPath(dirOfDest()); } });   // only called on click, after space exists
  const withApache = h("input", { type: "checkbox", checked: ex.include_apache !== false });
  const withTool = h("input", { type: "checkbox", checked: !!ex.include_tool });
  const withSetup = h("input", { type: "checkbox", checked: ex.include_setup !== false });
  const toolInfo = h("span", { class: "muted small-text" }, "Adds the VCF Download Tool (about 500 MB) so it can be used on the other side too. It is not unpacked into the depot.");
  const t = S().tool;
  if (t && (t.root || t.folder)) toolInfo.textContent = `Adds the VCF Download Tool ${t.version || ""} from ${t.root || t.folder} (about 500 MB; the original .tar.gz when it is there). On the other side the setup script can unpack it with --tool-dir. It is not put into the depot.`;
  else { withTool.disabled = true; withTool.checked = false; toolInfo.textContent = "Set up the VCF Download Tool on this server first (Download → Download tool)."; }
  const dirOfDest = () => dest.value.trim().replace(/\/[^/]*$/, "") || "/";
  const space = storageWidget(dirOfDest());
  dest.addEventListener("input", () => space.setPath(dirOfDest()));
  const info = h("div");
  async function sizes() {
    clear(info);
    try {
      const u = await api("GET", "/api/depot/usage?store_path=" + encodeURIComponent(src.value.trim()));
      if (!u.exists) return info.append(alertBox("warn", "This folder does not exist on the server."));
      info.append(h("div", { class: "stats" }, h("div", { class: "stat" }, h("b", {}, fmtKB(u.total_kb)), h("span", {}, "to export"))),
        alertBox("info", "The zip needs about the same free space where you save it. Files are stored as-is (VCF binaries are already compressed), so exporting is as fast as your disk."));
    } catch (e) { info.append(alertBox("err", e.message)); }
  }
  src.addEventListener("change", sizes);
  const start = h("button", { class: "btn big" }, "Create the zip");
  start.addEventListener("click", () => quiet(busy(start, async () => {
    if (!/\.zip$/i.test(dest.value.trim())) throw new Error("The file name must end with .zip");
    const opts = { source: src.value.trim(), dest: dest.value.trim(), include_apache: withApache.checked, include_tool: withTool.checked, include_setup: withSetup.checked };
    const r = await api("POST", "/api/export/start", opts);
    state.session.settings.export = opts;
    saveUi({ job_export: r.job_id }); go("exportrun");
  }, "Starting…")));
  m.append(card(h("div", { class: "row" }, field("Folder to export", src, "Usually your download folder, e.g. /var/www/html"), srcPicker.button), srcPicker.box, info),
    space,
    card(h("div", { class: "row" }, field("Save the zip as", dest, "On this server"), destPicker.button), destPicker.box,
      h("label", { class: "check" }, withApache, h("span", {}, h("b", {}, "Include Apache for an offline install"), h("br"),
        h("span", { class: "muted small-text" }, "Adds the Apache packages (about 50 MB) so the air-gapped server can install the web server without internet. Works when both servers run the same Ubuntu/Debian release."))),
      h("label", { class: "check" }, withTool, h("span", {}, h("b", {}, "Include the VCF Download Tool"), h("br"), toolInfo)),
      h("label", { class: "check" }, withSetup, h("span", {}, h("b", {}, "Include a setup script (.sh) to deploy without the Wizard"), h("br"),
        h("span", { class: "muted small-text" }, "Saves ", h("code", {}, "…-setup.sh"), " next to the zip (and a copy inside it). On the air-gapped server run ", h("code", {}, "sudo bash vcf-depot-…-setup.sh"),
          " next to the zip: it installs Apache and publishes the depot — same steps as “Set up an offline repository”, no Wizard needed.")))),
    footer({ back: "server", primary: start }));
  sizes();
}
async function viewExportRun() {
  const m = page("exportrun", "Creating the zip", "This runs on the server — you can close this page and come back later.");
  const { id, job, others } = await pickJob("job_export", /^export$/);
  if (!id) { m.append(card(h("p", {}, "No export yet.")), footer({ back: "export", primary: nextBtn("Choose what to export →", "export") })); return; }
  const after = h("div");
  m.append(jobPanel(id, { title: job ? job.title : "Export", onDone: (s, text, result) => {
    const zp = (text.match(/EXPORT_ZIP=(.+)/) || [])[1] || (job && job.zip);
    const sh = (text.match(/SETUP_SH=(.+)/) || [])[1];
    const shName = sh ? sh.split("/").pop() : "";
    const bytes = +((text.match(/EXPORT_BYTES=(\d+)/) || [])[1] || 0);
    if (s.state === "succeeded" && zp) {
      result.append(h("div", { class: "card ok" }, h("div", { class: "card-title" }, h("span", { class: "tick" }, "✓"), "Your zip is ready"),
        h("dl", { class: "kv" }, h("dt", {}, "File"), h("dd", { class: "mono" }, zp, " ", h("button", { class: "btn small ghost", onclick: () => copy(zp) }, "Copy")),
          h("dt", {}, "Size"), h("dd", {}, fmtBytes(bytes)),
          sh ? h("dt", {}, "Setup script") : null, sh ? h("dd", { class: "mono" }, sh) : null),
        h("div", { class: "row" }, h("a", { class: "btn ghost", href: "/api/fs/download?path=" + encodeURIComponent(zp) }, "Download the zip"),
          sh ? h("a", { class: "btn ghost", href: "/api/fs/download?path=" + encodeURIComponent(sh) }, "Download the setup script") : null),
        h("p", { class: "muted small-text" }, "For large depots, copying straight from the server is faster: ", h("code", {}, `scp ${S().username}@${S().host}:${zp}${sh ? " " + S().username + "@" + S().host + ":" + sh : ""} .`)),
        h("h3", {}, "Next, on the air-gapped side"),
        sh ? h("p", {}, h("b", {}, "With the Wizard"), " or ", h("b", {}, "without it"), ":") : null,
        h("ol", { class: "steps" }, h("li", {}, "Copy the zip", sh ? " and the setup script" : "", " to the air-gapped server (same folder)."),
          h("li", {}, "Open this wizard, choose ", h("b", {}, "Set up an offline repository"), " and pick that server",
            sh ? h("span", {}, " — or, on that server, run ", h("code", {}, `sudo bash ${shName}`), " and answer its questions (", h("code", {}, `bash ${shName} --help`), " lists the options for an unattended run).") : ".")))); 
    }
    clear(after).append(footer({ back: "export", primary: s.state === "succeeded" ? h("button", { class: "btn big", onclick: () => { setMode("repo"); go("server"); } }, "Set up the repository →") : null }));
  } }), after, historyBox(others, "job_export"));
}

// ================================================================== repo: source
async function viewSource() {
  const s = S(); const rs = state.ui.repo_source || {};
  const m = page("source", "Where are the depot files?", "The zip you exported on the download server — or a folder on this server that already holds the depot.");
  let kind = rs.kind || "zip";
  const body = h("div");
  m.append(card(h("h2", {}, "The depot files are…"), choiceCards("srckind", [
    { value: "zip", title: "A zip already on this server", text: "Copied with USB / scp — fastest for big depots" },
    { value: "upload", title: "A zip on this computer", text: "Upload it through the browser" },
    { value: "folder", title: "A folder on this server", text: "Already unpacked (e.g. downloads in /var/www/html)" },
  ], kind, (v) => { kind = v; draw(); }), body));
  const cont = h("button", { class: "btn big" }, "Continue →");
  m.append(footer({ back: "server", primary: cont }));
  let getValue = () => null;
  function draw() {
    clear(body);
    if (kind === "zip") {
      const zp = h("input", { placeholder: `/home/${s.username}/vcf-depot.zip`, value: rs.zip || "" });
      const pk = folderPicker(zp, { fileMatch: /\.zip$/i, fileOnly: true });
      body.append(h("div", { class: "row" }, field("Zip file on this server", zp, "Browse and click the .zip"), pk.button), pk.box);
      getValue = () => { if (!/^\/.*\.zip$/i.test(zp.value.trim())) throw new Error("Pick the .zip file"); return { kind, zip: zp.value.trim(), ready: true }; };
    } else if (kind === "upload") {
      const file = h("input", { type: "file", accept: ".zip,application/zip" });
      const dir = h("input", { value: `/home/${s.username}` });
      const pk = folderPicker(dir, { dirsOnly: true });
      const prog = h("div", { class: "progress", hidden: true }, h("div"));
      const status = h("div", { class: "muted small-text" });
      const up = h("button", { class: "btn" }, "Upload");
      let uploaded = rs.kind === "upload" && rs.zip ? rs.zip : null;
      if (uploaded) status.textContent = "Uploaded: " + uploaded;
      up.addEventListener("click", () => {
        const f = file.files[0];
        if (!f) return toast("Choose the .zip first", true);
        const xhr = new XMLHttpRequest();
        xhr.open("PUT", `/api/fs/upload-raw?dir=${encodeURIComponent(dir.value.trim())}&name=${encodeURIComponent(f.name.replace(/[^A-Za-z0-9._-]/g, "_"))}`);
        xhr.setRequestHeader("X-Wizard", "1");
        prog.hidden = false; up.disabled = true; const t0 = Date.now();
        xhr.upload.onprogress = (e) => { if (e.lengthComputable) { prog.firstChild.style.width = (100 * e.loaded / e.total) + "%";
          const rate = e.loaded / Math.max(1, (Date.now() - t0) / 1000); status.textContent = `${fmtBytes(e.loaded)} of ${fmtBytes(e.total)} · ${fmtBytes(rate)}/s`; } };
        xhr.onload = () => { up.disabled = false;
          if (xhr.status !== 200) { status.textContent = ""; return toast("Upload failed: " + xhr.responseText, true); }
          uploaded = JSON.parse(xhr.responseText).path; status.textContent = "✓ Uploaded: " + uploaded; toast("Upload complete"); };
        xhr.onerror = () => { up.disabled = false; toast("Upload failed", true); };
        xhr.send(f);
      });
      body.append(h("div", { class: "row" }, field("Zip on this computer", file), field("Save it in this server folder", dir), pk.button), pk.box, prog, status,
        h("div", { class: "row" }, up), alertBox("info", "Very large zips upload faster with scp or a USB disk — then choose “A zip already on this server”."));
      getValue = () => { if (!uploaded) throw new Error("Upload the zip first"); return { kind, zip: uploaded, ready: true }; };
    } else {
      const fd = h("input", { value: rs.folder || settings().depot_store || "/var/www/html" });
      const pk = folderPicker(fd, { dirsOnly: true });
      body.append(h("div", { class: "row" }, field("Depot folder on this server", fd, "Must contain PROD/…"), pk.button), pk.box);
      getValue = () => { if (!fd.value.trim().startsWith("/")) throw new Error("Pick the folder"); return { kind, folder: fd.value.trim(), ready: true }; };
    }
  }
  draw();
  cont.addEventListener("click", () => { try { saveUi({ repo_source: getValue() }); go("webserver"); } catch (e) { toast(e.message, true); } });
}

// ================================================================== repo: web server
async function viewWebServer() {
  const s = S(); const rs = state.ui.repo_source || {}; const rp = settings().repo || {};
  if (!state.env) { try { state.env = await api("GET", "/api/env"); } catch (_) {} }
  const ips = ((state.env && state.env.IPS) || "").trim().split(/\s+/).filter(Boolean);
  const m = page("webserver", "Set up the web server",
    "The wizard installs Apache, unpacks the depot into the web folder and protects it the way VCF expects.");
  const name = h("input", { value: rp.server_name || (state.env && state.env.HOSTNAME) || "" });
  const ip = h("input", { value: rp.ip || ips[0] || s.host });
  const web = h("input", { value: rs.kind === "folder" ? rs.folder : (rp.web_root || "/var/www/html") });
  const webSpace = storageWidget(web.value);
  const webPk = folderPicker(web, { dirsOnly: true, onChange: (v) => webSpace.setPath(v) });
  web.addEventListener("input", () => webSpace.setPath(web.value));
  let mode = rp.mode || "https-basic";
  const user = h("input", { value: rp.username || "vcfdepot" });
  const pw = h("input", { type: "password", autocomplete: "new-password", placeholder: "choose a password for VCF to use" });
  const needSudoPw = !(state.env && /nopasswd/i.test(state.env.SUDO || "")) && !s.sudo_password_in_memory;
  const sudo = h("input", { type: "password", autocomplete: "off", placeholder: "sudo password for " + s.username });
  const port = h("input", { type: "number", placeholder: "default", value: rp.port || "" });
  const cert = h("textarea", { placeholder: "CA-signed certificate chain (PEM)" });
  const key = h("textarea", { placeholder: "private key (PEM)" });
  const regen = h("input", { type: "checkbox" });
  const authBox = h("div", { class: "row", hidden: mode !== "https-basic" }, field("User name for VCF", user), field("Password for VCF", pw, "Stored on the server only as a hash"));
  const out = h("div");
  const body = (dry) => ({ server_name: name.value.trim(), ip: ip.value.trim(), web_root: web.value.trim(), mode,
    username: user.value.trim(), port: port.value ? +port.value : null, zip_path: rs.kind === "folder" ? null : rs.zip,
    basic_password: pw.value || null, sudo_password: sudo.value || null, cert_pem: cert.value.trim() || null,
    key_pem: key.value.trim() || null, regenerate_cert: regen.checked, dry_run: !!dry });
  const preview = h("button", { class: "btn ghost" }, "Show the setup script");
  preview.addEventListener("click", () => quiet(busy(preview, async () => {
    const r = await api("POST", "/api/repo/start", { ...body(true), basic_password: pw.value || "preview" });
    clear(out).append(h("details", { class: "raw", open: true }, h("summary", {}, "Setup script (runs with sudo)"), h("pre", { class: "out" }, r.script)));
  })));
  const dlSh = h("button", { class: "btn ghost" }, "Download as .sh");
  dlSh.title = "The same setup as a script to run yourself with sudo — e.g. on a server the Wizard cannot reach. Passwords and keys are not in it; it asks for them.";
  dlSh.addEventListener("click", () => quiet(busy(dlSh, async () => {
    const res = await fetch("/api/repo/script", { method: "POST", headers: { "Content-Type": "application/json", "X-Wizard": "1" }, body: JSON.stringify(body(true)) });
    if (!res.ok) { let msg = res.statusText; try { msg = (await res.json()).detail || msg; } catch (_) {} throw new Error(msg); }
    const url = URL.createObjectURL(await res.blob());
    const a = h("a", { href: url, download: "setup-offline-depot.sh" }); document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    clear(out).append(alertBox("info", h("b", { class: "t" }, "setup-offline-depot.sh downloaded"),
      "Copy it to the server", rs.kind === "folder" ? "" : " (same folder as the zip)", " and run ", h("code", {}, "sudo bash setup-offline-depot.sh"),
      ". It is filled in with this page; it asks for the password for VCF (or use ", h("code", {}, "--password-file"), "). ", h("code", {}, "--help"), " lists all options, ", h("code", {}, "--dry-run"), " shows the steps without changing anything."));
  })));
  const go1 = h("button", { class: "btn big" }, "Install & publish");
  go1.addEventListener("click", () => quiet(busy(go1, async () => {
    if (mode === "https-basic" && !pw.value) throw new Error("Choose a password for VCF");
    const r = await api("POST", "/api/repo/start", body(false));
    pw.value = sudo.value = "";
    state.session.settings.repo = { server_name: name.value.trim(), ip: ip.value.trim(), web_root: web.value.trim(), mode, username: user.value.trim(), url: r.url, applied: false };
    saveUi({ job_repo: r.job_id }); go("publish");
  }, "Starting…")));
  m.append(
    alertBox("info", h("b", { class: "t" }, "Depot files"), rs.kind === "folder" ? `Serve the folder ${rs.folder} as it is.` : `Unpack ${rs.zip} into the web folder below.`,
      " ", h("button", { class: "btn link small-text", onclick: () => go("source") }, "change")),
    card(h("div", { class: "row" }, field("Depot name (FQDN)", name, "VCF will use this name; it goes into the HTTPS certificate"), field("IP address", ip)),
      h("div", { class: "row" }, field("Web folder", web, "Where the depot is served from"), webPk.button), webPk.box,
      h("h3", {}, "How should VCF log in?"),
      choiceCards("dwmode", [
        { value: "https-basic", title: "HTTPS with user & password", text: "Recommended" },
        { value: "https", title: "HTTPS, no login", text: "Anyone on the network can read it" },
        { value: "http", title: "HTTP, no login", text: "Not encrypted — lab use only" },
      ], mode, (v) => { mode = v; authBox.hidden = v !== "https-basic"; }),
      authBox,
      needSudoPw ? field("Your sudo password on this server", sudo, "Needed to install Apache and write to the web folder. Not stored.") : null),
    webSpace,
    more("Use my own certificate or port",
      h("div", { class: "row" }, h("div", { class: "field small" }, h("label", {}, "Port"), port)),
      h("div", { class: "row" }, field("Certificate (PEM)", cert), field("Private key (PEM)", key)),
      h("label", { class: "check" }, regen, h("span", {}, "Create a new self-signed certificate"))),
    out, footer({ back: "source", secondary: h("span", { class: "row", style: "gap:8px" }, preview, dlSh), primary: go1 }));
}

// ================================================================== repo: publish
async function viewPublish() {
  const m = page("publish", "Publishing the offline depot", "Installing Apache, unpacking the depot and configuring HTTPS. This runs on the server — you can close this page.");
  const { id, job, others } = await pickJob("job_repo", /^repo$/);
  if (!id) { m.append(card(h("p", {}, "Not started yet.")), footer({ back: "webserver", primary: nextBtn("Set up the web server →", "webserver") })); return; }
  const after = h("div");
  m.append(jobPanel(id, { title: job ? job.title : "Publish", onDone: async (s, _text, result) => {
    if (s.state !== "succeeded") { clear(after).append(footer({ back: "webserver" })); return; }
    let r = {};
    try { r = await api("GET", `/api/repo/result/${id}`); } catch (_) {}
    state.session.settings.repo = { ...(settings().repo || {}), applied: true }; renderStepper("publish");
    const dlCert = r.certificate_pem ? h("button", { class: "btn ghost small", onclick: () => {
      const a = h("a", { href: URL.createObjectURL(new Blob([r.certificate_pem], { type: "application/x-pem-file" })), download: "vcf-offline-depot.crt" }); a.click(); } }, "Download certificate") : null;
    const rp = settings().repo || {};
    result.append(h("div", { class: "card ok" }, h("div", { class: "card-title" }, h("span", { class: "tick" }, "✓"), "Your offline depot is online"),
      h("dl", { class: "kv" }, h("dt", {}, "Depot URL"), h("dd", {}, r.url || rp.url, " ", h("button", { class: "btn small ghost", onclick: () => copy(r.url || rp.url) }, "Copy")),
        rp.mode === "https-basic" ? [h("dt", {}, "User name"), h("dd", {}, rp.username), h("dt", {}, "Password"), h("dd", {}, "the one you chose")] : null,
        r.certificate_sha256 ? [h("dt", {}, "Certificate SHA-256"), h("dd", { class: "mono small-text" }, r.certificate_sha256)] : null,
        r.check ? [h("dt", {}, "Self-test"), h("dd", {}, r.check.got === r.check.expected ? h("span", { class: "badge ok" }, `✓ HTTP ${r.check.got}`) : h("span", { class: "badge failed" }, `HTTP ${r.check.got} (expected ${r.check.expected})`))] : null),
      dlCert,
      h("h3", {}, "Now point VCF at it"),
      h("ol", { class: "steps" },
        h("li", {}, h("b", {}, "VCF Installer: "), "Depot Settings and Binary Management → Offline Depot → Configure."),
        h("li", {}, h("b", {}, "VCF Operations 9.x: "), "Fleet Management → Lifecycle → VCF Management → Depot Configuration → Offline Depot."),
        h("li", {}, h("b", {}, "SDDC Manager 5.2: "), "Administration → Online Depot → Offline Depot."),
        h("li", {}, "Using the self-signed certificate? Import it into the VCF appliance's trust store first."))));
    clear(after).append(footer({ back: "webserver" }));
  } }), after, historyBox(others, "job_repo"));
}

// ================================================================== shared widgets
function jobsTable(jobs, onOpen) {
  const tb = h("tbody");
  jobs.forEach(j => tb.append(h("tr", { style: "cursor:pointer", onclick: () => onOpen(j.id) },
    h("td", {}, h("span", { class: "badge " + j.state }, j.state)), h("td", {}, j.title), h("td", { class: "muted" }, new Date(j.created * 1000).toLocaleString()))));
  return h("div", { class: "table-wrap" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, h("th", {}, "State"), h("th", {}, "Job"), h("th", {}, "Started"))), tb));
}
function catalogCmd(key) {
  for (const cmds of Object.values(state.meta.catalog)) for (const c of cmds) if (c.key === key) return c;
  return null;
}
function inputFor(opt, value) {
  const id = "opt-" + opt.name;
  if (opt.kind === "flag") return h("label", { class: "check" }, h("input", { type: "checkbox", id, "data-opt": opt.name, checked: !!value }), "--" + opt.name);
  if (opt.kind === "enum") return h("select", { id, "data-opt": opt.name }, h("option", { value: "" }, "— any —"), opt.choices.map(c => h("option", { value: c, selected: value === c ? "selected" : null }, c)));
  if (opt.kind === "secret") return h("input", { id, type: "password", "data-opt": opt.name, autocomplete: "off", placeholder: opt.name.startsWith("depot-download") ? "(uses the saved activation code)" : "kept in memory only" });
  if (opt.kind === "multi") return h("input", { id, "data-opt": opt.name, placeholder: "comma separated", value: value || "" });
  return h("input", { id, "data-opt": opt.name, placeholder: opt.placeholder || "", value: value || "" });
}
function optionForm(options, defaults = {}) {
  const groups = {};
  for (const o of options) (groups[o.group] = groups[o.group] || []).push(o);
  const wrap = h("div", { class: "optform" });
  for (const [g, opts] of Object.entries(groups)) {
    const grid = h("div", { class: "grid" });
    for (const o of opts) {
      const inp = inputFor(o, defaults[o.name]);
      if (o.kind === "flag") grid.append(h("div", { class: "field" }, inp, h("div", { class: "hint" }, o.help)));
      else grid.append(field(`--${o.name}${o.short ? " / " + o.short : ""}${o.required ? " *" : ""}`, inp, o.help));
    }
    wrap.append(h("fieldset", {}, h("legend", {}, g), grid));
  }
  return wrap;
}
function collect(root) {
  const v = {};
  root.querySelectorAll("[data-opt]").forEach(el => {
    const n = el.dataset.opt;
    if (el.type === "checkbox") { if (el.checked) v[n] = true; }
    else if (el.value.trim() !== "") v[n] = el.value.trim();
  });
  return v;
}
function renderTable(table, { selectable = false, idCol = null, onSelect, preselect = [], rowClass = null, extraCol = null } = {}) {
  if (!table || !table.rows || !table.rows.length) return null;
  const rows = table.rows.slice(); let sortCol = null, asc = true;
  const selected = new Set(preselect);
  const filter = h("input", { placeholder: "Filter…", class: "filter", "aria-label": "Filter rows" });
  const tbody = h("tbody");
  const count = h("span", { class: "muted small-text" });
  const idKey = idCol || table.columns.find(c => /^(bundle\s*)?id$/i.test(c)) || table.columns.find(c => /id/i.test(c));
  const visible = () => { const f = filter.value.toLowerCase(); return rows.filter(r => !f || Object.values(r).join(" ").toLowerCase().includes(f)); };
  const summary = () => `${visible().length} of ${rows.length}` + (selectable ? ` · ${selected.size} selected` : "");
  // show ID last: people scan the component name first
  const cols = idKey ? [...table.columns.filter(c => c !== idKey), idKey] : table.columns;
  function draw() {
    clear(tbody);
    const shown = visible();
    if (sortCol) shown.sort((a, b) => (a[sortCol] || "").localeCompare(b[sortCol] || "", undefined, { numeric: true }) * (asc ? 1 : -1));
    for (const r of shown) {
      const id = idKey ? r[idKey] : null;
      const extra = rowClass ? rowClass(r) : "";
      const tr = h("tr", { class: [selected.has(id) ? "sel" : "", extra].join(" ") });
      if (selectable) {
        const cb = h("input", { type: "checkbox", checked: selected.has(id), disabled: !id, "aria-label": "select " + (id || "") });
        cb.addEventListener("change", () => { cb.checked ? selected.add(id) : selected.delete(id); tr.classList.toggle("sel", cb.checked); count.textContent = summary(); onSelect && onSelect([...selected]); });
        tr.append(h("td", {}, cb));
      }
      if (extraCol) tr.append(h("td", {}, extraCol.cell(r)));
      cols.forEach(c => tr.append(h("td", { class: c === idKey ? "mono small-text muted" : null }, r[c] || "")));
      tbody.append(tr);
    }
    count.textContent = summary();
  }
  const all = h("input", { type: "checkbox", title: "Select all", "aria-label": "Select all", checked: selectable && preselect.length === rows.length });
  all.addEventListener("change", () => {
    visible().forEach(r => { const id = idKey ? r[idKey] : null; if (!id) return; all.checked ? selected.add(id) : selected.delete(id); });
    draw(); onSelect && onSelect([...selected]);
  });
  const headRow = h("tr", {}, selectable ? h("th", {}, all) : null, extraCol ? h("th", {}, extraCol.title) : null,
    cols.map(c => h("th", { onclick: () => { asc = sortCol === c ? !asc : true; sortCol = c; draw(); } }, c + " ⇅")));
  filter.addEventListener("input", draw);
  draw();
  return h("div", {}, h("div", { class: "row center", style: "margin-bottom:8px" }, filter, count),
    h("div", { class: "table-wrap" }, h("table", { class: "data" }, h("thead", {}, headRow), tbody)));
}
function renderResult(res, target) {
  clear(target);
  if (res.job_id) {
    target.append(alertBox("ok", "Started in the background on the server. ", h("a", { href: "#x/jobs" }, "See the job list →")), h("div", { class: "cmdline" }, res.display));
    return;
  }
  target.append(h("div", { class: "row center" }, h("span", { class: "badge " + (res.rc === 0 ? "ok" : "failed") }, res.rc === 0 ? "OK" : `exit ${res.rc}`),
    res.seconds !== undefined ? h("span", { class: "muted small-text" }, `${res.seconds}s`) : null));
  if (res.rc && res.hint) target.append(hintBox(res.hint, null));
  if (res.display) target.append(h("div", { class: "cmdline" }, res.display));
  const t = renderTable(res.table);
  if (t) target.append(h("h3", {}, "Result"), t);
  target.append(h("details", { class: "raw", open: !t }, h("summary", {}, "Tool output"), h("pre", { class: "out" }, res.output || "(no output)")));
}
// folder picker (browse + new folder), bound to a text input. fileMatch: files that may be picked (others hidden)
function folderPicker(input, { dirsOnly = false, onChange = null, fileMatch = null, fileOnly = false } = {}) {
  const box = h("div", { class: "picker", hidden: true });
  let cwd = null;
  const join = (a, b) => (a.replace(/\/$/, "") + "/" + b).replace(/^\/\//, "/");
  const set = (v) => { input.value = v; if (onChange) onChange(v); };
  async function open(path) {
    let p = path || input.value.trim() || "~", r = null;
    if (!path && /\.[A-Za-z0-9]+$/.test(p) && !p.endsWith("/")) p = p.replace(/\/[^/]+$/, "") || "/";
    for (let i = 0; i < 12 && !r; i++) {
      try { r = await api("GET", "/api/tool/browse?path=" + encodeURIComponent(p)); }
      catch (e) { if (path || p === "/" || p === "~" || !p.startsWith("/")) throw e; p = p.replace(/\/[^/]+\/?$/, "") || "/"; }
    }
    cwd = r.path; if (!fileOnly) set(r.path); box.hidden = false; render(r.entries);
  }
  function render(entries) {
    const list = h("div", { class: "browse" });
    list.append(h("div", { onclick: () => open(cwd.replace(/\/[^/]+\/?$/, "") || "/").catch(e => toast(e.message, true)) }, "⬆ .."));
    entries.filter(e => e.endsWith("/") || (!dirsOnly && (!fileMatch || fileMatch.test(e)))).forEach(e => {
      const pick = fileMatch && fileMatch.test(e);
      const row = h("div", { class: pick ? "archive" : null }, (e.endsWith("/") ? "📁 " : pick ? "📦 " : "📄 ") + e);
      row.addEventListener("click", () => {
        if (e.endsWith("/")) return open(join(cwd, e.slice(0, -1))).catch(x => toast(x.message, true));
        list.querySelectorAll(".selected").forEach(x => x.classList.remove("selected"));
        row.classList.add("selected"); set(join(cwd, e));
      });
      list.append(row);
    });
    const form = h("div", { class: "row newdir", hidden: true });
    const name = h("input", { placeholder: "new folder name", maxlength: "255", autocomplete: "off" });
    const create = h("button", { class: "btn small" }, "Create");
    const cancel = h("button", { class: "btn ghost small", onclick: () => { form.hidden = true; } }, "Cancel");
    const doCreate = () => quiet(busy(create, async () => {
      const r = await api("POST", "/api/fs/mkdir", { parent: cwd, name: name.value.trim() });
      toast("Created " + r.path); await open(r.path);
    }));
    create.addEventListener("click", doCreate);
    name.addEventListener("keydown", (ev) => { if (ev.key === "Enter") doCreate(); if (ev.key === "Escape") form.hidden = true; });
    form.append(name, create, cancel);
    const newBtn = h("button", { class: "btn ghost small", onclick: () => { form.hidden = false; name.value = ""; name.focus(); } }, "+ New folder");
    const useBtn = dirsOnly ? null : h("button", { class: "btn ghost small", onclick: () => set(cwd) }, "Use this folder");
    const closeBtn = h("button", { class: "btn ghost small", onclick: () => { box.hidden = true; } }, "Close");
    clear(box).append(h("div", { class: "picker-bar" }, h("code", {}, cwd), fileOnly ? null : useBtn, newBtn, closeBtn), form, list);
  }
  const button = h("button", { class: "btn ghost", onclick: () => open().catch(e => toast(e.message, true)) }, "Browse…");
  return { button, box, open };
}

// ================================================================== server storage (free space, expand disk)
const pct = (a, b) => b ? Math.min(100, Math.round(100 * a / b)) : 0;
const needSudoPw = () => !(state.env && /nopasswd/i.test(state.env.SUDO || "")) && !S().sudo_password_in_memory;
function usageBar(used, size) {
  const bar = h("div", { class: "progress" }, h("div")); bar.firstChild.style.width = pct(used, size) + "%";
  if (pct(used, size) >= 90) bar.firstChild.style.background = "#c62f3b";
  return bar;
}
async function expandFs(f, sudoInput, onDone) {
  const plan = f.plan.map(s => "  " + s.cmd.join(" ")).join("\n");
  if (!confirm(`Grow ${f.mount} by about ${fmtBytes(f.expandable)}?\n\nThis runs online (no reboot, no data moved):\n${plan}\n\nTip: take a VM snapshot first if this server matters.`)) return;
  const r = await api("POST", "/api/system/storage/expand", { mount: f.mount, sudo_password: (sudoInput && sudoInput.value) || null });
  if (sudoInput) sudoInput.value = "";
  const nf = (r.storage.filesystems || []).find(x => x.mount === f.mount);
  if (r.rc === 0) toast(`✓ ${f.mount} now has ${nf ? fmtBytes(nf.avail) : "more"} free`);
  else toast("Expanding failed — see the details", true);
  onDone(r);
}
/** Compact "disk space for <path>" card with Refresh + Expand, used on the folder / export / web server steps. */
function storageWidget(path) {
  const box = h("div");
  let timer;
  box.setPath = (p) => { p = (p || "").trim(); if (!p.startsWith("/") || p === path) return; path = p; clearTimeout(timer); timer = setTimeout(load, 500); };
  async function load() {
    clear(box).append(h("p", { class: "muted small-text" }, h("span", { class: "spinner" }), " Checking disk space…"));
    let rep;
    try { rep = await api("GET", "/api/system/storage?paths=" + encodeURIComponent(path)); }
    catch (e) { clear(box).append(alertBox("err", e.message)); return; }
    const mount = rep.paths[path] || "/";
    const f = rep.filesystems.find(x => x.mount === mount);
    if (!f) {
      const t = (rep.path_types || {})[path];
      clear(box).append(alertBox("warn", h("b", { class: "t" }, `${path} is on ${mount}${t ? " (" + t + ")" : ""}`),
        t === "tmpfs" ? "That is a temporary in-memory folder: it is emptied on reboot and is not on a disk. Pick a folder such as /var/www/html."
          : "That is not a local disk partition, so the wizard cannot show or expand its disk space."));
      return;
    }
    const sudo = h("input", { type: "password", autocomplete: "off", placeholder: "sudo password" });
    const refresh = h("button", { class: "btn ghost small" }, "↻ Refresh");
    refresh.addEventListener("click", () => quiet(busy(refresh, load, "Refreshing…")));
    const grow = f.expandable > 0 && !f.blocked;
    const ex = h("button", { class: "btn small" }, `Expand to use +${fmtBytes(f.expandable || 0)}`);
    const out = h("div");
    ex.addEventListener("click", () => quiet(busy(ex, () => expandFs(f, sudo, (r) => {
      load().then(() => { if (r.rc !== 0) box.append(hintBox({ title: "Expanding failed", fix: "See the details." }, r.output)); });
    }), "Expanding…")));
    clear(box).append(h("div", { class: "card" },
      h("div", { class: "row center", style: "justify-content:space-between" },
        h("b", {}, `Disk space for ${path}`, mount !== path ? h("span", { class: "muted small-text" }, `  (on ${mount}, ${f.device})`) : null), refresh),
      h("div", { class: "stats" }, h("div", { class: "stat" }, h("b", {}, fmtBytes(f.avail)), h("span", {}, "free")),
        h("div", { class: "stat" }, h("b", {}, fmtBytes(f.size)), h("span", {}, "total")),
        f.expandable ? h("div", { class: "stat" }, h("b", {}, fmtBytes(f.expandable)), h("span", {}, "unused disk space")) : null),
      usageBar(f.used, f.size),
      grow ? alertBox("info", h("b", { class: "t" }, `This server has ${fmtBytes(f.expandable)} of disk space that ${mount} is not using`),
        "The wizard can grow it now — online, no reboot.", h("div", { class: "row center", style: "margin-top:8px" },
          needSudoPw() ? h("div", { style: "max-width:220px" }, sudo) : null, ex,
          h("a", { href: "#x/storage", class: "small-text" }, "Details"))) : null,
      f.blocked && f.expandable !== 0 ? alertBox("warn", f.blocked) : null,
      !grow && f.avail < 200 * 1024 ** 3 ? h("p", { class: "muted small-text" }, "Need more space? ",
        h("a", { href: "#x/inventory" }, "Clean up old packages"), ", or enlarge the disk in vSphere, then open ",
        h("a", { href: "#x/storage" }, "Server storage"), " and click “Rescan disks”.") : null, out));
  }
  load();
  return box;
}
async function viewStorage() {
  const m = expertPage("Server storage", "Free space on this server, disk space that is not in use yet, and one-click online expansion.");
  m.querySelector(".eyebrow").textContent = "Server";
  const sudo = h("input", { type: "password", autocomplete: "off", placeholder: "sudo password for " + S().username });
  const sudoField = needSudoPw() ? h("div", { class: "field", style: "max-width:300px" }, h("label", {}, "Sudo password"), sudo, h("div", { class: "hint" }, "Needed to rescan or expand. Not stored.")) : null;
  const refresh = h("button", { class: "btn ghost" }, "↻ Refresh");
  const rescan = h("button", { class: "btn ghost" }, "I enlarged the disk — rescan");
  const box = h("div"); const log = h("div");
  m.append(card(h("div", { class: "row center" }, refresh, rescan, sudoField),
    h("details", { class: "raw" }, h("summary", {}, "How do I give this VM more space?"),
      h("ol", { class: "steps" }, h("li", {}, "vSphere Client → the VM → ", h("b", {}, "Edit Settings → Hard disk 1"), " → enter a bigger size → OK (works while the VM is running; delete snapshots first if the field is greyed out)."),
        h("li", {}, "Here: click ", h("b", {}, "I enlarged the disk — rescan"), "."), h("li", {}, "Click ", h("b", {}, "Expand"), " on the filesystem that should get the space.")))), log, box);
  function render(rep) {
    clear(box);
    const fsCards = rep.filesystems.map(f => {
      const ex = h("button", { class: "btn" }, `Expand to use +${fmtBytes(f.expandable || 0)}`);
      ex.addEventListener("click", () => quiet(busy(ex, () => expandFs(f, sudo, (r) => {
        render(r.storage); clear(log).append(r.rc === 0 ? alertBox("ok", h("b", { class: "t" }, `✓ ${f.mount} expanded`), h("details", { class: "raw" }, h("summary", {}, "Show details"), h("pre", { class: "out" }, r.output)))
          : hintBox({ title: "Expanding failed", fix: "Nothing was changed if the first step failed. See the details." }, r.output));
      }), "Expanding…")));
      const tags = Object.entries(rep.paths || {}).filter(([, mt]) => mt === f.mount).map(([p]) => h("span", { class: "badge" }, p));
      return h("div", { class: "card" + (f.expandable > 0 && !f.blocked ? " focus" : "") },
        h("div", { class: "card-title" }, f.mount, h("span", { class: "muted small-text mono" }, `${f.device} · ${f.fstype}`), tags),
        h("div", { class: "stats" }, h("div", { class: "stat" }, h("b", {}, fmtBytes(f.avail)), h("span", {}, "free")),
          h("div", { class: "stat" }, h("b", {}, fmtBytes(f.used)), h("span", {}, "used")),
          h("div", { class: "stat" }, h("b", {}, fmtBytes(f.size)), h("span", {}, "total")),
          h("div", { class: "stat" }, h("b", {}, f.expandable === null ? "?" : f.expandable ? fmtBytes(f.expandable) : "—"), h("span", {}, "can grow by"))),
        usageBar(f.used, f.size),
        f.expandable > 0 && !f.blocked ? h("div", {}, h("div", { class: "row center" }, ex,
          h("span", { class: "muted small-text" }, "Online — no reboot, no data moved.")),
          h("details", { class: "raw" }, h("summary", {}, "What will run"), h("pre", { class: "out" }, f.plan.map(s => `# ${s.why}\n${s.cmd.join(" ")}`).join("\n")))) : null,
        f.blocked ? alertBox("warn", f.blocked) : null,
        f.note && !f.expandable ? h("p", { class: "muted small-text" }, f.note) : null);
    });
    box.append(h("h2", {}, "Filesystems"), ...fsCards);
    const tb = h("tbody");
    rep.disks.forEach(d => {
      tb.append(h("tr", {}, h("td", {}, h("b", {}, d.path)), h("td", {}, fmtBytes(d.size)), h("td", {}, d.partitions.length ? d.partitions.map(p => `${p.name} ${fmtBytes(p.size)}${p.fstype ? " " + p.fstype : ""}${p.mounts.length ? " → " + p.mounts.join(", ") : ""}`).join(" · ") : "—"),
        h("td", {}, d.unallocated ? h("span", { class: "badge running" }, fmtBytes(d.unallocated) + " unallocated") : h("span", { class: "muted" }, "none"))));
    });
    box.append(h("h2", { style: "margin-top:22px" }, "Disks"), h("div", { class: "table-wrap" }, h("table", { class: "data" },
      h("thead", {}, h("tr", {}, h("th", {}, "Disk"), h("th", {}, "Size"), h("th", {}, "Partitions"), h("th", {}, "Not used yet"))), tb)));
    rep.unused_disks.forEach(d => box.append(alertBox("info", h("b", { class: "t" }, `${d.path} (${fmtBytes(d.size)}) is not used`),
      "It has no partitions or filesystem. To use it for downloads, partition, format and mount it (e.g. at /var/www/html) — the wizard does not format disks.")));
    if (!rep.lvm_checked && rep.filesystems.some(f => f.kind === "lvm")) box.append(alertBox("warn", "Enter the sudo password and click Refresh to check LVM free space."));
  }
  async function load() {
    clear(box).append(h("p", { class: "muted" }, h("span", { class: "spinner" }), " Reading disks…"));
    try { render(await api("GET", "/api/system/storage")); } catch (e) { clear(box).append(alertBox("err", e.message)); }
  }
  refresh.addEventListener("click", () => quiet(busy(refresh, load, "Refreshing…")));
  rescan.addEventListener("click", () => quiet(busy(rescan, async () => {
    const r = await api("POST", "/api/system/storage/rescan", { sudo_password: sudo.value || null });
    sudo.value = sudo.value;  // keep for a following Expand click
    render(r.storage);
    clear(log).append(alertBox(r.rc === 0 ? "ok" : "err", h("b", { class: "t" }, r.rc === 0 ? "Disks rescanned" : "Rescan failed"), h("pre", { class: "out" }, r.output.trim() || "(no output)")));
  }, "Rescanning…")));
  load();
}

// ================================================================== depot inventory + cleanup of old packages
const fmtAge = (d) => d <= 0 ? "today" : d === 1 ? "yesterday" : d < 60 ? `${d} days ago` : d < 730 ? `${Math.round(d / 30)} months ago` : `${Math.round(d / 365)} years ago`;
async function viewInventory() {
  const m = expertPage("Depot inventory", "Everything in the download folder, package by package. Old packages are picked out by your cleanup rules — you decide what is removed.");
  m.querySelector(".eyebrow").textContent = "Depot";
  const st = settings();
  const store = h("input", { value: state.invStore || state.ui.inv_store || st.depot_store || (st.repo && st.repo.web_root) || "/var/www/html" });
  const picker = folderPicker(store, { dirsOnly: true, onChange: () => load() });
  const refresh = h("button", { class: "btn ghost" }, "↻ Refresh");
  const statsBox = h("div"); const rulesBox = h("div"); const listBox = h("div"); const bar = h("div"); const jobBox = h("div");
  m.append(card(h("div", { class: "row" }, field("Depot folder", store, "Your download folder, or the web folder of an offline repository"), picker.button, refresh), picker.box),
    statsBox, rulesBox, listBox, jobBox, bar);
  let rep = null; let selected = new Set(); let onlyRemovable = false; let filter = "";
  async function saveRules(patch) {
    try { rep.rules = (await api("PUT", "/api/depot/cleanup/rules", patch)).rules; state.session.settings.cleanup = rep.rules; }
    catch (e) { toast(e.message, true); }
    await load();   // rules changed: re-select by the new rules (never keep a now-protected package ticked)
  }
  function drawRules() {
    const r = rep.rules;
    const days = h("input", { type: "number", min: "0", max: "3650", value: String(r.min_age_days), style: "width:90px" });
    days.addEventListener("change", () => saveRules({ min_age_days: Math.max(0, +days.value || 0) }));
    const inc = h("input", { type: "checkbox", checked: r.remove_incomplete });
    inc.addEventListener("change", () => saveRules({ remove_incomplete: inc.checked }));
    const chips = h("div", { class: "row center" }, (r.protect_releases || []).map(v => h("span", { class: "chip" }, "VCF " + v,
      h("button", { class: "x", title: "Stop protecting " + v, onclick: () => setReleases(r.protect_releases.filter(x => x !== v)) }, "×"))));
    const relSel = h("select", { "aria-label": "VCF release" }, h("option", { value: "" }, "Add a VCF release…"));
    if (rep.can_check_releases) loadReleases().then(list => list.forEach(v => { if (!(r.protect_releases || []).includes(v)) relSel.append(h("option", { value: v }, v)); }));
    relSel.addEventListener("change", () => { if (relSel.value) setReleases([...(r.protect_releases || []), relSel.value]); });
    const never = h("input", { placeholder: "e.g. VCFDT, VCENTER", value: (r.never_clean || []).join(", ") });
    never.addEventListener("change", () => saveRules({ never_clean: never.value.toUpperCase().split(/[\s,]+/).filter(Boolean) }));
    const box = h("details", { class: "more", open: state.invRulesOpen !== false || null, ontoggle: (e) => { state.invRulesOpen = e.target.open; } },
      h("summary", {}, "Cleanup rules — what counts as “old”"),
      h("div", { class: "inner" },
        h("div", { class: "rule" }, h("b", {}, "Keep the newest"), segmented(["1", "2", "3", "5"], String(r.keep_versions), (v) => saveRules({ keep_versions: +v })),
          h("span", {}, "versions of every component"), h("div", { class: "hint" }, "2 is a good default: the current version plus one to fall back to.")),
        h("div", { class: "rule" }, h("b", {}, "Never remove anything downloaded in the last"), days, h("span", {}, "days"),
          h("div", { class: "hint" }, "Protects downloads you just made for an upcoming install or upgrade.")),
        h("div", { class: "rule" }, h("b", {}, "Always keep everything in these VCF releases"), chips,
          rep.can_check_releases ? relSel : h("span", { class: "muted small-text" }, "(needs the download tool and the Broadcom activation code on this server)"),
          h("div", { class: "hint" }, "The wizard asks Broadcom which component versions belong to the release, including all patches.")),
        h("div", { class: "rule" }, h("b", {}, "Never clean these components"), h("div", { style: "flex:1;min-width:220px" }, never)),
        h("label", { class: "check" }, inc, h("span", {}, h("b", {}, "Remove incomplete downloads"), " — partial or empty files left by an interrupted download (never while a download is running)"))));
    clear(rulesBox).append(box);
  }
  async function setReleases(list) {
    clear(rulesBox).append(card(h("p", { class: "muted" }, h("span", { class: "spinner" }), " Asking Broadcom which packages belong to " + (list.join(", ") || "…") + "…")));
    try {
      const r = await api("POST", "/api/depot/cleanup/releases", { releases: list });
      Object.entries(r.errors || {}).forEach(([k, v]) => toast(`VCF ${k}: ${v}`, true));
    } catch (e) { toast(e.message, true); }
    await load();   // rules changed: re-select by the new rules (never keep a now-protected package ticked)
  }
  function drawStats() {
    const sm = rep.summary;
    clear(statsBox).append(h("div", { class: "stats" },
      h("div", { class: "stat" }, h("b", {}, fmtKB(rep.total_kb)), h("span", {}, "in the depot")),
      h("div", { class: "stat" }, h("b", {}, String(sm.packages)), h("span", {}, `packages in ${rep.components.length} components`)),
      h("div", { class: "stat" + (sm.remove_bytes ? " warn" : "") }, h("b", {}, fmtBytes(sm.remove_bytes)), h("span", {}, `can be freed (${sm.remove_packages} old package${sm.remove_packages === 1 ? "" : "s"})`))));
  }
  function drawList() {
    const fl = h("input", { class: "filter", placeholder: "Filter components…", value: filter, "aria-label": "Filter" });
    fl.addEventListener("input", () => { filter = fl.value; drawTable(); });
    const only = h("input", { type: "checkbox", checked: onlyRemovable });
    only.addEventListener("change", () => { onlyRemovable = only.checked; drawTable(); });
    const tableBox = h("div");
    clear(listBox).append(h("div", { class: "row center", style: "margin:18px 0 8px" }, h("h2", { style: "margin:0" }, "Packages"), h("span", { class: "spacer" }), fl,
      h("label", { class: "check", style: "margin:0" }, only, h("span", {}, "Only show what the rules would remove"))), tableBox);
    function drawTable() {
      const tb = h("tbody");
      const f = filter.trim().toLowerCase();
      for (const c of rep.components) {
        if (f && !c.name.toLowerCase().includes(f)) continue;
        const pk = c.packages.filter(p => !onlyRemovable || p.action === "remove");
        if (onlyRemovable && !pk.length) continue;
        const removable = c.packages.filter(p => p.action === "remove").length;
        tb.append(h("tr", { class: "group" }, h("td", { colspan: "8" }, h("b", {}, c.name), h("span", { class: "muted small-text" },
          `  ${c.packages.length} version${c.packages.length === 1 ? "" : "s"} · ${fmtBytes(c.bytes)}` + (removable ? ` · ${removable} old` : "")))));
        for (const p of pk) {
          const cb = h("input", { type: "checkbox", checked: selected.has(p.key), "aria-label": "remove " + p.key });
          cb.addEventListener("change", () => { cb.checked ? selected.add(p.key) : selected.delete(p.key); tr.classList.toggle("sel", cb.checked); drawBar(); });
          const pinned = (rep.rules.pinned || []).includes(p.key);
          const pin = h("button", { class: "btn link small-text", title: pinned ? "Unpin: let the rules decide again" : "Pin: always keep this package" }, pinned ? "📌 pinned" : "pin");
          pin.addEventListener("click", () => saveRules({ pinned: pinned ? rep.rules.pinned.filter(x => x !== p.key) : [...(rep.rules.pinned || []), p.key] }));
          const files = h("details", { class: "files" }, h("summary", {}, `${p.files.length} file${p.files.length === 1 ? "" : "s"}`),
            h("div", { class: "mono small-text" }, p.files.map(x => h("div", {}, x.path.split("/").slice(1).join("/"), h("span", { class: "muted" }, "  " + fmtBytes(x.size))))));
          const tr = h("tr", { class: (selected.has(p.key) ? "sel " : "") + (p.action === "remove" ? "old" : "") },
            h("td", {}, cb), h("td", { class: "mono" }, p.version), h("td", { class: "mono muted small-text" }, p.build), h("td", {}, files),
            h("td", {}, fmtBytes(p.bytes)), h("td", { class: "muted" }, fmtAge(p.age_days)),
            h("td", {}, h("span", { class: "badge " + (p.action === "remove" ? "remove" : "keep") }, p.action === "remove" ? "Old" : "Keep"),
              h("span", { class: "muted small-text" }, " " + p.reason)),
            h("td", {}, pin));
          tb.append(tr);
        }
        if (c.other_files.length && !onlyRemovable) {
          tb.append(h("tr", { class: "support" }, h("td", {}), h("td", { colspan: "7", class: "muted small-text" },
            `${c.other_files.length} support file${c.other_files.length === 1 ? "" : "s"} (${fmtBytes(c.other_files.reduce((a, x) => a + x.size, 0))}) — manifests and other files without a version, managed by the tool, never cleaned`)));
        }
      }
      clear(tableBox).append(tb.children.length ? h("div", { class: "table-wrap" }, h("table", { class: "data inv" },
        h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "Version"), h("th", {}, "Build"), h("th", {}, "Files"), h("th", {}, "Size"), h("th", {}, "Downloaded"), h("th", {}, "Status"), h("th", {}, ""))), tb))
        : card(h("p", { class: "muted" }, onlyRemovable ? "Nothing is old by your rules — the depot is tidy." : "No packages in this folder yet.")));
    }
    drawTable();
    if (rep.sections.length) listBox.append(h("p", { class: "muted small-text", style: "margin-top:12px" }, "Managed by the tool, never cleaned here: ",
      rep.sections.map(sct => `${sct.path} (${fmtKB(sct.kb)})`).join(" · ")));
  }
  function drawBar() {
    const all = rep.components.flatMap(c => c.packages);
    const pick = all.filter(p => selected.has(p.key));
    const bytes = pick.reduce((a, p) => a + p.bytes, 0);
    const keepers = pick.filter(p => p.action !== "remove").length;
    const sudo = h("input", { type: "password", autocomplete: "off", placeholder: "sudo password (if asked)", style: "max-width:200px", hidden: !state.invNeedSudo });
    const go1 = h("button", { class: "btn danger big", disabled: !pick.length }, pick.length ? `Remove ${pick.length} package${pick.length === 1 ? "" : "s"} · frees ${fmtBytes(bytes)}` : "Nothing selected");
    go1.addEventListener("click", () => quiet(busy(go1, async () => {
      const warn = keepers ? `\n\n${keepers} of them are marked Keep by your rules.` : "";
      if (!confirm(`Permanently delete ${pick.length} package(s) (${fmtBytes(bytes)}) from ${rep.store}?${warn}\n\nThis cannot be undone.`)) return;
      try {
        const r = await api("POST", "/api/depot/cleanup/start", { keys: pick.map(p => p.key), store: rep.store, sudo_password: sudo.value || null });
        state.invNeedSudo = false;
        clear(bar); clear(jobBox).append(jobPanel(r.job_id, { title: "Cleaning up", onDone: () => load() }));
        jobBox.scrollIntoView({ behavior: "smooth", block: "center" });
      } catch (e) { if (/sudo/.test(e.message)) { state.invNeedSudo = true; drawBar(); } throw e; }
    }, "Starting…")));
    const reset = h("button", { class: "btn ghost small" }, "Select by rules");
    reset.addEventListener("click", () => { selected = new Set(all.filter(p => p.action === "remove").map(p => p.key)); drawList(); drawBar(); });
    const none = h("button", { class: "btn ghost small" }, "Clear");
    none.addEventListener("click", () => { selected = new Set(); drawList(); drawBar(); });
    const viaTool = pick.filter(p => p.bundle_id).length;
    const how = pick.length ? h("span", { class: "muted small-text" }, viaTool === pick.length ? "Removed with the tool's own cleanup."
      : viaTool ? `${viaTool} through the tool's own cleanup, ${pick.length - viaTool} by deleting the files.`
      : "Files are deleted directly (bundle IDs not known yet — they are learned when you list downloads).") : null;
    clear(bar).append(h("div", { class: "actionbar" }, reset, none, how, h("span", { style: "margin-left:auto" }), sudo, go1));
  }
  async function load(keepSelection = false) {
    state.invStore = store.value.trim();
    if (state.ui.inv_store !== state.invStore) saveUi({ inv_store: state.invStore });
    clear(listBox).append(h("p", { class: "muted" }, h("span", { class: "spinner" }), " Reading the depot…"));
    try { rep = await api("GET", "/api/depot/packages?store=" + encodeURIComponent(state.invStore)); }
    catch (e) { clear(listBox).append(alertBox("err", e.message)); clear(statsBox); clear(rulesBox); clear(bar); return; }
    if (!rep.exists) { clear(statsBox); clear(rulesBox); clear(bar); clear(listBox).append(alertBox("warn", "This folder does not exist on the server.")); return; }
    const keys = new Set(rep.components.flatMap(c => c.packages.map(p => p.key)));
    selected = keepSelection ? new Set([...selected].filter(k => keys.has(k))) : new Set();
    if (!keepSelection || !selected.size) rep.components.forEach(c => c.packages.forEach(p => { if (p.action === "remove") selected.add(p.key); }));
    drawStats(); drawRules(); drawList(); drawBar();
  }
  refresh.addEventListener("click", () => quiet(busy(refresh, () => load(), "Refreshing…")));
  store.addEventListener("change", () => load());
  load();
}

// ================================================================== expert tools
function expertPage(title, lead) {
  const m = clear(main()); m.classList.add("wide");
  m.append(h("button", { class: "btn link small-text", onclick: () => go(firstOpenStep()) }, "← Back to the wizard"),
    h("div", { class: "eyebrow" }, "Expert tools"), h("h1", {}, title), lead ? h("p", { class: "lead" }, lead) : null);
  return m;
}
async function viewJobsHistory() {
  const m = expertPage("Job history", "Every download, export and repository job on this server.");
  const box = h("div"); m.append(box);
  try {
    const r = await api("GET", "/api/jobs");
    box.append(r.jobs.length ? jobsTable(r.jobs, (jid) => {
      const j = r.jobs.find(x => x.id === jid) || {};
      if (j.key === "export") { setMode("export"); saveUi({ job_export: jid }); go("exportrun"); }
      else if (j.key === "repo") { setMode("repo"); saveUi({ job_repo: jid }); go("publish"); }
      else { setMode("download"); saveUi({ job_download: jid }); go("progress"); }
    }) : card(h("p", { class: "muted" }, "No jobs yet.")));
  } catch (e) { box.append(alertBox("err", e.message)); }
}
async function viewCommands() {
  if (!S().tool) { setMode("download"); return go("tool"); }
  const m = expertPage("All tool commands", "Every vcf-download-tool command and option as a form. The activation code, download folder and proxy are filled in automatically.");
  const list = h("div", { class: "cmd-list" }); const pane = h("div", { class: "grow" });
  for (const [grp, cmds] of Object.entries(state.meta.catalog)) {
    list.append(h("div", { class: "grp" }, grp));
    cmds.forEach(c => list.append(h("a", { class: state.cmd === c.key ? "active" : "", onclick: () => { state.cmd = c.key; viewCommands(); } }, c.key)));
  }
  m.append(h("div", { class: "split" }, card(list), pane));
  const c = catalogCmd(state.cmd || "binaries list");
  const form = optionForm(c.options);
  const bg = h("input", { type: "checkbox", checked: c.long_running });
  const out = h("div");
  const runBtn = h("button", { class: "btn" }, "Run");
  runBtn.addEventListener("click", () => quiet(busy(runBtn, async () => {
    renderResult(await api("POST", "/api/run", { command: c.key, values: collect(form), background: bg.checked }), out);
  }, "Running…")));
  pane.append(card(h("h2", {}, "vcf-download-tool " + c.key), h("p", { class: "muted" }, c.help, c.since ? ` (tool ${c.since}+)` : ""),
    form, h("label", { class: "check" }, bg, h("span", {}, "Run in the background (for long downloads)")), h("div", { class: "row" }, runBtn)), out);
}
async function viewHelp() {
  if (!S().tool) { setMode("download"); return go("tool"); }
  const m = expertPage("Live --help forms", "Forms built from the --help of the tool installed on your server — includes options newer than this wizard.");
  const path = state.advPath || [];
  const crumbs = h("div", { class: "row" }, h("button", { class: "btn ghost small", onclick: () => { state.advPath = []; viewHelp(); } }, "vcf-download-tool"),
    path.map((p, i) => h("button", { class: "btn ghost small", onclick: () => { state.advPath = path.slice(0, i + 1); viewHelp(); } }, p)));
  const box = h("div", {}, h("p", { class: "muted" }, h("span", { class: "spinner" }), " Reading help…"));
  m.append(card(crumbs), box);
  let help;
  try { help = await api("GET", "/api/tool/help?cmd=" + encodeURIComponent(path.join(" "))); }
  catch (e) { clear(box).append(alertBox("err", e.message)); return; }
  clear(box);
  if (help.commands.length) box.append(card(h("h2", {}, "Sub-commands"), h("div", { class: "row" }, help.commands.map(c => h("button", { class: "btn ghost", onclick: () => { state.advPath = [...path, c]; viewHelp(); } }, c)))));
  if (help.options.length && path.length) {
    const form = h("div"); const groups = {};
    help.options.forEach(o => (groups[o.group] = groups[o.group] || []).push(o));
    for (const [g, opts] of Object.entries(groups)) {
      const grid = h("div", { class: "grid" });
      opts.forEach(o => {
        let inp;
        if (!o.takes_value) inp = h("label", { class: "check" }, h("input", { type: "checkbox", "data-raw": o.name }), "--" + o.name);
        else if (o.choices.length) inp = h("select", { "data-raw": o.name }, h("option", { value: "" }, "— not set —"), o.choices.map(c => h("option", { value: c }, c)));
        else inp = h("input", { "data-raw": o.name, "data-secret": o.secret ? "1" : null, type: o.secret ? "password" : "text", placeholder: o.secret ? "secret — written to a temp file" : (o.metavar || "") });
        grid.append(o.takes_value ? field("--" + o.name + (o.short ? " / " + o.short : "") + (o.required_in_group ? " *" : ""), inp, o.help) : h("div", { class: "field" }, inp, h("div", { class: "hint" }, o.help)));
      });
      form.append(h("fieldset", {}, h("legend", {}, g), grid));
    }
    const bg = h("input", { type: "checkbox" }); const out = h("div");
    const runBtn = h("button", { class: "btn" }, "Run");
    runBtn.addEventListener("click", () => quiet(busy(runBtn, async () => {
      const values = {}; const secret_names = [];
      form.querySelectorAll("[data-raw]").forEach(el => {
        if (el.type === "checkbox") { if (el.checked) values[el.dataset.raw] = true; }
        else if (el.value.trim()) { values[el.dataset.raw] = el.value.trim(); if (el.dataset.secret) secret_names.push(el.dataset.raw); }
      });
      renderResult(await api("POST", "/api/run-raw", { path, values, secret_names, background: bg.checked }), out);
    }, "Running…")));
    box.append(card(h("h2", {}, "vcf-download-tool " + path.join(" ")), help.description ? h("p", { class: "muted" }, help.description) : null, form,
      h("p", { class: "muted small-text" }, "Leave the activation-code fields empty to use the saved code."),
      h("label", { class: "check" }, bg, h("span", {}, "Run in the background")), h("div", { class: "row" }, runBtn)), out);
  }
  box.append(h("details", { class: "raw" }, h("summary", {}, "Raw --help"), h("pre", { class: "out" }, help.raw)));
}
async function viewLogs() {
  if (!S().tool) { setMode("download"); return go("tool"); }
  const m = expertPage("Tool log files", "Logs written by vcf-download-tool on the server (last part of each file).");
  const sel = h("select", { "aria-label": "Log file" }); const pre = h("pre", { class: "out tall" });
  async function load(name) {
    const r = await api("GET", "/api/tool/logs?name=" + encodeURIComponent(name || sel.value || "vdt.log"));
    if (!sel.options.length || name === undefined) { clear(sel); r.files.forEach(f => sel.append(h("option", { value: f, selected: f === r.name ? "selected" : null }, f))); }
    pre.textContent = r.data || "(empty or not found)"; pre.scrollTop = pre.scrollHeight;
  }
  sel.addEventListener("change", () => load(sel.value).catch(e => toast(e.message, true)));
  m.append(card(h("div", { class: "row" }, field("Log file", sel), h("button", { class: "btn ghost", onclick: () => load(sel.value).catch(e => toast(e.message, true)) }, "Refresh")), pre));
  load().catch(e => toast(e.message, true));
}

const VIEWS = { start: viewStart, server: viewServer, tool: viewTool, access: viewAccess, folder: viewFolder, choose: viewChoose,
  progress: viewProgress, export: viewExport, exportrun: viewExportRun, source: viewSource, webserver: viewWebServer, publish: viewPublish };
const EXPERT = { jobs: viewJobsHistory, commands: viewCommands, help: viewHelp, logs: viewLogs, storage: viewStorage, inventory: viewInventory };

// ================================================================== boot
(async function boot() {
  $("#year").textContent = new Date().getFullYear();
  $("#logout").addEventListener("click", async () => {
    await api("DELETE", "/api/session").catch(() => {});
    state.session = null; state.env = null; state.releases = null; state.ui = {}; renderChrome(); go("server");
  });
  document.addEventListener("click", (e) => { const d = $("#expert"); if (d.open && !d.contains(e.target)) d.open = false; });
  state.meta = await api("GET", "/api/meta");
  $("#ver").textContent = "v" + state.meta.version;
  try {
    state.session = await api("GET", "/api/session", undefined, { quiet401: true });
    state.ui = state.session.ui || {};
    if (state.ui.mode && !state.mode) state.mode = state.ui.mode;
  } catch (_) { state.session = null; }
  if (state.session) { try { state.env = await api("GET", "/api/env"); } catch (_) {} }
  renderChrome();
  route();
})();
