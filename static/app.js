"use strict";
const $ = s => document.querySelector(s);
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const link = u => /^https?:\/\//i.test(u || "") ? `<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60))}</a>` : esc(u);
const tag = v => `<span class="tag ${esc(v)}">${esc(v)}</span>`;
const opts = (list, sel) => list.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(v)}"${v == sel ? " selected" : ""}>${esc(t)}</option>`; }).join("");
const table = (head, rows) => rows.length ? `<table><tr>${head.map(h => `<th>${h}</th>`).join("")}</tr>${rows.join("")}</table>` : `<p class="sub">Nothing here yet.</p>`;
let META, VIEW = location.hash.slice(1) || "Dashboard", STATE = {strategy: "category", rid: null, filters: {}, markets: JSON.parse(localStorage.getItem("markets") || '["United Kingdom"]')};
const catOptions = list => list.map(c => [c.slug, "\u00a0\u00a0".repeat(c.depth) + `${c.name} (${c.products})`]);
function marketPicker() {
  const regions = [...new Set(META.countries.map(c => c.region))];
  return `<fieldset class="markets"><legend>Target markets (select one or more)</legend>${regions.map(r => `<div class="region"><label class="chk head"><input type="checkbox" ${META.countries.filter(c => c.region === r).every(c => STATE.markets.includes(c.name)) ? "checked" : ""} onchange="setRegion('${r}',this.checked)">${esc(r)}</label>
  ${META.countries.filter(c => c.region === r).map(c => `<label class="chk"><input type="checkbox" value="${esc(c.name)}" ${STATE.markets.includes(c.name) ? "checked" : ""} onchange="setMarket(this.value,this.checked)">${esc(c.name)}</label>`).join("")}</div>`).join("")}</fieldset>`;
}
function saveMarkets() { localStorage.setItem("markets", JSON.stringify(STATE.markets)); }
function setMarket(name, on) { STATE.markets = STATE.markets.filter(m => m !== name).concat(on ? [name] : []); saveMarkets(); }
function setRegion(region, on) { for (const c of META.countries.filter(c => c.region === region)) setMarket(c.name, on); document.querySelectorAll(".markets input[value]").forEach(i => i.checked = STATE.markets.includes(i.value)); }

function toast(m) { const t = $("#toast"); t.textContent = m; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => t.hidden = true, 6000); }
async function api(path, body) {
  const r = await fetch(path, body ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)} : {});
  const d = await r.json();
  if (!r.ok) { toast(d.error || "Request failed"); throw new Error(d.error); }
  return d;
}
async function runJob(path, body, title) {
  const {job} = await api(path, body), box = $("#job");
  box.hidden = false;
  for (;;) {
    const j = await api("/api/job?id=" + job);
    box.textContent = `${title}: ${j.progress}`;
    if (j.status !== "running") {
      box.hidden = true;
      if (j.status === "failed") { toast(j.error); throw new Error(j.error); }
      return JSON.parse(j.result || "null");
    }
    await new Promise(r => setTimeout(r, 1200));
  }
}

