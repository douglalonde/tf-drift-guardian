"""One self-contained HTML file: every finding with its options. Choices are saved in the browser and exported as decisions.json
(`python3 -m drift_guardian.review act` reads it). The page changes nothing by itself."""
import json
from .analysis import CAT
from .act import GROUP, WHAT

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Terraform Drift Review</title>
<style>
:root{color-scheme:dark;--bg:#12161d;--card:#1a202a;--fg:#e6e9ef;--mut:#9aa4b5;--line:#2b3442;--acc:#7cb0ff;--bad:#ff8b7f;--ok:#58d39a;--warn:#f2b35e;--code:#10141b;--onacc:#0b1220}
:root[data-theme=light]{color-scheme:light;--bg:#f6f7f9;--card:#fff;--fg:#1c2330;--mut:#5d6778;--line:#d9dee7;--acc:#175cd3;--bad:#b42318;--ok:#067647;--warn:#b54708;--code:#eef1f6;--onacc:#fff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--line);padding:12px 16px}
h1{font-size:18px;margin:0 0 2px}.mut{color:var(--mut)}.wrap{max-width:1080px;margin:0 auto;padding:0 16px}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px}
select,input[type=search],input[type=text],textarea{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:6px 8px;font:inherit}
a.btn{display:inline-block;text-decoration:none;border-radius:6px;padding:7px 12px;font:inherit;border:1px solid var(--acc);color:var(--acc)}a.btn:active{transform:translateY(1px) scale(.96)}button{background:var(--acc);color:var(--onacc);border:0;border-radius:6px;padding:7px 12px;font:inherit;cursor:pointer}button.alt{background:transparent;color:var(--acc);border:1px solid var(--acc)}button{transition:transform .08s,filter .08s}button:active:not(:disabled){transform:translateY(1px) scale(.96);filter:brightness(1.3)}@keyframes pop{0%{transform:scale(1);filter:none}35%{transform:scale(.93);filter:brightness(1.4)}100%{transform:scale(1);filter:none}}button.pressed{animation:pop .3s ease-out}@media(prefers-reduced-motion:reduce){button:active:not(:disabled){transform:none}@keyframes pop{0%{filter:none}35%{filter:brightness(1.4)}100%{filter:none}}}
section{margin:18px 0}section>h2{font-size:15px;margin:0 0 8px}details.cat>summary{cursor:pointer;font-size:15px;font-weight:600;padding:6px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:8px 0}.card.chosen{border-color:var(--acc)}
.card h3{font-size:14px;margin:0;word-break:break-all}.meta{font-size:12px;color:var(--mut);margin:2px 0 6px}
pre{background:var(--code);border-radius:6px;padding:8px;overflow:auto;max-height:240px;font-size:12px;margin:6px 0;white-space:pre-wrap;word-break:break-word}
.opts{display:flex;flex-direction:column;gap:3px;margin-top:6px}.opts label{cursor:pointer}.spin{display:inline-block;width:12px;height:12px;border:2px solid var(--line);border-top-color:var(--acc);border-radius:50%;animation:spn .8s linear infinite;margin-right:7px;vertical-align:-2px}@keyframes spn{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.spin{animation:none}}.danger{color:var(--bad)}.ok{color:var(--ok)}.prod{color:var(--bad);font-weight:600}select.prodsel,option.prod{color:var(--bad)}.note{font-size:12px;color:var(--warn);margin-left:22px}
.copies{margin:6px 0 2px 22px;border-left:3px solid var(--line);padding-left:10px}.copies .row{display:flex;gap:8px;align-items:center;margin:3px 0;flex-wrap:wrap}
.copies input[type=text]{width:min(420px,100%)}.pill{display:inline-block;font-size:11px;border-radius:10px;padding:1px 8px;border:1px solid var(--line);color:var(--mut)}
textarea{width:calc(100% - 22px);margin:4px 0 0 22px;min-height:54px}.sum span{margin-right:14px}.hidden{display:none}
.ask{margin:8px 0 2px}.ask .r{display:flex;gap:6px}.ask input[type=text]{flex:1}.ans{white-space:pre-wrap;word-break:break-word;background:var(--code);border-radius:6px;padding:8px;margin:6px 0;font:13px/1.45 system-ui,sans-serif}
.ackrow{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:2px 0 0 22px;font-size:13px}.ackrow input[type=text]{flex:1;min-width:180px}.ackbanner{background:var(--code);border-left:3px solid var(--warn);border-radius:4px;padding:5px 9px;margin:6px 0;font-size:13px}.card.acked{opacity:.8}
table.facts{border-collapse:collapse;margin:6px 0;font-size:13px;width:100%}table.facts th{text-align:left;color:var(--mut);font-weight:500;padding:2px 12px 2px 0;vertical-align:top;white-space:nowrap;width:1%}table.facts td{padding:2px 0;word-break:break-word}.sum1{font-size:12px;color:var(--mut);margin:0 0 6px;word-break:break-word}
#rv{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:20;display:flex;align-items:flex-start;justify-content:center;overflow:auto;padding:24px 12px}
#rv .box{background:var(--card);border:1px solid var(--line);border-radius:10px;max-width:960px;width:100%;padding:16px 18px}#rv h2{margin:0 0 4px;font-size:17px}#rv h3{font-size:14px;margin:14px 0 4px}
#rv .it{display:flex;gap:8px;align-items:flex-start;padding:4px 0;border-bottom:1px solid var(--line)}#rv .it .t{word-break:break-all}#rv .btns{display:flex;gap:8px;margin-top:14px;flex-wrap:wrap}
#rv pre.log{max-height:360px}#rv .warn{color:var(--warn)}button:disabled{opacity:.5;cursor:not-allowed}button.stop{background:var(--bad);color:var(--onacc)}
#au{position:fixed;inset:0;background:rgba(0,0,0,.7);z-index:40;display:flex;align-items:flex-start;justify-content:center;padding:60px 12px}#au .box{background:var(--card);border:2px solid var(--warn);border-radius:10px;max-width:560px;width:100%;padding:18px 20px}#au h2{margin:0 0 6px;font-size:17px}
footer{color:var(--mut);font-size:12px;margin:24px 0 60px}
</style></head><body>
<header><div class="wrap">
<h1>Terraform drift review</h1>
<div class="mut" id="sub"></div>
<div class="bar"><select id="fp"></select><span style="position:relative"><button class="alt" id="fcb" aria-haspopup="true" aria-expanded="false" title="Choose which categories are listed"></button><div id="fcm" style="display:none;position:absolute;left:0;top:100%;margin-top:6px;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px;min-width:280px;z-index:30;box-shadow:0 6px 20px rgba(0,0,0,.35)"></div></span><input id="q" type="search" placeholder="Filter by name" size="22">
<label class="mut"><input type="checkbox" id="sa"> Show acknowledged and completed (<span id="san"></span>)</label>
<input id="me" type="text" placeholder="Your name" size="16" title="Recorded with every Don't ask again">
<span class="mut" id="count"></span><span style="flex:1"></span>
<a id="gear" href="/setup" title="Setup: choose repositories and GCP projects" style="display:none;color:var(--acc);font-size:20px;text-decoration:none;padding:0 6px">&#9881;</a><button class="alt" id="sp" style="display:none" title="Scan the projects you choose again and update this page">Scan Project(s)</button><button id="rb" title="Review the chosen items, plan them and optionally apply">Review &amp; apply…</button><a class="btn alt" id="sr" href="/setup#repo" style="display:none" title="Choose another Terraform repository and the folders inside it">Select Terraform Repository</a></div>
</div></header>
<main class="wrap" id="main"></main>
<footer class="wrap" id="foot"></footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
try{document.documentElement.dataset.theme=localStorage.getItem('drift-theme')||'dark'}catch(e){document.documentElement.dataset.theme='dark'}      // chosen on the Setup page
const ASK=__ASK__;const HIST={};
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('button');if(b&&!b.disabled){b.classList.remove('pressed');void b.offsetWidth;b.classList.add('pressed')}},true);const KEY='drift-review-'+D.run_id;let S={};try{S=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){}};
const el=(t,a,...k)=>{const e=document.createElement(t);for(const[x,v]of Object.entries(a||{})){if(x==='class')e.className=v;else if(x==='text')e.textContent=v;else if(x in e&&x!=='list')e[x]=v;else e.setAttribute(x,v)}k.flat().forEach(c=>c!=null&&e.append(c));return e};
const PRODRE=/^pr-/,pn=n=>PRODRE.test(n||'')?el('span',{class:'prod',title:'Production project',text:n}):document.createTextNode(n||'');
const st=f=>S[f.id]||(S[f.id]={option:'leave',edits:'',copies:{},ack:!!f.ack,note:f.ack?f.ack.note:''});
const me=document.getElementById('me'),sa=document.getElementById('sa');try{me.value=localStorage.getItem('drift-reviewer')||D.reviewer||''}catch(e){me.value=D.reviewer||''}
me.addEventListener('input',()=>{try{localStorage.setItem('drift-reviewer',me.value)}catch(e){}});
if(ASK)D.findings.forEach(f=>{const s=st(f);s.ack=!!f.ack;s.note=f.ack?f.ack.note:''});
D.findings.forEach(f=>{if(f.done)st(f).option='leave'});document.getElementById('san').textContent=D.findings.filter(f=>f.ack||f.done).length;
if(D.ack_error)document.getElementById('sub').after(el('div',{class:'danger',text:D.ack_error}));
document.getElementById('sub').replaceChildren('Generated '+D.generated+'  |  ',...D.projects.flatMap((p,i)=>[i?'  |  ':'',pn(p.project),': '+(p.error?'NOT SCANNED':p.findings+' findings')+(p.scanned?' (scanned '+p.scanned+')':'')]));
const fp=document.getElementById('fp'),q=document.getElementById('q');
const ROW='display:flex;gap:8px;align-items:center;padding:4px 0;cursor:pointer';
const CATKEYS=Object.keys(D.categories),CATDEF=['changed','missing_in_gcp'].filter(k=>CATKEYS.includes(k));
let CATSEL=new Set(CATDEF);try{const s=JSON.parse(localStorage.getItem('catsel-v1')||'null');if(Array.isArray(s))CATSEL=new Set(s.filter(k=>CATKEYS.includes(k)))}catch(e){}
const fc={addEventListener(){},get value(){return ''}},fcb=document.getElementById('fcb'),fcm=document.getElementById('fcm');
function catLabel(){return CATSEL.size===CATKEYS.length?'All categories':CATSEL.size?(CATSEL.size===1?D.categories[[...CATSEL][0]]:CATSEL.size+' categories'):'No categories'}
function catMenu(){fcb.textContent=catLabel()+' \u25BE';fcm.replaceChildren(el('div',{style:'display:flex;gap:6px;margin-bottom:6px'},
    el('button',{class:'alt',text:'Select all',onclick:()=>setCats(CATKEYS)}),el('button',{class:'alt',text:'None',onclick:()=>setCats([])}),el('button',{class:'alt',text:'Default',onclick:()=>setCats(CATDEF)})),
  ...CATKEYS.map(k=>{const cb=el('input',{type:'checkbox'});cb.checked=CATSEL.has(k);cb.onchange=()=>{cb.checked?CATSEL.add(k):CATSEL.delete(k);setCats([...CATSEL],true)};
    return el('label',{style:ROW},cb,D.categories[k]+'  ('+D.findings.filter(f=>f.category===k).length+')')}))}
