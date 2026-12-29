const $=(s,r=document)=>r.querySelector(s), main=$('#main');
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const inr=n=>n==null?'':new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',minimumFractionDigits:n%1?2:0,maximumFractionDigits:2}).format(n);
const when=t=>new Date(t*1000).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'numeric',minute:'2-digit'});
const day=s=>s?new Date(s+'T00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'}):'';
const STATUS={running:'Running',approved:'Approved',review:'Needs review',rejected:'Rejected',failed:'Could not read'};
const PATH={pass:'M2 6.5 5 9.5 10 3',flag:'M6 2v5M6 10v.1',stop:'M3 3l6 6M9 3l-6 6',failed:'M3 3l6 6M9 3l-6 6',info:'M6 6v4M6 2.2v.1',skipped:'M3 6h6'};
const WORD={pass:'Passed',flag:'Needs attention',stop:'Failed',failed:'Failed',info:'Note',skipped:'Skipped',waiting:'Waiting',running:'Running'};
const icon=s=>`<span class="ic ${s}" role="img" aria-label="${WORD[s]}">${PATH[s]?`<svg viewBox="0 0 12 12" aria-hidden="true"><path d="${PATH[s]}"/></svg>`:''}</span>`;
let toastT; const toast=m=>{$('#toast').textContent=m;clearTimeout(toastT);toastT=setTimeout(()=>$('#toast').textContent='',5000)};
async function api(u,o){let r;try{r=await fetch(u,o)}catch{throw Error("Can't reach the server. Check your connection and try again.")}
  const j=await r.json().catch(()=>({}));if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'The server could not do that. Try again.');return j}
let view=0,timer;

/* ---- cursor ---- */
const mouse=matchMedia('(hover:hover) and (pointer:fine)'),calm=matchMedia('(prefers-reduced-motion:reduce)'),wide=matchMedia('(min-width:901px)');
const lens=$('#lens'),peekBox=$('#peek'),wire=$('#wire'),root=document.documentElement;
let zoom=false,px=0,py=0,queued=false,linked=null,peekT;
const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
addEventListener('pointermove',e=>{if(!mouse.matches)return;px=e.clientX;py=e.clientY;if(!queued){queued=true;requestAnimationFrame(follow)}},{passive:true});
function follow(){
  queued=false;root.style.setProperty('--mx',px+'px');root.style.setProperty('--my',py+'px');
  const pile=$('.drop');if(pile&&!calm.matches){const b=pile.getBoundingClientRect(),x=clamp((px-b.left-b.width/2)/innerWidth*2,-1,1),y=clamp((py-b.top-b.height/2)/innerHeight*2,-1,1);pile.style.setProperty('--tx',x.toFixed(3));pile.style.setProperty('--ty',y.toFixed(3))}
  const img=zoom&&document.elementFromPoint(px,py)?.closest('.sheet')?.querySelector('img');
  lens.hidden=!img||!img.complete;
  if(!lens.hidden){const b=img.getBoundingClientRect(),z=2.1,w=260,h=130,x=px-b.left,y=py-b.top;
    lens.style.backgroundImage=`url(${img.src})`;lens.style.backgroundSize=`${b.width*z}px ${b.height*z}px`;lens.style.backgroundPosition=`${w/2-x*z}px ${h/2-y*z}px`;
    lens.style.transform=`translate(${clamp(px-w/2,8,innerWidth-w-8)}px,${py>h+40?py-h-26:py+26}px)`}
  if(!peekBox.hidden)placePeek();
}
function placePeek(){peekBox.style.transform=`translate(${Math.min(px+24,innerWidth-250)}px,${clamp(py-120,8,innerHeight-310)}px)`}
function peek(id){clearTimeout(peekT);peekBox.hidden=true;if(!id||!mouse.matches)return;peekT=setTimeout(()=>{const i=new Image();i.alt='';i.onload=()=>{if(peekT){peekBox.replaceChildren(i);placePeek();peekBox.hidden=false}};const mine=peekT;i.src=`/api/runs/${id}/page/0.jpg`;i.decode?.().catch(()=>{});if(mine!==peekT)i.onload=null},140)}
function unlink(){linked=null;wire.innerHTML='';document.querySelectorAll('.linked').forEach(e=>e.classList.remove('linked'))}
function link(from,mark){
  unlink();if(!mark)return;mark.classList.add('linked');from?.classList.add('linked');if(!from||!wide.matches)return;
  const doc=$('#doc'),d=doc.getBoundingClientRect();let m=mark.getBoundingClientRect();
  if(m.top<d.top||m.bottom>Math.min(d.bottom,innerHeight)){doc.scrollTop+=m.top-d.top-120;m=mark.getBoundingClientRect()}
  linked=[from,mark];wireUp(true)}
