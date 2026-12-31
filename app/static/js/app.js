/* VCF Download Wizzard - front-end (c) ICTBIT. Proprietary.
   A guided wizard: Connect -> Download tool -> Broadcom access -> Download folder -> Choose downloads -> Progress
   (-> optional: Share as offline depot). Expert tools live behind one menu.
   Vanilla JS, no external dependencies. DOM is built with createElement only (no innerHTML with data). */
"use strict";

// ================================================================== utils
const BROADCOM_LINKS = {
  // Support Portal → My Downloads → VMware Cloud Foundation (pick version → Drivers & Tools → VCF download tool)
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
  const init = { method, headers: { "X-Wizzard": "1" }, credentials: "same-origin" };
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
function sizeToGB(s) {
  const m = /([\d.]+)\s*(K|M|G|T)i?B/i.exec(s || ""); if (!m) return 0;
  return parseFloat(m[1]) * ({ K: 1 / 1048576, M: 1 / 1024, G: 1, T: 1024 })[m[2].toUpperCase()];
}
function field(label, input, hint) {
  return h("div", { class: "field" }, h("label", {}, label), input, hint ? h("div", { class: "hint" }, hint) : null);
}
function card(...kids) { return h("div", { class: "card" }, ...kids); }
function alertBox(kind, ...kids) { return h("div", { class: "alert " + kind }, ...kids); }
function hintBox(hint, output) {
  return alertBox("err", h("b", { class: "t" }, hint ? hint.title : "The tool reported an error"),
    hint ? h("div", {}, hint.fix) : null,
    output ? h("details", { class: "raw" }, h("summary", {}, "Show details"), h("pre", { class: "out" }, output)) : null);
}
function choiceCards(name, options, value, onChange) {
  const wrap = h("div", { class: "choices", role: "radiogroup" });
  const cards = options.map(o => {
    const inp = h("input", { type: "radio", name, value: o.value, checked: o.value === value });
    const c = h("label", { class: "choice" + (o.value === value ? " on" : "") }, inp, h("b", {}, o.title), o.text ? h("span", {}, o.text) : null);
    inp.addEventListener("change", () => { cards.forEach(x => x.classList.remove("on")); c.classList.add("on"); onChange(o.value); });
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

// ================================================================== state
const state = { session: null, meta: null, env: null, pollers: [], releases: null, ui: {} };
function stopPollers() { state.pollers.forEach(clearInterval); state.pollers = []; }
const S = () => state.session || {};
const settings = () => (state.session && state.session.settings) || {};
let uiTimer, uiPending = {};
function saveUi(patch) {
  state.ui = { ...state.ui, ...patch };
  uiPending = { ...uiPending, ...patch };
  clearTimeout(uiTimer);
  uiTimer = setTimeout(() => { const p = uiPending; uiPending = {}; quiet(api("PUT", "/api/ui-state", p)); }, 300);
}

// ================================================================== wizard definition
const STEPS = [
  { id: "connect", title: "Connect", done: () => !!state.session },
  { id: "tool", title: "Download tool", done: () => !!(S().tool), needs: ["connect"] },
  { id: "access", title: "Broadcom access", done: () => !!(S().credential && S().credential.set), needs: ["tool"] },
  { id: "folder", title: "Download folder", done: () => !!settings().depot_store, needs: ["tool"] },
  { id: "choose", title: "Choose downloads", done: () => !!state.ui.last_job, needs: ["access", "folder"] },
  { id: "progress", title: "Progress", done: () => false, needs: ["connect"] },
  { id: "share", title: "Share as depot", optional: true, done: () => !!settings().depot_web, needs: ["folder"] },
];
const stepById = (id) => STEPS.find(s => s.id === id);
function lockedReason(step) {
  for (const n of step.needs || []) if (!stepById(n).done()) return `Complete "${stepById(n).title}" first`;
  return null;
}
function firstOpenStep() {
  if (!state.session) return "connect";
  for (const st of STEPS) if (!st.optional && st.id !== "progress" && !st.done()) return st.id;
  return state.ui.last_job ? "progress" : "choose";
}
function go(id) { if ((location.hash || "").slice(1) === id) route(); else location.hash = id; }

function renderStepper(current) {
  const ol = h("ol");
  STEPS.forEach((st, i) => {
    const lock = lockedReason(st);
    const done = st.done() && st.id !== current;
    const cls = [done ? "done" : "", st.id === current ? "current" : "", lock ? "locked" : "", st.optional ? "optional" : ""].join(" ");
    const a = h("a", { href: "#" + st.id, title: lock || st.title, "aria-current": st.id === current ? "step" : null,
      onclick: (e) => { e.preventDefault(); if (lock) return toast(lock, true); go(st.id); } },
      h("span", { class: "n" }, done ? "✓" : String(i + 1)), h("span", { class: "lbl" }, st.title));
    ol.append(h("li", { class: cls }, a));
  });
  clear($("#stepper")).append(ol);
  const cur = ol.querySelector("li.current");
  if (cur && $("#stepper").scrollWidth > $("#stepper").clientWidth) cur.scrollIntoView({ block: "nearest", inline: "center" });
}
function renderChrome() {
  const s = state.session;
  $("#conn .dot").className = "dot " + (s ? "on" : "off");
  $("#conn-text").textContent = s ? `${s.username}@${s.host}` + (s.tool ? ` · tool ${s.tool.version || "?"}` : "") : "Not connected";
  $("#logout").hidden = !s;
  $("#expert").hidden = !s;
}

/** Common page frame: eyebrow + title + lead, then content; steps add a footer with Back / primary. */
function page(stepId, title, lead, ...content) {
  const m = clear(main()); m.classList.remove("wide");
  const idx = STEPS.findIndex(s => s.id === stepId);
  m.append(h("div", { class: "eyebrow" }, `Step ${idx + 1} of ${STEPS.length}` + (STEPS[idx].optional ? " · optional" : "")),
    h("h1", {}, title), lead ? h("p", { class: "lead" }, lead) : null, ...content);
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
    if (!state.session) { location.hash = "connect"; return; }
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

// ================================================================== step 1: connect
async function viewConnect() {
  if (state.session) {
    const s = state.session;
    page("connect", "Connected", null,
      h("div", { class: "card ok" }, h("div", { class: "card-title" }, h("span", { class: "tick" }, "✓"), `${s.username}@${s.host}`),
        h("p", { class: "muted small-text" }, "The SSH connection stays open while you use the wizard."),
        state.env ? h("dl", { class: "kv" }, h("dt", {}, "System"), h("dd", {}, state.env.OS || ""), h("dt", {}, "Host name"), h("dd", {}, state.env.HOSTNAME || "")) : null),
      footer({ primary: nextBtn("Continue →", firstOpenStep() === "connect" ? "tool" : firstOpenStep()) }));
    return;
  }
  let profile = null;
  try { profile = (await api("GET", "/api/profiles/last")).profile; } catch (_) {}
  const changing = state.changeVm || !profile;
  const host = h("input", { placeholder: "e.g. 10.60.7.247", value: profile ? profile.host : "", autocomplete: "off" });
  const user = h("input", { placeholder: "e.g. ubuntu", value: profile ? profile.username : "", autocomplete: "username" });
  const port = h("input", { type: "number", value: profile ? String(profile.port) : "22" });
  const pass = h("input", { type: "password", autocomplete: "current-password", placeholder: "VM password" });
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
    if (!target.host || !target.username) throw new Error("Enter the VM address and user name");
    if (!useKey.checked && !pass.value) throw new Error("Enter the VM password");
    const scan = await api("POST", "/api/ssh/scan", { host: target.host, port: target.port });
    const known = profile && profile.host === target.host && profile.port === target.port ? profile.fingerprint : null;
    if (scan.fingerprint !== known && scan.fingerprint !== confirmedFp) {
      // first connection (or the key changed): ask once; the server remembers it afterwards
      const ok = h("input", { type: "checkbox" });
      ok.addEventListener("change", () => { confirmedFp = ok.checked ? scan.fingerprint : null; if (ok.checked) connectBtn.click(); });
      clear(fpBox).append(alertBox(known ? "err" : "info",
        h("b", { class: "t" }, known ? "Warning: this VM's identity changed" : "First connection to this VM"),
        h("div", {}, known ? "The SSH host key is different from last time. Only continue if the VM was reinstalled." :
          "Confirm this is your VM's SSH key fingerprint. The wizard remembers it and won't ask again."),
        h("div", { class: "cmdline" }, `${scan.type}  ${scan.fingerprint}`),
        h("label", { class: "check" }, ok, known ? "I trust the new key — connect" : "Yes, this is my VM — connect")));
      throw new Error(known ? "The VM's host key changed — confirm below" : "Confirm the VM fingerprint below");
    }
    const body = { ...target, fingerprint: scan.fingerprint, use_password_for_sudo: useSudo.checked };
    if (useKey.checked) { body.private_key = key.value; body.key_passphrase = pph.value || null; } else body.password = pass.value;
    const r = await api("POST", "/api/session", body);
    pass.value = key.value = pph.value = "";
    state.env = r.env; state.session = r; state.ui = r.ui || {}; state.changeVm = false;
    renderChrome(); toast("Connected to " + target.host);
    go(firstOpenStep());
  }
  connectBtn.addEventListener("click", () => quiet(busy(connectBtn, doConnect, "Connecting…")));
  [pass, host, user].forEach(i => i.addEventListener("keydown", e => { if (e.key === "Enter") connectBtn.click(); }));

  const advanced = more("More options (port, SSH key, sudo)",
    h("div", { class: "row" }, h("div", { class: "field small" }, h("label", {}, "SSH port"), port)),
    h("label", { class: "check" }, useKey, h("span", {}, "Log in with an SSH private key instead of a password")), key, pph,
    h("label", { class: "check" }, useSudo, h("span", {}, "Let the wizard use this password for sudo during this session (only needed to create folders under /var or to share the depot)")));

  if (!changing) {
    page("connect", "Welcome back", "Enter your VM password to continue where you left off.",
      h("div", { class: "card focus" },
        h("div", { class: "card-title" }, `${profile.username}@${profile.host}`),
        h("div", { class: "row" }, passField), fpBox,
        h("div", { class: "secure" }, "🔒 Used only to open the SSH connection — the password is never stored."),
        profile.has_credential ? h("p", { class: "muted small-text" }, "Your Broadcom activation code and settings are saved on this server and load automatically.") : null,
        h("button", { class: "btn link small-text", onclick: () => { state.changeVm = true; viewConnect(); } }, "Connect to a different VM")),
      advanced, footer({ primary: connectBtn }));
    setTimeout(() => pass.focus(), 0);
    return;
  }
  page("connect", "Connect to your depot VM",
    "The VM where the VCF Download Tool runs and where the downloads will be stored. The wizard connects to it over SSH.",
    h("div", { class: "card" },
      h("div", { class: "row" }, field("VM address", host, "IP address or host name"), field("User name", user)),
      h("div", { class: "row" }, passField), fpBox,
      h("div", { class: "secure" }, "🔒 Used only to open the SSH connection — the password is never stored.")),
    advanced,
    profile ? h("button", { class: "btn link small-text", onclick: () => { state.changeVm = false; viewConnect(); } }, `← Back to ${profile.username}@${profile.host}`) : null,
    footer({ primary: connectBtn }));
  setTimeout(() => host.focus(), 0);
}

// ================================================================== step 2: download tool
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
        { value: "vm", title: "It's already on the VM", text: "Pick its folder or the .tar.gz file" },
        { value: "upload", title: "Upload it from this computer", text: "Send the .tar.gz to the VM" },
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
    const picker = folderPicker(folder, { onChange });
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
    return [h("div", { class: "row" }, field("Tool folder or archive on the VM", folder, "The extracted folder, its bin/ folder, or the vcf-download-tool-….tar.gz"), picker.button, use), picker.box, res];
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
      const xhr = new XMLHttpRequest(); xhr.open("POST", "/api/tool/upload"); xhr.setRequestHeader("X-Wizzard", "1");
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
    return [h("div", { class: "row" }, field("Archive on this computer", file), field("Put it in this VM folder", dest), picker.button), picker.box, prog,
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

  // CEIP - the tool asks this once; answering it here prevents the tool from stopping on a prompt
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
  cont.addEventListener("click", () => quiet(busy(cont, async () => {
    if (!settings().ceip) await saveCeip("DISABLE");   // make the default explicit
    go("access");
  })));
  m.append(footer({ back: "connect", primary: cont }));
}

// ================================================================== step 3: Broadcom access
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
      res),
      footer({ back: "tool", primary: nextBtn("Continue →", "folder") }));
    return;
  }

  // 1. Software Depot ID (read from the tool; generated only if it has none - never regenerated)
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
  // 3. activation code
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
      // a code Broadcom rejected must not stay saved (or the step would look done)
      if (!v.hint || /activation code|token/i.test(v.hint.title)) {
        await api("DELETE", "/api/auth/credentials"); state.session.credential = { set: false };
      }
      clear(res).append(hintBox(v.hint, v.output)); renderStepper("access"); return;
    }
    val.value = ""; state.replaceCode = false; toast("✓ Broadcom accepted the activation code"); go("folder");
  }, "Checking with Broadcom…")));
  val.addEventListener("keydown", e => { if (e.key === "Enter") save.click(); });

  m.append(
    card(h("div", { class: "sub" }, h("span", { class: "num" }, "1"), h("div", { class: "body" },
      h("h2", {}, "Your Software Depot ID"), idBox))),
    card(h("div", { class: "sub" }, h("span", { class: "num" }, "2"), h("div", { class: "body" },
      h("h2", {}, "Register it on vcf.broadcom.com"),
      h("ol", { class: "steps" },
        h("li", {}, "Open vcf.broadcom.com and sign in."),
        h("li", {}, "Top-left: select the tenant / Site ID that holds your VCF entitlement."),
        h("li", {}, "Go to ", h("b", {}, "Software Depot Registrations → New Registration"), " and paste the ID above."),
        h("li", {}, "Copy the ", h("b", {}, "activation code"), " it shows you.")),
      regLink))),
    card(h("div", { class: "sub" }, h("span", { class: "num" }, "3"), h("div", { class: "body" },
      h("h2", {}, "Paste the activation code"),
      field("Activation code", val),
      h("label", { class: "check" }, remember, h("span", {}, "Remember it on this server (encrypted) so I don't have to paste it again")),
      more("I have a legacy download token instead", h("label", { class: "check" }, isToken, h("span", {}, "This is a download token (VCF 5.x style). ESX and artifact downloads still need an activation code."))),
      res))),
    footer({ back: "tool", primary: save }));
  loadId();
}