function setCats(list,keep){CATSEL=new Set(list);try{localStorage.setItem('catsel-v1',JSON.stringify([...CATSEL]))}catch(e){}fcb.textContent=catLabel()+' \u25BE';if(!keep)catMenu();render()}
fcb.onclick=e=>{e.stopPropagation();const o=fcm.style.display==='none';fcm.style.display=o?'block':'none';fcb.setAttribute('aria-expanded',String(o))};
document.addEventListener('click',e=>{if(!fcm.contains(e.target)&&e.target!==fcb){fcm.style.display='none';fcb.setAttribute('aria-expanded','false')}});
fp.append(el('option',{value:'',text:'All projects'}),...D.projects.map(p=>el('option',{value:p.project,text:p.project,class:PRODRE.test(p.project)?'prod':''})));
catMenu();
function card(f){
  const s=st(f),c=el('article',{class:'card'+(f.ack?' acked':'')+(s.option!=='leave'?' chosen':''),id:'f-'+f.id,'data-p':f.project,'data-c':f.category,'data-t':(f.title+' '+(f.name||'')).toLowerCase()});
  const bits=[f.project,f.tf_type||''];if(f.who)bits.push('created by '+f.who);if((f.found_in||[]).length)bits.push('name found in Terraform code');if(f.when)bits.push(f.when_et||f.when);
  c.append(el('h3',{text:f.title}),el('div',{class:'meta'},pn(f.project),(bits.slice(1).filter(Boolean).length?'  |  '+bits.slice(1).filter(Boolean).join('  |  '):'')));
  if(f.done)c.append(el('div',{class:'ackbanner',text:'Already done: '+f.done.what+' on '+f.done.when_et}));
  if(f.ack)c.append(el('div',{class:'ackbanner',text:'Acknowledged by '+f.ack.who+(f.ack.account?' ('+f.ack.account+')':'')+' on '+f.ack.when_et+(f.ack.note?': '+f.ack.note:'')+(f.ack.changed?'  (the details have changed since)':'')}));
  if(f.summary)c.append(el('div',{class:'sum1',text:f.summary}));
  {const d=el('details',{},el('summary',{class:'mut',text:'What was found'}),(f.facts||[]).length?el('table',{class:'facts'},...f.facts.map(([k,v])=>el('tr',{},el('th',{text:k}),el('td',{text:v})))):null,f.details?el('pre',{text:f.details}):null);
    const qi=el('input',{type:'text',placeholder:ASK?'Ask Claude about this item (read-only: it can read the Terraform code and describe GCP resources)':'Ask Claude: start the page with  python3 -m drift_guardian.review serve',disabled:!ASK}),
      go=el('button',{class:'alt',text:'Ask Claude',disabled:!ASK}),ans=el('div',{class:'ans hidden'});
    const send=async()=>{const q=qi.value.trim();if(!q)return;go.disabled=true;qi.disabled=true;ans.classList.remove('hidden');ans.textContent='Claude is reading the Terraform code and GCP (this can take a minute) ...';
      try{const r=await fetch('/ask',{method:'POST',headers:{'Content-Type':'application/json','X-Ask-Token':ASK.token},body:JSON.stringify({id:f.id,question:q,history:HIST[f.id]||[]})});const j=await r.json();
        if(!r.ok)throw new Error(j.error||r.status);(HIST[f.id]=HIST[f.id]||[]).push([q,j.answer]);ans.textContent=j.answer;qi.value=''}
      catch(e){ans.textContent='Could not get an answer: '+e.message}
      go.disabled=false;qi.disabled=false;qi.focus()};
    go.addEventListener('click',send);qi.addEventListener('keydown',e=>{if(e.key==='Enter')send()});
    d.append(el('div',{class:'ask'},el('div',{class:'r'},qi,go),ans));c.append(d)}
  if(f.category==='new_in_gcp'||f.category==='changed'){const wb=el('button',{class:'alt',text:f.category==='new_in_gcp'?'Who added this?':'Who changed this?',disabled:!ASK,title:ASK?'Looks the resource up in the GCP audit log (last 90 days) with your login':'Open the page with: python3 -m drift_guardian.review serve'}),wo=el('div',{class:'ans hidden',style:'margin-top:6px'});
    wb.onclick=async()=>{wb.disabled=true;wo.classList.remove('hidden');wo.replaceChildren('Reading the audit log for ',pn(f.project),' (the first lookup in a project can take a minute)...');
      try{const j=await api('/who',{id:f.id});const L=[];
        if(j.created)L.push('Created by '+j.created.who+(j.created.managed?' [Google-managed account]':'')+' on '+j.created.when+' ('+j.created.method+')');
        else if(f.category==='new_in_gcp')L.push('No create event found in the '+(j.truncated?'events read (back to '+j.oldest+')':'last '+j.days+' days')+(j.created_at_gcp?'; GCP says it was created '+j.created_at_gcp:'')+'. It is older than the audit log read here, or was made by a Google service.');
        if(j.rows.length){L.push('',(f.category==='new_in_gcp'?'All changes':'Matching changes')+' in the last '+j.days+' days (newest first):');j.rows.forEach(r=>L.push('  '+r.when+'  '+r.who+(r.managed?' [Google-managed account]':'')+'  '+r.method+(r.count>1?'  x'+r.count:'')))}
        else L.push('No matching change in the last '+j.days+' days ('+j.events+' audit events read).');
        if(j.truncated)L.push('','Only the newest '+j.events+' audit events could be read (back to '+j.oldest+'), so older changes may be missing.');L.push('','This comes from the Admin Activity audit log and is a correlation, not proof.');wo.textContent=L.join('\n');wo.style.whiteSpace='pre-wrap'}
      catch(e){wo.textContent='Could not look it up: '+e.message}wb.disabled=false};
    c.append(el('div',{style:'margin:6px 0'},wb),wo)}
  const ob=el('div',{class:'opts'});
  const ed=el('textarea',{placeholder:'Describe what to change before it is added to Terraform (for example: set the label env=prod, use a different name).'}),cp=el('div',{class:'copies'});
  const sync=()=>{const o=f.options.find(x=>x.key===s.option)||f.options[0];ed.classList.toggle('hidden',!o.edit);cp.classList.toggle('hidden',!(o.copies&&(f.env_copies||[]).length));c.classList.toggle('chosen',s.option!=='leave')};
  f.options.forEach(o=>{const r=el('input',{type:'radio',name:'o-'+f.id,value:o.key,checked:s.option===o.key});
    r.addEventListener('change',()=>{s.option=o.key;save();sync();count()});
    ob.append(el('label',{class:o.destructive?'danger':''},r,' '+o.label+' ',o.side==='gcp'?el('span',{class:'pill danger',text:'changes GCP'}):o.side==='terraform'?el('span',{class:'pill',text:'Terraform PR'}):null));
    if(o.note)ob.append(el('div',{class:'note',text:o.note}));
    if(o.key==='leave'){const ab=el('input',{type:'checkbox',checked:!!s.ack}),nt=el('input',{type:'text',placeholder:'Optional note (why we are not acting)',value:s.note||''}),msg=el('span',{class:'mut'});
      const showNote=()=>nt.classList.toggle('hidden',!ab.checked);
      const post=async()=>{if(!ASK){msg.textContent='saved when you run: review act decisions.json';return}
        try{const r=await fetch('/ack',{method:'POST',headers:{'Content-Type':'application/json','X-Ask-Token':ASK.token},body:JSON.stringify({id:f.id,project:f.project,category:f.category,title:f.title,dhash:f.dhash,ack:ab.checked,note:nt.value,who:me.value})});
          const j=await r.json();if(!r.ok)throw new Error(j.error||r.status);msg.textContent='saved'}catch(e){msg.textContent='NOT saved: '+e.message}};
      ab.addEventListener('change',()=>{if(ab.checked&&!me.value.trim()){ab.checked=false;msg.textContent='Enter your name at the top first.';me.focus();return}
        s.ack=ab.checked;if(ab.checked){s.option='leave';ob.querySelector('input[value=leave]').checked=true;sync()}save();showNote();count();post()});
      let t;nt.addEventListener('input',()=>{s.note=nt.value;save();clearTimeout(t);t=setTimeout(()=>{if(ab.checked)post()},700)});
      showNote();ob.append(el('div',{class:'ackrow'},el('label',{},ab," Don't ask again"),nt,msg))}});
  ed.value=s.edits||'';ed.addEventListener('input',()=>{s.edits=ed.value;save()});
  if((f.env_copies||[]).length){cp.append(el('div',{class:'mut',text:'Also add copies for other environments (names follow the convention already used here; edit them if needed):'}));
    f.env_copies.forEach(e=>{const cs=s.copies[e.env]||(s.copies[e.env]={on:f.category==='env_copy_missing',name:e.name});
      const cb=el('input',{type:'checkbox',checked:cs.on}),nm=el('input',{type:'text',value:cs.name});
      cb.addEventListener('change',()=>{cs.on=cb.checked;save()});nm.addEventListener('input',()=>{cs.name=nm.value;save()});
      cp.append(el('div',{class:'row'},cb,el('b',{text:e.env}),nm,e.warn?el('span',{class:'pill danger',text:e.warn}):null,e.source&&f.category==='env_copy_missing'?el('span',{class:'pill',text:'copy of '+e.source}):null))})}
  c.append(ob,ed,cp);sync();return c}
