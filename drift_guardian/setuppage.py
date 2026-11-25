"""The Setup page of `review serve`: first-launch screen and the gear icon. Choose which repositories hold your Terraform and which GCP project each one reflects."""
import json

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Terraform Drift Review: Setup</title>
<style>
:root{color-scheme:dark;--bg:#12161d;--card:#1a202a;--fg:#e6e9ef;--mut:#9aa4b5;--line:#2b3442;--acc:#7cb0ff;--bad:#ff8b7f;--ok:#58d39a;--warn:#f2b35e;--code:#10141b;--onacc:#0b1220}
:root[data-theme=light]{color-scheme:light;--bg:#f6f7f9;--card:#fff;--fg:#1c2330;--mut:#5d6778;--line:#d9dee7;--acc:#175cd3;--bad:#b42318;--ok:#067647;--warn:#b54708;--code:#eef1f6;--onacc:#fff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}.wrap{max-width:980px;margin:0 auto;padding:18px 16px 60px}
h1{font-size:20px;margin:0 0 4px}details{margin:14px 0;border-top:1px solid var(--line);padding-top:8px}summary{font-size:15px;font-weight:600;cursor:pointer;padding:4px 0}summary:focus-visible{outline:2px solid var(--acc);outline-offset:2px}.mut{color:var(--mut)}.danger{color:var(--bad)}.ok{color:var(--ok)}.warn{color:var(--warn)}.prod{color:var(--bad);font-weight:600}input.prod{color:var(--bad)}
input[type=text],select,textarea{background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:6px 8px;font:inherit;width:100%}
button{background:var(--acc);color:var(--onacc);border:0;border-radius:6px;padding:7px 12px;font:inherit;cursor:pointer}button.alt{background:transparent;color:var(--acc);border:1px solid var(--acc)}button{transition:transform .08s,filter .08s}button:active:not(:disabled){transform:translateY(1px) scale(.96);filter:brightness(1.3)}@keyframes pop{0%{transform:scale(1);filter:none}35%{transform:scale(.93);filter:brightness(1.4)}100%{transform:scale(1);filter:none}}button.pressed{animation:pop .3s ease-out}@media(prefers-reduced-motion:reduce){button:active:not(:disabled){transform:none}@keyframes pop{0%{filter:none}35%{filter:brightness(1.4)}100%{filter:none}}}button.stop{background:var(--bad)}button:disabled{opacity:.5;cursor:not-allowed}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:10px 0}.grid{display:grid;grid-template-columns:1fr 1.6fr;gap:8px 12px}.grid label{display:block;font-size:12px;color:var(--mut)}.full{grid-column:1/-1}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px}pre{background:var(--code);border-radius:6px;padding:8px;overflow:auto;max-height:200px;font-size:12px;white-space:pre-wrap}
.cand{display:flex;gap:8px;align-items:center;padding:4px 0;border-bottom:1px solid var(--line);flex-wrap:wrap}.cand .d{flex:2;min-width:220px;word-break:break-all}.cand input[type=text]{flex:1;min-width:180px}
@media(max-width:700px){.grid{grid-template-columns:1fr}}
</style></head><body><div class="wrap">
<h1>Setup</h1>
<div class="mut" id="intro"></div>
<details id="s-tools"><summary>Tools</summary><div class="card" id="tools"><span class="mut">Checking the tools this app needs...</span></div></details>
<details id="repo"><summary>Terraform repository</summary>
<div class="card"><div class="mut">Enter a repository and the app lists the folders that contain Terraform and the GCP project each seems to deploy to. Tick the ones to add as projects.</div>
<div class="grid"><div><label>Repository URL</label><input type="text" id="rurl" placeholder="git@bitbucket.org:org/repo.git"></div><div><label>Branch</label><input type="text" id="rbr" value="master"></div></div>
<div class="row"><button id="rscan">Scan repository</button></div><div id="rres"></div>
<div style="margin-top:14px"><label>Or type the Terraform folder paths inside this repository (one per line, relative to the repository root)</label>
<textarea id="rpaths" rows="3" style="width:100%" placeholder="path/to/terraform/project-a&#10;path/to/terraform/project-b"></textarea>
<div class="row"><button class="alt" id="rpadd">Add these folders as projects</button><span class="mut" id="rpmsg"></span></div></div></div></details>
<details id="s-projects"><summary>Projects to scan</summary><div class="mut">Each project is a GCP project plus the repository folder that holds its Terraform. The app keeps its own clone of the repository: nothing needs to be checked out on this machine.</div>
<div id="list"></div>
<div class="row"><button class="alt" id="add">+ Add a project</button><span class="mut" id="gcpmsg"></span></div>
<datalist id="gcpl"></datalist></details>
<details id="s-decisions"><summary>Review decisions</summary><div class="card"><div class="mut" id="dmsg">Loading your review choices...</div>
<div class="row"><button class="alt" id="dl" disabled>Download decisions.json</button><button class="alt" id="cp" disabled>Copy decisions</button></div></div></details>
<details id="s-themes"><summary>Themes</summary><div class="card"><label for="themesel">Colour theme for the report and this page</label>
<select id="themesel" style="max-width:240px"><option value="dark">Dark</option><option value="light">Light</option></select> <span class="mut" id="thememsg"></span></div></details>
<div class="row" style="margin-top:22px"><button id="save">Save</button><button class="alt" id="savescan">Save and run a scan now</button><a class="mut" href="/" id="back">Back to the report</a><span id="msg"></span></div>
<pre id="log" style="display:none"></pre>
</div>
<script id="boot" type="application/json">__BOOT__</script>
<script>
const B=JSON.parse(document.getElementById('boot').textContent);const T=B.token;let P=B.projects.map(p=>Object.assign({},p));
try{document.documentElement.dataset.theme=localStorage.getItem('drift-theme')||'dark'}catch(e){}
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('button');if(b&&!b.disabled){b.classList.remove('pressed');void b.offsetWidth;b.classList.add('pressed')}},true);const $=id=>document.getElementById(id);
const el=(t,a,...k)=>{const e=document.createElement(t);for(const[x,v]of Object.entries(a||{})){if(x==='class')e.className=v;else if(x==='text')e.textContent=v;else if(x in e&&x!=='list')e[x]=v;else e.setAttribute(x,v)}k.flat().forEach(c=>c!=null&&e.append(c));return e};
const api=async(path,body)=>{const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Ask-Token':T},body:JSON.stringify(body||{})});const j=await r.json();if(!r.ok)throw new Error(j.error||r.status);return j};
const poll=(job,logEl,stop)=>new Promise(res=>{let n=0;const tick=async()=>{try{const r=await fetch('/job?id='+job+'&since='+n,{headers:{'X-Ask-Token':T}});const j=await r.json();if(j.lines&&j.lines.length){logEl.textContent+=j.lines.join('\n')+'\n';logEl.scrollTop=logEl.scrollHeight}n=j.next||n;if(stop(j.state))return res(j)}catch(e){}setTimeout(tick,1000)};tick()});
$('intro').textContent=B.noreport&&!B.first?'Your projects are set up but there is no report yet. Use "Save and run a scan now" to create the first one.':B.first?'Welcome. Add at least one project to get started: say where your Terraform lives (which repository and folder) and which GCP project it reflects.':'Change which repositories and GCP projects the review covers. Saving keeps a backup of the previous config next to it.';
$('back').style.display=(B.first||B.noreport)?'none':'';
const app=(c,...k)=>k.flat().forEach(x=>x!=null&&c.append(x));
function card(p,i){const f=(k,lab,ph,list)=>el('div',{},el('label',{text:lab}),el('input',Object.assign({type:'text',value:p[k]||'',placeholder:ph||'',class:k==='project'&&PRODRE.test(p[k]||'')?'prod':'',oninput:e=>{p[k]=e.target.value;if(k==='project'){e.target.classList.toggle('prod',PRODRE.test(e.target.value));const t=e.target.closest('.card').querySelector('b');if(t){t.textContent=e.target.value||'New project';t.classList.toggle('prod',PRODRE.test(e.target.value))}}}},list?{list}:{})));
  const c=el('div',{class:'card'}),res=el('div');
  const sc=el('select',{onchange:e=>{p.scm=e.target.value}},el('option',{value:'bitbucket',text:'Bitbucket'}),el('option',{value:'github',text:'GitHub'}));sc.value=p.scm||'bitbucket';
  app(c,el('label',{class:'row'},el('input',{type:'checkbox',checked:p.enabled!==false,onchange:e=>{p.enabled=e.target.checked}}),el('b',{class:PRODRE.test(p.project||'')?'prod':'',text:p.project||'New project'}),p.stacks?el('span',{class:'mut',text:'  (+'+p.stacks+' extra Terraform roots kept as they are)'}):null),
    el('div',{class:'grid'},f('project','GCP project id','np-ca-finance','gcpl'),f('repo_url','Repository URL','git@bitbucket.org:org/repo.git'),f('tf_dir','Terraform folder in the repository','path/to/terraform'),f('branch','Branch','master'),el('div',{},el('label',{text:'Source control'}),sc)),
    p.legacy_path?el('div',{class:'warn',text:'Currently reads a local checkout at '+p.legacy_path+'. Enter a repository URL above to stop depending on it.'}):null,
    el('div',{class:'row'},el('button',{class:'alt',text:'Find Terraform folders in this repository',onclick:()=>scan(p.repo_url,p.branch||'master',res,x=>{p.tf_dir=x.tf_dir;if(x.gcp_project)p.project=x.gcp_project;draw()})}),el('button',{class:'alt stop',text:'Remove',onclick:()=>{P.splice(i,1);draw()}})),res);return c}
const PRODRE=/^pr-/;
const byName=(a,b)=>!a.project!==!b.project?(a.project?-1:1):(a.project||'').toLowerCase().localeCompare((b.project||'').toLowerCase());
function draw(){P.sort(byName);$('list').replaceChildren(...P.map(card));if(!P.length)$('list').append(el('div',{class:'mut',text:'No projects yet.'}))}
async function scan(url,branch,out,use,multi){out.replaceChildren(el('pre',{text:''}));const lg=out.firstChild;
  try{const {job}=await api('/setup/scan',{repo_url:url,branch});const j=await poll(job,lg,s=>s!=='scanning');
    const rs=(j.extra&&j.extra.roots)||[];if(j.state==='failed'||!rs.length){out.append(el('div',{class:'danger',text:j.state==='failed'?(j.notes||[]).join(' '):'No Terraform folders found.'}));return}
    lg.remove();const boxes=[];out.append(el('div',{class:'mut',text:rs.length+' Terraform folder(s) found:'}));
    rs.forEach(x=>{const g=el('input',{type:'text',value:x.gcp_project,placeholder:'GCP project',list:'gcpl'}),cb=el('input',{type:'checkbox'});boxes.push({x,g,cb});
      out.append(el('div',{class:'cand'},multi?cb:null,el('span',{class:'d',text:x.tf_dir+'  ('+x.files+' files)'}),multi?g:el('span',{class:'mut',text:x.gcp_project?'looks like '+x.gcp_project:'project not detected'}),multi?null:el('button',{class:'alt',text:'Use',onclick:()=>use(x)})))});
    if(multi)out.append(el('div',{class:'row'},el('button',{text:'Add ticked as projects',onclick:()=>{const add=boxes.filter(b=>b.cb.checked);add.forEach(b=>P.push({project:b.g.value.trim(),repo_url:url,tf_dir:b.x.tf_dir,branch,scm:'bitbucket',enabled:true,stacks:0}));draw();out.replaceChildren(el('div',{class:'ok',text:add.length+' project(s) added below: check the GCP project ids, then Save.'}))}})))
  }catch(e){out.replaceChildren(el('div',{class:'danger',text:String(e.message||e)}))}}
$('add').onclick=()=>{P.push({project:'',repo_url:'',tf_dir:'',branch:'master',scm:'bitbucket',enabled:true,stacks:0});draw()};
$('rpadd').onclick=()=>{const url=$('rurl').value.trim(),branch=$('rbr').value.trim()||'master',m=$('rpmsg');m.className='mut';
  if(!url){m.className='danger';m.textContent='Enter the repository URL first.';return}
  const ps=$('rpaths').value.split('\n').map(x=>x.trim().replace(/^\/+|\/+$/g,'')).filter(Boolean);
  if(!ps.length){m.className='danger';m.textContent='Type at least one folder path.';return}
  if(ps.some(x=>x.split('/').includes('..')||!/^[A-Za-z0-9._\/-]+$/.test(x))){m.className='danger';m.textContent='Paths must be relative folders (letters, digits, . _ - /).';return}
  ps.forEach(x=>P.push({project:'',repo_url:url,tf_dir:x,branch,scm:'bitbucket',enabled:true,stacks:0}));draw();$('rpaths').value='';m.className='ok';m.textContent=ps.length+' project(s) added above: fill in each GCP project id, then Save.'};
$('rscan').onclick=()=>scan($('rurl').value.trim(),$('rbr').value.trim()||'master',$('rres'),null,true);
async function doSave(){$('msg').textContent='';try{const j=await api('/setup/save',{projects:P});$('msg').className='ok';$('msg').textContent='Saved '+j.saved+' project(s).';if(j.projects){P.splice(0,P.length,...j.projects);draw()}return true}catch(e){$('msg').className='danger';$('msg').textContent=String(e.message||e);return false}}
$('save').onclick=async()=>{if(await doSave()&&!B.noreport)location.href='/'};
$('savescan').onclick=async()=>{if(!await doSave())return;const lg=$('log');lg.style.display='';lg.textContent='';try{const {job}=await api('/scan');const j=await poll(job,lg,s=>s!=='scanning');
  if(j.state==='scanned'){$('msg').className='ok';$('msg').textContent='Scan finished.';location.href='/'}else{$('msg').className='danger';$('msg').textContent='The scan failed: read the log.'}}catch(e){$('msg').className='danger';$('msg').textContent=String(e.message||e)}};
(async()=>{try{const r=await fetch('/setup/gcp',{headers:{'X-Ask-Token':T}});const j=await r.json();if(!r.ok)throw new Error(j.error);const dl=$('gcpl');j.projects.forEach(p=>dl.append(el('option',{value:p.id,label:p.name})));$('gcpmsg').textContent=j.projects.length+' GCP projects visible to your login (start typing to pick one).'}catch(e){$('gcpmsg').className='warn';$('gcpmsg').textContent='Could not list your GCP projects ('+String(e.message||e).slice(0,120)+'); type the project id by hand.'}})();
function drawTools(list){const t=$('tools');t.replaceChildren(...list.map(x=>{
  const inp=el('input',{type:'text',value:x.how==='config'?(x.path||''):'',placeholder:x.path?'type a different full path to use another copy':'/full/path/to/'+x.name,style:'flex:1;min-width:240px'}),
    msg=el('span',{class:'mut'}),btn=el('button',{class:'alt',text:'Use this path'});
  btn.onclick=async()=>{msg.className='mut';msg.textContent='Checking...';try{const j=await api('/setup/tool',{name:x.name,path:inp.value});drawTools(j.tools);
      const m=$('tools').querySelector('[data-t="'+x.name+'"] .tm');if(m){m.className='ok tm';m.textContent=inp.value.trim()?'saved ('+(j.version||'ok')+')':'forgotten; looking in the usual places again'}}catch(e){msg.className='danger';msg.textContent=String(e.message||e)}};
  const st=x.path?el('span',{class:'ok',text:'found: '+x.path+'  ('+(x.how==='config'?'saved in config.json':x.how==='PATH'?'on your PATH':'in a standard install folder')+')'}):el('span',{class:x.needed?'danger':'warn',text:(x.needed?'NOT FOUND, required: ':'not found (optional): ')+x.why+'.'});
  return el('div',{class:'cand','data-t':x.name},el('b',{text:x.name,style:'min-width:80px'}),st,el('span',{class:'tm'}),el('div',{class:'row',style:'flex-basis:100%'},inp,btn,msg))}))}
(async()=>{try{const r=await fetch('/setup/tools',{headers:{'X-Ask-Token':T}});const j=await r.json();if(!r.ok)throw new Error(j.error);drawTools(j.tools);const f=Object.keys(j.found||{});if(f.length)$('tools').prepend(el('div',{class:'ok',text:'Found automatically and saved: '+f.map(n=>n+' ('+j.found[n]+')').join(', ')}))}catch(e){$('tools').textContent='Could not check the tools: '+(e.message||e)}})();
{const ts=$('themesel');let m='dark';try{m=localStorage.getItem('drift-theme')||'dark'}catch(e){}ts.value=m==='light'?'light':'dark';
 ts.onchange=()=>{document.documentElement.dataset.theme=ts.value;let ok=true;try{localStorage.setItem('drift-theme',ts.value)}catch(e){ok=false}$('thememsg').textContent=ok?'Applied; the report uses it too.':'Applied for this page only (your browser blocked saving it).'}}
draw();if(B.first&&!P.length)$('add').click();if(location.hash==='#repo'){$('repo').open=true;$('repo').scrollIntoView();$('rurl').focus()}
(async()=>{const m=$('dmsg'),dl=$('dl'),cp=$('cp');try{const r=await fetch('/setup/decisions',{headers:{'X-Ask-Token':T}});const j=await r.json();if(!r.ok)throw new Error(j.error||r.status);
  if(!j.run_id){m.textContent='No report yet, so there are no decisions to export.';return}
  let S={},me='';try{S=JSON.parse(localStorage.getItem('drift-review-'+j.run_id)||'{}');me=localStorage.getItem('drift-reviewer')||j.reviewer||''}catch(e){me=j.reviewer||''}
  const st=f=>S[f.id]||{option:'leave',edits:'',copies:{},ack:!!f.ack,note:f.ack?f.ack.note:''};
  const decisions=j.findings.filter(f=>st(f).option!=='leave').map(f=>{const s=st(f),o=f.options.find(x=>x.key===s.option)||{};return{id:f.id,project:f.project,option:s.option,edits:o.edit?s.edits:'',env_copies:o.copies?Object.entries(s.copies||{}).filter(([e,c])=>c.on&&(f.env_copies||[]).some(x=>x.env===e)).map(([e,c])=>({env:e,name:c.name})):[]}});
  const acknowledge=j.findings.filter(f=>st(f).ack&&(!f.ack||f.ack.note!==st(f).note)).map(f=>({id:f.id,project:f.project,category:f.category,title:f.title,dhash:f.dhash,note:st(f).note||''}));
  const unacknowledge=j.findings.filter(f=>f.ack&&!st(f).ack).map(f=>({id:f.id,project:f.project}));
  const payload=()=>JSON.stringify({run_id:j.run_id,generated:j.generated,reviewer:me.trim(),decisions,acknowledge,unacknowledge},null,2);
  m.textContent='Report '+j.run_id+': '+decisions.length+' decision(s), '+acknowledge.length+' acknowledgement(s) chosen in this browser.';dl.disabled=cp.disabled=false;
  dl.onclick=()=>{const a=el('a',{href:URL.createObjectURL(new Blob([payload()],{type:'application/json'})),download:'drift-decisions-'+j.run_id+'.json'});document.body.append(a);a.click();a.remove()};
  cp.onclick=async()=>{try{await navigator.clipboard.writeText(payload());cp.textContent='Copied'}catch(e){window.prompt('Copy:',payload())}}
}catch(e){m.className='warn';m.textContent='Could not load the review choices ('+String(e.message||e).slice(0,120)+').'}})();
</script></body></html>"""


def render(token, projects, first, noreport=False):
    boot = json.dumps({"token": token, "projects": projects, "first": first, "noreport": noreport}).replace("</", "<\\/")
    return PAGE.replace("__BOOT__", boot)
