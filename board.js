"use strict";
const $ = id => document.getElementById(id);
const stages = [
  ["ready", "Ready", "Needs a reviewer"],
  ["active", "In review", "Claimed or reviewed"],
  ["waiting", "Waiting", "Checks or feedback"],
  ["held", "On hold", "Action needed"],
  ["reviewed", "Approved", "Human approval"]
];
const url = "https://github.com/vllm-project/speculators/pull/";
const format = new Intl.DateTimeFormat("en-US", {timeZone:"America/New_York",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"});
let rows = [], stage = "", limit = 25, generated;
function el(tag, text, cls) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (cls) item.className = cls;
  return item;
}
function link(text, href) {
  const a = el("a",text);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  return a;
}
function age(date) {
  const h = Math.max(0, Math.floor((new Date(generated) - new Date(date))/3600000));
  return h < 1 ? "<1h" : h < 24 ? h+"h" : Math.floor(h/24)+"d";
}
const users = names => names.map(n=>"@"+n).join(", ");
function show(nodes) {
  $("detail").replaceChildren(...nodes);
  $("modal").showModal();
}
$("modal").onclick = e => { if(e.target === $("modal")) $("modal").close(); };
$("help").onclick = () => show([
  el("h2","How a PR reaches the queue"),
  el("strong","1 · Look for outstanding feedback"),
  el("p","Open SpeculatorsBot threads block review. If the current review has only inline findings and every thread is resolved, it can enter the queue. Unclear review text stays in Waiting."),
  el("strong","2 · Give the bot time to review"),
  el("p","Without a visible review, green PRs can qualify after 24 hours. Inferred means the board found no visible blocker. It does not indicate bot approval. Code needs a quality or Buildkite success. A documentation build counts for docs-only changes. Limited means the visible checks are insufficient."),
  el("strong","3 · Maintainers pick up the work"),
  el("p","Priority runs from P0 to P3 using labels, wait time, size and checks. Owners come from the base branch’s CODEOWNERS, excluding the author. Assign yourself on GitHub to claim a PR. An owner review on this commit also moves it into review."),
  el("p","All changes happen on GitHub. The board refreshes from scheduled snapshots."),
  link("Read the rules ↗","https://github.com/shanjiaz/speculators-review-board#readme")
]);
function details(p) {
  const nodes = [el("span","#"+p.number+"  ·  @"+p.author,"meta"), el("h2",p.title),
    el("strong",stages.find(s=>s[0]===p.stage)[1]+(p.priority===null?"":" · P"+p.priority)),
    el("p",p.reason),
    ...(p.basis?[el("strong",p.basis),el("p",p.basis==="Inferred"?"Green checks and a 24-hour wait. No explicit bot approval.":"The bot’s inline threads have been resolved.")]:[]),
    el("strong","Code owners"),el("p",users(p.owners)||"No other matching owner. Needs team triage.")];
  if(p.claimed.length) nodes.push(el("strong","Assigned or reviewed by"),el("p",users(p.claimed)));
  nodes.push(el("strong","Current commit · "+p.head.slice(0,8)),
    el("p",p.files+" files · +"+p.adds+" −"+p.deletes+" · Checks "+p.ci.toLowerCase()),
    el("p","Updated "+format.format(new Date(p.updated))),link("Open pull request ↗",url+p.number));
  show(nodes);
}
function row(p) {
  const r = el("article",undefined,"grid row"), subject = el("div",undefined,"subject");
  const title = el("button",p.title,"title");
  title.onclick=()=>details(p);
  const meta=el("div",undefined,"meta"), diff=el("span",undefined,"diff");
  diff.append(el("b","+"+p.adds),el("em"," −"+p.deletes));
  meta.append(link("#"+p.number,url+p.number),el("span","@"+p.author),diff);
  subject.append(title,meta);
  const badge=el("div");
  const tag=p.priority===null ? p.reason : "P"+p.priority+" · "+(p.stage==="ready"?"Ready":"In review");
  const style=p.priority!==null ? "p"+p.priority : p.stage;
  badge.append(el("span",tag,"badge "+style));
  badge.title=p.reason;
  if(p.priority!==null) {
    badge.append(el("small",p.basis,"basis"));
    badge.append(el("small",p.reason,"explain"));
  }
  const owners=el("div",undefined,"people");
  const first=p.owners.includes($("owner").value)?$("owner").value:p.owners[0];
  owners.append(el("span",first?"@"+first:"Unassigned"));
  if(p.owners.length>1) owners.append(el("b","+"+(p.owners.length-1)));
  owners.title=users(p.owners);
  const opened=el("span",age(p.opened),"age");
  opened.title=format.format(new Date(p.opened));
  r.append(subject,badge,owners,el("span",p.ci,"check "+p.ci),opened);
  return r;
}
function render() {
  const cards=stages.map(([key,label,hint])=>{
    const b=el("button",undefined,"stage "+key+"Dot");
    const caption=el("b",label);
    caption.prepend(el("i"));
    b.append(caption,el("strong",String(rows.filter(p=>p.stage===key).length)),el("small",hint));
    b.setAttribute("aria-pressed",String(stage===key));
    b.onclick=()=>{ stage=key; limit=25; render(); };
    return b;
  });
  $("stages").replaceChildren(...cards);
  const owner=$("owner").value, ci=$("ci").value, query=$("q").value.trim().toLowerCase();
  const inStage=rows.filter(p=>p.stage===stage);
  const items=inStage.filter(p=>(!owner||(owner==="-"?!p.owners.length:p.owners.includes(owner)))&&
    (!ci||p.ci===ci)&&("#"+p.number+" "+p.title+" @"+p.author+" "+users(p.owners)).toLowerCase().includes(query));
  const sort=$("sort").value;
  if(sort==="small") items.sort((a,b)=>(a.adds+a.deletes)-(b.adds+b.deletes));
  if(sort==="new"||sort==="old") items.sort((a,b)=>(sort==="new"?-1:1)*(a.number-b.number));
  $("sort").options[0].textContent=["ready","active"].includes(stage)?"Priority first":"Default order";
  $("statusLabel").textContent=["ready","active"].includes(stage)?"Priority":"Status";
  const inferred=inStage.some(p=>p.basis==="Inferred");
  $("notice").hidden=stage!=="waiting"&&!inferred;
  $("notice").textContent=inferred?"Inferred PRs have green checks and have waited at least 24 hours. Bot approval remains unconfirmed.":"Waiting for green checks, the 24-hour window, or clarification of previous feedback.";
  $("rows").replaceChildren(...items.slice(0,limit).map(row));
  if(!items.length) {
    const box=el("div",undefined,"empty");
    box.append(el("h2",inStage.length?"No matches":stage==="ready"?"No PRs ready for review":"No PRs in this stage"),
      el("p",inStage.length?"Try another search or reset the filters.":stage==="ready"?"Check Waiting for outstanding checks and review windows.":"Check another stage or come back later."));
    $("rows").append(box);
  }
  $("total").textContent=Math.min(limit,items.length)+" of "+items.length+" PRs";
  $("more").hidden=limit>=items.length;
}
function updateStamp(){
  if(!generated) return;
  const stale=Date.now()-new Date(generated)>3600000;
  $("sync").classList.toggle("stale",stale);
  $("stamp").textContent=(stale?"Last snapshot ":"Synced ")+format.format(new Date(generated));
}
async function refresh(){
  try{
    const response=await fetch("./board.json",{cache:"no-store"});
    if(!response.ok) throw Error();
    const data=await response.json();
    rows=data.rows; generated=data.generated;
    const n=rows.filter(p=>p.stage==="ready").length;
    $("summary").textContent=rows.length+" open non-draft PRs · "+n+" ready for a maintainer";
    if(!stage) stage=stages.find(([key])=>rows.some(p=>p.stage===key))?.[0]||"waiting";
    const selected=$("owner").value, owners=[...new Set(rows.flatMap(p=>p.owners))].sort((a,b)=>a.localeCompare(b));
    $("owner").replaceChildren(new Option("All code owners",""),new Option("Unassigned","-"),...owners.map(o=>new Option("@"+o,o)));
    if(selected==="-"||owners.includes(selected)) $("owner").value=selected;
    updateStamp(); render(); $("panel").hidden=false;
  }catch{
    $("summary").textContent="Refresh failed. "+(generated?"Showing the last snapshot.":"Try refreshing in a moment.");
  }
}
$("more").onclick=()=>{ limit+=25; render(); };
$("reset").onclick=()=>{ for(const key of ["owner","ci","sort"]) $(key).selectedIndex=0; $("q").value=""; limit=25; render(); };
for(const key of ["owner","ci","sort","q"]) $(key).oninput=()=>{ limit=25; render(); };
$("sync").onclick=refresh;
setInterval(()=>{updateStamp(); if(!document.hidden) refresh();},300000);
refresh();