const shown=f=>(sa.checked||!(f.ack||f.done))&&(!fp.value||f.project===fp.value)&&(!q.value||(f.title+' '+(f.name||'')).toLowerCase().includes(q.value.toLowerCase()));      // what the main page lists for the current filters (category is checked separately)
function render(){
  const m=document.getElementById('main');m.replaceChildren();BARS=[];
  for(const[k,label]of Object.entries(D.categories)){
    const fs=sortFound(D.findings.filter(f=>f.category===k&&shown(f)));
    if(!CATSEL.has(k))continue;
    const d=el('details',{class:'cat',open:k!=='env_copy_differs'},el('summary',{text:label+'  ('+fs.length+')'}));
    if(!fs.length)d.append(el('div',{class:'mut',text:'Nothing found.'}));if(fs.length>1)d.append(bulkBar(fs,label));fs.forEach(f=>d.append(card(f)));
    if(k==='env_copy_differs')d.append(el('div',{class:'mut',text:'Heuristic: copies legitimately differ in size, replicas and so on. Review before choosing.'}));
    m.append(d)}
  if(!CATSEL.size)m.append(el('div',{class:'mut',text:'No categories are selected. Use the categories menu above.'}));
  D.projects.filter(p=>p.error&&(!fp.value||p.project===fp.value)).forEach(p=>m.prepend(errEl(p)));
  {const ft=document.getElementById('foot'),its=D.footer_items;ft.replaceChildren();
    if(its)its.filter(i=>!fp.value||i.project===null||i.project===fp.value).forEach(i=>ft.append(noteEl(i)));
    else ft.append(el('div',{text:D.footer}))}
  count()}