function wireUp(fresh){
  if(!linked)return;const [a,b]=linked.map(e=>e.getBoundingClientRect());if(!a.width||!b.width)return unlink();
  const x1=a.left,y1=clamp(a.top+Math.min(a.height/2,46),0,innerHeight),x2=b.right+4,y2=b.top+b.height/2,k=Math.max(50,(x1-x2)*.45);
  const tone=linked[1].classList.contains('stop')?'stop':linked[1].classList.contains('flag')?'flag':'';
  wire.innerHTML=`<path class="${tone} ${fresh?'fresh':''}" pathLength="1" d="M${x1} ${y1}C${x1-k} ${y1} ${x2+k} ${y2} ${x2} ${y2}"/><circle class="${tone}" cx="${x2}" cy="${y2}" r="4"/>`}
addEventListener('scroll',()=>wireUp(),{passive:true,capture:true});addEventListener('resize',()=>wireUp());
document.addEventListener('pointerleave',()=>{lens.hidden=true;peek()});

async function home(v){
  const [samples,rec]=await Promise.all([api('/api/samples'),api('/api/records')]); if(v!==view)return;
  main.innerHTML=`<div class="start"><div><h1>Check an invoice before it's paid</h1>
   <p>Upload a vendor invoice. It is read, matched to a purchase order, and approved, held or rejected with reasons.</p>
   <label class="drop"><input type="file" id="file" accept=".pdf,.png,.jpg,.jpeg"><span class="copy pink"></span><span class="copy yellow"></span><span class="copy top"><span class="ask"><b>Choose an invoice</b><span>or drop it here</span><span class="small">PDF, PNG or JPG, up to 10 MB</span></span><img alt="" hidden></span></label>
   <p class="small muted" style="margin-top:12px">This is a public demo, so anyone with the link can see uploads. Don't use real invoices.${rec.ai?' Files are sent to Google Gemini to be read.':' No AI key is set, so the backup reader is in use.'}</p></div>
   <div><h2>Or run a sample</h2><ul class="samples">${samples.map(s=>`<li data-prev="${s.key}"><div><b>${esc(s.name)}</b><span class="muted">${esc(s.about)}</span></div><a class="small" href="/api/samples/${s.key}.pdf" target="_blank" aria-label="View ${esc(s.name)} PDF">View PDF</a><button class="btn plain" data-s="${s.key}" aria-label="Run ${esc(s.name)}">Run</button></li>`).join('')}</ul>
   <p class="small muted" style="margin-top:12px">You can run samples as many times as you like. To test the duplicate check, run a sample, then download its PDF and upload it. The app will reject it.</p></div></div>`;
  const go=async f=>{try{const r=await f();location.hash='#/run/'+r.id}catch(e){toast(e.message)}};
  const send=f=>{if(!f)return;const d=new FormData();d.append('file',f);go(()=>api('/api/runs',{method:'POST',body:d}))};
  main.querySelectorAll('[data-s]').forEach(b=>b.onclick=()=>go(()=>api(`/api/samples/${b.dataset.s}/run`,{method:'POST'})));
  $('#file').onchange=e=>send(e.target.files[0]);
  const d=$('.drop'),pic=$('.drop img');
  main.querySelectorAll('[data-prev]').forEach(li=>{new Image().src=`previews/${li.dataset.prev}.jpg`;const on=()=>{pic.src=`previews/${li.dataset.prev}.jpg`;pic.hidden=false;d.classList.add('showing')},off=()=>{pic.hidden=true;d.classList.remove('showing')};
    li.addEventListener('pointerenter',on);li.addEventListener('pointerleave',off);li.addEventListener('focusin',on);li.addEventListener('focusout',off)});
  ['dragover','dragenter'].forEach(n=>d.addEventListener(n,e=>{e.preventDefault();d.classList.add('over')}));d.addEventListener('dragleave',()=>d.classList.remove('over'));
  d.addEventListener('drop',e=>{e.preventDefault();d.classList.remove('over');send(e.dataTransfer.files[0])});
}