// ================================================================== step 4: download folder
async function viewFolder() {
  const s = S(); const st = settings();
  const m = page("folder", "Where should the downloads go?",
    "A folder on the VM. VCF binaries are large, so plan for several hundred GB. If you share it as an offline depot later, this folder is what VCF reads.");
  const path = h("input", { value: st.depot_store || "/var/www/vcf-depot" });
  const picker = folderPicker(path, { dirsOnly: true });
  const usage = h("div");
  async function showUsage() {
    clear(usage);
    if (!settings().depot_store) return;
    try {
      const u = await api("GET", "/api/depot/usage");
      if (!u.exists) return usage.append(alertBox("warn", "The folder does not exist yet — it will be created."));
      const pct = u.fs_kb ? Math.round(100 * u.fs_used_kb / u.fs_kb) : 0;
      const bar = h("div", { class: "progress" }, h("div")); bar.firstChild.style.width = pct + "%";
      usage.append(h("dl", { class: "kv" }, h("dt", {}, "Already downloaded"), h("dd", {}, fmtKB(u.total_kb)),
        h("dt", {}, "Disk"), h("dd", {}, `${fmtKB(u.fs_avail_kb)} free of ${fmtKB(u.fs_kb)}`)), bar,
        u.fs_avail_kb < 200 * 1024 * 1024 ? alertBox("warn", h("b", { class: "t" }, "Low disk space"), "Less than 200 GB free. Give the VM a bigger disk or pick a folder on another disk.") : null);
    } catch (e) { usage.append(alertBox("err", e.message)); }
  }
  // proxy (rare) - collapsed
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
  const proxy = more("My VM needs a proxy to reach the internet",
    h("div", { class: "row" }, field("Proxy server (host:port)", ps), field("Proxy user", pu), field("Proxy password", pp, "Kept for this session only")),
    h("label", { class: "check" }, phttps, h("span", {}, "The proxy itself uses HTTPS")),
    h("div", { class: "row" }, pBtn),
    h("h3", {}, "Proxy that inspects HTTPS?"),
    h("p", { class: "muted small-text" }, "Paste its CA certificate so the tool trusts it."), ca, h("div", { class: "row" }, caBtn), caOut);
  if (st.proxy_server) proxy.open = true;

  const cont = h("button", { class: "btn big" }, "Use this folder →");
  cont.addEventListener("click", () => quiet(busy(cont, async () => {
    const p = path.value.trim();
    if (!p.startsWith("/")) throw new Error("Enter a full path, starting with /");
    await api("POST", "/api/depot/create", { path: p });
    state.session.settings.depot_store = p; go("choose");
  }, "Preparing folder…")));
  m.append(card(h("div", { class: "row" }, field("Download folder on the VM", path, "Created for you (with sudo if needed) and owned by your SSH user"), picker.button),
    picker.box, usage), proxy, footer({ back: "access", primary: cont }));
  showUsage();
}