const PORD=Object.fromEntries(D.projects.map((p,i)=>[p.project,i]));
/* the order of the projects menu, then the order the resources appear in the Terraform files (file name, then line); items with no place in the code (they exist only in GCP) follow in the order they were found */
function sortFound(a){return a.map((f,i)=>[f,i]).sort((x,y)=>{const a=x[0],b=y[0],pa=PORD[a.project]??999,pb=PORD[b.project]??999;if(pa!==pb)return pa-pb;
  if(a.src&&b.src){if(a.src[0]!==b.src[0])return a.src[0]<b.src[0]?-1:1;if(a.src[1]!==b.src[1])return a.src[1]-b.src[1]}else if(a.src||b.src)return a.src?-1:1;return x[1]-y[1]}).map(x=>x[0])}
function bulkBar(fs,label){
  const first=()=>fs.find(f=>st(f).option!=='leave'),btn=el('button',{class:'alt'}),note=el('span',{class:'mut',style:'margin-left:8px'}),
    bar=el('div',{style:'margin:6px 0 10px'},btn,note);
  const upd=()=>{const f=first();btn.textContent='Apply to all in this category ('+(fs.length-1)+' others)';
    note.textContent=f?'uses the choice made on the first chosen item: '+f.title.slice(0,60):'first choose an option on one item; that choice is what gets applied'};
  BARS.push(upd);upd();
  btn.onclick=()=>{const src=first();
    if(!src){alert('Choose an option on one item first. The first item you have chosen for decides what is applied to the others.');return}
    const op=src.options.find(x=>x.key===st(src).option),targets=fs.filter(f=>f!==src&&f.options.some(x=>x.key===op.key)),skipped=fs.length-1-targets.length,
      replaced=targets.filter(f=>st(f).option!=='leave'&&st(f).option!==op.key).length,byP={};targets.forEach(f=>byP[f.project]=(byP[f.project]||0)+1);
    if(!targets.length){alert('No other item in this category offers "'+op.label+'".');return}
    const ok=el('input',{type:'checkbox'}),go=el('button',{style:'background:var(--bad);color:#fff',text:'Apply to '+targets.length+' items',disabled:true}),no=el('button',{class:'alt',text:'Cancel'});
    ok.onchange=()=>go.disabled=!ok.checked;
    const li=t=>el('li',{text:t,style:'margin:4px 0'});
    const box=el('div',{class:'card',style:'background:var(--card);padding:20px;border-radius:10px;max-width:640px;width:92vw;max-height:88vh;overflow:auto;border:2px solid var(--bad)'},
      el('h2',{class:'danger',text:'Warning: apply one choice to many items'}),
      el('div',{},'You are about to give the choice "'+op.label+'", taken from "'+src.title+'", to '+targets.length+' more item(s) in "'+label+'". Projects: ',...Object.entries(byP).flatMap(([p,n],i)=>[i?', ':'',pn(p),' ('+n+')']),'.'
        +(skipped?' '+skipped+' item(s) do not offer this option and stay as they are.':'')+(replaced?' '+replaced+' item(s) already have a different choice, which will be replaced.':'')),
      el('ul',{style:'margin:10px 0 10px 18px'},
        li('You have not looked at these items one by one. They can differ from the first one in ways that make this choice wrong for them.'),
        li('Nothing is changed yet: every item becomes part of Review & apply, which plans first. With this many items the plan can contain hundreds of changes that are hard to read properly.'),
        ...(op.side==='gcp'?[li('This option changes GCP itself. Deleting or overwriting resources cannot be undone, and deleted data is gone.')]:[]),
        ...(op.destructive?[li('This option is marked destructive'+(op.note?': '+op.note:'')+'.')]:[]),
        ...(op.side==='terraform'?[li('Terraform code is written for each item by Claude. Check the diff of every one before you approve: a mistake in one resource can break the whole apply.')]:[]),
        li('Filter by project or category first if you only mean some of them. This applies to what is listed in this category right now.')),
      el('label',{class:'row'},ok,' I understand the risks and have checked that this choice is right for all of them'),
      el('div',{style:'display:flex;gap:8px;justify-content:flex-end;margin-top:14px'},no,go));
    const ov=el('div',{style:'position:fixed;inset:0;background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;z-index:60'},box);document.body.append(ov);no.focus();
    no.onclick=()=>ov.remove();
    go.onclick=()=>{targets.forEach(f=>{const t=st(f);t.option=op.key;if(op.edit)t.edits=st(src).edits});save();ov.remove();render();count()}};
  return bar}
const more=(label,full)=>el('details',{style:'margin:2px 0'},el('summary',{style:'cursor:pointer;color:var(--acc)',text:label}),el('pre',{text:full,style:'white-space:pre-wrap;word-break:break-word;max-height:320px;overflow:auto;font-size:12px'}));
function noteEl(i){
  const t=i.text||'';
  if(t.startsWith('SKIPPED in ')){const k=t.indexOf('report: ');
    const bl=i.bullets||(k>0?t.slice(k+8).replace(/\.$/,'').split('; ').filter(Boolean).map(x=>({text:x,full:''})):null);
    if(k>0&&bl)return el('div',{style:'margin:0 0 8px'},el('b',{class:'danger',text:t.slice(0,k+7)}),el('ul',{style:'margin:4px 0 0 18px'},...bl.map(x=>el('li',{},x.full?more(x.text,x.full):x.text))))}
  return el('div',{text:t,style:'margin:0 0 6px'})}
function errEl(p){
  const raw=p.error||'',parts=raw.split(/Error: /).map(x=>x.trim()).filter(Boolean),c=el('div',{class:'card'},el('b',{class:'danger',text:p.project+' could not be scanned'+(parts.length>1?':':': ')}));
  if(parts.length<=1){c.append(raw);return c}
  c.append(el('ul',{style:'margin:6px 0 0 18px'},...parts.slice(0,40).map(x=>{const one=x.replace(/\s+/g,' ');return el('li',{},more(one.slice(0,170)+(one.length>170?'...':''),'Error: '+x))}),parts.length>40?el('li',{class:'mut',text:'and '+(parts.length-40)+' more'}):null));return c}
function decisions(){return D.findings.filter(f=>st(f).option!=='leave').map(f=>{const s=st(f),o=f.options.find(x=>x.key===s.option)||{};
  return{id:f.id,project:f.project,option:s.option,edits:o.edit?s.edits:'',env_copies:o.copies?Object.entries(s.copies).filter(([e,c])=>c.on&&(f.env_copies||[]).some(x=>x.env===e)).map(([e,c])=>({env:e,name:c.name})):[]}})}