const LABEL={vendor_name:'Vendor',vendor_gstin:'Tax ID (GSTIN)',invoice_number:'Invoice number',invoice_date:'Invoice date',po_number:'PO number',subtotal:'Subtotal',tax:'Tax',total:'Total',bank_account:'Bank account',ifsc:'IFSC'};
const fieldList=f=>`<dl class="fields">${Object.entries(LABEL).map(([k,l])=>`<dt>${l}</dt><dd>${f[k]==null?'<span class="muted">Not found</span>':esc(['subtotal','tax','total'].includes(k)?inr(f[k]):k==='invoice_date'?day(f[k]):f[k])}</dd>`).join('')}
  ${f.line_items.map(l=>`<dd class="wide">${esc(l.description)}<span class="muted">, ${l.qty??'?'} × ${inr(l.rate)||'?'} = ${inr(l.amount)||'?'}</span></dd>`).join('')}</dl>`;
function stageHtml(s,r){
  const body=(s.key==='extract'&&r.fields?fieldList(r.fields):'')+(s.items.length?`<ul class="items">${s.items.map(i=>`<li ${i.field&&r.boxes[i.field]?`data-field="${i.field}" tabindex="0"`:''}>${icon(i.result)}<span><b>${esc(i.label)}</b>${esc(i.note)}${i.run?` <a href="#/run/${esc(i.run)}">Open the earlier one</a>`:''}</span></li>`).join('')}</ul>`:'');
  const head=`${icon(s.status)}<b>${esc(s.name)}</b><span class="small muted">${s.ms!=null&&s.status!=='skipped'?(s.ms<1?'&lt;1 ms':s.ms<1000?s.ms+' ms':(s.ms/1000).toFixed(1)+' s'):''}</span>${s.summary?`<span class="sum">${esc(s.summary)}</span>`:''}`;
  return `<li class="stage ${s.status}" data-key="${s.key}">${body?`<details ${['flag','stop'].includes(s.status)?'open':''}><summary>${head}</summary>${body}</details>`:`<div class="row">${head}</div>`}</li>`}