// ================================================================== step 5: choose downloads
const WHAT = [
  { value: "install", title: "VCF installation files", text: "Everything the VCF Installer needs for a new deployment" },
  { value: "upgrade", title: "Upgrade files", text: "Bundles to upgrade an existing VCF" },
  { value: "esx", title: "ESX patches & drivers", text: "Replaces UMDS for vSphere Lifecycle Manager" },
  { value: "artifacts", title: "Workload artifacts", text: "Supervisor, VKS, VCF services & CLI (9.1.1+)" },
  { value: "metadata", title: "Metadata only", text: "Refresh release & compatibility data" },
];
async function loadReleases() {
  if (state.releases) return state.releases;
  try {
    const r = await api("POST", "/api/run", { command: "releases list", values: {} });
    const vers = new Set();
    ((r.table && r.table.rows) || []).forEach(row => Object.values(row).forEach(v => { const m = /^\d+\.\d+\.\d+(\.\d+)?$/.exec(String(v).trim()); if (m) vers.add(m[0]); }));
    if (!vers.size && r.rc === 0) (r.output || "").replace(/\b(\d+\.\d+\.\d+(?:\.\d+)?)\b/g, (_, v) => { if (!/^\d+\.\d+\.\d+\.\d{6,}/.test(v)) vers.add(v); });
    state.releases = [...vers].sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
  } catch (_) { state.releases = []; }
  return state.releases;
}
async function viewChoose() {
  const m = page("choose", "What do you want to download?", "Pick what you need. You'll see Broadcom's list before anything is downloaded.");
  const dl = state.ui.downloads || {};
  const body = h("div"); const foot = h("div");
  m.append(choiceCards("what", WHAT, dl.what || "install", (v) => { saveUi({ downloads: { ...(state.ui.downloads || {}), what: v } }); render(v); }), body, foot);
  function render(what) {
    clear(body); clear(foot);
    if (what === "install" || what === "upgrade" || what === "artifacts") bundlesUi(body, foot, what);
    else if (what === "esx") esxUi(body, foot);
    else metadataUi(body, foot);
  }
  render(dl.what || "install");
}
function startedJob(r, title) {
  saveUi({ last_job: r.job_id, last_job_title: title });
  go("progress");
}
function bundlesUi(body, foot, what) {
  const kind = what === "artifacts" ? "artifacts" : "binaries";
  const saved = ((state.ui.downloads || {})[what]) || {};
  const v = { sku: saved.sku || "VCF", version: saved.version || "", auto: saved.auto !== false };
  const verSel = h("select", { "aria-label": "Version" }, h("option", { value: "" }, "Loading versions from Broadcom…"));
  const verTxt = h("input", { placeholder: "e.g. 9.1.0", value: v.version, hidden: true, "aria-label": "Version" });
  loadReleases().then(list => {
    clear(verSel);
    if (!list.length) { verSel.hidden = true; verTxt.hidden = false; return; }
    list.forEach(x => verSel.append(h("option", { value: x }, x)));
    verSel.value = list.includes(v.version) ? v.version : list[0];
  });
  const autoCb = h("input", { type: "checkbox", checked: v.auto });
  const extraOpts = (catalogCmd(kind + " list") || { options: [] }).options.filter(o => o.group === "Filters" &&
    !["sku", "vcf-version", "type", "automated-install", "id", "download-spec-file"].includes(o.name));
  const extraForm = optionForm(extraOpts, saved.extra || {});
  const out = h("div");
  let selected = [], rows = [];
  const dlBtn = h("button", { class: "btn big", disabled: true }, "Download");
  function updateBtn() {
    const gb = rows.filter(r => selected.includes(r._id)).reduce((a, r) => a + sizeToGB(r._size), 0);
    clear(dlBtn).append(selected.length ? `Download ${selected.length} item${selected.length > 1 ? "s" : ""}` + (gb ? ` (${gb.toFixed(1)} GB)` : "") : "Show the list first");
    dlBtn.disabled = !selected.length;
  }
  const show = h("button", { class: "btn" }, "Show what's available");
  show.addEventListener("click", () => quiet(busy(show, async () => {
    const version = verTxt.hidden ? verSel.value : verTxt.value.trim();
    const extra = collect(extraForm);
    const values = { sku: v.sku, ...extra };
    if (version) values["vcf-version"] = version;
    if (kind === "binaries") { values.type = what === "upgrade" ? "UPGRADE" : "INSTALL"; if (what === "install" && autoCb.checked) values["automated-install"] = true; }
    saveUi({ downloads: { ...(state.ui.downloads || {}), what, [what]: { sku: v.sku, version, auto: autoCb.checked, extra } } });
    const r = await api("POST", "/api/run", { command: kind + " list", values });
    clear(out); rows = []; selected = []; updateBtn();
    if (r.rc !== 0) return out.append(hintBox(r.hint, r.output));
    const t = r.table;
    if (!t || !t.rows.length) return out.append(alertBox("info", "Nothing matches. Try another version or fewer filters."),
      h("details", { class: "raw" }, h("summary", {}, "Show tool output"), h("pre", { class: "out" }, r.output)));
    const idKey = t.columns.find(c => /^(bundle\s*)?id$/i.test(c)) || t.columns.find(c => /id/i.test(c));
    const sizeKey = t.columns.find(c => /size/i.test(c));
    rows = t.rows.map(x => ({ ...x, _id: x[idKey], _size: sizeKey ? x[sizeKey] : "" }));
    selected = rows.map(x => x._id).filter(Boolean);                 // everything selected by default
    out.append(h("h3", {}, `${rows.length} item${rows.length > 1 ? "s" : ""} available — all selected`),
      renderTable(t, { selectable: true, idCol: idKey, preselect: selected, onSelect: (ids) => { selected = ids; updateBtn(); } }),
      h("details", { class: "raw" }, h("summary", {}, "Show tool output"), h("pre", { class: "out" }, r.output)));
    updateBtn();
  }, "Asking Broadcom…")));
  dlBtn.addEventListener("click", () => quiet(busy(dlBtn, async () => {
    const r = await api("POST", "/api/downloads/start", { kind, ids: selected });
    startedJob(r, `${WHAT.find(w => w.value === what).title} (${selected.length})`);
  }, "Starting…")));
  body.append(card(
    h("div", { class: "row" },
      h("div", { class: "field", style: "flex:0 0 auto;min-width:0" }, h("label", {}, "Product"), segmented(["VCF", "VVF"], v.sku, (x) => { v.sku = x; })),
      field("Version", h("div", {}, verSel, verTxt))),
    what === "install" ? h("label", { class: "check" }, autoCb, h("span", {}, h("b", {}, "Only what the VCF Installer needs"), h("br"), h("span", { class: "muted small-text" }, "Recommended. Optional components can be added later."))) : null,
    extraOpts.length ? more("More filters", extraForm) : null,
    h("div", { class: "row" }, show)), out);
  updateBtn();
  foot.append(footer({ back: "folder", primary: dlBtn }));
}
function esxUi(body, foot) {
  const out = h("div");
  const force = h("input", { type: "checkbox" });
  const dis = h("input", { placeholder: "e.g. embeddedEsx-6.7-INTL, armEsx-9.1-INTL" });
  const cfgOut = h("div");
  const cfg = h("button", { class: "btn ghost small" }, "Show which ESX platforms are included");
  cfg.addEventListener("click", () => quiet(busy(cfg, async () => {
    const r = await api("POST", "/api/run", { command: "esx configuration", values: { get: true } });
    clear(cfgOut).append(r.rc === 0 ? h("pre", { class: "out" }, r.output) : hintBox(r.hint, r.output));
  })));
  const apply = h("button", { class: "btn ghost small" }, "Skip these platforms");
  apply.addEventListener("click", () => quiet(busy(apply, async () => {
    if (!dis.value.trim()) throw new Error("Enter at least one platform name");
    const r = await api("POST", "/api/run", { command: "esx configuration", values: { "disable-host": dis.value.trim() } });
    clear(cfgOut).append(r.rc === 0 ? alertBox("ok", "✓ Saved") : hintBox(r.hint, r.output));
  })));
  const start = h("button", { class: "btn big" }, "Download ESX patches");
  start.addEventListener("click", () => quiet(busy(start, async () => {
    const r = await api("POST", "/api/run", { command: "esx download", values: force.checked ? { force: true } : {} });
    if (!r.job_id) { clear(out).append(hintBox(r.hint, r.output)); return; }
    startedJob(r, "ESX patches & drivers");
  }, "Starting…")));
  body.append(card(h("p", {}, "Downloads ESX patches, drivers and their metadata for vSphere Lifecycle Manager. Needs an activation code."),
    more("Save space: skip ESX platforms you don't use",
      h("p", { class: "muted small-text" }, "Older or special platforms (6.7, DPU/esxio, Arm) take a lot of space."), h("div", { class: "row" }, cfg), cfgOut,
      h("div", { class: "row" }, field("Platforms to skip", dis), apply)),
    more("Start from scratch", h("label", { class: "check" }, force, h("span", {}, "Delete existing ESX content in the download folder first")))), out);
  foot.append(footer({ back: "folder", primary: start }));
}
function metadataUi(body, foot) {
  const start = h("button", { class: "btn big" }, "Download metadata");
  start.addEventListener("click", () => quiet(busy(start, async () => startedJob(await api("POST", "/api/run", { command: "metadata download", values: {} }), "Metadata"), "Starting…")));
  body.append(card(h("p", {}, "Refreshes the release manifest, product catalog and vSAN compatibility data. Installation and upgrade downloads already include it.")));
  foot.append(footer({ back: "folder", primary: start }));
}

