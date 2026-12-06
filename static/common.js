// Shared helpers used by both the citizen page and the admin page.
const esc = s => String(s).replace(/[&<>"]/g, m => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[m]));
const BAND_COL = {Critical:"#b3261e", High:"#c2620a", Medium:"#c9a400", Low:"#3b7d4f"};
const UI = {why:null, box:null};

async function api(url, opt = {}) {
  const r = await fetch(url, {credentials:"same-origin", ...opt});
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(d.error || "Something went wrong");
  return d;
}
const J = (method, body) => ({method, headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
const ago = t => { const h = (Date.now()/1000 - t)/3600; return h < 1 ? "just now" : h < 24 ? Math.floor(h)+"h ago" : Math.floor(h/24)+"d ago"; };

function whyBox(c) {
  const p = c.priority, f = [["Severity","sev","#b3261e"],["Waiting time","wait","#c2620a"],["People affected","aff","#0b6e78"],["Community support","com","#6b5bb3"]];
  const bar = f.map(x => `<i style="width:${p.parts[x[1]]}%;background:${x[2]}"></i>`).join("");
  const leg = f.map(x => `<span><b style="background:${x[2]}"></b>${x[0]} ${p.parts[x[1]]}</span>`).join("");
  const top = f.slice().sort((a,b) => p.parts[b[1]]-p.parts[a[1]]).slice(0,2).map(x => x[0].toLowerCase()).join(" and ");
  return `<div class="why"><b>${p.band} priority (${p.score}/100)</b>, driven mainly by ${top}. ${esc(c.reason || "")}
    Community support scores ${p.community}/100 after comparing with the normal level for this ward. Open for ${p.days} days.
    <div class="bar">${bar}</div><div class="leg">${leg}</div>
    <p class="note">Score = 40% severity + 20% waiting time + 20% people affected + 20% community support.</p></div>`;
}

function card(c, admin, rank) {
  const p = c.priority, id = String(c.id);
  return `<div class="cmp">${rank ? `<div class="rank">${rank}</div>` : ""}<div class="cb">
   <div class="top"><span class="ttl">${esc(c.title)}</span><span class="badge ${p.band}">${p.band}</span>
   <span class="st s${c.status.replace(/ /g,"")}">${c.status}</span><span class="score">${p.score}</span></div>
   <div class="meta">${esc(c.category)}, ${esc(c.ward_name.split(" – ")[0])}, reported ${ago(c.created_at)}${c.distance != null ? ", "+c.distance+" km away" : ""}, ${esc(c.place)}${admin ? ", "+c.affected+" affected" : ""}</div>
   <div class="desc">${esc(c.description)}</div>
   ${c.photo ? `<img class="ph" data-a="zoom" src="${c.photo}" alt="Photo of the problem, tap to enlarge">` : ""}
   <div class="acts"><button class="${c.liked ? "on" : ""}" data-a="like" data-id="${id}">👍 Support ${c.likes}</button>
   <button data-a="cm" data-id="${id}">💬 Comment ${c.comments.length}</button>
   <button data-a="why" data-id="${id}">${UI.why === id ? "Hide reason" : "Why this priority?"}</button>
   ${admin ? `<select class="stsel" data-a="st" data-id="${id}" aria-label="Status">${["Not started","In progress","Pending","Resolved"].map(s => `<option${s===c.status?" selected":""}>${s}</option>`).join("")}</select>` : ""}</div>
   ${c.comments.map(t => `<p class="cm">“${esc(t)}”</p>`).join("")}
   ${UI.box === id ? `<div class="cin"><input id="ci" aria-label="Your comment" maxlength="300" placeholder="Add a comment"><button class="btn" data-a="post" data-id="${id}">Post</button></div>` : ""}
   ${UI.why === id ? whyBox(c) : ""}</div></div>`;
}

// Handles Support / Comment / Why / photo zoom / admin status change for a list container.
function bindCards(root, reload) {
  root.addEventListener("click", async e => {
    const b = e.target.closest("[data-a]"); if (!b || b.tagName === "SELECT") return;
    const a = b.dataset.a, id = b.dataset.id;
    try {
      if (a === "zoom") { b.classList.toggle("big"); return; }
      if (a === "why") UI.why = UI.why === id ? null : id;
      else if (a === "cm") UI.box = UI.box === id ? null : id;
      else if (a === "like") await api(`/api/complaints/${id}/support`, J("POST", {}));
      else if (a === "post") { const v = root.querySelector("#ci").value.trim(); if (v) { await api(`/api/complaints/${id}/comments`, J("POST", {text:v})); UI.box = null; } }
      await reload();
      const ci = root.querySelector("#ci"); if (ci) ci.focus();
    } catch (err) { alert(err.message); }
  });
  root.addEventListener("change", async e => {
    const t = e.target; if (t.dataset.a !== "st") return;
    try { await api(`/api/admin/complaints/${t.dataset.id}/status`, J("PATCH", {status:t.value})); await reload(); } catch (err) { alert(err.message); }
  });
}