function acks(){return D.findings.filter(f=>st(f).ack&&(!f.ack||f.ack.note!==st(f).note)).map(f=>({id:f.id,project:f.project,category:f.category,title:f.title,dhash:f.dhash,note:st(f).note||''}))}
function unacks(){return D.findings.filter(f=>f.ack&&!st(f).ack).map(f=>({id:f.id,project:f.project}))}
let BARS=[];function count(){BARS.forEach(u=>u());const a=D.findings.filter(f=>st(f).ack).length;document.getElementById('count').textContent=decisions().length+' chosen'+(a?', '+a+" don't ask again":'')}
[fp,q,sa].forEach(x=>x.addEventListener('input',render));fp.addEventListener('input',()=>fp.classList.toggle('prodsel',PRODRE.test(fp.value)));

if(ASK){document.getElementById('sr').style.display='';const sp=document.getElementById('sp');sp.style.display='';sp.onclick=()=>{
  const names=ASK.projects||[],boxes=names.map(n=>{const cb=el('input',{type:'checkbox'});cb.checked=!fp.value||fp.value===n;return {n,cb}});
  const all=el('input',{type:'checkbox'});all.checked=boxes.every(b=>b.cb.checked);all.onchange=()=>boxes.forEach(b=>b.cb.checked=all.checked);
  const st=el('div',{class:'mut',style:'margin-top:8px;min-height:1.4em'}),go=el('button',{text:'Scan selected'}),no=el('button',{class:'alt',text:'Cancel'});
  const lg=el('pre',{style:'white-space:pre-wrap;word-break:break-word;max-height:260px;overflow:auto;font-size:12px;margin:6px 0 0'}),dt=el('details',{style:'margin-top:8px;display:none'},el('summary',{style:'cursor:pointer;color:var(--acc)',text:'Show command output'}),lg);
  const list=el('div',{style:'max-height:50vh;overflow:auto;margin:10px 0'},el('label',{style:ROW},all,el('b',{text:'Select all'})),...boxes.map(b=>el('label',{style:ROW},b.cb,pn(b.n))));
  const box=el('div',{class:'card',style:'background:var(--card);padding:18px;border-radius:10px;min-width:340px;max-width:90vw'},el('h3',{text:'Scan project(s)'}),
    el('div',{class:'mut',text:'Only the ticked projects are scanned again (Terraform on master, GCP inventory, audit log); the others keep their last results. Nothing is changed in GCP or Terraform.'}),list,st,dt,el('div',{style:'display:flex;gap:8px;justify-content:flex-end;margin-top:10px'},no,go));
  const ov=el('div',{style:'position:fixed;inset:0;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;z-index:50'},box);document.body.append(ov);
  no.onclick=()=>ov.remove();
  go.onclick=async()=>{const pick=boxes.filter(b=>b.cb.checked).map(b=>b.n);if(!pick.length){st.textContent='Tick at least one project.';return}
    go.disabled=true;boxes.forEach(b=>b.cb.disabled=true);all.disabled=true;st.textContent='Starting...';dt.style.display='';lg.textContent='';
    const undo=()=>{go.disabled=false;boxes.forEach(b=>b.cb.disabled=false);all.disabled=false};
    try{if(!await authCheck('Scanning needs your Google sign-in.')){st.textContent='Sign in using the popup, then press Scan selected again.';undo();return}
      const j=await api('/scan',{projects:pick});let n=0,cur='';
      const t=setInterval(async()=>{try{const r=await fetch('/job?id='+j.job+'&since='+n,{headers:{'X-Ask-Token':ASK.token}});if(r.status===403||r.status===404){clearInterval(t);st.textContent='The server was restarted, so this scan was lost. Reload the page and try again.';return}
        const v=await r.json();n=v.next;v.lines.forEach(l=>{if(l.startsWith('== Scanning '))cur=l.slice(12)});if(v.lines.length){lg.textContent=(lg.textContent+v.lines.join('\n')+'\n').slice(-200000);lg.scrollTop=lg.scrollHeight}st.textContent=cur?'Scanning '+cur+' ('+(pick.indexOf(cur)+1)+' of '+pick.length+')... a few minutes each':'Starting...';
        if(v.state==='scanned'){clearInterval(t);st.textContent='Done. Reloading...';setTimeout(()=>location.reload(),dt.open?15000:600)}else if(v.state==='failed'){clearInterval(t);st.textContent='Scan failed: '+(v.lines.filter(l=>l.startsWith('ERROR')).pop()||v.notes[0]||'see the server log');no.textContent='Close'}}catch(e){}},1500)
    }catch(e){st.textContent=e.message;undo()}}}}
if(ASK)document.getElementById('gear').style.display='';const rb=document.getElementById('rb'),OPT=D.groups||{},GN={add:'Add',edit:'Edit',remove:'Remove',ignore:"Ignore (don't ask again)"};
rb.disabled=!ASK;if(!ASK)rb.title='Start the page with  python3 -m drift_guardian.review serve  to plan and apply from here';
const api=async(path,body)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Ask-Token':ASK.token},body:JSON.stringify(body)});const j=await r.json();if(r.status===403)throw new Error('This page is out of date (the server was restarted since it was opened). Reload the page (Cmd+R) and try again.');if(!r.ok){if(AUTHRE.test(j.error||'')){authCheck(j.error);throw new Error('Waiting for Google sign-in: use the popup.')}throw new Error(j.error||r.status)}return j};
const poll=(job,log,stop,from)=>new Promise(res=>{let n=from||0;const tick=async()=>{try{const r=await fetch('/job?id='+job+'&since='+n,{headers:{'X-Ask-Token':ASK.token}});if(r.status===403||r.status===404){log.textContent+='\nThe server was restarted, so this run was lost (nothing was applied by it). Reload the page (Cmd+R) and run it again.\n';return res({state:'lost',lines:[],plans:[],deletes:[],notes:[],prs:[],next:n})}const j=await r.json();
  if(j.lines&&j.lines.length){log.textContent+=j.lines.join('\n')+'\n';log.scrollTop=log.scrollHeight}n=j.next||n;if(stop(j.state))return res(j)}catch(e){}setTimeout(tick,1000)};tick()});
