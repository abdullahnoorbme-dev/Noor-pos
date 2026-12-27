/* Internal work tabs. Every extra tab is its own same-origin frame, so page scripts,
   typed values and an unsaved sale stay intact while switching between tabs. */
(() => {
"use strict";
const bar=document.getElementById("noor-tabbar");
const addBtn=document.getElementById("noor-tab-new");
const panels=document.getElementById("noor-tab-panels");
const main=document.querySelector(".main-content");

// Highlight the current section in the top menu.
document.querySelectorAll(".ribbon-tab").forEach(a=>{
  const p=a.getAttribute("href");
  const on=p==="/"?location.pathname==="/":!p.includes("#")&&(location.pathname===p||location.pathname.startsWith(p+"/"));
  a.classList.toggle("active",on);
});

// Inside a tab frame: show only the page content.
if(window.self!==window.top){
  document.body.classList.add("noor-embedded");
  document.querySelectorAll('a[href="/logout"]').forEach(a=>a.target="_top");
  return;
}
// No tabs on the login and first-run screens: their forms must load normally.
if(!bar||!addBtn||!panels||!main||!document.querySelector(".ribbon")){
  document.getElementById("noor-tab-workspace")?.remove();
  return;
}

const MAX=12;let tabs=[],active=null,serial=0;

const clean=s=>(s||"").replace(/\s*[·|-]\s*Noor POS\s*$/i,"").replace(/\s+/g," ").trim().slice(0,26)||"Page";

function makeTab(title,el){
  if(tabs.length>=MAX){alert("Maximum 12 internal tabs. Close a tab first.");return null}
  const t={id:"nt"+(++serial),el};
  const b=document.createElement("button");b.type="button";b.className="noor-tab";
  const label=document.createElement("span");label.className="noor-tab-name";label.textContent=title;
  const close=document.createElement("span");close.className="noor-tab-close";close.textContent="×";close.title="Close tab";
  b.append(label,close);b.onclick=()=>switchTab(t);
  close.onclick=e=>{e.stopPropagation();closeTab(t)};
  t.button=b;t.label=label;tabs.push(t);bar.insertBefore(b,addBtn);
  return t;
}
function makeFrame(){
  const f=document.createElement("iframe");
  f.className="noor-tab-frame";f.name="noor-frame-"+(serial+1);f.hidden=true;
  return f;
}
function watch(t){
  t.el.addEventListener("load",()=>{
    try{
      const w=t.el.contentWindow;
      if(w.location.href==="about:blank")return;
      if(w.location.pathname==="/login"){window.location.href=w.location.href;return} // session ended
      t.label.textContent=clean(w.document.title);t.url=w.location.href;
    }catch(_){}
  });
}
function switchTab(t){
  active=t;
  tabs.forEach(x=>{x.el.hidden=x!==t;x.button.classList.toggle("active",x===t)});
}
function hasUnsaved(t){
  try{
    const w=t.el===main?window:t.el.contentWindow;
    return !!w.document.querySelector("#cart tbody tr");
  }catch(_){return false}
}
function closeTab(t){
  if(hasUnsaved(t)&&!confirm("This tab has an unsaved invoice. Close it anyway?"))return;
  const i=tabs.indexOf(t);if(i<0)return;
  tabs.splice(i,1);t.button.remove();
  if(t.el===main){main.innerHTML="";main.hidden=true}else t.el.remove();
  if(active!==t)return;
  if(tabs.length)switchTab(tabs[Math.max(0,i-1)]);else openTab("/","Home");
}
function openTab(url,title){
  const f=makeFrame();const t=makeTab(clean(title),f);
  if(!t)return null;
  t.url=new URL(url,location.href).href;
  watch(t);panels.appendChild(f);f.src=t.url;switchTab(t);
  return t;
}

const first=makeTab(location.pathname==="/"?"Home":clean(document.title),main);
first.url=location.href;switchTab(first);

// Menu links, and links on the first page, open in a tab (an already open page is reused).
document.addEventListener("click",e=>{
  const a=e.target.closest&&e.target.closest("a[href]");
  if(!a||e.defaultPrevented||a.target==="_blank"||a.hasAttribute("download"))return;
  if(a.getAttribute("href").startsWith("#"))return;
  if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
  const u=new URL(a.href,location.href);
  if(u.origin!==location.origin)return;
  if(/^\/(backup$|manual\/editable)|\/(export|download)$/.test(u.pathname)||u.searchParams.get("format")==="csv")return; // file downloads
  if(u.pathname==="/logout"){
    if(tabs.some(hasUnsaved)&&!confirm("There is an unsaved invoice. Log out anyway?"))e.preventDefault();
    return;
  }
  e.preventDefault();
  const open=tabs.find(t=>t.url===u.href);
  if(open)switchTab(open);else openTab(u.href,a.innerText);
});
addBtn.addEventListener("click",()=>openTab("/","Home"));

// A form submitted on the first page loads inside that tab, so other tabs stay open.
document.addEventListener("submit",e=>{
  const f=e.target;
  if(e.defaultPrevented||!main.contains(f)||f.target)return;
  const frame=makeFrame();frame.hidden=false;
  first.el=frame;watch(first);panels.appendChild(frame);
  f.target=frame.name;
  // Hide, but keep, the old content until the browser has sent the form.
  main.hidden=true;
});
})();