const VIEWS = {
  async Dashboard() {
    const d = await api("/api/dashboard");
    const perf = rows => table(["Name", "Companies", "Responses"], rows.map(r => `<tr><td>${esc(r.name)}</td><td>${r.companies}</td><td>${r.responses}</td></tr>`));
    return `<h1>Dashboard</h1><p class="sub">Marketing performance. *Delivered = accepted by the mail server and not bounced.</p>
    <div class="grid">${Object.entries(d.stats).map(([k, v]) => `<div class="stat"><b>${v}</b><span>${esc(k)}</span></div>`).join("")}</div>
    <div class="card"><h2>Best-performing categories / products</h2>${perf(d.by_category)}</div>
    <div class="card"><h2>Target markets</h2>${perf(d.by_market)}</div>
    <div class="card"><h2>Telephone results</h2>${table(["Outcome", "Calls"], d.calls.map(c => `<tr><td>${esc(c.outcome)}</td><td>${c.n}</td></tr>`))}</div>
    <div class="card"><h2>Follow-ups</h2>${table(["Company", "Date", "Status"], d.follow_ups.map(c => `<tr class="click" onclick="openCompany(${c.id})"><td>${esc(c.name)}</td><td>${esc(c.follow_up)}</td><td>${tag(c.status)}</td></tr>`))}</div>`;
  },

  async Research() {
    const list = await api("/api/researches");
    STATE.rid = STATE.rid || (list[0] && list[0].id);
    const s = STATE.strategy;
    const picker = s === "category" ? `<label>PONDESK category<select id="cat" style="min-width:360px">${opts([["", "Choose a category..."], ...catOptions(META.categories)], STATE.cat)}</select></label>`
      : s === "industry" ? `<label>PONDESK industry<select id="ind" style="min-width:360px">${opts([["", "Choose an industry..."], ...catOptions(META.industries)], STATE.ind)}</select></label>`
      : `<label>Category<select id="pcat" onchange="productFilters(true)">${opts([["", "All categories"], ...catOptions(META.categories)], STATE.pcat)}</select></label>
         <label>Manufacturer<select id="pbrand" onchange="findProduct()"><option value="">All manufacturers</option></select></label>
         <label>Name / model / part number<input id="pq" size="28" value="${esc(STATE.pq)}" oninput="clearTimeout(this._t);this._t=setTimeout(findProduct,350)" placeholder="e.g. RTX A4000"></label>
         <label style="flex-basis:100%">Product<select id="prod" size="8" style="width:100%"></select></label><small id="pcount"></small>`;
    let result = "";
    if (STATE.rid) {
      const r = await api("/api/research?id=" + STATE.rid), d = r.data;
      if (r.source.includes("still working")) watchResearch(r.id);
      result = `<div class="card" id="result">${r.source.includes("still working") ? `<div class="note">Quick result shown below. Local AI is still improving it (2-5 minutes); this page updates itself. You can already find companies.</div>` : ""}<h2>${esc(r.label)}</h2><p class="sub">${esc(d.summary)} Analysis by: ${esc(r.source)}${d.product_count ? ` · ${d.product_count} product(s) analysed` : ""}</p>
      ${table(["Question", "Answer"], [["Product type", d.product_type], ["Market", d.market], ["Applications", (d.applications || []).join(", ")], ["Likely buyers", (d.likely_buyers || []).join("; ")], ["Suitable for", (d.suitability || []).join(", ")], ["Target markets", (d.markets || []).join(", ")], ...(d.relevant_categories ? [["Relevant product categories", d.relevant_categories.map(c => `${c.name} (${c.n})`).join(", ")]] : [])].map(([a, b]) => `<tr><td>${a}</td><td>${esc(b)}</td></tr>`))}</div>
      <div class="card"><h2>PONDESK products (sample)</h2>${(d.sample_products || []).map(p => `<div>${esc(p.name)} <a href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">view</a></div>`).join("")}</div>
      <div class="card"><h2>Market segments</h2>${table(["Segment", "Potential customers", "Strength", "Why", "Decision-makers", ""], d.segments.map(g => `<tr><td><b>${esc(g.name)}</b></td><td>${esc(g.customers)}</td><td>${g.strength}</td><td>${esc(g.why)}</td><td>${esc(g.titles.join(", "))}</td><td><button class="btn small" onclick="findCompanies('${esc(g.id)}')">Find companies</button></td></tr>`))}</div>`;
    }
    return `<h1>Market research</h1><p class="sub">Step 1: choose a strategy. The market is analysed before any company is collected.</p>
    <div class="card"><div class="tabs">${[["category", "A. Category"], ["industry", "B. Industry"], ["product", "C. Product"]].map(([k, t]) => `<button class="btn alt ${s === k ? "on" : ""}" onclick="STATE.strategy='${k}';render()">${t}</button>`).join("")}</div>
    <div class="row">${picker}</div>${marketPicker()}
    <button class="btn" onclick="doResearch()">Analyse market</button>
    <p class="sub">PONDESK database: ${META.products} published products (backup dated ${esc(META.catalog_date)}). <button class="btn alt small" onclick="reloadCatalogue()">Reload database</button></p></div>
    ${list.length ? `<div class="row"><label>Saved research<select onchange="STATE.rid=this.value;render()">${opts(list.map(r => [r.id, `${r.label} (${r.strategy})`]), STATE.rid)}</select></label></div>` : ""}${result}`;
  },

  async Discover() {
    const list = await api("/api/researches");
    if (!list.length) return `<h1>Find companies</h1><p class="sub">Run market research first.</p>`;
    STATE.rid = STATE.rid || list[0].id;
    const r = await api("/api/research?id=" + STATE.rid);
    const rows = await api("/api/leads?research_id=" + STATE.rid);
    return `<h1>Find companies</h1><p class="sub">Step 2: companies are checked against their own website. No evidence or no country means not saved. Competitors go to a separate list.</p>
    <div class="card"><div class="row"><label>Research<select onchange="STATE.rid=this.value;STATE.segment=null;render()">${opts(list.map(x => [x.id, x.label]), STATE.rid)}</select></label>
    <label>Segment<select id="seg">${opts(r.data.segments.map(g => [g.id, g.name]), STATE.segment)}</select></label>
    <label>Method<select id="method">${opts([["auto", "Automatic"], ["ai", "AI web search (winston API)"], ["map", "Map search (city / postcode)"], ["urls", "My own website list"]])}</select></label></div>
    ${marketPicker()}<div class="row">
    <label>City / industrial area / business park<input id="city" placeholder="empty = main cities"></label><label>Postcode / ZIP<input id="postcode" placeholder="e.g. SL1 4DX"></label>
    <label>Radius (km)<input id="radius" type="number" value="8" min="1" max="50"></label><label>Max per country<input id="limit" type="number" value="10" min="1" max="50"></label></div>
    <label>Websites (only for "My own website list")<textarea id="urls" placeholder="https://company-one.co.uk&#10;https://company-two.com"></textarea></label><p></p>
    <button class="btn" onclick="discover()">Find companies</button></div><div id="found">${STATE.found || ""}</div>
    <div class="card"><h2>Companies for ${esc(r.label)} (${rows.length})</h2>${table(["Score", "Company", "Location", "Segment", "Why recommended", "Contacts"], rows.map(l => `<tr class="click" onclick="openCompany(${l.id})"><td><b>${l.score}</b><br>${tag(l.rating)}</td><td><b>${esc(l.name)}</b><br>${link(l.website)}</td><td>${esc([l.city, l.postcode, l.country].filter(Boolean).join(", "))}</td><td>${esc(l.industry)}</td><td>${esc(l.reason)}${l.verified ? "" : " " + tag("unconfirmed")}</td><td>${l.contacts}</td></tr>`))}</div>`;
  },

  async Leads() {
    const f = STATE.filters, q = new URLSearchParams(Object.entries(f).filter(x => x[1])).toString();
    const rows = await api("/api/leads?" + q);
    const sel = (k, label, list) => `<label>${label}<select onchange="STATE.filters.${k}=this.value;render()">${opts([["", "All"], ...list], f[k])}</select></label>`;
    const inp = (k, label) => `<label>${label}<input value="${esc(f[k])}" onchange="STATE.filters.${k}=this.value;render()"></label>`;
    return `<h1>Leads</h1><p class="sub">Scored buyers. Click a row to review contacts and approve.</p><div class="card"><div class="row">
    ${sel("country", "Country", META.countries.map(c => c.name))}${sel("industry", "Industry", META.segments)}${sel("buyer_type", "Buyer type", META.buyer_types)}${sel("rating", "Lead score", ["High-Potential", "Potential", "Low-Potential"])}${sel("status", "Status", META.statuses)}
    ${inp("location", "City / postcode")}${inp("text", "Name / website")}
    <a href="/api/export/companies?${esc(q)}">Export companies</a><a href="/api/export/contacts">Export contacts</a></div>
    ${table(["Score", "Company", "Location", "Industry", "Why recommended", "Contacts", "Status"], rows.map(l => `<tr class="click" onclick="openCompany(${l.id})"><td><b>${l.score}</b><br>${tag(l.rating)}</td><td><b>${esc(l.name)}</b><br>${link(l.website)}</td><td>${esc([l.city, l.postcode, l.country].filter(Boolean).join(", "))}</td><td>${esc(l.industry)}<br><small>${esc(l.label)}</small></td><td>${esc(l.reason)}${l.verified ? "" : " " + tag("unconfirmed")}</td><td>${l.contacts}</td><td>${tag(l.status)}</td></tr>`))}</div>`;
  },

  async Outreach() {
    const d = await api("/api/outreach"); STATE.messages = d.messages;
    return `<h1>Outreach &amp; promotions</h1><p class="sub">Nothing is sent without your approval.</p>
    ${META.test_mode ? `<div class="note">TEST MODE: no SMTP server configured. "Send" only saves the email to data/outbox.</div>` : ""}
    <div class="card"><h2>Messages</h2><button class="btn alt small" onclick="inbox()">Check inbox for replies, bounces, opt-outs</button>
    ${d.messages.map(messageCard).join("") || `<p class="sub">Draft messages from a lead's page.</p>`}</div>
    <div class="card"><h2>Social content and sales promotions</h2><div class="row"><label>Research<select id="prid">${opts((await api("/api/researches")).map(r => [r.id, r.label]))}</select></label><label>Type<select id="ptype">${opts(META.promotions)}</select></label><button class="btn" onclick="promo()">Create draft</button></div>
    <p class="sub">Publish approved posts yourself on each platform. Prices, discounts, availability and terms are yours to set.</p>
    ${d.promotions.map(p => `<div class="card"><b>${esc(p.title)}</b> ${tag(p.status)}<textarea id="pb${p.id}">${esc(p.body)}</textarea><div class="row"><label>Commercial terms<input id="pt${p.id}" size="60" value="${esc(p.terms)}"></label><button class="btn alt small" onclick="savePromo(${p.id},false)">Save draft</button><button class="btn small" onclick="savePromo(${p.id},true)">Approve</button></div></div>`).join("")}</div>
    <div class="card"><h2>Opted-out / unsubscribed</h2><div class="row"><label>Email or domain<input id="opt"></label><button class="btn alt" onclick="optout()">Add</button></div>
    ${table(["Value", "Reason", "Date"], d.suppression.map(s => `<tr><td>${esc(s.value)}</td><td>${esc(s.reason)}</td><td>${esc(s.created_at)}</td></tr>`))}</div>`;
  },

  async Competitors() {
    const d = await api("/api/competitors");
    return `<h1>Competitors</h1><p class="sub">Kept separately and excluded from prospecting.</p>
    <div class="card"><div class="row"><label>Competitor website<input id="cw" size="36" placeholder="https://..."></label><label>Country<select id="cc">${opts(META.countries.map(c => c.name))}</select></label><button class="btn" onclick="addComp()">Analyse and add</button><button class="btn alt" onclick="report()">Generate report</button></div>
    ${table(["Name", "Country", "Website", "Why competitor", "Sales channels"], d.competitors.map(c => `<tr class="click" onclick="openCompany(${c.id})"><td>${esc(c.name)}</td><td>${esc(c.country)}</td><td>${link(c.website)}</td><td>${esc(c.notes)}</td><td>${esc(c.channels.join(", "))}</td></tr>`))}</div>
    <div class="card"><h2>Price comparison</h2><div class="row"><label>PONDESK product URL<input id="pu" size="45"></label><label>Competitor product URL<input id="cu" size="45"></label><button class="btn" onclick="compare()">Compare</button></div></div>
    <div class="card"><h2>Exclusion list</h2><div class="row"><label>Company name or domain<input id="ex"></label><button class="btn alt" onclick="exclude()">Exclude</button></div>${table(["Excluded", "Reason"], d.exclusions.map(e => `<tr><td>${esc(e.value)}</td><td>${esc(e.reason)}</td></tr>`))}</div>
    <div class="card"><h2>Reports</h2>${d.reports.map(r => `<details><summary>${esc(r.title)} · ${esc(r.created_at)}</summary><pre>${esc(r.body)}</pre></details>`).join("") || `<p class="sub">No reports yet.</p>`}</div>`;
  }
};

function messageCard(m) {
  const open = !["sent", "test_saved", "replied", "bounced"].includes(m.status);
  return `<div class="card"><b>${esc(m.company)}</b> · ${esc(m.channel)} · ${esc(m.email || "no email")} ${tag(m.status)} ${m.error ? esc(m.error) : ""}
  <div class="row"><input id="ms${m.id}" value="${esc(m.subject)}" size="70" ${open ? "" : "readonly"}></div><textarea id="mb${m.id}" rows="9" ${open ? "" : "readonly"}>${esc(m.body)}</textarea>
  ${open ? `<div class="row"><button class="btn alt small" onclick="msg(${m.id},'edit')">Save changes</button><button class="btn small" onclick="msg(${m.id},'approve')" ${m.status === "approved" ? "disabled" : ""}>Approve</button>
  ${m.channel === "email" ? `<button class="btn small" onclick="msg(${m.id},'send')" ${m.status === "approved" && m.contact_approved ? "" : "disabled"}>Send</button>${m.contact_approved ? "" : "<small>Approve the contact on the lead page first.</small>"}` : "<small>Use this text yourself, then log the result on the lead page.</small>"}
  <button class="btn alt small" onclick="msg(${m.id},'discard')">Discard</button></div>` : ""}</div>`;
}

async function openCompany(id) {
  const d = await api("/api/company?id=" + id), c = d.company, box = $("#drawer");
  STATE.company = d;
  const consent = META.countries.find(x => x.name === c.country)?.consent;
  box.hidden = false;
  box.innerHTML = `<button class="btn alt small" onclick="closeDrawer()">Close</button>
  <h1>${esc(c.name)}</h1><p class="sub">${esc([c.city, c.postcode, c.country].filter(Boolean).join(", "))} · ${link(c.website)} · ${esc(c.buyer_type)}</p>
  ${consent ? `<div class="note">${esc(c.country)} normally requires prior consent for marketing email. Prefer phone or post unless you have consent.</div>` : ""}
  <div class="card"><div class="row"><label>Status<select onchange="update(${id},{status:this.value})">${opts(META.statuses, c.status)}</select></label><label>Follow-up date<input type="date" value="${esc(c.follow_up)}" onchange="update(${id},{follow_up:this.value})"></label>
  <button class="btn alt small" onclick="update(${id},{kind:'${c.kind === "lead" ? "competitor" : "lead"}'})">Mark as ${c.kind === "lead" ? "competitor" : "lead"}</button></div></div>
  ${d.matches.map(m => `<div class="card"><h2>${esc(m.label)} · ${m.score}/100 ${tag(m.rating)}</h2><p><b>Reason:</b> ${esc(m.reason)}</p><p><b>Evidence:</b> “${esc(m.evidence)}”</p><p><b>Sources:</b> ${JSON.parse(m.source_urls).map(link).join(" · ")}</p><p class="sub">${esc(m.explanation)}</p>
  <div class="row">${META.channels.map(ch => `<button class="btn alt small" onclick="makeDraft(${id},${m.research_id},'${ch}')">Draft ${ch.replace("_", " ")}</button>`).join("")}</div></div>`).join("")}
  <div class="card"><h2>Contacts</h2>${table(["Approve", "Person", "Email", "Phone", "Fit"], d.contacts.map(k => `<tr><td><input type="checkbox" style="min-width:0" ${k.approved ? "checked" : ""} onchange="api('/api/contact/approve',{id:${k.id},approved:this.checked})"></td><td>${esc(k.name || "-")}<br><small>${esc(k.title)}</small></td><td>${esc(k.email)} ${k.email ? tag(k.email_status) + (k.generic ? tag("generic") : "") : ""}<br><small>${esc(k.email_note)}</small></td><td>${esc(k.phone)}<br><small>${esc(k.phone_type)} ${k.whatsapp ? "· WhatsApp " + esc(k.whatsapp) : ""}</small></td><td>${k.relevance}</td></tr>`))}
  <div class="row"><input id="kn" placeholder="Name"><input id="kt" placeholder="Job title"><input id="ke" placeholder="Email"><input id="kp" placeholder="Phone"><button class="btn small" onclick="addContact(${id})">Add contact</button></div></div>
  <div class="card"><h2>History</h2><div class="row"><select id="at">${opts(["call", "email", "linkedin", "postal", "note"])}</select><select id="ao">${opts(["answered", "no answer", "voicemail", "interested", "not interested", "quote requested", "replied", "note"])}</select><input id="an" placeholder="What was said" size="30"><button class="btn small" onclick="logActivity(${id})">Log</button></div>
  ${table(["Date", "Type", "Outcome", "Note"], d.activities.map(a => `<tr><td>${esc(a.created_at)}</td><td>${esc(a.type)}</td><td>${esc(a.outcome)}</td><td>${esc(a.note)}</td></tr>`))}</div>`;
}
function closeDrawer() { $("#drawer").hidden = true; render(); }
async function update(id, data) { await api("/api/company/update", {id, ...data}); openCompany(id); }
async function addContact(id) { await api("/api/contact/add", {company_id: id, name: $("#kn").value, title: $("#kt").value, email: $("#ke").value, phone: $("#kp").value}); openCompany(id); }
async function logActivity(id) { await api("/api/activity", {company_id: id, type: $("#at").value, outcome: $("#ao").value, note: $("#an").value}); openCompany(id); }
async function makeDraft(cid, rid, channel) { await runJob("/api/draft", {company_id: cid, research_id: rid, channel}, "Writing draft"); $("#drawer").hidden = true; go("Outreach"); }
async function msg(id, action) {
  const m = STATE.messages.find(x => x.id === id);
  if (action === "approve" && ($("#mb" + id).value !== m.body || $("#ms" + id).value !== m.subject)) return toast("Save your changes first, then approve.");
  const r = await api("/api/message", {id, action, subject: $("#ms" + id).value, body: $("#mb" + id).value});
  if (action === "send") toast((r.status === "sent" ? "Sent." : "Saved to data/outbox (test mode).") + " " + r.warning);
  render();
}
async function inbox() { const r = await runJob("/api/sync", {what: "inbox"}, "Checking inbox"); toast(`Replies ${r.reply}, bounces ${r.bounce}, opt-outs ${r.optout}`); render(); }
async function promo() { await runJob("/api/promotion", {research_id: $("#prid").value, type: $("#ptype").value}, "Writing content"); render(); }
async function savePromo(id, approve) { await api("/api/promotion", {id, approve, body: $("#pb" + id).value, terms: $("#pt" + id).value}); render(); }
async function optout() { await api("/api/optout", {value: $("#opt").value}); render(); }
async function addComp() { await runJob("/api/competitor/add", {website: $("#cw").value, country: $("#cc").value}, "Reading website"); render(); }
async function report() { await runJob("/api/competitor/report", {}, "Building report"); render(); }
async function compare() { const r = await runJob("/api/competitor/compare", {product_url: $("#pu").value.trim(), competitor_url: $("#cu").value.trim()}, "Comparing"); toast(r.note); render(); }
async function exclude() { await api("/api/exclude", {value: $("#ex").value}); render(); }
async function findProduct() {
  STATE.pq = $("#pq").value; STATE.pcat = $("#pcat").value; const brand = $("#pbrand").value;
  const rows = await api("/api/products?" + new URLSearchParams({q: STATE.pq, category: STATE.pcat, brand}));
  if (!$("#prod")) return;
  $("#prod").innerHTML = opts(rows.map(p => [p.url, `${p.name}${p.mpn ? " [" + p.mpn + "]" : ""}${p.price ? " - GBP " + p.price.toFixed(2) : ""}`]));
  $("#pcount").textContent = rows.length === 200 ? "First 200 shown; narrow the search." : rows.length ? `${rows.length} product(s)` : "Choose a category or type a name / part number.";
}
async function productFilters(reset) {
  STATE.pcat = $("#pcat").value;
  const brands = await api("/api/brands?category=" + encodeURIComponent(STATE.pcat));
  if (!$("#pbrand")) return;
  $("#pbrand").innerHTML = opts([["", "All manufacturers"], ...brands], reset ? "" : $("#pbrand").value);
  findProduct();
}
async function reloadCatalogue() { const r = await runJob("/api/sync", {what: "catalogue"}, "Reading PONDESK database"); toast(`${r.products} products, backup dated ${r.database_date}`); META = await api("/api/meta"); render(); }
function watchResearch(id) {
  clearTimeout(STATE.watch);
  STATE.watch = setTimeout(async () => {
    if (VIEW !== "Research" || String(STATE.rid) !== String(id)) return;
    const r = await api("/api/research?id=" + id);
    if (r.source.includes("still working")) return watchResearch(id);
    toast("AI analysis finished."); render();
  }, 8000);
}
async function doResearch() {
  if (STATE.busy) return;
  const s = STATE.strategy;
  const selection = $(s === "category" ? "#cat" : s === "industry" ? "#ind" : "#prod").value;
  if (!selection) return toast("Choose from the list first.");
  if (!STATE.markets.length) return toast("Select at least one target market.");
  if (s === "category") STATE.cat = selection; if (s === "industry") STATE.ind = selection;
  STATE.busy = true;
  try {
    const r = await runJob("/api/research", {strategy: s, selection, markets: STATE.markets}, "Researching");
    STATE.rid = r.id; STATE.segment = null; await render();
    $("#result").scrollIntoView({behavior: "smooth"});
  } finally { STATE.busy = false; }
}
async function findCompanies(segment) {
  if (STATE.busy) return toast("A search is already running.");
  STATE.segment = segment; STATE.found = "";
  await go("Discover");
  window.scrollTo(0, 0);
  await discover();
}
async function discover() {
  if (STATE.busy) return toast("A search is already running.");
  if (!STATE.markets.length) return toast("Select at least one target market.");
  STATE.busy = true; STATE.segment = $("#seg").value; STATE.found = "";
  let r;
  try {
  r = await runJob("/api/discover", {research_id: STATE.rid, segment: $("#seg").value, method: $("#method").value, countries: STATE.markets,
    city: $("#city").value, postcode: $("#postcode").value, radius_km: $("#radius").value, limit: $("#limit").value, urls: $("#urls").value}, "Finding companies");
  } finally { STATE.busy = false; }
  STATE.found = `<div class="card"><h2>Result</h2><p>${Object.entries(r.outcomes).map(([k, v]) => `${tag(k)} ${v}`).join(" ") || "No candidates found."}</p>${r.notes.map(n => `<div class="note">${esc(n)}</div>`).join("")}<button class="btn" onclick="go('Leads')">View leads</button></div>`;
  render();
}

async function render() {
  $("#nav").innerHTML = Object.keys(VIEWS).map(v => `<button class="${v === VIEW ? "on" : ""}" onclick="go('${v}')">${v}</button>`).join("");
  if (!VIEWS[VIEW]) VIEW = "Dashboard";
  const name = VIEW, html = await VIEWS[name]();
  if (name !== VIEW) return;
  $("#view").innerHTML = html;
  if ($("#pcat")) productFilters();
}
function go(v) { VIEW = v; history.replaceState(null, "", "#" + v); $("#drawer").hidden = true; return render(); }
(async () => {
  META = await api("/api/meta");
  while (META.loading) { $("#view").textContent = "Reading the PONDESK database (about 2 minutes, first time only)..."; await new Promise(r => setTimeout(r, 3000)); META = await api("/api/meta"); }
  render();
  const s = await api("/api/status");
  $("#status").innerHTML = [["winston", "Winston AI search"], ["ollama", "Local AI (Ollama)"]].map(([k, t]) => `<div title="${esc(s[k].error || "online")}"><span class="dot ${s[k].ok ? "ok" : ""}"></span>${t}</div>`).join("");
})();