function openReview(extra){
  extra=extra||new Set();      // categories the person asked to include although the page's filters hide them
  const items=[],vis=f=>(shown(f)&&CATSEL.has(f.category))||extra.has(f.category),hid=[];      // by default only what the main page is showing now: the project, category, search and acknowledged filters all apply
  decisions().forEach(d=>{const f=D.findings.find(x=>x.id===d.id),o=f.options.find(x=>x.key===d.option);if(!vis(f)){hid.push(f);return}items.push({g:OPT[d.option]||'edit',f,d,label:o.label})});
  acks().forEach(a=>{const f=D.findings.find(x=>x.id===a.id);if(!vis(f)){hid.push(f);return}items.push({g:'ignore',f,a,label:"Don't ask again"+(a.note?': '+a.note:'')})});
  const ov=el('div',{id:'rv'}),box=el('div',{class:'box'});ov.append(box);document.body.append(ov);const close=()=>ov.remove();
  box.append(el('h2',{text:'Review and confirm'}),el('div',{class:'mut',text:'Only the items you chose and can see on the page now are listed. Untick any you want to leave out. Confirming runs terraform plan only: nothing is applied until you say so on the next step.'}),
    el('div',{class:'mut'},'Showing: ',fp.value?pn(fp.value):'all projects',q.value?'; search "'+q.value+'"':''),extra.size?el('div',{class:'mut',text:'Including hidden categories: '+[...extra].map(k=>D.categories[k]||k).join(', ')}):null);
  if(hid.length){      // chosen items the filters hide: say so, and let the person bring whole categories into this review
    const cats=[...new Set(hid.map(f=>f.category))],bx=cats.map(k=>({k,n:hid.filter(f=>f.category===k).length,cb:el('input',{type:'checkbox'})})),again=ks=>{const ex=new Set(extra);ks.forEach(k=>ex.add(k));ov.remove();openReview(ex)};
    box.append(el('div',{class:'card'},el('div',{class:'warn',text:hid.length+' chosen item(s) are hidden by the current filters and are NOT included.'}),
      el('div',{class:'mut',text:'Tick the categories to bring into this review (their items come with the project shown on each line):'}),
      ...bx.map(b=>el('label',{class:'it'},b.cb,el('span',{text:(D.categories[b.k]||b.k)+'  ('+b.n+')'}))),
      el('div',{class:'btns'},el('button',{class:'alt',text:'Show the ticked categories',onclick:()=>{const ks=bx.filter(b=>b.cb.checked).map(b=>b.k);if(ks.length)again(ks)}}),el('button',{class:'alt',text:'Show all hidden items',onclick:()=>again(cats)}))))}
  if(!items.length){box.append(el('p',{text:'Nothing chosen yet among the items shown: pick an option on at least one item.'}),el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}
  const rows=[],all=el('input',{type:'checkbox',checked:true});box.append(el('label',{class:'it'},all,el('b',{text:'Select all'})));
  const lab=i=>i.d?(D.what[i.d.option]||i.d.option):GN.ignore,GO=['add','edit','remove','ignore'];
  const labels=[...new Set(items.map(lab))].sort((a,b)=>{const ga=GO.indexOf(items.find(i=>lab(i)===a).g),gb=GO.indexOf(items.find(i=>lab(i)===b).g);return ga-gb||a.localeCompare(b)});
  for(const L of labels){const xs=items.filter(i=>lab(i)===L);box.append(el('h3',{class:/GCP/.test(L)&&L!==GN.ignore?'danger':'',text:L+'  ('+xs.length+')'}));
    xs.forEach(i=>{const cb=el('input',{type:'checkbox',checked:true});rows.push({cb,i});
      box.append(el('label',{class:'it'},cb,el('div',{},el('div',{class:'t',text:i.f.title}),el('div',{class:'meta'},pn(i.f.project),(i.f.stack?' / '+i.f.stack:'')+'  |  '+i.label+(i.d&&i.d.env_copies.length?'  |  + '+i.d.env_copies.map(c=>c.name).join(', '):'')))))})}
  if(items.some(i=>i.g==='ignore')&&!me.value.trim())box.append(el('div',{class:'danger',text:"Enter your name at the top of the page first: every 'don't ask again' records who asked."}));
  const view=el('div'),ok=el('button',{text:'Confirm: run terraform plan'}),no=el('button',{class:'alt',text:'Cancel',onclick:close}),btns=el('div',{class:'btns'},ok,no);box.append(btns,view);
  const sync=()=>{const n=rows.filter(r=>r.cb.checked).length;ok.disabled=!n;all.checked=n===rows.length;all.indeterminate=n>0&&n<rows.length};rows.forEach(r=>r.cb.addEventListener('change',sync));all.onchange=()=>{rows.forEach(r=>r.cb.checked=all.checked);sync()};
  ok.onclick=async()=>{ok.disabled=true;no.disabled=true;let stopBusy=busy(view,'Processing: checking your sign-in');if(!await authCheck('Your login must be valid before planning.')){stopBusy();no.disabled=false;sync();view.replaceChildren(el('div',{class:'danger',text:'The plan did not start: this page is out of date (the server was restarted) or your Google sign-in is not valid. Reload the page (Cmd+R) and choose the items again, or use the sign-in popup if one is showing.'}));return}const pick=rows.filter(r=>r.cb.checked).map(r=>r.i);rows.forEach(r=>r.cb.disabled=true);all.disabled=true;btns.remove();stopBusy();
    const log=el('pre',{class:'log'});view.append(el('h3',{text:'Plan'}),log);stopBusy=busy(view,'Processing: preparing the plan (the Terraform edits can take a few minutes)');
    let job;try{job=(await api('/plan',{run_id:D.run_id,reviewer:me.value.trim(),decisions:pick.filter(i=>i.d).map(i=>i.d),acknowledge:pick.filter(i=>i.a).map(i=>i.a)})).job}
    catch(e){stopBusy();const msg=String(e.message||e);view.append(el('div',{class:'danger',text:msg}));const bb=el('div',{class:'btns'});view.append(bb);
      if(/still running/.test(msg)){let cur=null;try{cur=await (await fetch('/job?current=1',{headers:{'X-Ask-Token':ASK.token}})).json()}catch(x){}
        if(cur&&cur.job){view.append(el('div',{class:'mut',text:'Running now: a '+cur.state+' job started '+cur.age+' seconds ago.'}));
          bb.append(el('button',{text:'Show it',onclick:async()=>{bb.remove();const lg=el('pre',{class:'log'}),stp=el('button',{class:'alt',text:'Stop it'});view.append(el('h3',{text:'Running job'}),lg,el('div',{class:'btns'},stp));
            stp.onclick=async()=>{try{await api('/cancel',{job:cur.job});stp.disabled=true;stp.textContent='Stopping...'}catch(x){alert(String(x.message||x))}};
            const jj=await poll(cur.job,lg,s=>!['planning','applying','deleting','scanning'].includes(s));if(jj.state==='lost')return;
            if(jj.state==='planned'||jj.state==='nothing')afterPlan(cur.job,jj,view,close);else view.append(el('div',{class:'mut',text:'Job ended: '+jj.state}),el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})))}}))}}
      bb.append(el('button',{class:'alt',text:'Close',onclick:close}));return}
    const stopb=el('button',{class:'alt',text:'Stop'});stopb.onclick=async()=>{try{await api('/cancel',{job});stopb.disabled=true;stopb.textContent='Stopping...'}catch(x){alert(String(x.message||x))}};view.insertBefore(el('div',{class:'btns'},stopb),log);
    const j=await poll(job,log,s=>s!=='planning');stopBusy();stopb.remove();if(j.state==='lost'){view.append(el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}afterPlan(job,j,view,close)}}