function slip(r){
  const d=r.decision,f=r.fields;
  if(r.status==='running'){const s=r.stages.find(s=>s.status==='running');return `<div class="slip"><p class="who">${esc(r.filename)}</p><h1>${s?esc(s.name):'Starting'}…</h1><p class="muted">Step ${s?r.stages.indexOf(s)+1:1} of ${r.stages.length}</p></div>`}
  if(r.status==='failed')return `<div class="slip failed"><p class="who">Could not process ${esc(r.filename)}</p><h1>Nothing was approved</h1><p>${esc(r.error)}</p><p style="margin-top:14px"><a class="btn" href="#/">Try another file</a></p></div>`;
  const h=r.human, state=h?`${STATUS[r.status]} by a reviewer`:{approved:'Approved automatically',review:'Needs review',rejected:'Rejected automatically'}[r.status];
  const facts=[f.invoice_number&&'Invoice '+f.invoice_number,inr(f.total)].filter(Boolean).join(', ');
  return `<div class="slip ${r.status}"><p class="who">${state}${facts?': '+esc(facts):''}</p><h1>${esc(d.headline)}</h1><ul>${d.reasons.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>
   ${h?`<p><b>Reviewer's reason:</b> ${esc(h.note)} <span class="small">(${when(h.at)})</span></p>${r.status==='approved'?'<p>Payment goes to the bank account on file, not to any new account on the invoice.</p>':''}`:`<p><b>Next:</b> ${esc(d.next_step)}</p>`}
   ${d.message&&!h?`<details><summary>Draft message to ${esc(d.message.to)}</summary><div class="mail" id="mail"><b>${esc(d.message.subject)}</b>\n\n${esc(d.message.body)}</div><button class="btn plain" id="copy">Copy message</button></details>`:''}
   ${r.status==='review'?`<form class="decide"><label for="note">Your reason</label><input id="note" maxlength="500" autocomplete="off" placeholder="For example: confirmed with procurement"><div class="acts"><button class="btn" value="approved">Approve</button><button class="btn plain" value="rejected">Reject</button></div></form>`:''}</div>`}
function versus(c){
  const at=(q,r)=>q==null&&r==null?'<span class="muted">None</span>':`${q??1}${r==null?'':` <span class="muted">at ${inr(r)}</span>`}`,pct=n=>Math.max(0,n/Math.max(c.total,c.before+(c.now||0))*100),fits=Math.min(c.now||0,Math.max(0,c.total-c.before)),past=Math.round(((c.now||0)-fits)*100)/100,
    seg=(k,n)=>n>0?`<i class="${k}" style="width:${pct(n)}%">${pct(n)>=12?`<span>${inr(n)}</span>`:''}</i>`:'',key=(k,l,n)=>n>0?`<span class="key ${k}">${l}<em class="${pct(n)<12?'show':''}"> ${inr(n)}</em></span>`:'';
  return `<section class="versus"><h2>Invoice vs ${esc(c.po_number)}${c.suggested?' (suggested)':''}</h2><div class="scroll"><table><thead><tr><th>Item</th><th>Ordered</th><th>Billed before</th><th>This invoice</th></tr></thead><tbody>
  ${c.rows.map(r=>`<tr><td>${esc(r.description)}</td><td>${r.ordered==null?'<span class="muted">Not on the PO</span>':at(r.ordered,r.po_rate)}</td><td>${r.before||'<span class="muted">None</span>'}</td><td><span class="${r.bad_qty||r.bad_rate?'off':''}">${r.now==null&&r.amount!=null?inr(r.amount):at(r.now,r.rate)}</span></td></tr>`).join('')}
  <tr class="sum"><td>Total with tax</td><td>${inr(c.total)}</td><td>${c.before?inr(c.before):'<span class="muted">None</span>'}</td><td><span class="${c.over?'off':''}">${inr(c.now)||'Not found'}</span></td></tr></tbody></table>
  <div class="budget"><div class="limit" style="--at:${pct(c.total)}%"><span>PO limit ${inr(c.total)}</span></div>
  <div class="split">${seg('old',c.before)}${seg('new',fits)}${seg('past',past)}${c.left>0?`<i class="rest" style="width:${pct(c.left)}%">${pct(c.left)>=14?`<span>${inr(c.left)} left</span>`:''}</i>`:''}</div>
  <p class="small">${key('old','Billed before',c.before)}${key('new',past>0?'This invoice, within the PO':'This invoice',fits)}${key('past','This invoice, over the PO',past)}<b>${c.now==null?'':c.left<0?inr(-c.left)+' over the PO'+(c.over?'':', within tolerance'):c.left===0?'Uses exactly what was left':inr(c.left)+' left after this'}</b>${c.waiting?`<span class="muted"> (${inr(c.waiting)} more is waiting for review)</span>`:''}</p></div></div></section>`}
async function runView(id,v){
  let last='',shown=0;
  main.innerHTML=`<div class="crumb"><a href="#/history">All past runs</a><a href="#/">Process another invoice</a></div><div class="run"><div class="left"><div class="doc" id="doc"><div class="sheet blank muted">Opening the document</div></div><button class="zoom" id="zoom" type="button" aria-label="Magnifier" title="Magnifier"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5 21 21M10.5 7.5v6M7.5 10.5h6"/></svg></button></div><div class="side"><div id="slip" aria-live="polite"></div><div id="versus"></div><ol class="stages"></ol></div></div>`;
  const zb=$('#zoom'),setZoom=on=>{zoom=on;zb.setAttribute('aria-pressed',on);zb.title=on?'Turn magnifier off':'Turn magnifier on';$('.left').classList.toggle('zooming',on);if(!on)lens.hidden=true};setZoom(zoom);zb.onclick=()=>setZoom(!zoom);
  let pointed=false;
  const draw=r=>{
    const key=JSON.stringify(r);if(key===last)return;last=key;
    const kept=$('#note')?.value;$('#slip').innerHTML=slip(r);if(kept&&$('#note'))$('#note').value=kept;
    $('#versus').innerHTML=r.comparison&&r.status!=='running'?versus(r.comparison):'';
    const open=new Set([...main.querySelectorAll('.stage details[open]')].map(d=>d.closest('li').dataset.key));
    $('.stages').innerHTML=r.stages.map(s=>stageHtml(s,r)).join('');open.forEach(k=>{const d=$(`.stage[data-key="${k}"] details`);if(d)d.open=true});
    if(r.pages&&shown!==r.pages){shown=r.pages;$('.doc').innerHTML=Array.from({length:r.pages},(_,i)=>`<div class="sheet" data-p="${i}"><img src="/api/runs/${r.id}/page/${i}.jpg" alt="Invoice page ${i+1}"></div>`).join('')}
    if(!r.pages&&r.status==='failed')$('.doc').innerHTML='<div class="sheet blank muted">No preview for this file</div>';
    const now=r.stages.find(s=>s.status==='running')?.key;$('.doc').classList.toggle('reading',now==='extract');
    const worst={};r.stages.flatMap(s=>s.items).forEach(i=>{if(i.field&&['flag','stop'].includes(i.result))worst[i.field]=i.result});
    main.querySelectorAll('.mark').forEach(m=>m.remove());
    Object.entries(r.boxes||{}).forEach(([k,b])=>{const p=$(`.sheet[data-p="${b.page}"]`);if(!p)return;const m=document.createElement('span');m.className='mark '+(worst[k]||'');m.dataset.f=k;m.dataset.label=LABEL[k];
      m.style.cssText=`left:${b.x*100-.4}%;top:${b.y*100-.25}%;width:${b.w*100+.8}%;height:${b.h*100+.5}%`;p.append(m)});
    main.querySelectorAll('[data-field]').forEach(li=>{const m=()=>$(`.mark[data-f="${li.dataset.field}"]`);li.onpointerenter=li.onfocus=()=>link(li,m());li.onpointerleave=li.onblur=unlink});
    main.querySelectorAll('.mark').forEach(m=>{m.onpointerenter=()=>{const li=[...main.querySelectorAll(`[data-field="${m.dataset.f}"]`)].pop();const box=li?.closest('details');link(li?(box.open?li:box.querySelector('summary')):null,m)};m.onpointerleave=unlink});
    if(!pointed&&r.status==='review'&&r.decision){pointed=true;const bad=r.stages.flatMap(s=>s.items).find(i=>i.field&&i.result==='flag'&&r.boxes[i.field]);if(bad)setTimeout(()=>{if(v===view)link($('.slip'),$(`.mark[data-f="${bad.field}"]`))},350)}
    if($('#copy'))$('#copy').onclick=async()=>{try{await navigator.clipboard.writeText($('#mail').textContent);toast('Message copied')}catch{toast('Copying is blocked in this browser. Select the text instead.')}};
    const form=$('.decide');if(form)form.onsubmit=async e=>{e.preventDefault();const action=e.submitter?.value||'approved';
      try{draw(await api(`/api/runs/${id}/review`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,note:$('#note').value})}));toast(STATUS[action])}catch(x){toast(x.message);$('#note')?.focus()}};
  };
  let misses=0;
  const tick=async()=>{let r;try{r=await api('/api/runs/'+id);misses=0}catch(e){if(v!==view)return;if(!last||++misses>8){main.innerHTML=`<h1>Can't show this run</h1><p style="margin:10px 0 18px">${esc(e.message)}</p><a class="btn" href="#/">Process an invoice</a>`;return}timer=setTimeout(tick,1000);return}
    if(v!==view)return;draw(r);if(r.status==='running')timer=setTimeout(tick,250)};
  await tick();
}

