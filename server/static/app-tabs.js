(() => {
"use strict";
const bar=document.getElementById("noor-tabbar");
const addBtn=document.getElementById("noor-tab-new");
const main=document.querySelector(".main-content");
if(!bar||!addBtn||!main)return;
document.body.classList.add("noor-true-tabs");
const MAX=12;let tabs=[],active=null,serial=0;
const initial={url:location.href,title:document.title,html:main.innerHTML,scroll:0};
function tabTitle(url,txt){if(txt&&txt.trim())return txt.trim().replace(/\s+/g," ").slice(0,26);try{return decodeURIComponent(new URL(url).pathname.split("/").filter(Boolean).pop()||"Home").replace(/[-_]/g," ").slice(0,26)}catch(e){return "Page"}}
function makeTab(url,title,html=null){
 if(tabs.length>=MAX){alert("Maximum 12 internal tabs. Close a tab first.");return null}
 const id="nt"+(++serial),t={id,url,title:title||tabTitle(url),html,scroll:0,dirty:false};
 tabs.push(t);const b=document.createElement("button");b.type="button";b.className="noor-tab";b.dataset.tab=id;
 const label=document.createElement("span");label.className="noor-tab-name";label.textContent=t.title;
 const close=document.createElement("span");close.className="noor-tab-close";close.textContent="×";close.title="Close tab";
 b.append(label,close);label.onclick=()=>switchTab(id);b.onclick=()=>switchTab(id);
 close.onclick=e=>{e.stopPropagation();closeTab(id)};
 bar.insertBefore(b,addBtn);return t;
}
function saveActive(){if(!active)return;active.html=main.innerHTML;active.scroll=main.scrollTop;active.url=location.href;active.title=document.title}
function activateUI(t){active=t;bar.querySelectorAll(".noor-tab").forEach(b=>b.classList.toggle("active",b.dataset.tab===t.id));main.innerHTML=t.html||'<div class="flash">Loading page…</div>';main.scrollTop=t.scroll||0;history.replaceState({noorTab:t.id},'',t.url);document.title=t.title+" · Noor POS";runScripts(main);bindContent()}
function switchTab(id){if(active)saveActive();let t=tabs.find(x=>x.id===id);if(t)activateUI(t)}
function closeTab(id){let i=tabs.findIndex(x=>x.id===id);if(i<0)return;let was=tabs[i]===active;tabs.splice(i,1);bar.querySelector('[data-tab="'+id+'"]')?.remove();if(was){if(tabs.length)switchTab(tabs[Math.max(0,i-1)].id);else{let t=makeTab(location.origin+"/","Home",initial.html);activateUI(t)}}}
async function loadIntoTab(t,url,method="GET",body=null){
 try{const res=await fetch(url,{method,body,credentials:"same-origin",redirect:"follow",headers:{"X-Requested-With":"NoorPOS-InternalTab"}});const text=await res.text();
 const doc=new DOMParser().parseFromString(text,"text/html");const next=doc.querySelector(".main-content");
 if(!next){if(active===t)main.innerHTML='<div class="flash error">This route returned a page without the Noor POS content area, so it cannot be shown in an internal tab.</div>';return}
 t.url=res.url;t.title=tabTitle(res.url,doc.title.replace(/\s*[·|-]\s*Noor POS\s*$/,""));t.html=next.innerHTML;t.scroll=0;
 const b=bar.querySelector('[data-tab="'+t.id+'"] .noor-tab-name');if(b)b.textContent=t.title;
 if(active===t){activateUI(t)}else{t.html=next.innerHTML}
 }catch(err){main.innerHTML='<div class="flash error">Could not load this page. Check Noor POS server connection and try again.</div>';console.error(err)}
}
function openInternal(url,title){const t=makeTab(url,title);if(t){switchTab(t.id);loadIntoTab(t,url)}}
function bindContent(){
 // Bind forms in the current tab only. Link navigation is handled by ONE global
 // delegated listener below; installing it on every page load caused stale handlers.
 main.querySelectorAll("form").forEach(f=>{
  if(f.dataset.noorBound)return;f.dataset.noorBound="1";
  f.addEventListener("submit",e=>{
   if(e.defaultPrevented)return;
   const submit=e.submitter;const method=(submit&&submit.formMethod||f.method||"GET").toUpperCase();
   const action=(submit&&submit.formAction)||f.action||location.href;const u=new URL(action,location.href);
   if(u.origin!==location.origin||f.target==="_blank")return;
   e.preventDefault();if(!active)return;saveActive();
   let body;if(method==="GET"){const fd=new FormData(f);fd.forEach((v,k)=>{if(typeof v==="string")u.searchParams.set(k,v)});loadIntoTab(active,u.href)}
   else{body=new FormData(f);if(submit&&submit.name)body.append(submit.name,submit.value);loadIntoTab(active,u.href,method,body)}
  });
 });
}
function runScripts(container){container.querySelectorAll("script").forEach(old=>{const s=document.createElement("script");for(const a of old.attributes)s.setAttribute(a.name,a.value);s.textContent=old.textContent;old.replaceWith(s)})}
// Single global delegated handler: catches ribbon, toolbar, and dynamically-added links.
// Each normal same-origin section link gets a fresh internal tab; current tab stays put.
document.addEventListener("click",e=>{
 const a=e.target.closest && e.target.closest("a[href]");
 if(!a||a.target==="_blank"||a.hasAttribute("download"))return;
 if(a.closest("#noor-tab-workspace")||a.getAttribute("href").startsWith("#"))return;
 if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
 let u;try{u=new URL(a.href,location.href)}catch(_){return}
 if(u.origin!==location.origin||/\/logout(?:\?|$)/i.test(u.pathname))return;
 if(!active)return;
 e.preventDefault();e.stopPropagation();e.stopImmediatePropagation();
 saveActive();
 const label=(a.innerText||a.getAttribute("aria-label")||"").trim();
 openInternal(u.href,label||tabTitle(u.href));
},true);
addBtn.addEventListener("click",()=>openInternal(location.origin+"/","Home"));
const first=makeTab(initial.url,"Home",initial.html);activateUI(first);
window.addEventListener("popstate",()=>{if(active)loadIntoTab(active,location.href)});
})();