function busy(out,text){const t0=Date.now(),lab=el('span'),e=el('div',{class:'mut',role:'status'},el('span',{class:'spin','aria-hidden':'true'}),lab),draw=()=>{lab.textContent=text+'... '+Math.round((Date.now()-t0)/1000)+' s'};draw();const id=setInterval(draw,1000);out.append(e);return()=>{clearInterval(id);e.remove()}}      // tells the person something is happening while a request or job runs
function rescanOffer(r,out){
  const ps=[...new Set((r.plans||[]).filter(p=>p.applied||(p.published&&!(r.prs||[]).length)).map(p=>String(p.key).split('|')[0]))],names=ps.filter(n=>(ASK.projects||[]).includes(n));
  if(!names.length)return;
  const card=el('div',{class:'card'}),st=el('div',{class:'mut'}),go=el('button',{text:'Rescan '+names.length+' project(s)'}),skip=el('button',{class:'alt',text:'Not now',onclick:()=>card.remove()});
  card.append(el('h3',{text:'Rescan the affected projects?'}),el('div',{class:'mut'},'Changes were applied, or pushed to master. A read-only scan checks that they took effect and refreshes this report: ',...names.flatMap((n,i)=>[i?', ':'',pn(n)]),'.'),el('div',{class:'btns'},go,skip),st);
  go.onclick=async()=>{go.disabled=true;skip.disabled=true;st.textContent='';let stop=busy(card,'Processing: starting the scan');
    try{const j=await api('/scan',{projects:names});stop();stop=busy(card,'Scanning (a few minutes per project)');
      const res=await poll(j.job,el('pre'),s=>s!=='scanning');stop();
      if(res.state==='scanned'){st.className='ok';st.textContent='Scan finished. Reloading the report...';setTimeout(()=>location.reload(),800)}
      else{st.className='danger';st.textContent='The scan failed: '+((res.lines||[]).filter(l=>l.startsWith('ERROR')).pop()||'see the server log');go.disabled=false;skip.disabled=false}
    }catch(e){stop();st.className='danger';st.textContent=String(e.message||e);go.disabled=false;skip.disabled=false}};
  out.append(card)}
function diffBtn(job,out){const box=el('div'),b=el('button',{class:'alt',text:'Show diff'});let open=false;out.append(box);      // read-only look at the Terraform edits before they are pushed
  b.onclick=async()=>{if(open){box.replaceChildren();open=false;b.textContent='Show diff';return}
    b.disabled=true;const stop=busy(box,'Processing: reading the diff');
    try{const r=await fetch('/job/diff?id='+job,{headers:{'X-Ask-Token':ASK.token}}),d=await r.json();stop();if(!r.ok)throw new Error(d.error||r.status);
      const col=l=>l.startsWith('+++')||l.startsWith('---')?'var(--mut)':l.startsWith('+')?'var(--ok)':l.startsWith('-')?'var(--bad)':l.startsWith('@@')?'var(--acc)':'inherit';
      box.replaceChildren(...(d.diffs.length?d.diffs.flatMap(x=>{const ls=x.diff.split('\n'),cap=ls.slice(0,6000);return[el('h3',{},pn(x.key)),el('div',{class:'mut',style:'white-space:pre-wrap'},x.stat),
        el('pre',{class:'log'},...cap.map(l=>el('span',{style:'display:block;color:'+col(l),text:l||' '}))),(x.truncated||ls.length>cap.length)?el('div',{class:'warn',text:'The diff is long: only the first part is shown. Check the rest in the local branch before pushing.'}):null]}):[el('div',{class:'mut',text:'No Terraform edits to show.'})]));
      open=true;b.textContent='Hide diff'}catch(e){stop();box.replaceChildren(el('div',{class:'danger',text:'Could not read the diff: '+String(e.message||e)}))}b.disabled=false};
  return b}
function afterPlan(job,j,view,close){
  const out=el('div');view.append(out);j.notes.forEach(n=>out.append(el('div',{class:'warn',text:'Note: '+n})));
  out.append(el('h3',{text:'Result of the plan'}));
  if(!j.plans.length&&!j.deletes.length)out.append(el('div',{class:'mut',text:'No Terraform plan was needed.'}));
  if(j.plans.some(p=>AUTHRE.test(p.error||''))||j.lines&&AUTHRE.test(j.lines.join(' ')))authCheck('A step failed because the Google login is no longer valid.');
  j.plans.forEach(p=>{out.append(el('div',{},el('b',{text:p.key+': '}),p.error?el('span',{class:'danger',text:'FAILED. '+p.error}):el('span',{text:p.summary||'(no summary line)'})));
    if(p.local_branch)out.append(el('div',{class:'meta',text:'Edits are only in local branch '+p.local_branch+' (not pushed).'}));
    (p.warnings||[]).forEach(w=>out.append(el('div',{class:'danger',text:'CHECK: '+w})))});
  const bad=j.plans.filter(p=>p.errors&&p.errors.length);
  bad.forEach(p=>{out.append(el('div',{class:'danger'},el('b',{text:p.key+': terraform reported errors, so apply is NOT offered. '}),'The plan cannot be trusted until they are fixed:'));p.errors.forEach(e=>out.append(el('div',{class:'danger',text:'  '+e})))});
  const can=j.plans.some(p=>p.changes&&!(p.errors&&p.errors.length)),btns=el('div',{class:'btns'});
  const done=(msg)=>{btns.replaceChildren(el('span',{class:'mut',text:msg}),el('button',{class:'alt',text:'Close',onclick:close}))};
  if(can){const pub=el('input',{type:'radio',name:'pushmode'}),dir=el('input',{type:'radio',name:'pushmode',checked:true});
    out.append(el('h3',{text:'Run terraform apply for these?'}),el('div',{class:'mut',text:'Applies exactly the plan shown above, nothing else. Read the plan output for anything unexpected (destroy or replace) first.'}),
      j.plans.some(p=>p.local_branch)?el('div',{},el('div',{class:'mut',text:'After a successful apply, where should the Terraform edits go?'}),
        el('label',{class:'it'},dir,el('span',{text:' Push directly to master (default). Nobody else reviews it, and it fails if master is protected'})),
        el('label',{class:'it'},pub,el('span',{text:' Push to a feature branch and create a pull request instead'}))):'');
    
    const yes=el('button',{class:'stop',text:'Yes, run terraform apply'});yes.onclick=async()=>{btns.remove();const log=el('pre',{class:'log'});out.append(el('h3',{text:'Apply'}),log);const sb=busy(out,'Processing: running terraform apply');
      try{await api('/apply',{job,publish:pub.checked,direct:dir.checked})}catch(e){sb();out.append(el('div',{class:'danger',text:String(e.message||e)}));return}
      const r=await poll(job,log,s=>s!=='applying',j.next);sb();if(r.state==='lost'){out.append(el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}out.append(el('div',{class:r.state==='applied'?'':'danger',text:r.state==='applied'?'Apply finished.':'Apply finished WITH ERRORS: read the log above.'}));r.prs.forEach(u=>out.append(el('div',{text:'PR: '+u})));rescanOffer(r,out);delCard(job,r,out,close)};
    btns.append(yes,...(j.plans.some(p=>p.local_branch)?[diffBtn(job,out)]:[]),el('button',{class:'alt',text:'No, do not apply',onclick:()=>done('Not applied. The saved plan is discarded when you close this.')}))}
  else if(j.plans.some(p=>p.local_branch&&!p.changes&&!p.error&&!(p.errors&&p.errors.length)&&!p.published)){
    const eds=j.plans.filter(p=>p.local_branch&&!p.changes&&!p.error&&!(p.errors&&p.errors.length)&&!p.published),dir=el('input',{type:'radio',name:'pubmode',checked:true}),pub=el('input',{type:'radio',name:'pubmode'});
    out.append(el('h3',{text:'Push the Terraform edits?'}),el('div',{class:'mut'},(eds.every(p=>p.skipped)?'No terraform plan was run: these edits only comment out or remove code for resources GCP no longer has, so nothing in GCP can change. ':'The plan found nothing for terraform to apply, so nothing in GCP changes. ')+'The edits only exist in a local branch for: ',...eds.flatMap((p,i)=>[i?', ':'',pn(p.key)]),'.'),
      el('label',{class:'it'},dir,el('span',{text:' Push directly to master. Nobody else reviews it, and it fails if master is protected'})),
      el('label',{class:'it'},pub,el('span',{text:' Push to a feature branch and create a pull request instead'})));
    const yes=el('button',{class:'stop',text:'Yes, push the edits'});yes.onclick=async()=>{btns.remove();const log=el('pre',{class:'log'});out.append(el('h3',{text:'Publish'}),log);const sb=busy(out,'Processing: pushing the edits');
      try{await api('/publish',{job,publish:pub.checked,direct:dir.checked})}catch(e){sb();out.append(el('div',{class:'danger',text:String(e.message||e)}));return}
      const r=await poll(job,log,s=>s!=='applying',j.next);sb();if(r.state==='lost'){out.append(el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}
      out.append(el('div',{class:r.state==='applied'?'ok':'danger',text:r.state==='applied'?'Done.'+((r.prs||[]).length?' PR: '+r.prs.join(', '):''):'FAILED: read the log above. Nothing was forced.'}));rescanOffer(r,out);out.append(el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})))};
    btns.append(yes,diffBtn(job,out),el('button',{class:'alt',text:'No, leave it local',onclick:()=>done('Not pushed. The edits stay in the local branch.')}))}
  else if(j.deletes.length)delCard(job,j,out,close);else btns.append(el('button',{class:'alt',text:'Close',onclick:close}));
  if(can&&j.deletes.length)btns.append(el('span',{class:'mut',text:'GCP deletes are offered after this step.'}));
  out.append(btns)}