async function history(v){
  let filter='all';
  main.innerHTML=`<div class="top"><h1>Past runs</h1><button class="btn plain" id="reset">Reset demo</button></div><div id="list"></div>`;
  $('#reset').onclick=async e=>{if(!e.target.dataset.sure){e.target.dataset.sure=1;e.target.textContent='Delete all runs and restore the sample history?';setTimeout(()=>{if(e.target.isConnected){delete e.target.dataset.sure;e.target.textContent='Reset demo'}},5000);return}
    e.target.disabled=true;e.target.textContent='Resetting';try{await api('/api/reset',{method:'POST'});toast('Demo reset')}catch(x){toast(x.message)}if(v===view)route()};
  const tick=async()=>{const rs=await api('/api/runs');if(v!==view)return;
    const of=s=>rs.filter(r=>s==='all'||r.status===s||(s==='rejected'&&r.status==='failed')),sum=a=>a.reduce((t,r)=>t+(r.replaced?0:r.total||0),0);
    const btn=(s,l)=>`<button class="${s}" data-f="${s}" aria-pressed="${filter===s}"><strong>${of(s).length}</strong>${l}${s==='all'?'':`<br><span class="small">${inr(sum(of(s)))}</span>`}</button>`;
    const focus=document.activeElement?.dataset?.f, rows=of(filter);
    $('#list').innerHTML=`<div class="bar">${btn('all','All runs')}${btn('approved','Approved')}${btn('review','Needs review')}${btn('rejected','Rejected or unreadable')}</div>${rs.some(r=>r.replaced)?'<p class="small muted once">Amounts count each sample once, however many times it was run.</p>':''}
    <div class="scroll"><table><thead><tr><th>Invoice</th><th>Vendor</th><th class="num">Total</th><th>PO</th><th>Status</th><th>Outcome</th><th>Run</th></tr></thead><tbody>${rows.map(r=>`<tr class="go" data-id="${r.id}"><td><a href="#/run/${r.id}">${esc(r.invoice_number||r.filename)}</a></td><td>${esc(r.vendor||'Unknown')}</td><td class="num">${inr(r.total)}</td><td style="white-space:nowrap">${esc(r.po_number||'None')}</td><td><span class="tag ${r.status}">${STATUS[r.status]}</span></td><td>${esc(r.human?'Reviewer: '+r.human.note:r.headline||'')}</td><td class="small muted" style="white-space:nowrap">${when(r.created)}${['running','failed'].includes(r.status)?'':`<br>Checked in ${r.ms<1000?'under 1 s':Math.round(r.ms/1000)+' s'}`}${r.seeded?'<br>Sample history':r.replaced?'<br>Run again later':''}</td></tr>`).join('')||`<tr><td colspan="7">No runs here yet. <a href="#/">Process an invoice</a></td></tr>`}</tbody></table></div>`;
    main.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{filter=b.dataset.f;clearTimeout(timer);tick()});if(focus)$(`[data-f="${focus}"]`)?.focus();
    main.querySelectorAll('tr.go').forEach(t=>{t.onpointerenter=()=>peek(t.dataset.id);t.onpointerleave=()=>peek()});
    main.querySelectorAll('tr.go').forEach(t=>t.onclick=e=>{if(!e.target.closest('a'))location.hash='#/run/'+t.dataset.id});
    timer=setTimeout(()=>tick().catch(()=>{}),rs.some(r=>r.status==='running')?800:5000)};
  await tick();
}