// ================================================================== step 6: progress
async function viewProgress() {
  const m = page("progress", "Download progress", "Downloads run on the VM — you can close this page and come back later.");
  const box = h("div"); const hist = h("div"); m.append(box, hist);
  let jobs = [];
  try { jobs = (await api("GET", "/api/jobs")).jobs; } catch (e) { box.append(alertBox("err", e.message)); }
  const id = state.ui.last_job && jobs.some(j => j.id === state.ui.last_job) ? state.ui.last_job : (jobs[0] && jobs[0].id);
  if (!id) {
    box.append(card(h("p", {}, "Nothing is downloading yet.")));
    m.append(footer({ back: "choose", primary: nextBtn("Choose downloads →", "choose") }));
    return;
  }
  const job = jobs.find(j => j.id === id) || {};
  const pctEl = h("span", { class: "pct" }, ""); const stEl = h("span", { class: "badge" });
  const bar = h("div", { class: "progress indeterminate" }, h("div"));
  const act = h("div", { class: "activity" }, "Starting…");
  const elapsed = h("span", { class: "muted small-text" });
  const result = h("div"); const pre = h("pre", { class: "out tall" });
  const cancel = h("button", { class: "btn danger small" }, "Cancel download");
  cancel.addEventListener("click", async () => { if (confirm("Cancel this download? Files already downloaded are kept.")) { await api("POST", `/api/jobs/${id}/cancel`); toast("Cancel requested"); } });
  const after = h("div");
  box.append(h("div", { class: "card focus" },
    h("div", { class: "row", style: "justify-content:space-between;align-items:center" }, h("h2", { style: "margin:0" }, job.title || "Download"), stEl),
    h("div", { class: "bigstat" }, pctEl, elapsed), bar, act, h("div", { class: "row" }, cancel), result,
    h("details", { class: "raw" }, h("summary", {}, "Show details (tool output)"), pre)), after);
  let offset = 0; const started = (job.created || Date.now() / 1000) * 1000;
  async function tick() {
    try {
      const s = await api("GET", `/api/jobs/${id}`);
      const lg = await api("GET", `/api/jobs/${id}/log?offset=${offset}`);
      if (lg.data) { pre.append(lg.data); offset = lg.next_offset; pre.scrollTop = pre.scrollHeight; }
      const text = pre.textContent;
      const pcts = [...text.matchAll(/(\d{1,3}(?:\.\d+)?)\s?%/g)];
      const lines = text.split(/\r?\n|\r/).map(x => x.trim()).filter(x => x && !/^\$ /.test(x) && !/^\*+/.test(x));
      if (lines.length) act.textContent = lines[lines.length - 1];
      const running = s.state === "running" || s.state === "starting";
      stEl.className = "badge " + s.state;
      stEl.textContent = { running: "Downloading", starting: "Starting", succeeded: "Done", failed: "Failed", cancelled: "Cancelled", lost: "Interrupted" }[s.state] || s.state;
      if (pcts.length) { bar.classList.remove("indeterminate"); const p = Math.min(100, parseFloat(pcts[pcts.length - 1][1])); bar.firstChild.style.width = p + "%"; pctEl.textContent = Math.round(p) + "%"; }
      const end = s.finished ? Date.parse(s.finished) : Date.now();
      const begin = s.started ? Date.parse(s.started) : started;
      const secs = Math.max(0, Math.round((end - begin) / 1000));
      elapsed.textContent = isNaN(secs) ? "" : (running ? "running for " : "took ") + (secs >= 60 ? `${Math.floor(secs / 60)} min ` : "") + `${secs % 60} s`;
      cancel.hidden = !running;
      if (!running) {
        stopPollers();
        bar.classList.remove("indeterminate");
        if (s.state === "succeeded") {
          bar.firstChild.style.width = "100%"; pctEl.textContent = "100%";
          clear(result).append(alertBox("ok", h("b", { class: "t" }, "✓ Download complete"), `Saved in ${settings().depot_store || "the download folder"}.`));
        } else {
          clear(result).append(hintBox(s.hint || { title: s.state === "cancelled" ? "The download was cancelled" : "The download did not finish",
            fix: "Open the details below to see what the tool reported, then start the download again." }, null));
        }
        clear(after).append(footer({ back: "choose",
          secondary: h("button", { class: "btn ghost", onclick: () => go("choose") }, "Download more"),
          primary: s.state === "succeeded" ? nextBtn("Share as offline depot →", "share") : h("button", { class: "btn big", onclick: () => go("choose") }, "Try again") }));
      }
    } catch (e) { stopPollers(); toast(e.message, true); }
  }
  await tick();
  if (!cancel.hidden) state.pollers.push(setInterval(tick, 2000));
  if (jobs.length > 1) hist.append(more(`Earlier downloads (${jobs.length - 1})`, jobsTable(jobs.filter(j => j.id !== id), (jid) => { saveUi({ last_job: jid }); route(); })));
}
function jobsTable(jobs, onOpen) {
  const tb = h("tbody");
  jobs.forEach(j => tb.append(h("tr", { style: "cursor:pointer", onclick: () => onOpen(j.id) },
    h("td", {}, h("span", { class: "badge " + j.state }, j.state)), h("td", {}, j.title), h("td", { class: "muted" }, new Date(j.created * 1000).toLocaleString()))));
  return h("div", { class: "table-wrap" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, h("th", {}, "State"), h("th", {}, "Download"), h("th", {}, "Started"))), tb));
}