function delCard(job,j,out,close){
  if(!j.deletes.length){out.append(el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}
  out.append(el('h3',{text:'GCP deletes ("Remove from GCP"): not Terraform'}),el('div',{class:'mut',text:'These run the gcloud command shown, with your login, and cannot be undone. Nothing is ticked: tick only what you are sure of.'}));
  const rs=j.deletes.map(d=>{const cb=el('input',{type:'checkbox'});out.append(el('label',{class:'it'},cb,el('div',{},el('div',{class:'t',text:d.desc}),el('pre',{text:d.cmd}))));return{d,cb}});
  const go=el('button',{class:'stop',text:'Delete the ticked items'}),log=el('pre',{class:'log hidden'});
  go.onclick=async()=>{const ids=rs.filter(r=>r.cb.checked).map(r=>r.d.id);if(!ids.length)return;go.disabled=true;log.classList.remove('hidden');
    try{await api('/delete',{job,ids})}catch(e){log.textContent=String(e.message||e);return}await poll(job,log,s=>s!=='deleting',j.next);log.textContent+='Finished.\n'};
  out.append(el('div',{class:'btns'},go,el('button',{class:'alt',text:'Close',onclick:close})),log)}

const AUTHRE=/reauthenticat|invalid_grant|invalid_rapt|Invalid Credentials|HTTP 401|UNAUTHENTICATED|gcloud auth|default credentials|sign-in needed/i;let AUTHUP=false;
function authPopup(j,why){if(AUTHUP)return;AUTHUP=true;
  const ov=el('div',{id:'au'}),box=el('div',{class:'box'}),st=el('div'),msg=el('div',{class:'mut'}),go=el('button',{text:'Sign in now'}),later=el('button',{class:'alt',text:'Not now',onclick:()=>{AUTHUP=false;ov.remove()}});
  const row=(n,ok)=>el('div',{text:(ok?'OK   ':'NEEDS SIGN-IN   ')+n,class:ok?'':'danger'});
  let cur=j;const draw=s=>{cur=s;if(s.gcloud&&s.adc&&!s.running){go.textContent='Sign in again anyway';msg.textContent='Both logins are valid right now, so nothing needs signing in. If it still fails, close this and retry, or sign in again anyway.'}st.replaceChildren(row('gcloud (acknowledged list, deletes, lookups)',s.gcloud),row('Application Default Credentials (terraform)',s.adc),...(s.why?Object.entries(s.why).filter(([k])=>!s[k]).map(([k,v])=>el('div',{class:'mut',text:'Why '+k+': '+v})):[]),...(s.url&&s.running?[el('div',{class:'mut'},'No window opened? ',el('a',{href:s.url,target:'_blank',text:'Open the Google sign-in page',style:'color:var(--acc)'}))]:[]))};
  box.append(el('h2',{text:'Google sign-in needed'}),el('div',{text:why||'Your gcloud login has expired.'}),st,msg,el('div',{class:'btns'},go,later));ov.append(box);document.body.append(ov);draw(j);
  go.onclick=async()=>{go.disabled=true;const forced=!!(cur.gcloud&&cur.adc);msg.textContent=forced?'Your logins are valid right now. Opening a fresh Google sign-in anyway; finish it in the browser tab that opens.':'A Google sign-in page should open in your browser. Finish signing in there; this window updates by itself.';
    try{await fetch('/reauth',{method:'POST',headers:{'Content-Type':'application/json','X-Ask-Token':ASK.token},body:JSON.stringify({force:forced,gcloud:!!cur.gcloud,adc:!!cur.adc})})}catch(e){}
    const t=setInterval(async()=>{try{const s=await(await fetch('/auth',{headers:{'X-Ask-Token':ASK.token}})).json();draw(s);
      if(s.gcloud&&s.adc&&!s.running){clearInterval(t);msg.textContent='Signed in as '+(s.account||'you')+'. Reload the page to continue.';go.textContent='Reload page';go.disabled=false;go.onclick=()=>location.reload()}
      else if(!s.running&&s.msg){clearInterval(t);msg.textContent=s.msg;go.textContent='Try again';go.disabled=false;go.onclick=()=>{ov.remove();AUTHUP=false;authCheck('')}}}catch(e){}},2000)}}
async function authCheck(why){if(!ASK)return true;try{const j=await(await fetch('/auth',{headers:{'X-Ask-Token':ASK.token}})).json();if(j.gcloud&&j.adc)return true;if(j.error==='forbidden'){stalePage();return false}authPopup(j,why);return false}catch(e){return true}}
function stalePage(){if(document.getElementById('stale'))return;const b=el('div',{id:'stale',class:'warn',style:'position:fixed;top:0;left:0;right:0;z-index:99;padding:10px 16px;text-align:center'},'This page is out of date because the server was restarted. ',el('a',{href:'#',text:'Reload it',style:'color:var(--acc)',onclick:e=>{e.preventDefault();location.reload()}}),' to continue.');document.body.append(b)}
if(ASK){authCheck('');if(D.ack_error&&AUTHRE.test(D.ack_error))authCheck('The shared "don\'t ask again" list could not be read.');
  if(D.projects.some(p=>AUTHRE.test(p.error||'')))authCheck('A project could not be scanned because the Google sign-in is no longer valid.');
  let lastAuth=Date.now();document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-lastAuth>60000){lastAuth=Date.now();authCheck('')}});setInterval(()=>{if(!document.hidden){lastAuth=Date.now();authCheck('')}},300000)}
rb.onclick=openReview;
render();
</script></body></html>"""


def render(doc, ask=None):
    """doc: {run_id, generated, findings, projects:[{project, findings, error}], footer}. ask: {"token"} only when served by `review serve`."""
    data = dict(doc, categories=CAT, groups=GROUP, what=WHAT)
    blob = json.dumps(data).replace("</", "<\\/").replace("<!--", "<\\!--")
    return PAGE.replace("__ASK__", json.dumps(ask)).replace("__DATA__", blob)