async function records(v){
  const d=await api('/api/records');if(v!==view)return;const p=d.policy,vn=Object.fromEntries(d.vendors.map(x=>[x.id,x.name]));
  main.innerHTML=`<h1 style="margin-bottom:8px">POs, vendors and rules</h1><p class="muted" style="margin-bottom:28px;max-width:70ch">What each invoice for ${esc(d.buyer.name)} is checked against. All companies and figures are fictional.</p>
  <section><h2>Purchase orders</h2><div class="scroll"><table><thead><tr><th>PO</th><th>Vendor</th><th>Items</th><th class="num">Value with tax</th><th>Billed so far</th><th class="num">Left</th></tr></thead><tbody>${d.purchase_orders.map(o=>`<tr><td><b>${esc(o.po_number)}</b></td><td>${esc(vn[o.vendor_id])}</td><td>${o.lines.map(l=>`${esc(l.description)}<span class="muted">, ${l.qty} × ${inr(l.rate)}</span>`).join('<br>')}</td><td class="num">${inr(o.total)}</td><td>${inr(o.approved)} approved${o.waiting?`, ${inr(o.waiting)} in review`:''}<div class="used" aria-hidden="true"><i style="width:${Math.min(100,o.approved/o.total*100)}%"></i><i style="width:${Math.max(0,Math.min(100-o.approved/o.total*100,o.waiting/o.total*100))}%"></i></div></td><td class="num">${inr(Math.round((o.total-o.approved)*100)/100)}</td></tr>`).join('')}</tbody></table></div></section>
  <section><h2>Vendors</h2><div class="scroll"><table><thead><tr><th>Vendor</th><th>Tax ID (GSTIN)</th><th>Bank account</th><th>Phone</th><th>Status</th></tr></thead><tbody>${d.vendors.map(x=>`<tr><td><b>${esc(x.name)}</b></td><td>${esc(x.gstin)}</td><td>${esc(x.bank_account)}</td><td>${esc(x.phone)}</td><td><span class="tag ${x.status==='approved'?'approved':'rejected'}">${x.status==='approved'?'Approved':'Blocked'}</span></td></tr>`).join('')}</tbody></table></div></section>
  <section><h2>Rules</h2><ul class="rules"><li><b>Approved</b> only when every check passes. Any doubt goes to a person.</li><li><b>Rejected</b> only for a blocked vendor or an exact repeat of an invoice already approved or in review.</li><li>An invoice can go over its PO balance by ${p.tolerance_pct}% of the PO or ${inr(p.tolerance_cap)}, whichever is lower.</li><li>Same vendor and amount within ${p.near_duplicate_days} days, with a similar number or the same date, is held as a possible duplicate.</li><li>Any change to bank details is held, even when everything else matches.</li><li>Invoices above ${inr(p.auto_approve_limit)} always need a person.</li><li>AI only reads the document. These rules make the decision.</li></ul></section>`;
}
async function route(){
  const v=++view;clearTimeout(timer);unlink();peek();lens.hidden=true;$('#toast').textContent='';const h=location.hash||'#/',m=h.match(/^#\/run\/(\w+)/);
  document.querySelectorAll('nav a').forEach(a=>{const on=a.getAttribute('href')===(m?'#/history':h);on?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current')});
  try{await(m?runView(m[1],v):h==='#/history'?history(v):h==='#/records'?records(v):home(v))}catch(e){if(v===view)main.innerHTML=`<h1>This page didn't load</h1><p style="margin:10px 0 18px">${esc(e.message)}</p><button class="btn" onclick="route()">Try again</button>`}
}
addEventListener('hashchange',()=>{route();scrollTo(0,0);main.focus()});route();