// ================================================================== step 7: share as offline depot
async function viewShare() {
  const s = S(); const dw = settings().depot_web || {};
  if (!state.env) { try { state.env = await api("GET", "/api/env"); } catch (_) {} }
  const ips = ((state.env && state.env.IPS) || "").trim().split(/\s+/).filter(Boolean);
  const m = page("share", "Share the downloads as an offline depot",
    "Optional. Publishes the download folder over HTTPS so VCF Installer, VCF Operations or SDDC Manager can install and upgrade from it.");
  const name = h("input", { value: dw.server_name || (state.env && state.env.HOSTNAME) || "" });
  const ip = h("input", { value: dw.ip || ips[0] || s.host });
  let mode = dw.mode || "https-basic";
  const user = h("input", { value: dw.username || "vcfdepot" });
  const pw = h("input", { type: "password", autocomplete: "new-password", placeholder: "choose a password for VCF to use" });
  const needSudoPw = !(state.env && /nopasswd/i.test(state.env.SUDO || "")) && !s.sudo_password_in_memory;
  const sudo = h("input", { type: "password", autocomplete: "off", placeholder: "sudo password for " + s.username });
  const port = h("input", { type: "number", placeholder: "default", value: dw.port || "" });
  const cert = h("textarea", { placeholder: "CA-signed certificate chain (PEM)" });
  const key = h("textarea", { placeholder: "private key (PEM)" });
  const regen = h("input", { type: "checkbox" });
  const authBox = h("div", { class: "row", hidden: mode !== "https-basic" }, field("User name for VCF", user), field("Password for VCF", pw, "Stored on the VM only as a hash"));
  const out = h("div");
  const body = () => ({ server_name: name.value.trim(), ip: ip.value.trim(), depot_root: settings().depot_store || "/var/www/vcf-depot", mode,
    port: port.value ? +port.value : null, username: user.value.trim(), basic_password: pw.value || null,
    sudo_password: sudo.value || null, cert_pem: cert.value.trim() || null, key_pem: key.value.trim() || null, regenerate_cert: regen.checked });
  const pub = h("button", { class: "btn big" }, dw.url ? "Update depot" : "Publish depot");
  pub.addEventListener("click", () => quiet(busy(pub, async () => {
    if (mode === "https-basic" && !pw.value) throw new Error("Choose a password for VCF");
    const r = await api("POST", "/api/depot-web/apply", body()); pw.value = sudo.value = "";
    clear(out);
    if (r.rc !== 0) { out.append(hintBox({ title: "Setting up the web server failed", fix: "See the details for the exact error." }, r.output)); return; }
    state.session.settings.depot_web = { server_name: name.value.trim(), ip: ip.value.trim(), mode, username: user.value.trim(), url: r.url };
    renderStepper("share");
    const dlCert = r.certificate_pem ? h("button", { class: "btn ghost small", onclick: () => {
      const a = h("a", { href: URL.createObjectURL(new Blob([r.certificate_pem], { type: "application/x-pem-file" })), download: "vcf-offline-depot.crt" }); a.click(); } }, "Download certificate") : null;
    out.append(h("div", { class: "card ok" }, h("div", { class: "card-title" }, h("span", { class: "tick" }, "✓"), "Your offline depot is online"),
      h("dl", { class: "kv" }, h("dt", {}, "Depot URL"), h("dd", {}, r.url, " ", h("button", { class: "btn small ghost", onclick: () => copy(r.url) }, "Copy")),
        r.username ? [h("dt", {}, "User name"), h("dd", {}, r.username), h("dt", {}, "Password"), h("dd", {}, "the one you chose")] : null,
        r.certificate_sha256 ? [h("dt", {}, "Certificate SHA-256"), h("dd", { class: "mono" }, r.certificate_sha256)] : null), dlCert,
      h("h3", {}, "Now point VCF at it"),
      h("ol", { class: "steps" },
        h("li", {}, h("b", {}, "VCF Installer: "), "Depot Settings and Binary Management → Offline Depot → Configure."),
        h("li", {}, h("b", {}, "VCF Operations 9.x: "), "Fleet Management → Lifecycle → VCF Management → Depot Configuration → Offline Depot."),
        h("li", {}, h("b", {}, "SDDC Manager 5.2: "), "Administration → Online Depot → Offline Depot."),
        h("li", {}, "Using the self-signed certificate? Import it into the VCF appliance's trust store first.")),
      h("details", { class: "raw" }, h("summary", {}, "Show setup log"), h("pre", { class: "out" }, r.output))));
  }, "Publishing…")));
  const test = h("button", { class: "btn ghost" }, "Test the depot");
  test.addEventListener("click", () => quiet(busy(test, async () => {
    const r = await api("POST", "/api/depot-web/test", {});
    toast(`${r.url}: home page HTTP ${r.root_status}, /PROD/COMP/ HTTP ${r.comp_status}`);
  })));
  m.append(
    dw.url ? alertBox("ok", h("b", { class: "t" }, "✓ Already published"), dw.url) : null,
    card(h("div", { class: "row" }, field("Depot name (FQDN)", name, "Goes into the HTTPS certificate"), field("IP address", ip)),
      h("h3", {}, "How should VCF log in?"),
      choiceCards("dwmode", [
        { value: "https-basic", title: "HTTPS with user & password", text: "Recommended" },
        { value: "https", title: "HTTPS, no login", text: "Anyone on the network can read it" },
        { value: "http", title: "HTTP, no login", text: "Not encrypted — lab use only" },
      ], mode, (v) => { mode = v; authBox.hidden = v !== "https-basic"; }),
      authBox,
      needSudoPw ? field("Your sudo password on the VM", sudo, "Needed once to install nginx. Not stored.") : null),
    more("Use my own certificate or port",
      h("div", { class: "row" }, h("div", { class: "field small" }, h("label", {}, "Port"), port)),
      h("div", { class: "row top" }, field("Certificate (PEM)", cert), field("Private key (PEM)", key)),
      h("label", { class: "check" }, regen, h("span", {}, "Create a new self-signed certificate"))),
    out, footer({ back: "progress", secondary: dw.url ? test : null, primary: pub }));
}

