/* VCF Download Wizzard - front-end (c) ICTBIT. Proprietary.
   Vanilla JS, no external dependencies. All DOM is built with createElement (no innerHTML with data). */
"use strict";

// ------------------------------------------------------------------ utils
const BROADCOM_LINKS = {
  // Support Portal → My Downloads → VMware Cloud Foundation (pick version → Drivers & Tools → VCF download tool)
  download: "https://support.broadcom.com/group/ecx/productdownloads?subfamily=VMware%20Cloud%20Foundation",
  docs: "https://techdocs.broadcom.com/us/en/vmware-cis/vcf/vcf-9-0-and-later/9-1/lifecycle-management/binary-management-for-vmware-cloud-foundation/download-bundles-to-an-offline-depot.html",
};
const $ = (sel, root = document) => root.querySelector(sel);
function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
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
function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

async function api(method, path, body, opts = {}) {
  const init = { method, headers: { "X-Wizzard": "1" }, credentials: "same-origin" };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }
  const r = await fetch(path, init);
  let data = null;
  try { data = await r.json(); } catch (_) { data = null; }
  if (!r.ok) {
    if (r.status === 401 && !opts.quiet401) { state.session = null; renderConn(); }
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
async function busy(btn, fn) {
  const label = btn.textContent; btn.disabled = true; clear(btn).append(h("span", { class: "spinner" }), "Working…");
  try { return await fn(); }
  catch (e) { toast(e.message, true); throw e; }
  finally { btn.disabled = false; btn.textContent = label; }
}
function copy(text) { navigator.clipboard.writeText(text).then(() => toast("Copied to clipboard")); }
function fmtKB(kb) {
  const u = ["KB", "MB", "GB", "TB"]; let v = kb, i = 0;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v < 10 && i ? 1 : 0)} ${u[i]}`;
}
function field(label, input, hint) {
  return h("div", { class: "field" }, h("label", {}, label), input, hint ? h("div", { class: "hint" }, hint) : null);
}
function card(...kids) { return h("div", { class: "card" }, ...kids); }
function alertBox(kind, ...kids) { return h("div", { class: "alert " + kind }, ...kids); }
function needSession() {
  if (state.session) return false;
  clear(main()).append(h("h1", {}, "Not connected"), alertBox("info", "Connect to your depot VM first."),
    h("button", { class: "btn", onclick: () => go("connect") }, "Go to Connect"));
  return true;
}
function needTool() {
  if (needSession()) return true;
  if (state.session.tool) return false;
  clear(main()).append(h("h1", {}, "Download Tool not selected"),
    alertBox("info", "Tell the wizard where the VCF Download Tool is on the VM."),
    h("button", { class: "btn", onclick: () => go("tool") }, "Select tool folder"));
  return true;
}

// ------------------------------------------------------------------ state + routing
const state = { session: null, meta: null, view: "connect", pollers: [] };

function stopPollers() { state.pollers.forEach(clearInterval); state.pollers = []; }
function go(view) { location.hash = view; }
window.addEventListener("hashchange", route);

function route() {
  stopPollers();
  const view = (location.hash || "#connect").slice(1);
  state.view = VIEWS[view] ? view : "connect";
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("active", a.dataset.view === state.view));
  markDone();
  VIEWS[state.view]();
}
function markDone() {
  const s = state.session;
  const done = { connect: !!s, tool: !!(s && s.tool), auth: !!(s && s.credential && s.credential.set),
                 depot: !!(s && s.settings && s.settings.depot_store),
                 depotweb: !!(s && s.settings && s.settings.depot_web) };
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("done", !!done[a.dataset.view] && a.dataset.view !== state.view));
}
function renderConn() {
  const s = state.session;
  $("#conn .dot").className = "dot " + (s ? "on" : "off");
  $("#conn-text").textContent = s ? `${s.username}@${s.host}` + (s.tool ? ` · VCFDT ${s.tool.version || "?"}` : "") : "Not connected";
  $("#logout").hidden = !s;
  markDone();
}
async function refreshSession() {
  try { state.session = await api("GET", "/api/session", undefined, { quiet401: true }); }
  catch (_) { state.session = null; }
  renderConn();
}

// ------------------------------------------------------------------ generic option form
function inputFor(opt, value) {
  const id = "opt-" + opt.name;
  if (opt.kind === "flag") return h("label", { class: "check" }, h("input", { type: "checkbox", id, "data-opt": opt.name, checked: !!value }), "--" + opt.name);
  if (opt.kind === "enum") {
    return h("select", { id, "data-opt": opt.name }, h("option", { value: "" }, "— not set —"),
      opt.choices.map(c => h("option", { value: c, selected: value === c ? "selected" : null }, c)));
  }
  if (opt.kind === "secret") {
    return h("input", { id, type: "password", "data-opt": opt.name, autocomplete: "off",
      placeholder: opt.name.startsWith("depot-download") ? "(uses the code from Authentication)" : "kept in memory only" });
  }
  if (opt.kind === "multi") return h("input", { id, "data-opt": opt.name, placeholder: "comma separated", value: value || "" });
  return h("input", { id, "data-opt": opt.name, placeholder: opt.placeholder || "", value: value || "" });
}
function optionForm(options, defaults = {}, { hideAuth = false } = {}) {
  const groups = {};
  for (const o of options) {
    if (hideAuth && o.group === "Authentication") continue;
    (groups[o.group] = groups[o.group] || []).push(o);
  }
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

// ------------------------------------------------------------------ result rendering
function renderTable(table, { selectable = false, idCol = null, onSelect } = {}) {
  if (!table || !table.rows || !table.rows.length) return null;
  let rows = table.rows.slice(); let sortCol = null, asc = true;
  const selected = new Set();
  const filter = h("input", { placeholder: "Filter rows…", class: "filter" });
  const tbody = h("tbody");
  const count = h("span", { class: "muted" });
  const idKey = idCol || table.columns.find(c => /^(bundle\s*)?id$/i.test(c)) || table.columns.find(c => /id/i.test(c));
  function draw() {
    clear(tbody);
    const f = filter.value.toLowerCase();
    let shown = rows.filter(r => !f || Object.values(r).join(" ").toLowerCase().includes(f));
    if (sortCol) shown.sort((a, b) => (a[sortCol] || "").localeCompare(b[sortCol] || "", undefined, { numeric: true }) * (asc ? 1 : -1));
    for (const r of shown) {
      const id = idKey ? r[idKey] : null;
      const tr = h("tr", { class: selected.has(id) ? "sel" : "" });
      if (selectable) {
        const cb = h("input", { type: "checkbox", checked: selected.has(id), disabled: !id });
        cb.addEventListener("change", () => { cb.checked ? selected.add(id) : selected.delete(id); tr.className = cb.checked ? "sel" : ""; onSelect && onSelect([...selected]); });
        tr.append(h("td", {}, cb));
      }
      table.columns.forEach(c => tr.append(h("td", {}, r[c] || "")));
      tbody.append(tr);
    }
    count.textContent = `${shown.length} of ${rows.length} rows`;
  }
  const headRow = h("tr", {}, selectable ? h("th", {}, h("input", { type: "checkbox", title: "Select all visible", onchange: (e) => {
    const f = filter.value.toLowerCase();
    rows.filter(r => !f || Object.values(r).join(" ").toLowerCase().includes(f)).forEach(r => {
      const id = idKey ? r[idKey] : null; if (!id) return; e.target.checked ? selected.add(id) : selected.delete(id); });
    draw(); onSelect && onSelect([...selected]);
  } })) : null, table.columns.map(c => h("th", { onclick: () => { asc = sortCol === c ? !asc : true; sortCol = c; draw(); } }, c + " ⇅")));
  filter.addEventListener("input", draw);
  draw();
  return h("div", {}, h("div", { class: "row" }, h("div", { class: "field" }, filter), count),
    h("div", { class: "table-wrap" }, h("table", { class: "data" }, h("thead", {}, headRow), tbody)));
}
function renderResult(res, target) {
  clear(target);
  if (res.job_id) {
    target.append(alertBox("ok", "Started as background job ", h("b", {}, res.job_id), " — it keeps running on the VM even if you close the browser. ",
      h("a", { href: "#jobs", onclick: () => { state.openJob = res.job_id; } }, "Open in Jobs →")),
      h("div", { class: "cmdline" }, res.display));
    return;
  }
  target.append(
    h("div", { class: "row" }, h("span", { class: "badge " + (res.rc === 0 ? "ok" : "failed") }, res.rc === 0 ? "exit 0" : `exit ${res.rc}`),
      res.seconds !== undefined ? h("span", { class: "muted" }, `${res.seconds}s`) : null),
    res.display ? h("div", { class: "cmdline" }, res.display) : null);
  const t = renderTable(res.table);
  if (t) target.append(h("h3", {}, "Parsed result"), t);
  target.append(h("h3", {}, "Raw output"), h("pre", { class: "out" }, res.output || "(no output)"));
}

// ------------------------------------------------------------------ VIEW: connect
async function viewConnect() {
  const m = clear(main());
  m.append(h("h1", {}, "Connect to the depot VM"),
    h("p", { class: "lead" }, "Enter the VM where the VCF Download Tool runs. The wizard connects over SSH; your credentials are used only to open the connection and are never written to disk, logs or Kubernetes."));
  if (state.session) {
    m.append(card(h("h2", {}, "Connected"), h("dl", { class: "kv" },
      h("dt", {}, "VM"), h("dd", {}, state.session.host), h("dt", {}, "User"), h("dd", {}, state.session.username),
      h("dt", {}, "Sudo password in memory"), h("dd", {}, state.session.sudo_password_in_memory ? "yes" : "no")),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => go("tool") }, "Next: Download Tool →"))));
    if (state.env) m.append(envCard(state.env));
    return;
  }
  const host = h("input", { placeholder: "10.60.7.247", value: localStorage.getItem("vcfw_host") || "" });
  const port = h("input", { type: "number", value: "22" });
  const user = h("input", { placeholder: "ubuntu", value: localStorage.getItem("vcfw_user") || "" });
  const pass = h("input", { type: "password", autocomplete: "off" });
  const key = h("textarea", { placeholder: "-----BEGIN OPENSSH PRIVATE KEY-----", hidden: true });
  const pph = h("input", { type: "password", placeholder: "key passphrase (optional)", hidden: true, autocomplete: "off" });
  const useSudo = h("input", { type: "checkbox", checked: true });
  const fpBox = h("div");
  let fingerprint = null;
  const method = h("select", {}, h("option", { value: "password" }, "Password"), h("option", { value: "key" }, "Private key"));
  method.addEventListener("change", () => { const k = method.value === "key"; key.hidden = !k; pph.hidden = !k; pass.parentElement.hidden = k; });
  const scanBtn = h("button", { class: "btn ghost" }, "1. Check host key");
  scanBtn.addEventListener("click", () => busy(scanBtn, async () => {
    const r = await api("POST", "/api/ssh/scan", { host: host.value.trim(), port: +port.value || 22 });
    fingerprint = r.fingerprint;
    clear(fpBox).append(alertBox("info", h("div", {}, "Host key (", r.type, "): ", h("code", {}, r.fingerprint)),
      h("label", { class: "check" }, h("input", { type: "checkbox", id: "fp-ok" }), "I verified this fingerprint belongs to my VM")));
  }));
  const connectBtn = h("button", { class: "btn" }, "2. Connect");
  connectBtn.addEventListener("click", () => busy(connectBtn, async () => {
    if (!fingerprint) throw new Error("Check the host key first");
    if (!$("#fp-ok") || !$("#fp-ok").checked) throw new Error("Confirm the host key fingerprint");
    const body = { host: host.value.trim(), port: +port.value || 22, username: user.value.trim(), fingerprint,
      use_password_for_sudo: useSudo.checked };
    if (method.value === "key") { body.private_key = key.value; body.key_passphrase = pph.value || null; } else body.password = pass.value;
    const r = await api("POST", "/api/session", body);
    pass.value = ""; key.value = ""; pph.value = "";
    localStorage.setItem("vcfw_host", body.host); localStorage.setItem("vcfw_user", body.username);
    state.env = r.env; state.session = r; renderConn();
    toast("Connected to " + body.host);
    go(r.tool ? "auth" : "tool");
  }));
  m.append(card(
    h("div", { class: "row" }, field("VM IP / hostname", host), h("div", { class: "field small" }, h("label", {}, "SSH port"), port)),
    h("div", { class: "row" }, field("Username", user), field("Authentication", method)),
    h("div", { class: "row" }, field("Password", pass)), key, pph,
    h("label", { class: "check" }, useSudo, "Keep the password in memory for sudo actions during this session (depot web server setup)"),
    h("div", { class: "row", style: "margin-top:14px" }, scanBtn, connectBtn), fpBox));
}
function envCard(env) {
  return card(h("h2", {}, "VM facts"), h("dl", { class: "kv" }, Object.entries(env).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])));
}

// ------------------------------------------------------------------ folder picker (browse + new folder)
// Binds to a text input: browsing a folder writes its path into the input; files are selectable unless dirsOnly.
function folderPicker(input, { dirsOnly = false, onChange = null } = {}) {
  const box = h("div", { class: "picker", hidden: true });
  let cwd = null;
  const join = (a, b) => (a.replace(/\/$/, "") + "/" + b).replace(/^\/\//, "/");
  const set = (v) => { input.value = v; if (onChange) onChange(v); };
  async function open(path) {
    let p = path || input.value.trim() || "~", r = null;
    if (!path && /\.(tar\.gz|tgz)$/.test(p)) p = p.replace(/\/[^/]+$/, "") || "/";  // a selected archive: open its folder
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
      const row = h("div", { class: /\.(tar\.gz|tgz)$/.test(e) ? "archive" : null }, (e.endsWith("/") ? "📁 " : /\.(tar\.gz|tgz)$/.test(e) ? "📦 " : "📄 ") + e);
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
    const doCreate = () => busy(create, async () => {
      const r = await api("POST", "/api/fs/mkdir", { parent: cwd, name: name.value.trim() });
      toast("Created " + r.path); await open(r.path);
    }).catch(() => {});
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

// ------------------------------------------------------------------ VIEW: tool
async function viewTool() {
  if (needSession()) return;
  const m = clear(main());
  const s = state.session;
  m.append(h("h1", {}, "VCF Download Tool"),
    h("p", { class: "lead" }, "Point the wizard at the folder where you extracted vcf-download-tool-<version>.tar.gz. If you only have the archive, upload or extract it here."),
    card(h("h2", {}, "Get the tool from Broadcom"),
      h("ol", { class: "steps" },
        h("li", {}, "Sign in to the Broadcom Support Portal and open ", h("b", {}, "My Downloads → VMware Cloud Foundation"), "."),
        h("li", {}, "Click your VCF version (9.1.1 or later), then ", h("b", {}, "Drivers & Tools"), "."),
        h("li", {}, "Download ", h("b", {}, "VCF download tool"), " (vcf-download-tool-<version>.tar.gz) and upload it below.")),
      h("div", { class: "row" },
        h("a", { class: "btn", href: BROADCOM_LINKS.download, target: "_blank", rel: "noopener noreferrer" }, "Open Broadcom downloads ↗"),
        h("a", { class: "btn ghost", href: BROADCOM_LINKS.docs, target: "_blank", rel: "noopener noreferrer" }, "Broadcom instructions ↗"))));
  if (s.tool) {
    m.append(card(h("h2", {}, "Current tool"), h("dl", { class: "kv" },
      h("dt", {}, "Version"), h("dd", {}, s.tool.version || "unknown"), h("dt", {}, "Folder"), h("dd", {}, s.tool.root),
      h("dt", {}, "Binary"), h("dd", {}, s.tool.binary)),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => go("auth") }, "Next: Authentication →"))));
  }
  const folder = h("input", { placeholder: "/home/ubuntu/vcf-download-tool-9.1.x", value: (s.settings && s.settings.tool_folder) || (s.tool && s.tool.root) || "" });
  const result = h("div");
  const isArchive = (p) => /\.(tar\.gz|tgz)$/i.test(p || "");
  // archive, binary or an extracted vcf-download-tool-<ver> folder -> the folder it lives in; plain folders as-is
  const dirOf = (p) => (isArchive(p) || /\/vcf-download-tool(-[^/]+)?\/?$/.test(p)) ? (p.replace(/\/+$/, "").replace(/\/[^/]+$/, "") || "/") : p.replace(/\/+$/, "") || "/";
  // the upload destination follows the tool folder until the user changes it themselves
  const dest = h("input", { value: folder.value ? dirOf(folder.value) : "/home/" + s.username });
  let destTouched = false;
  dest.addEventListener("input", () => { destTouched = true; });
  const locateBtn = h("button", { class: "btn" }, "Use this folder");
  const onFolder = (p) => {
    if (!destTouched && p) dest.value = dirOf(p.trim());
    locateBtn.textContent = isArchive(p) ? "Extract & use archive" : "Use this folder";
  };
  folder.addEventListener("input", () => onFolder(folder.value));
  const toolPicker = folderPicker(folder, { onChange: onFolder });
  locateBtn.addEventListener("click", () => busy(locateBtn, async () => {
    clear(result);
    try {
      const r = await api("POST", "/api/tool/locate", { folder: folder.value });
      state.session.tool = r.tool; state.session.settings = { ...(state.session.settings || {}), tool_folder: r.tool.root }; renderConn(); toast((isArchive(folder.value) ? "Extracted and found VCF Download Tool " : "Found VCF Download Tool ") + (r.tool.version || ""));
      viewTool();
    } catch (e) {
      result.append(alertBox("err", e.message));
      const tars = (e.data && e.data.tarballs) || [];
      tars.forEach(t => {
        const b = h("button", { class: "btn small" }, "Extract " + t.split("/").pop());
        b.addEventListener("click", () => busy(b, async () => {
          const r = await api("POST", "/api/tool/extract", { tarball: t, dest: t.replace(/\/[^/]+$/, "") });
          state.session.tool = r.tool; state.session.settings = { ...(state.session.settings || {}), tool_folder: r.tool.root }; renderConn(); toast("Extracted and detected tool " + (r.tool.version || "")); viewTool();
        }));
        result.append(h("div", { class: "row" }, b));
      });
      throw e;
    }
  }).catch(() => {}));
  m.append(card(h("h2", {}, "Tool folder on the VM"),
    h("div", { class: "row" }, field("Folder", folder, "The extracted folder, its bin/ folder, or the vcf-download-tool .tar.gz archive (extracted for you)"),
      toolPicker.button, locateBtn),
    toolPicker.box, result));

  // upload archive
  // NB: accept=".tar.gz" greys the file out in many OS file dialogs (they only match the last extension) -
  // accept any gzip and validate the name ourselves.
  const file = h("input", { type: "file", accept: ".gz,.tgz,application/gzip,application/x-gzip,application/x-compressed-tar" });
  file.addEventListener("change", () => {
    const f = file.files[0];
    if (f && !isArchive(f.name)) { toast(f.name + " is not a .tar.gz / .tgz archive", true); file.value = ""; }
  });
  const upBtn = h("button", { class: "btn ghost" }, "Upload archive to VM");
  const prog = h("div", { class: "progress", hidden: true }, h("div"));
  upBtn.addEventListener("click", () => {
    if (!file.files[0]) return toast("Choose the vcf-download-tool .tar.gz first", true);
    const fd = new FormData(); fd.append("dest", dest.value); fd.append("file", file.files[0]);
    const xhr = new XMLHttpRequest(); xhr.open("POST", "/api/tool/upload"); xhr.setRequestHeader("X-Wizzard", "1");
    prog.hidden = false;
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) prog.firstChild.style.width = (100 * e.loaded / e.total) + "%"; };
    xhr.onload = async () => {
      if (xhr.status !== 200) return toast("Upload failed: " + xhr.responseText, true);
      const r = JSON.parse(xhr.responseText); toast("Uploaded " + r.path + " — extracting…");
      try { const x = await api("POST", "/api/tool/extract", { tarball: r.path, dest: dest.value });
        state.session.tool = x.tool; state.session.settings = { ...(state.session.settings || {}), tool_folder: x.tool.root }; renderConn(); viewTool(); } catch (e) { toast(e.message, true); }
    };
    xhr.send(fd);
  });
  const destPicker = folderPicker(dest, { dirsOnly: true, onChange: () => { destTouched = true; } });
  m.append(card(h("h2", {}, "Don't have it on the VM yet?"),
    h("p", { class: "muted" }, "Upload the archive from your workstation; the wizard copies it over SSH and extracts it. ",
      h("a", { href: BROADCOM_LINKS.download, target: "_blank", rel: "noopener noreferrer" }, "Download it from Broadcom ↗")),
    h("div", { class: "row" }, field("Archive", file), field("Destination folder on VM", dest), destPicker.button, upBtn), destPicker.box, prog));

  // CEIP
  const ceip = h("select", {}, h("option", { value: "" }, "— choose —"), h("option", { value: "DISABLE" }, "DISABLE"), h("option", { value: "ENABLE" }, "ENABLE"));
  ceip.value = (s.settings && s.settings.ceip) || "";
  const ceipBtn = h("button", { class: "btn ghost" }, "Save CEIP choice");
  ceipBtn.addEventListener("click", () => busy(ceipBtn, async () => {
    if (!state.session.tool) throw new Error("Select the tool folder first");
    await api("POST", "/api/tool/ceip", { value: ceip.value }); state.session.settings.ceip = ceip.value; toast("CEIP set to " + ceip.value);
  }).catch(() => {}));
  m.append(card(h("h2", {}, "Customer Experience Improvement Program"),
    h("p", { class: "muted" }, "The tool asks this on first run; the wizard answers it for you so commands never hang on a prompt."),
    h("div", { class: "row" }, field("CEIP", ceip), ceipBtn)));
  if (state.env) m.append(envCard(state.env));
}

// ------------------------------------------------------------------ VIEW: auth
async function viewAuth() {
  if (needTool()) return;
  const m = clear(main());
  const s = state.session;
  m.append(h("h1", {}, "Authenticate with Broadcom"),
    h("p", { class: "lead" }, "VCF 9.x uses an activation code tied to this Download Tool instance. The wizard generates the Software Depot ID, tells you exactly where to register it, and keeps the resulting activation code in memory only."));
  const idBox = h("div");
  function showId(id, url) {
    clear(idBox).append(
      h("h3", {}, "Your Software Depot ID"),
      h("div", { class: "big-id" }, h("span", {}, id || "(not detected — see raw output)"), id ? h("button", { class: "btn small", onclick: () => copy(id) }, "Copy") : null),
      h("h3", {}, "Register it in the VCF Business Services console"),
      h("ol", { class: "steps" },
        h("li", {}, "Open ", h("a", { href: url || "https://vcf.broadcom.com/", target: "_blank", rel: "noopener" }, url || "https://vcf.broadcom.com/"), " and log in with your Broadcom account."),
        h("li", {}, "In the upper-left corner, next to the tenant name, click the arrow and select the tenant and Site ID that hold your VCF / vSphere Foundation entitlement."),
        h("li", {}, "Navigate to ", h("b", {}, "Software Depot Registrations → New Registration"), "."),
        h("li", {}, "Paste the Software Depot ID above ", h("b", {}, id || ""), " and complete the registration (use a descriptive name, e.g. the VM hostname)."),
        h("li", {}, "Copy the ", h("b", {}, "activation code"), " that is displayed and paste it below.")));
  }
  if (s.depot_id) showId(s.depot_id);
  const genOut = h("div");
  const genBtn = h("button", { class: "btn" }, "Generate Software Depot ID");
  genBtn.addEventListener("click", () => busy(genBtn, async () => {
    const r = await api("POST", "/api/auth/depot-id");
    state.session.depot_id = r.depot_id; showId(r.depot_id, r.registration_url);
    clear(genOut).append(h("details", {}, h("summary", { class: "muted" }, "Raw tool output"), h("pre", { class: "out" }, r.output)));
  }).catch(() => {}));
  m.append(h("div", { class: "card hero" }, h("h2", {}, "Step A · Software Depot ID"),
    h("p", { class: "muted" }, "Runs: vcf-download-tool configuration generate --software-depot-id"), genBtn, idBox, genOut));

  const kind = h("select", {}, h("option", { value: "activation" }, "Activation code (recommended, required for ESX & artifacts)"),
    h("option", { value: "token" }, "Download token (legacy)"));
  const val = h("input", { type: "password", autocomplete: "off", placeholder: "paste here" });
  const status = h("div");
  function showStatus() {
    const c = state.session.credential;
    clear(status).append(c && c.set ? alertBox("ok", `✔ ${c.kind === "token" ? "Download token" : "Activation code"} loaded in memory for this session.`)
      : alertBox("warn", "No activation code / token loaded yet."));
  }
  showStatus();
  const saveBtn = h("button", { class: "btn" }, "Use for this session");
  saveBtn.addEventListener("click", () => busy(saveBtn, async () => {
    await api("POST", "/api/auth/credentials", { kind: kind.value, value: val.value }); val.value = "";
    state.session.credential = { set: true, kind: kind.value }; showStatus(); renderConn(); toast("Credential loaded (memory only)");
  }).catch(() => {}));
  const verOut = h("div");
  const verifyBtn = h("button", { class: "btn ghost" }, "Verify with Broadcom");
  verifyBtn.addEventListener("click", () => busy(verifyBtn, async () => {
    const r = await api("POST", "/api/auth/verify");
    clear(verOut).append(r.ok ? alertBox("ok", "✔ Broadcom accepted the credential (releases list succeeded).") : alertBox("err", "Verification failed — see output."));
    const t = renderTable(r.table); if (t) verOut.append(t);
    verOut.append(h("details", {}, h("summary", { class: "muted" }, "Raw output"), h("pre", { class: "out" }, r.output)));
  }).catch(() => {}));
  const forgetBtn = h("button", { class: "btn danger" }, "Forget");
  forgetBtn.addEventListener("click", async () => { await api("DELETE", "/api/auth/credentials"); state.session.credential = { set: false }; showStatus(); });
  m.append(card(h("h2", {}, "Step B · Activation code"),
    h("div", { class: "row" }, field("Type", kind), field("Value", val, "Kept in server memory only; written to a 0600 temp file on the VM only while a command runs.")),
    h("div", { class: "row" }, saveBtn, verifyBtn, forgetBtn), status, verOut,
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "btn ghost", onclick: () => go("depot") }, "Next: Depot & Proxy →"))));
}

// ------------------------------------------------------------------ VIEW: depot & proxy
async function viewDepot() {
  if (needTool()) return;
  const m = clear(main());
  const s = state.session; const st = s.settings || {};
  m.append(h("h1", {}, "Depot store & proxy"),
    h("p", { class: "lead" }, "The depot store is the folder where binaries and metadata are downloaded. If you also publish it with the Depot Web Server step, it becomes the web root of your VCF offline depot (Broadcom recommends a dedicated disk of 1 TB or more)."));
  const path = h("input", { value: st.depot_store || "/var/www/vcf-depot" });
  const usage = h("div");
  async function showUsage() {
    clear(usage);
    if (!state.session.settings.depot_store) return;
    try {
      const u = await api("GET", "/api/depot/usage");
      if (!u.exists) return usage.append(alertBox("warn", "Folder does not exist yet."));
      const pct = u.fs_kb ? Math.round(100 * u.fs_used_kb / u.fs_kb) : 0;
      usage.append(h("dl", { class: "kv" }, h("dt", {}, "Depot content"), h("dd", {}, fmtKB(u.total_kb)),
        h("dt", {}, "Filesystem"), h("dd", {}, `${fmtKB(u.fs_used_kb)} used of ${fmtKB(u.fs_kb)} · ${fmtKB(u.fs_avail_kb)} free`)),
        h("div", { class: "progress" }, h("div", { style: `width:${pct}%` })),
        u.fs_avail_kb < 200 * 1024 * 1024 ? alertBox("warn", "Less than 200 GB free — VCF binaries need a lot of space.") : null);
      if (u.dirs.length) usage.append(renderTable({ columns: ["Folder", "Size"], rows: u.dirs.map(d => ({ Folder: d.path, Size: fmtKB(d.kb) })) }));
    } catch (e) { usage.append(alertBox("err", e.message)); }
  }
  const useBtn = h("button", { class: "btn" }, "Create / use folder");
  useBtn.addEventListener("click", () => busy(useBtn, async () => {
    await api("POST", "/api/depot/create", { path: path.value.trim() });
    state.session.settings.depot_store = path.value.trim(); markDone(); toast("Depot store set"); showUsage();
  }).catch(() => {}));
  const depotPicker = folderPicker(path, { dirsOnly: true });
  m.append(card(h("h2", {}, "Depot store"), h("div", { class: "row" }, field("Folder on VM", path, "Created with sudo if needed and owned by your SSH user"), depotPicker.button, useBtn,
    h("button", { class: "btn ghost", onclick: showUsage }, "Refresh usage")), depotPicker.box, usage));
  showUsage();

  const ps = h("input", { value: st.proxy_server || "", placeholder: "proxy.example.com:3128" });
  const phttps = h("input", { type: "checkbox", checked: !!st.proxy_https });
  const pu = h("input", { value: st.proxy_user || "" });
  const pp = h("input", { type: "password", autocomplete: "off", placeholder: s.proxy_password_in_memory ? "(set — leave empty to keep)" : "" });
  const pBtn = h("button", { class: "btn" }, "Save proxy");
  pBtn.addEventListener("click", () => busy(pBtn, async () => {
    const body = { proxy_server: ps.value.trim(), proxy_https: phttps.checked, proxy_user: pu.value.trim() };
    if (pp.value) body.proxy_password = pp.value;
    const r = await api("PUT", "/api/settings", body); pp.value = "";
    Object.assign(state.session.settings, body); delete state.session.settings.proxy_password;
    state.session.proxy_password_in_memory = r.proxy_password_in_memory; toast("Proxy settings saved — applied to every command that supports a proxy");
  }).catch(() => {}));
  const ca = h("textarea", { placeholder: "-----BEGIN CERTIFICATE-----" });
  const caAlias = h("input", { value: "vcfw-proxy-ca" });
  const caOut = h("div");
  const caBtn = h("button", { class: "btn ghost" }, "Import CA into tool JRE");
  caBtn.addEventListener("click", () => busy(caBtn, async () => {
    const r = await api("POST", "/api/proxy/ca", { pem: ca.value, alias: caAlias.value });
    clear(caOut).append(alertBox(r.rc === 0 ? "ok" : "err", r.rc === 0 ? "Certificate imported" : "Import failed"), h("pre", { class: "out" }, r.output));
  }).catch(() => {}));
  m.append(card(h("h2", {}, "Internet proxy (optional)"),
    h("p", { class: "muted" }, "Used for binaries, artifacts, metadata, releases and esx commands. Kerberos / NTLMv2 proxies are not supported by VCF."),
    h("div", { class: "row" }, field("--proxy-server", ps), field("--proxy-user", pu), field("Proxy password (memory only)", pp)),
    h("label", { class: "check" }, phttps, "--proxy-https (proxy uses HTTPS)"),
    h("div", { class: "row", style: "margin-top:10px" }, pBtn),
    h("h3", {}, "HTTPS proxy CA certificate"),
    h("p", { class: "muted" }, "--proxy-https requires the proxy CA in the tool's JRE trust store; the wizard runs keytool for you."),
    field("CA certificate (PEM)", ca), h("div", { class: "row" }, field("Alias", caAlias), caBtn), caOut));
}

// ------------------------------------------------------------------ VIEW: downloads
const DL_TABS = [["binaries", "VCF binaries"], ["artifacts", "Artifacts (9.1.1+)"], ["releases", "Releases"], ["esx", "ESX"], ["metadata", "Metadata"]];
async function viewDownloads() {
  if (needTool()) return;
  const m = clear(main());
  m.append(h("h1", {}, "Available downloads"),
    h("p", { class: "lead" }, "List what Broadcom offers for your entitlement, pick bundles and download them into the depot store as background jobs."));
  if (!state.session.credential || !state.session.credential.set) m.append(alertBox("warn", "Load an activation code first (Authentication step)."));
  if (!state.session.settings.depot_store) m.append(alertBox("warn", "Set the depot store folder first (Depot & Proxy step)."));
  const tabs = h("div", { class: "tabs" });
  const body = h("div");
  const active = state.dlTab || "binaries";
  DL_TABS.forEach(([k, label]) => tabs.append(h("button", { class: k === active ? "active" : "", onclick: () => { state.dlTab = k; viewDownloads(); } }, label)));
  m.append(tabs, body);
  ({ binaries: dlBundles, artifacts: dlBundles, releases: dlReleases, esx: dlEsx, metadata: dlMetadata })[active](body, active);
}
function catalogCmd(key) {
  for (const cmds of Object.values(state.meta.catalog)) for (const c of cmds) if (c.key === key) return c;
  return null;
}
function dlBundles(body, kind) {
  const listCmd = catalogCmd(kind + " list");
  const filterOpts = listCmd.options.filter(o => o.group === "Filters");
  const defaults = state.dlFilters && state.dlFilters[kind] || (kind === "binaries" ? { sku: "VCF", "vcf-version": "9.1", type: "INSTALL" } : { sku: "VCF", "vcf-version": "9.1" });
  const form = optionForm(filterOpts, defaults);
  const out = h("div"); let selected = [];
  const selInfo = h("span", { class: "muted" }, "0 selected");
  const listBtn = h("button", { class: "btn" }, "List available");
  const dlSel = h("button", { class: "btn", disabled: true }, "Download selected");
  const dlAll = h("button", { class: "btn ghost" }, "Download everything matching filters");
  listBtn.addEventListener("click", () => busy(listBtn, async () => {
    const values = collect(form); state.dlFilters = { ...(state.dlFilters || {}), [kind]: values };
    const r = await api("POST", "/api/run", { command: kind + " list", values });
    clear(out);
    if (r.rc !== 0) out.append(alertBox("err", "The tool reported an error — see raw output."));
    const t = renderTable(r.table, { selectable: true, onSelect: (ids) => { selected = ids; selInfo.textContent = `${ids.length} selected`; dlSel.disabled = !ids.length; } });
    out.append(t || alertBox("info", "No table found in the output."), h("details", {}, h("summary", { class: "muted" }, "Raw output"), h("pre", { class: "out" }, r.output)));
  }).catch(() => {}));
  dlSel.addEventListener("click", () => busy(dlSel, async () => {
    const r = await api("POST", "/api/downloads/start", { kind, ids: selected });
    state.openJob = r.job_id; toast("Download job started"); go("jobs");
  }).catch(() => {}));
  dlAll.addEventListener("click", () => busy(dlAll, async () => {
    const values = collect(form);
    if (!confirm(`Download ALL ${kind} matching these filters into ${state.session.settings.depot_store}?`)) return;
    const r = await api("POST", "/api/run", { command: kind + " download", values });
    state.openJob = r.job_id; go("jobs");
  }).catch(() => {}));
  body.append(card(h("h2", {}, kind === "binaries" ? "Filter VCF binaries" : "Filter workload artifacts"),
    h("p", { class: "muted" }, kind === "binaries" ? "Tip: SKU + version + type INSTALL + automated-install = exactly what the VCF Installer needs." : "Artifacts are Supervisor, VKS, VCF services and CLI packages (OCI images are downloaded as TAR)."),
    form, h("div", { class: "row" }, listBtn, dlSel, dlAll, selInfo)), out);
}
function dlReleases(body) {
  const ver = h("input", { placeholder: "empty = all releases, or e.g. 9.1.0" });
  const out = h("div");
  const btn = h("button", { class: "btn" }, "List releases");
  btn.addEventListener("click", () => busy(btn, async () => {
    const values = ver.value.trim() ? { "vcf-version": ver.value.trim() } : {};
    renderResult(await api("POST", "/api/run", { command: "releases list", values }), out);
  }).catch(() => {}));
  body.append(card(h("h2", {}, "VCF releases"), h("div", { class: "row" }, field("--vcf-version", ver, "With a version: products in that release"), btn)), out);
}
function dlEsx(body) {
  const out = h("div");
  const getBtn = h("button", { class: "btn ghost" }, "Show ESX configuration");
  getBtn.addEventListener("click", () => busy(getBtn, async () => renderResult(await api("POST", "/api/run", { command: "esx configuration", values: { get: true } }), out)).catch(() => {}));
  const dis = h("input", { placeholder: "embeddedEsx-6.7-INTL, esxio-9.1-INTL, armEsx-9.1-INTL" });
  const en = h("input", { placeholder: "embeddedEsx-9.1-INTL" });
  const addUrl = h("input", { placeholder: "https://vendor.example.com/index.xml" });
  const rmUrl = h("input");
  const applyBtn = h("button", { class: "btn ghost" }, "Apply configuration changes");
  applyBtn.addEventListener("click", () => busy(applyBtn, async () => {
    const values = {};
    if (dis.value.trim()) values["disable-host"] = dis.value.trim();
    if (en.value.trim()) values["enable-host"] = en.value.trim();
    if (addUrl.value.trim()) values["add-url"] = addUrl.value.trim();
    if (rmUrl.value.trim()) values["remove-url"] = rmUrl.value.trim();
    renderResult(await api("POST", "/api/run", { command: "esx configuration", values }), out);
  }).catch(() => {}));
  const force = h("input", { type: "checkbox" });
  const dlBtn = h("button", { class: "btn" }, "Download ESX binaries + metadata");
  dlBtn.addEventListener("click", () => busy(dlBtn, async () => {
    const r = await api("POST", "/api/run", { command: "esx download", values: force.checked ? { force: true } : {} });
    state.openJob = r.job_id; go("jobs");
  }).catch(() => {}));
  const mdBtn = h("button", { class: "btn ghost" }, "Download ESX metadata only");
  mdBtn.addEventListener("click", () => busy(mdBtn, async () => {
    const r = await api("POST", "/api/run", { command: "esx metadata", values: {} }); state.openJob = r.job_id; go("jobs");
  }).catch(() => {}));
  body.append(card(h("h2", {}, "ESX patches & updates (replaces UMDS)"),
    h("p", { class: "muted" }, "Requires an activation code. Disable host platforms you don't need to save a lot of storage (6.7, esxio/DPU, Arm…). Progress is logged to logs/esximage.log (see Tool Logs)."),
    h("div", { class: "row" }, getBtn),
    h("div", { class: "row" }, field("Disable host platforms (-D)", dis), field("Enable host platforms (-E)", en)),
    h("div", { class: "row" }, field("Add third-party depot URL", addUrl), field("Remove depot URL", rmUrl), applyBtn),
    h("hr", { style: "border-color:#333;margin:18px 0" }),
    h("label", { class: "check" }, force, "--force (clean existing ESX content first)"),
    h("div", { class: "row", style: "margin-top:10px" }, dlBtn, mdBtn)), out);
}
function dlMetadata(body) {
  const out = h("div");
  const btn = h("button", { class: "btn" }, "Download all VCF metadata");
  btn.addEventListener("click", () => busy(btn, async () => {
    const r = await api("POST", "/api/run", { command: "metadata download", values: {} }); state.openJob = r.job_id; go("jobs");
  }).catch(() => {}));
  body.append(card(h("h2", {}, "Metadata"), h("p", { class: "muted" }, "Unified release manifest, product version catalog, vSAN HCL and compatibility data (ESX metadata is under the ESX tab). Binaries downloads already include metadata — run this to refresh it."), btn), out);
}

// ------------------------------------------------------------------ VIEW: jobs
async function viewJobs() {
  if (needTool()) return;
  const m = clear(main());
  m.append(h("h1", {}, "Jobs"), h("p", { class: "lead" }, "Long-running commands run detached on the VM (setsid) — they survive browser closes, pod restarts and SSH drops. Secrets used by a job are deleted the moment it ends."));
  const listBox = h("div"); const detail = h("div");
  m.append(card(h("div", { class: "row" }, h("h2", { style: "margin:0" }, "Recent jobs"), h("button", { class: "btn ghost small", onclick: load }, "Refresh")), listBox), detail);
  async function load() {
    try {
      const r = await api("GET", "/api/jobs");
      clear(listBox);
      if (!r.jobs.length) return listBox.append(h("p", { class: "muted" }, "No jobs yet."));
      const tb = h("tbody");
      r.jobs.forEach(j => tb.append(h("tr", { class: state.openJob === j.id ? "sel" : "", style: "cursor:pointer", onclick: () => { state.openJob = j.id; openJob(j.id); load(); } },
        h("td", {}, h("span", { class: "badge " + j.state }, j.state)), h("td", {}, j.title), h("td", { class: "muted" }, new Date(j.created * 1000).toLocaleString()), h("td", { class: "mono muted" }, j.id))));
      listBox.append(h("div", { class: "table-wrap" }, h("table", { class: "data" }, h("thead", {}, h("tr", {}, h("th", {}, "State"), h("th", {}, "Job"), h("th", {}, "Created"), h("th", {}, "ID"))), tb)));
    } catch (e) { toast(e.message, true); }
  }
  let logOffset = 0, logTimer = null;
  async function openJob(id) {
    if (logTimer) clearInterval(logTimer);
    logOffset = 0;
    const st = h("span", { class: "badge" }); const pct = h("div"); const bar = h("div", { class: "progress" }, pct);
    const pre = h("pre", { class: "out tall" });
    const cancel = h("button", { class: "btn danger small" }, "Cancel job");
    const del = h("button", { class: "btn ghost small" }, "Delete job record");
    cancel.addEventListener("click", async () => { if (confirm("Cancel this job?")) { await api("POST", `/api/jobs/${id}/cancel`); toast("Cancel requested"); } });
    del.addEventListener("click", async () => { try { await api("DELETE", `/api/jobs/${id}`); clear(detail); load(); } catch (e) { toast(e.message, true); } });
    clear(detail).append(card(h("div", { class: "row" }, h("h2", { style: "margin:0" }, "Job " + id), st, cancel, del), bar, pre));
    async function tick() {
      try {
        const s = await api("GET", `/api/jobs/${id}`);
        st.className = "badge " + s.state; st.textContent = s.state + (s.exit_code !== null ? ` (exit ${s.exit_code})` : "");
        const lg = await api("GET", `/api/jobs/${id}/log?offset=${logOffset}`);
        if (lg.data) { pre.append(lg.data); pre.scrollTop = pre.scrollHeight; logOffset = lg.next_offset; }
        const all = pre.textContent; const ms = [...all.matchAll(/(\d{1,3}(?:\.\d+)?)\s?%/g)];
        if (ms.length) pct.style.width = Math.min(100, parseFloat(ms[ms.length - 1][1])) + "%";
        if (s.state === "succeeded") pct.style.width = "100%";
        cancel.hidden = !(s.state === "running" || s.state === "starting");
        if (!["running", "starting"].includes(s.state)) { clearInterval(logTimer); load(); }
      } catch (e) { clearInterval(logTimer); }
    }
    await tick(); logTimer = setInterval(tick, 2000); state.pollers.push(logTimer);
  }
  await load();
  if (state.openJob) openJob(state.openJob);
  state.pollers.push(setInterval(load, 10000));
}

// ------------------------------------------------------------------ VIEW: depot web server
async function viewDepotWeb() {
  if (needSession()) return;
  const m = clear(main());
  const s = state.session; const dw = (s.settings && s.settings.depot_web) || {};
  const ips = ((state.env && state.env.IPS) || "").trim().split(/\s+/).filter(Boolean);
  m.append(h("h1", {}, "Offline depot web server"),
    h("p", { class: "lead" }, "Publishes the depot store over HTTPS with nginx so VCF Installer, SDDC Manager and VCF Operations can use it as an Offline Depot. Implements Broadcom's \"Set Up an Offline Depot Web Server\" layout: basic auth on PROD/COMP and PROD/metadata, open vSAN HCL and UMDS patch store, TLS 1.2/1.3."));
  const name = h("input", { value: dw.server_name || (state.env && state.env.HOSTNAME) || "" });
  const ip = h("input", { value: dw.ip || ips[0] || s.host });
  const root = h("input", { value: dw.depot_root || s.settings.depot_store || "/var/www/vcf-depot" });
  const mode = h("select", {}, h("option", { value: "https-basic" }, "HTTPS + basic authentication (recommended)"),
    h("option", { value: "https" }, "HTTPS without authentication"), h("option", { value: "http" }, "HTTP without authentication"));
  mode.value = dw.mode || "https-basic";
  const port = h("input", { type: "number", placeholder: "443 / 80", value: dw.port || "" });
  const user = h("input", { value: dw.username || "vcfdepot" });
  const pw = h("input", { type: "password", autocomplete: "off", placeholder: "used once, stored only as a SHA-512 hash on the VM" });
  const sudo = h("input", { type: "password", autocomplete: "off", placeholder: s.sudo_password_in_memory ? "(using login password)" : "required unless passwordless sudo" });
  const cert = h("textarea", { placeholder: "optional: CA-signed certificate chain (PEM). Empty = self-signed with SAN for name + IP" });
  const key = h("textarea", { placeholder: "optional: private key (PEM)" });
  const regen = h("input", { type: "checkbox" });
  const out = h("div");
  const body = () => ({ server_name: name.value.trim(), ip: ip.value.trim(), depot_root: root.value.trim(), mode: mode.value,
    port: port.value ? +port.value : null, username: user.value.trim(), basic_password: pw.value || null,
    sudo_password: sudo.value || null, cert_pem: cert.value.trim() || null, key_pem: key.value.trim() || null, regenerate_cert: regen.checked });
  const prevBtn = h("button", { class: "btn ghost" }, "Preview nginx config");
  prevBtn.addEventListener("click", () => busy(prevBtn, async () => {
    const r = await api("POST", "/api/depot-web/preview", body());
    clear(out).append(card(h("h2", {}, "nginx site (" + r.url + ")"), h("pre", { class: "out" }, r.nginx_conf)));
  }).catch(() => {}));
  const applyBtn = h("button", { class: "btn" }, "Install & configure");
  applyBtn.addEventListener("click", () => busy(applyBtn, async () => {
    const r = await api("POST", "/api/depot-web/apply", body()); pw.value = ""; sudo.value = "";
    state.session.settings.depot_web = { url: r.url }; markDone();
    clear(out);
    if (r.rc !== 0) { out.append(alertBox("err", "Setup failed"), h("pre", { class: "out" }, r.output)); return; }
    const certBtn = r.certificate_pem ? h("button", { class: "btn ghost small", onclick: () => {
      const a = h("a", { href: URL.createObjectURL(new Blob([r.certificate_pem], { type: "application/x-pem-file" })), download: "vcf-offline-depot.crt" }); a.click(); } }, "Download certificate") : null;
    out.append(h("div", { class: "card hero" }, h("h2", {}, "✔ Offline depot is online"),
      h("dl", { class: "kv" }, h("dt", {}, "Depot URL"), h("dd", {}, r.url, " ", h("button", { class: "btn small ghost", onclick: () => copy(r.url) }, "Copy")),
        r.username ? [h("dt", {}, "Username"), h("dd", {}, r.username), h("dt", {}, "Password"), h("dd", {}, "the one you entered")] : null,
        r.certificate_sha256 ? [h("dt", {}, "Cert SHA-256"), h("dd", { class: "mono" }, r.certificate_sha256)] : null), certBtn,
      h("h3", {}, "Connect VCF to it"),
      h("ol", { class: "steps" },
        h("li", {}, h("b", {}, "VCF Installer: "), "Depot Settings and Binary Management → Offline Depot → Configure, enter the URL above, port, and the username/password."),
        h("li", {}, h("b", {}, "VCF Operations (9.x): "), "Fleet Management → Lifecycle → VCF Management → Depot Configuration → Offline Depot, same values."),
        h("li", {}, h("b", {}, "SDDC Manager 5.2: "), "Administration → Online Depot → Offline Depot, same values."),
        h("li", {}, "If you used the self-signed certificate, import it into the trust store of the VCF appliance (or replace it with a CA-signed one here).")),
      h("details", {}, h("summary", { class: "muted" }, "Setup log"), h("pre", { class: "out" }, r.output))));
  }).catch(() => {}));
  const testBtn = h("button", { class: "btn ghost" }, "Test depot");
  testBtn.addEventListener("click", () => busy(testBtn, async () => {
    const r = await api("POST", "/api/depot-web/test", {});
    toast(`${r.url}: / → HTTP ${r.root_status}, /PROD/COMP/ → HTTP ${r.comp_status}`);
  }).catch(() => {}));
  m.append(card(
    h("div", { class: "row" }, field("Server name (FQDN)", name, "Used for the certificate CN/SAN"), field("IP address", ip)),
    h("div", { class: "row" }, field("Web root = depot store", root), field("Mode", mode), h("div", { class: "field small" }, h("label", {}, "Port"), port)),
    h("div", { class: "row" }, field("Basic-auth user", user), field("Basic-auth password", pw), field("sudo password", sudo)),
    h("details", {}, h("summary", {}, "Use my own certificate"), h("div", { class: "row" }, field("Certificate (PEM)", cert), field("Private key (PEM)", key)),
      h("label", { class: "check" }, regen, "Regenerate the self-signed certificate")),
    h("div", { class: "row", style: "margin-top:12px" }, prevBtn, applyBtn, testBtn)), out);
}

// ------------------------------------------------------------------ VIEW: all commands
async function viewCommands() {
  if (needTool()) return;
  const m = clear(main());
  m.append(h("h1", {}, "All commands"), h("p", { class: "lead" }, "Every vcf-download-tool command and option, as a form. Authentication, depot store and proxy are filled in automatically from the wizard unless you override them. Use \"Live --help\" for options that only exist in your installed tool build."));
  const list = h("div", { class: "cmd-list" }); const pane = h("div", { class: "grow" });
  for (const [grp, cmds] of Object.entries(state.meta.catalog)) {
    list.append(h("div", { class: "grp" }, grp));
    cmds.forEach(c => list.append(h("a", { class: state.cmd === c.key ? "active" : "", onclick: () => { state.cmd = c.key; viewCommands(); } }, c.key)));
  }
  m.append(h("div", { class: "split" }, card(list), h("div", { class: "grow" }, pane)));
  const c = catalogCmd(state.cmd || "binaries list");
  const form = optionForm(c.options);
  const extra = h("input", { placeholder: "extra raw arguments, e.g. --some-new-flag value" });
  const bg = h("input", { type: "checkbox", checked: c.long_running });
  const out = h("div");
  const runBtn = h("button", { class: "btn" }, "Run");
  runBtn.addEventListener("click", () => busy(runBtn, async () => {
    const values = collect(form); if (extra.value.trim()) values._extra = extra.value.trim();
    renderResult(await api("POST", "/api/run", { command: c.key, values, background: bg.checked }), out);
  }).catch(() => {}));
  pane.append(card(h("h2", {}, "vcf-download-tool " + c.key), h("p", { class: "muted" }, c.help, c.since ? ` (tool ${c.since}+)` : ""),
    c.fixed_args.length ? h("div", { class: "cmdline" }, "always adds: " + c.fixed_args.join(" ")) : null,
    form, field("Extra arguments", extra), h("label", { class: "check" }, bg, "Run as background job"),
    h("div", { class: "row", style: "margin-top:10px" }, runBtn)), out);
}

// ------------------------------------------------------------------ VIEW: live --help (advanced)
async function viewAdvanced() {
  if (needTool()) return;
  const m = clear(main());
  m.append(h("h1", {}, "Live --help (advanced)"), h("p", { class: "lead" }, "Reads --help from the tool installed on the VM and builds a form from it, so every option of your exact build is available — including ones newer than this wizard."));
  const path = state.advPath || [];
  const crumbs = h("div", { class: "row" }, h("button", { class: "btn ghost small", onclick: () => { state.advPath = []; viewAdvanced(); } }, "vcf-download-tool"),
    path.map((p, i) => h("button", { class: "btn ghost small", onclick: () => { state.advPath = path.slice(0, i + 1); viewAdvanced(); } }, p)));
  const box = h("div", {}, h("p", { class: "muted" }, h("span", { class: "spinner" }), "Reading help…"));
  m.append(card(crumbs), box);
  let help;
  try { help = await api("GET", "/api/tool/help?cmd=" + encodeURIComponent(path.join(" "))); }
  catch (e) { clear(box).append(alertBox("err", e.message)); return; }
  clear(box);
  if (help.commands.length) {
    box.append(card(h("h2", {}, "Sub-commands"), h("div", { class: "row" }, help.commands.map(c => h("button", { class: "btn ghost", onclick: () => { state.advPath = [...path, c]; viewAdvanced(); } }, c)))));
  }
  if (help.options.length && path.length) {
    const form = h("div");
    const groups = {};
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
    runBtn.addEventListener("click", () => busy(runBtn, async () => {
      const values = {}; const secret_names = [];
      form.querySelectorAll("[data-raw]").forEach(el => {
        if (el.type === "checkbox") { if (el.checked) values[el.dataset.raw] = true; }
        else if (el.value.trim()) { values[el.dataset.raw] = el.value.trim(); if (el.dataset.secret) secret_names.push(el.dataset.raw); }
      });
      renderResult(await api("POST", "/api/run-raw", { path, values, secret_names, background: bg.checked }), out);
    }).catch(() => {}));
    box.append(card(h("h2", {}, "vcf-download-tool " + path.join(" ")), help.description ? h("p", { class: "muted" }, help.description) : null,
      help.usage ? h("div", { class: "cmdline" }, help.usage) : null, form,
      h("p", { class: "muted" }, "Leave the activation-code/token fields empty to use the code loaded in Authentication. Secrets are written to a 0600 temp file only while the command runs."),
      h("label", { class: "check" }, bg, "Run as background job"), h("div", { class: "row", style: "margin-top:10px" }, runBtn)), out);
  }
  box.append(card(h("h3", {}, "Raw --help"), h("pre", { class: "out" }, help.raw)));
}

// ------------------------------------------------------------------ VIEW: tool logs
async function viewLogs() {
  if (needTool()) return;
  const m = clear(main());
  m.append(h("h1", {}, "Tool logs"), h("p", { class: "lead" }, "Logs written by vcf-download-tool on the VM (tail)."));
  const sel = h("select"); const pre = h("pre", { class: "out tall" });
  async function load(name) {
    const r = await api("GET", "/api/tool/logs?name=" + encodeURIComponent(name || sel.value || "vcf-download-tool.log"));
    if (!sel.options.length || name === undefined) { clear(sel); r.files.forEach(f => sel.append(h("option", { value: f, selected: f === r.name ? "selected" : null }, f))); }
    pre.textContent = r.data || "(empty or not found)"; pre.scrollTop = pre.scrollHeight;
  }
  sel.addEventListener("change", () => load(sel.value));
  m.append(card(h("div", { class: "row" }, field("Log file", sel), h("button", { class: "btn ghost", onclick: () => load(sel.value).catch(e => toast(e.message, true)) }, "Refresh")), pre));
  load().catch(e => toast(e.message, true));
}

const VIEWS = { connect: viewConnect, tool: viewTool, auth: viewAuth, depot: viewDepot, downloads: viewDownloads, jobs: viewJobs,
  depotweb: viewDepotWeb, commands: viewCommands, advanced: viewAdvanced, logs: viewLogs };

// ------------------------------------------------------------------ boot
(async function boot() {
  $("#year").textContent = new Date().getFullYear();
  document.querySelectorAll("#nav a").forEach(a => a.addEventListener("click", () => go(a.dataset.view)));
  $("#logout").addEventListener("click", async () => { await api("DELETE", "/api/session").catch(() => {}); state.session = null; state.env = null; renderConn(); go("connect"); route(); });
  state.meta = await api("GET", "/api/meta");
  $("#ver").textContent = "v" + state.meta.version;
  await refreshSession();
  if (state.session && !state.env) { try { state.env = await api("GET", "/api/env"); } catch (_) {} }
  route();
})();
