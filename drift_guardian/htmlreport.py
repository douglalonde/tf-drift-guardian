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
.opts{display:flex;flex-direction:column;gap:3px;margin-top:6px}.opts label{cursor:pointer}.danger{color:var(--bad)}.note{font-size:12px;color:var(--warn);margin-left:22px}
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
<div class="bar"><select id="fp"></select><select id="fc"></select><input id="q" type="search" placeholder="Filter by name" size="22">
<label class="mut"><input type="checkbox" id="sa"> Show acknowledged and completed (<span id="san"></span>)</label>
<input id="me" type="text" placeholder="Your name" size="16" title="Recorded with every Don't ask again">
<span class="mut" id="count"></span><span style="flex:1"></span>
<a id="gear" href="/setup" title="Setup: choose repositories and GCP projects" style="display:none;color:var(--acc);font-size:20px;text-decoration:none;padding:0 6px">&#9881;</a><button class="alt" id="th" title="Switch between dark and light">Light theme</button><button id="rb" title="Review the chosen items, plan them and optionally apply">Review &amp; apply…</button><button class="alt" id="sp" style="display:none" title="Scan the projects you choose again and update this page">Scan Project(s)</button><a class="btn alt" id="sr" href="/setup#repo" style="display:none" title="Choose another Terraform repository and the folders inside it">Select Terraform Repository</a><span style="position:relative"><button class="alt" id="hb" aria-label="Menu" aria-haspopup="true" aria-expanded="false" title="Menu" style="font-size:18px;line-height:1;padding:5px 11px">&#9776;</button><div id="menu" role="menu" style="display:none;position:absolute;right:0;top:100%;margin-top:6px;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px;min-width:210px;z-index:30;box-shadow:0 6px 20px rgba(0,0,0,.35);flex-direction:column;gap:4px"><button class="alt" id="dl" role="menuitem">Download decisions.json</button><button class="alt" id="cp" role="menuitem">Copy decisions</button></div></span></div>
</div></header>
<main class="wrap" id="main"></main>
<footer class="wrap" id="foot"></footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
{const th=document.getElementById('th'),R=document.documentElement;let m='dark';try{m=localStorage.getItem('drift-theme')||'dark'}catch(e){}
 const ap=()=>{R.dataset.theme=m;th.textContent=m==='dark'?'Light theme':'Dark theme'};ap();
 th.onclick=()=>{m=m==='dark'?'light':'dark';try{localStorage.setItem('drift-theme',m)}catch(e){}ap()}}const ASK=__ASK__;const HIST={};
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('button');if(b&&!b.disabled){b.classList.remove('pressed');void b.offsetWidth;b.classList.add('pressed')}},true);const KEY='drift-review-'+D.run_id;let S={};try{S=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){}};
const el=(t,a,...k)=>{const e=document.createElement(t);for(const[x,v]of Object.entries(a||{})){if(x==='class')e.className=v;else if(x==='text')e.textContent=v;else if(x in e&&x!=='list')e[x]=v;else e.setAttribute(x,v)}k.flat().forEach(c=>c!=null&&e.append(c));return e};
const st=f=>S[f.id]||(S[f.id]={option:'leave',edits:'',copies:{},ack:!!f.ack,note:f.ack?f.ack.note:''});
const me=document.getElementById('me'),sa=document.getElementById('sa');try{me.value=localStorage.getItem('drift-reviewer')||D.reviewer||''}catch(e){me.value=D.reviewer||''}
me.addEventListener('input',()=>{try{localStorage.setItem('drift-reviewer',me.value)}catch(e){}});
if(ASK)D.findings.forEach(f=>{const s=st(f);s.ack=!!f.ack;s.note=f.ack?f.ack.note:''});
D.findings.forEach(f=>{if(f.done)st(f).option='leave'});document.getElementById('san').textContent=D.findings.filter(f=>f.ack||f.done).length;
if(D.ack_error)document.getElementById('sub').after(el('div',{class:'danger',text:D.ack_error}));
document.getElementById('sub').textContent='Generated '+D.generated+'  |  '+D.projects.map(p=>p.project+': '+(p.error?'NOT SCANNED':p.findings+' findings')+(p.scanned?' (scanned '+p.scanned+')':'')).join('  |  ');
const fp=document.getElementById('fp'),fc=document.getElementById('fc'),q=document.getElementById('q');
fp.append(el('option',{value:'',text:'All projects'}),...D.projects.map(p=>el('option',{value:p.project,text:p.project})));
fc.append(el('option',{value:'',text:'All categories'}),...Object.entries(D.categories).map(([k,v])=>el('option',{value:k,text:v})));
function card(f){
  const s=st(f),c=el('article',{class:'card'+(f.ack?' acked':'')+(s.option!=='leave'?' chosen':''),id:'f-'+f.id,'data-p':f.project,'data-c':f.category,'data-t':(f.title+' '+(f.name||'')).toLowerCase()});
  const bits=[f.project,f.tf_type||''];if(f.who)bits.push('created by '+f.who);if((f.found_in||[]).length)bits.push('name found in Terraform code');if(f.when)bits.push(f.when_et||f.when);
  c.append(el('h3',{text:f.title}),el('div',{class:'meta',text:bits.filter(Boolean).join('  |  ')}));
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
    wb.onclick=async()=>{wb.disabled=true;wo.classList.remove('hidden');wo.textContent='Reading the audit log for '+f.project+' (the first lookup in a project can take a minute)...';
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
function render(){
  const m=document.getElementById('main');m.replaceChildren();
  for(const[k,label]of Object.entries(D.categories)){
    const fs=D.findings.filter(f=>f.category===k&&(sa.checked||!(f.ack||f.done))&&(!fp.value||f.project===fp.value)&&(!fc.value||f.category===fc.value)&&(!q.value||(f.title+' '+(f.name||'')).toLowerCase().includes(q.value.toLowerCase())));
    if(!fs.length&&(fc.value&&fc.value!==k))continue;
    const d=el('details',{class:'cat',open:k!=='env_copy_differs'},el('summary',{text:label+'  ('+fs.length+')'}));
    if(!fs.length)d.append(el('div',{class:'mut',text:'Nothing found.'}));fs.forEach(f=>d.append(card(f)));
    if(k==='env_copy_differs')d.append(el('div',{class:'mut',text:'Heuristic: copies legitimately differ in size, replicas and so on. Review before choosing.'}));
    m.append(d)}
  D.projects.filter(p=>p.error).forEach(p=>m.prepend(el('div',{class:'card'},el('b',{class:'danger',text:p.project+' could not be scanned: '}),p.error)));
  count()}
function decisions(){return D.findings.filter(f=>st(f).option!=='leave').map(f=>{const s=st(f),o=f.options.find(x=>x.key===s.option)||{};
  return{id:f.id,project:f.project,option:s.option,edits:o.edit?s.edits:'',env_copies:o.copies?Object.entries(s.copies).filter(([e,c])=>c.on&&(f.env_copies||[]).some(x=>x.env===e)).map(([e,c])=>({env:e,name:c.name})):[]}})}
function acks(){return D.findings.filter(f=>st(f).ack&&(!f.ack||f.ack.note!==st(f).note)).map(f=>({id:f.id,project:f.project,category:f.category,title:f.title,dhash:f.dhash,note:st(f).note||''}))}
function unacks(){return D.findings.filter(f=>f.ack&&!st(f).ack).map(f=>({id:f.id,project:f.project}))}
function count(){const a=D.findings.filter(f=>st(f).ack).length;document.getElementById('count').textContent=decisions().length+' chosen'+(a?', '+a+" don't ask again":'')}
[fp,fc,q,sa].forEach(x=>x.addEventListener('input',render));
const payload=()=>JSON.stringify({run_id:D.run_id,generated:D.generated,reviewer:me.value.trim(),decisions:decisions(),acknowledge:acks(),unacknowledge:unacks()},null,2);
document.getElementById('dl').onclick=()=>{const a=el('a',{href:URL.createObjectURL(new Blob([payload()],{type:'application/json'})),download:'drift-decisions-'+D.run_id+'.json'});document.body.append(a);a.click();a.remove()};
document.getElementById('cp').onclick=async()=>{try{await navigator.clipboard.writeText(payload());document.getElementById('cp').textContent='Copied'}catch(e){window.prompt('Copy:',payload())}};

const hb=document.getElementById('hb'),mn=document.getElementById('menu'),shut=()=>{mn.style.display='none';hb.setAttribute('aria-expanded','false')};
hb.onclick=e=>{e.stopPropagation();const o=mn.style.display==='none';mn.style.display=o?'flex':'none';hb.setAttribute('aria-expanded',String(o))};
document.addEventListener('click',e=>{if(!mn.contains(e.target))shut()});document.addEventListener('keydown',e=>{if(e.key==='Escape')shut()});mn.addEventListener('click',()=>setTimeout(shut,150));
if(ASK){document.getElementById('sr').style.display='';const sp=document.getElementById('sp');sp.style.display='';sp.onclick=()=>{
  const names=ASK.projects||[],boxes=names.map(n=>{const cb=el('input',{type:'checkbox'});cb.checked=!fp.value||fp.value===n;return {n,cb}});
  const all=el('input',{type:'checkbox'});all.checked=boxes.every(b=>b.cb.checked);all.onchange=()=>boxes.forEach(b=>b.cb.checked=all.checked);
  const st=el('div',{class:'mut',style:'margin-top:8px;min-height:1.4em'}),go=el('button',{text:'Scan selected'}),no=el('button',{class:'alt',text:'Cancel'});
  const list=el('div',{style:'max-height:50vh;overflow:auto;margin:10px 0'},el('label',{class:'row'},all,el('b',{text:'Select all'})),...boxes.map(b=>el('label',{class:'row'},b.cb,b.n)));
  const box=el('div',{class:'card',style:'background:var(--card);padding:18px;border-radius:10px;min-width:340px;max-width:90vw'},el('h3',{text:'Scan project(s)'}),
    el('div',{class:'mut',text:'Only the ticked projects are scanned again (Terraform on master, GCP inventory, audit log); the others keep their last results. Nothing is changed in GCP or Terraform.'}),list,st,el('div',{style:'display:flex;gap:8px;justify-content:flex-end;margin-top:10px'},no,go));
  const ov=el('div',{style:'position:fixed;inset:0;background:rgba(0,0,0,.5);display:flex;align-items:center;justify-content:center;z-index:50'},box);document.body.append(ov);
  no.onclick=()=>ov.remove();
  go.onclick=async()=>{const pick=boxes.filter(b=>b.cb.checked).map(b=>b.n);if(!pick.length){st.textContent='Tick at least one project.';return}
    go.disabled=true;boxes.forEach(b=>b.cb.disabled=true);all.disabled=true;st.textContent='Starting...';
    const undo=()=>{go.disabled=false;boxes.forEach(b=>b.cb.disabled=false);all.disabled=false};
    try{if(!await authCheck('Scanning needs your Google sign-in.')){st.textContent='Sign in using the popup, then press Scan selected again.';undo();return}
      const j=await api('/scan',{projects:pick});let n=0,cur='';
      const t=setInterval(async()=>{try{const r=await fetch('/job?id='+j.job+'&since='+n,{headers:{'X-Ask-Token':ASK.token}});if(r.status===403||r.status===404){clearInterval(t);st.textContent='The server was restarted, so this scan was lost. Reload the page and try again.';return}
        const v=await r.json();n=v.next;v.lines.forEach(l=>{if(l.startsWith('== Scanning '))cur=l.slice(12)});st.textContent=cur?'Scanning '+cur+' ('+(pick.indexOf(cur)+1)+' of '+pick.length+')... a few minutes each':'Starting...';
        if(v.state==='scanned'){clearInterval(t);st.textContent='Done. Reloading...';location.reload()}else if(v.state==='failed'){clearInterval(t);st.textContent='Scan failed: '+(v.lines.filter(l=>l.startsWith('ERROR')).pop()||v.notes[0]||'see the server log');no.textContent='Close'}}catch(e){}},1500)
    }catch(e){st.textContent=e.message;undo()}}}}
if(ASK)document.getElementById('gear').style.display='';const rb=document.getElementById('rb'),OPT=D.groups||{},GN={add:'Add',edit:'Edit',remove:'Remove',ignore:"Ignore (don't ask again)"};
rb.disabled=!ASK;if(!ASK)rb.title='Start the page with  python3 -m drift_guardian.review serve  to plan and apply from here';
const api=async(path,body)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Ask-Token':ASK.token},body:JSON.stringify(body)});const j=await r.json();if(r.status===403)throw new Error('This page is out of date (the server was restarted since it was opened). Reload the page (Cmd+R) and try again.');if(!r.ok){if(AUTHRE.test(j.error||'')){authCheck(j.error);throw new Error('Waiting for Google sign-in: use the popup.')}throw new Error(j.error||r.status)}return j};
const poll=(job,log,stop,from)=>new Promise(res=>{let n=from||0;const tick=async()=>{try{const r=await fetch('/job?id='+job+'&since='+n,{headers:{'X-Ask-Token':ASK.token}});if(r.status===403||r.status===404){log.textContent+='\nThe server was restarted, so this run was lost (nothing was applied by it). Reload the page (Cmd+R) and run it again.\n';return res({state:'lost',lines:[],plans:[],deletes:[],notes:[],prs:[],next:n})}const j=await r.json();
  if(j.lines&&j.lines.length){log.textContent+=j.lines.join('\n')+'\n';log.scrollTop=log.scrollHeight}n=j.next||n;if(stop(j.state))return res(j)}catch(e){}setTimeout(tick,1000)};tick()});
function openReview(){
  const items=[];
  decisions().forEach(d=>{const f=D.findings.find(x=>x.id===d.id),o=f.options.find(x=>x.key===d.option);items.push({g:OPT[d.option]||'edit',f,d,label:o.label})});
  acks().forEach(a=>{const f=D.findings.find(x=>x.id===a.id);items.push({g:'ignore',f,a,label:"Don't ask again"+(a.note?': '+a.note:'')})});
  const ov=el('div',{id:'rv'}),box=el('div',{class:'box'});ov.append(box);document.body.append(ov);const close=()=>ov.remove();
  box.append(el('h2',{text:'Review and confirm'}),el('div',{class:'mut',text:'Only the items you chose are listed. Untick any you want to leave out. Confirming runs terraform plan only: nothing is applied until you say so on the next step.'}));
  if(!items.length){box.append(el('p',{text:'Nothing chosen yet: pick an option on at least one item.'}),el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}
  const rows=[],all=el('input',{type:'checkbox',checked:true});box.append(el('label',{class:'it'},all,el('b',{text:'Select all'})));
  const lab=i=>i.d?(D.what[i.d.option]||i.d.option):GN.ignore,GO=['add','edit','remove','ignore'];
  const labels=[...new Set(items.map(lab))].sort((a,b)=>{const ga=GO.indexOf(items.find(i=>lab(i)===a).g),gb=GO.indexOf(items.find(i=>lab(i)===b).g);return ga-gb||a.localeCompare(b)});
  for(const L of labels){const xs=items.filter(i=>lab(i)===L);box.append(el('h3',{class:/GCP/.test(L)&&L!==GN.ignore?'danger':'',text:L+'  ('+xs.length+')'}));
    xs.forEach(i=>{const cb=el('input',{type:'checkbox',checked:true});rows.push({cb,i});
      box.append(el('label',{class:'it'},cb,el('div',{},el('div',{class:'t',text:i.f.title}),el('div',{class:'meta',text:i.f.project+(i.f.stack?' / '+i.f.stack:'')+'  |  '+i.label+(i.d&&i.d.env_copies.length?'  |  + '+i.d.env_copies.map(c=>c.name).join(', '):'')}))))})}
  if(items.some(i=>i.g==='ignore')&&!me.value.trim())box.append(el('div',{class:'danger',text:"Enter your name at the top of the page first: every 'don't ask again' records who asked."}));
  const view=el('div'),ok=el('button',{text:'Confirm: run terraform plan'}),no=el('button',{class:'alt',text:'Cancel',onclick:close}),btns=el('div',{class:'btns'},ok,no);box.append(btns,view);
  const sync=()=>{const n=rows.filter(r=>r.cb.checked).length;ok.disabled=!n;all.checked=n===rows.length;all.indeterminate=n>0&&n<rows.length};rows.forEach(r=>r.cb.addEventListener('change',sync));all.onchange=()=>{rows.forEach(r=>r.cb.checked=all.checked);sync()};
  ok.onclick=async()=>{if(!await authCheck('Your login must be valid before planning.'))return;const pick=rows.filter(r=>r.cb.checked).map(r=>r.i);rows.forEach(r=>r.cb.disabled=true);all.disabled=true;btns.remove();
    const log=el('pre',{class:'log'});view.append(el('h3',{text:'Plan'}),log);
    let job;try{job=(await api('/plan',{run_id:D.run_id,reviewer:me.value.trim(),decisions:pick.filter(i=>i.d).map(i=>i.d),acknowledge:pick.filter(i=>i.a).map(i=>i.a)})).job}
    catch(e){view.append(el('div',{class:'danger',text:String(e.message||e)}),el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}
    const j=await poll(job,log,s=>s!=='planning');if(j.state==='lost'){view.append(el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}afterPlan(job,j,view,close)}}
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
    
    const yes=el('button',{class:'stop',text:'Yes, run terraform apply'});yes.onclick=async()=>{btns.remove();const log=el('pre',{class:'log'});out.append(el('h3',{text:'Apply'}),log);
      try{await api('/apply',{job,publish:pub.checked,direct:dir.checked})}catch(e){out.append(el('div',{class:'danger',text:String(e.message||e)}));return}
      const r=await poll(job,log,s=>s!=='applying',j.next);if(r.state==='lost'){out.append(el('div',{class:'btns'},el('button',{class:'alt',text:'Close',onclick:close})));return}out.append(el('div',{class:r.state==='applied'?'':'danger',text:r.state==='applied'?'Apply finished.':'Apply finished WITH ERRORS: read the log above.'}));r.prs.forEach(u=>out.append(el('div',{text:'PR: '+u})));delCard(job,r,out,close)};
    btns.append(yes,el('button',{class:'alt',text:'No, do not apply',onclick:()=>done('Not applied. The saved plan is discarded when you close this.')}))}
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
  let cur=j;const draw=s=>{cur=s;if(s.gcloud&&s.adc&&!s.running){go.textContent='Sign in again anyway';msg.textContent='Both logins are valid right now, so nothing needs signing in. If it still fails, close this and retry, or sign in again anyway.'}st.replaceChildren(row('gcloud (acknowledged list, deletes, lookups)',s.gcloud),row('Application Default Credentials (terraform)',s.adc),...(s.url&&s.running?[el('div',{class:'mut'},'No window opened? ',el('a',{href:s.url,target:'_blank',text:'Open the Google sign-in page',style:'color:var(--acc)'}))]:[]))};
  box.append(el('h2',{text:'Google sign-in needed'}),el('div',{text:why||'Your gcloud login has expired.'}),st,msg,el('div',{class:'btns'},go,later));ov.append(box);document.body.append(ov);draw(j);
  go.onclick=async()=>{go.disabled=true;const forced=!!(cur.gcloud&&cur.adc);msg.textContent=forced?'Your logins are valid right now. Opening a fresh Google sign-in anyway; finish it in the browser tab that opens.':'A Google sign-in page should open in your browser. Finish signing in there; this window updates by itself.';
    try{await fetch('/reauth',{method:'POST',headers:{'Content-Type':'application/json','X-Ask-Token':ASK.token},body:JSON.stringify({force:forced})})}catch(e){}
    const t=setInterval(async()=>{try{const s=await(await fetch('/auth',{headers:{'X-Ask-Token':ASK.token}})).json();draw(s);
      if(s.gcloud&&s.adc&&!s.running){clearInterval(t);msg.textContent='Signed in as '+(s.account||'you')+'. Reload the page to continue.';go.textContent='Reload page';go.disabled=false;go.onclick=()=>location.reload()}
      else if(!s.running&&s.msg){clearInterval(t);msg.textContent=s.msg;go.textContent='Try again';go.disabled=false;go.onclick=()=>{ov.remove();AUTHUP=false;authCheck('')}}}catch(e){}},2000)}}
async function authCheck(why){if(!ASK)return true;try{const j=await(await fetch('/auth',{headers:{'X-Ask-Token':ASK.token}})).json();if(j.gcloud&&j.adc)return true;authPopup(j,why);return false}catch(e){return true}}
if(ASK){authCheck('');if(D.ack_error&&AUTHRE.test(D.ack_error))authCheck('The shared "don\'t ask again" list could not be read.');
  if(D.projects.some(p=>AUTHRE.test(p.error||'')))authCheck('A project could not be scanned because the Google sign-in is no longer valid.');
  let lastAuth=Date.now();document.addEventListener('visibilitychange',()=>{if(!document.hidden&&Date.now()-lastAuth>60000){lastAuth=Date.now();authCheck('')}});setInterval(()=>{if(!document.hidden){lastAuth=Date.now();authCheck('')}},300000)}
rb.onclick=openReview;
document.getElementById('foot').append(el('div',{text:D.footer}));render();
</script></body></html>"""


def render(doc, ask=None):
    """doc: {run_id, generated, findings, projects:[{project, findings, error}], footer}. ask: {"token"} only when served by `review serve`."""
    data = dict(doc, categories=CAT, groups=GROUP, what=WHAT)
    blob = json.dumps(data).replace("</", "<\\/").replace("<!--", "<\\!--")
    return PAGE.replace("__ASK__", json.dumps(ask)).replace("__DATA__", blob)