// ================================================================== shared widgets
function catalogCmd(key) {
  for (const cmds of Object.values(state.meta.catalog)) for (const c of cmds) if (c.key === key) return c;
  return null;
}
function inputFor(opt, value) {
  const id = "opt-" + opt.name;
  if (opt.kind === "flag") return h("label", { class: "check" }, h("input", { type: "checkbox", id, "data-opt": opt.name, checked: !!value }), "--" + opt.name);
  if (opt.kind === "enum") {
    return h("select", { id, "data-opt": opt.name }, h("option", { value: "" }, "— any —"),
      opt.choices.map(c => h("option", { value: c, selected: value === c ? "selected" : null }, c)));
  }
  if (opt.kind === "secret") {
    return h("input", { id, type: "password", "data-opt": opt.name, autocomplete: "off",
      placeholder: opt.name.startsWith("depot-download") ? "(uses the saved activation code)" : "kept in memory only" });
  }
  if (opt.kind === "multi") return h("input", { id, "data-opt": opt.name, placeholder: "comma separated", value: value || "" });
  return h("input", { id, "data-opt": opt.name, placeholder: opt.placeholder || "", value: value || "" });
}
function optionForm(options, defaults = {}) {
  const groups = {};
  for (const o of options) (groups[o.group] = groups[o.group] || []).push(o);
  const wrap = h("div", { class: "optform" });
  for (const [g, opts] of Object.entries(groups)) {
    const fs = h("fieldset", {}, h("legend", {}, g));
    const grid = h("div", { class: "grid" });
    for (const o of opts) {
      const inp = inputFor(o, defaults[o.name]);
      if (o.kind === "flag") grid.append(h("div", { class: "field" }, inp, h("div", { class: "hint" }, o.help)));
      else grid.append(field(`--${o.name}${o.short ? " / " + o.short : ""}${o.required ? " *" : ""}`, inp, o.help));
    }
    fs.append(grid); wrap.append(fs);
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
function renderTable(table, { selectable = false, idCol = null, onSelect, preselect = [] } = {}) {
  if (!table || !table.rows || !table.rows.length) return null;
  const rows = table.rows.slice(); let sortCol = null, asc = true;
  const selected = new Set(preselect);
  const filter = h("input", { placeholder: "Filter…", class: "filter", "aria-label": "Filter rows" });
  const tbody = h("tbody");
  const count = h("span", { class: "muted small-text" });
  const idKey = idCol || table.columns.find(c => /^(bundle\s*)?id$/i.test(c)) || table.columns.find(c => /id/i.test(c));
  const visible = () => { const f = filter.value.toLowerCase(); return rows.filter(r => !f || Object.values(r).join(" ").toLowerCase().includes(f)); };
  function draw() {
    clear(tbody);
    const shown = visible();
    if (sortCol) shown.sort((a, b) => (a[sortCol] || "").localeCompare(b[sortCol] || "", undefined, { numeric: true }) * (asc ? 1 : -1));
    for (const r of shown) {
      const id = idKey ? r[idKey] : null;
      const tr = h("tr", { class: selected.has(id) ? "sel" : "" });
      if (selectable) {
        const cb = h("input", { type: "checkbox", checked: selected.has(id), disabled: !id, "aria-label": "select " + (id || "") });
        cb.addEventListener("change", () => { cb.checked ? selected.add(id) : selected.delete(id); tr.className = cb.checked ? "sel" : ""; count.textContent = summary(); onSelect && onSelect([...selected]); });
        tr.append(h("td", {}, cb));
      }
      table.columns.forEach(c => tr.append(h("td", {}, r[c] || "")));
      tbody.append(tr);
    }
    count.textContent = summary();
  }
  const summary = () => `${visible().length} of ${rows.length}` + (selectable ? ` · ${selected.size} selected` : "");
  const all = h("input", { type: "checkbox", title: "Select all", "aria-label": "Select all", checked: selectable && preselect.length === rows.length });
  all.addEventListener("change", () => {
    visible().forEach(r => { const id = idKey ? r[idKey] : null; if (!id) return; all.checked ? selected.add(id) : selected.delete(id); });
    draw(); onSelect && onSelect([...selected]);
  });
  const headRow = h("tr", {}, selectable ? h("th", {}, all) : null,
    table.columns.map(c => h("th", { onclick: () => { asc = sortCol === c ? !asc : true; sortCol = c; draw(); } }, c + " ⇅")));
  filter.addEventListener("input", draw);
  draw();
  return h("div", {}, h("div", { class: "row", style: "align-items:center;margin-bottom:8px" }, filter, count),
    h("div", { class: "table-wrap" }, h("table", { class: "data" }, h("thead", {}, headRow), tbody)));
}
function renderResult(res, target) {
  clear(target);
  if (res.job_id) {
    target.append(alertBox("ok", "Started in the background on the VM. ", h("a", { href: "#progress", onclick: () => saveUi({ last_job: res.job_id }) }, "Follow progress →")),
      h("div", { class: "cmdline" }, res.display));
    return;
  }
  target.append(h("div", { class: "row", style: "align-items:center" }, h("span", { class: "badge " + (res.rc === 0 ? "ok" : "failed") }, res.rc === 0 ? "OK" : `exit ${res.rc}`),
    res.seconds !== undefined ? h("span", { class: "muted small-text" }, `${res.seconds}s`) : null));
  if (res.rc && res.hint) target.append(hintBox(res.hint, null));
  if (res.display) target.append(h("div", { class: "cmdline" }, res.display));
  const t = renderTable(res.table);
  if (t) target.append(h("h3", {}, "Result"), t);
  target.append(h("details", { class: "raw", open: !t }, h("summary", {}, "Tool output"), h("pre", { class: "out" }, res.output || "(no output)")));
}

// folder picker (browse + new folder), bound to a text input
function folderPicker(input, { dirsOnly = false, onChange = null } = {}) {
  const box = h("div", { class: "picker", hidden: true });
  let cwd = null;
  const join = (a, b) => (a.replace(/\/$/, "") + "/" + b).replace(/^\/\//, "/");
  const set = (v) => { input.value = v; if (onChange) onChange(v); };
  async function open(path) {
    let p = path || input.value.trim() || "~", r = null;
    if (!path && /\.(tar\.gz|tgz)$/.test(p)) p = p.replace(/\/[^/]+$/, "") || "/";
    for (let i = 0; i < 12 && !r; i++) {  // typed path may not exist yet: walk up to the nearest existing parent
      try { r = await api("GET", "/api/tool/browse?path=" + encodeURIComponent(p)); }
      catch (e) { if (path || p === "/" || p === "~" || !p.startsWith("/")) throw e; p = p.replace(/\/[^/]+\/?$/, "") || "/"; }
    }
    cwd = r.path; set(r.path); box.hidden = false; render(r.entries);
  }
  function render(entries) {
    const list = h("div", { class: "browse" });
    list.append(h("div", { onclick: () => open(cwd.replace(/\/[^/]+\/?$/, "") || "/").catch(e => toast(e.message, true)) }, "⬆ .."));
    entries.filter(e => !dirsOnly || e.endsWith("/")).forEach(e => {
      const arch = /\.(tar\.gz|tgz)$/.test(e);
      const row = h("div", { class: arch ? "archive" : null }, (e.endsWith("/") ? "📁 " : arch ? "📦 " : "📄 ") + e);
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
    const closeBtn = h("button", { class: "btn ghost small", onclick: () => { box.hidden = true; } }, "Close");
    clear(box).append(h("div", { class: "picker-bar" }, h("code", {}, cwd), newBtn, closeBtn), form, list);
  }
  const button = h("button", { class: "btn ghost", onclick: () => open().catch(e => toast(e.message, true)) }, "Browse…");
  return { button, box, open };
}

// ================================================================== expert tools
function expertPage(title, lead) {
  const m = clear(main()); m.classList.add("wide");
  m.append(h("button", { class: "btn link small-text", onclick: () => go(firstOpenStep()) }, "← Back to the wizard"),
    h("div", { class: "eyebrow" }, "Expert tools"), h("h1", {}, title), lead ? h("p", { class: "lead" }, lead) : null);
  return m;
}
async function viewJobsHistory() {
  const m = expertPage("Download history", "Every download job on this VM. Click one to follow it.");
  try {
    const r = await api("GET", "/api/jobs");
    m.append(r.jobs.length ? jobsTable(r.jobs, (jid) => { saveUi({ last_job: jid }); go("progress"); }) : card(h("p", { class: "muted" }, "No downloads yet.")));
  } catch (e) { m.append(alertBox("err", e.message)); }
}
async function viewCommands() {
  if (!S().tool) return go("tool");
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
  if (!S().tool) return go("tool");
  const m = expertPage("Live --help forms", "Forms built from the --help of the tool installed on your VM — includes options newer than this wizard.");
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
  if (!S().tool) return go("tool");
  const m = expertPage("Tool log files", "Logs written by vcf-download-tool on the VM (last part of each file).");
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

const VIEWS = { connect: viewConnect, tool: viewTool, access: viewAccess, folder: viewFolder, choose: viewChoose, progress: viewProgress, share: viewShare };
const EXPERT = { jobs: viewJobsHistory, commands: viewCommands, help: viewHelp, logs: viewLogs };

// ================================================================== boot
(async function boot() {
  $("#year").textContent = new Date().getFullYear();
  $("#logout").addEventListener("click", async () => {
    await api("DELETE", "/api/session").catch(() => {});
    state.session = null; state.env = null; state.releases = null; state.ui = {}; renderChrome(); go("connect");
  });
  document.addEventListener("click", (e) => { const d = $("#expert"); if (d.open && !d.contains(e.target)) d.open = false; });
  state.meta = await api("GET", "/api/meta");
  $("#ver").textContent = "v" + state.meta.version;
  try { state.session = await api("GET", "/api/session", undefined, { quiet401: true }); state.ui = state.session.ui || {}; }
  catch (_) { state.session = null; }
  if (state.session) { try { state.env = await api("GET", "/api/env"); } catch (_) {} }
  renderChrome();
  route();
})();
