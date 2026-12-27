'use strict';
const $=id=>document.getElementById(id);
const esc=v=>String(v).replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
const fmt=(v,d=2)=>v==null?'—':v.toLocaleString('en-US',{maximumFractionDigits:d});
const paths={
  Overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  'Data quality':'M12 2l9 4v6q-1 7-9 10-8-3-9-10V6z M8 12l3 3 5-6',
  'Ask DataPilot':'M10 3Q10 12 2 13Q10 14 10 22Q11 14 18 13Q11 12 10 3Z M19 2v6M16 5h6',
  'Model lab':'M3 18l5-8 5 4 7-10 M15 4h5v5 M3 21h18',
  rows:'M3 4h18v16H3z M3 9h18 M3 14h18',
  fields:'M3 4h18v16H3z M9 4v16 M15 4v16',
  nulls:'M12 3L2 21h20z M12 10v4 M12 17v.2',
  copy:'M9 8h12v13H9z M15 5V3H3v12h3',
  import:'M12 16V3 M7 8l5-5 5 5 M3 15v6h18v-6',
  export:'M12 3v13 M7 11l5 5 5-5 M3 16v5h18v-5',
  db:'M3 6a9 4 0 1 1 18 0a9 4 0 1 1-18 0 M3 6v12a9 4 0 0 0 18 0V6 M3 12a9 4 0 0 0 18 0'
};
const icon=(key,size=19)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
const tabs=['Overview','Data quality','Ask DataPilot','Model lab'];
let raw, data, name, demo, actions=[], active=0, testResult, history=[], model='',timer,chartVersion=0;
function message(s) {
  $('notice').textContent=s;$('notice').hidden=false;
  clearTimeout(timer);timer=setTimeout(()=>$('notice').hidden=true,6500);
}
async function post(url,body) {
  const res=await fetch(url,{method:'POST',headers:{'X-DataPilot':'local','Content-Type':body instanceof File?'text/csv':'application/json'},body:body instanceof File?body:JSON.stringify(body)});
  if(!res.ok) {
    const err=await res.json().catch(()=>({}));
    throw Error(typeof err.detail==='string'?err.detail:'Check the input and try again.');
  }
  return url.endsWith('export')?res.blob():res.json();
}
const run=(job,opts={})=>post('/run/'+job,{key:raw.key,actions,...opts});
async function busy(button,task) {
  const old=button.innerHTML;
  button.disabled=true;button.textContent='Working…';
  try {await task()}catch(e){message(e.message)}finally{button.disabled=false;button.innerHTML=old}
}
async function load(file) {
  if(file && file.size>8388608) return message('Choose a CSV under 8 MiB.');
  $('intro').textContent='Reading data…';
  try {
    const next=await post('/load'+(file?'':'?sample=true'),file||{});
    raw=data=next;demo=!file;name=file?file.name:'Retail orders';testResult=null;actions=[];history=[];active=0;
  }catch(e){message(e.message)}
  if(raw)render();
}
$('load').insertAdjacentHTML('afterbegin',icon('import',16));
$('download').insertAdjacentHTML('afterbegin',icon('export',16));
$('load').onclick=()=>$('upload').showModal();
$('close').onclick=()=>$('upload').close();
$('choose').onclick=()=>{$('upload').close();$('file').click()};
$('sample').onclick=()=>{$('upload').close();load()};
$('file').onchange=e=>{const file=e.target.files[0];if(file)load(file);e.target.value=''};
$('download').onclick=()=>busy($('download'),async()=>{
  const a=document.createElement('a');
  a.download='datapilot_export.csv';a.href=URL.createObjectURL(await run('export'));a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);
});
function render(){
  chartVersion++;
  $('nav').innerHTML=tabs.map((t,i)=>`<button class="${i===active?'active':''}">${icon(t)}${t}</button>`).join('');
  [...$('nav').children].forEach((b,i)=>b.onclick=()=>{active=i;render();window.scrollTo(0,0)});
  $('crumb').innerHTML=icon('db',16)+' Analysis workspace &nbsp; / &nbsp; '+tabs[active];
  const desc=['Explore key metrics and check your data before modeling.','Review the proposed changes before applying them to your working copy.','Ask for a calculation across the current dataset.','Compare two models with a simple baseline on unseen rows.'];
  $('intro').innerHTML=`<div class="title"><h1>${esc(active?tabs[active]:name)}</h1><span class="badge">${active?esc(name):demo?'Sample data':'CSV file'}</span>${actions.length&&active!==3?'<span class="tag">Edited</span>':''}</div><p>${desc[active]}</p>`;
  [overview,quality,ask,lab][active]();
}
const options=(cols,sel)=>cols.map(c=>`<option ${c===sel?'selected':''} value="${esc(c)}">${esc(c)}</option>`).join('');
const select=(id,title,cols,sel)=>`<select id="${id}" aria-label="${title}">${options(cols,sel)}</select>`;
function table(head,rows){
  return '<div class="scroll"><table><thead><tr>'+head.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(x=>`<td title="${esc(x)}">${x===''?'—':esc(x)}</td>`).join('')+'</tr>').join('')+'</tbody></table></div>';
}
function cards(d){
  return '<div class="cards">'+[['rows','Total rows',d.n],['fields','Columns',d.cols.length],['nulls','Missing cells',d.missing],['copy','Duplicate rows',d.dupes]].map(([k,t,v])=>`<div class="card"><div class="tile">${icon(k,21)}</div><div><span>${t}</span><b>${fmt(v)}</b></div></div>`).join('')+'</div>';
}
function bars(points){
  const max=Math.max(1e-15,...points.map(p=>Math.abs(p[1])));
  return '<div class="bars">'+points.map(([key,v])=>`<div class="bar"><span title="${esc(key)}">${esc(key)}</span><div class="track"><div class="fill" style="width:${100*Math.abs(v)/max}%;${v<0?'background:#cf5972':''}"></div></div><b>${fmt(v)}</b></div>`).join('')+'</div>';
}
function line(points){
  if(points.length<2)return bars(points);
  const vals=points.map(p=>p[1]),low=Math.min(0,...vals),hi=Math.max(0,...vals);
  const x=i=>65+i*430/(points.length-1),y=v=>15+(hi-v)*166/((hi-low)||1);
  let grid='',ticks='';
  for(let i=0;i<5;i++){
    const v=hi-(hi-low)*i/4;
    grid+=`<path d="M65 ${y(v)}H495" stroke="#e5e8f2" stroke-dasharray="4 4"/><text x="55" y="${y(v)+4}" text-anchor="end">${Intl.NumberFormat('en',{notation:'compact',maximumFractionDigits:1}).format(v)}</text>`;
  }
  const coords=points.map(([k,v],i)=>{
    if(i%Math.ceil(points.length/6)===0)ticks+=`<text x="${x(i)}" y="205" text-anchor="middle">${esc(k.slice(0,8))}</text>`;
    return x(i)+','+y(v);
  }).join(' ');
  return `<svg viewBox="0 0 524 217" class="line" role="img" aria-label="Grouped values sorted by group label"><defs><linearGradient id="fog" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#8667fa" stop-opacity=".32"/><stop offset="1" stop-color="#8667fa" stop-opacity=".02"/></linearGradient></defs>${grid}${ticks}
    <polygon points="65,${y(0)} ${coords} 495,${y(0)}" fill="url(#fog)"/><polyline points="${coords}" stroke-width="3.3" stroke="#714ae8" stroke-linejoin="round" fill="none"/>
    ${points.map(([k,v],i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="4.5" stroke="white" stroke-width="2" fill="#6942f2"><title>${esc(k)} · ${fmt(v)}</title></circle>`).join('')}</svg>`;
}
function overview(){
  const cols=data.cols.map(c=>c.name),nums=data.cols.filter(c=>c.num).map(c=>c.name);
  const dim=data.cols.filter(c=>!c.num&&c.unique>1&&c.unique<50).map(c=>c.name);
  const field=demo?'Sales':nums[0],a=dim.find(c=>/month|date|year/i.test(c))||dim[0]||cols[0];
  const b=dim.find(c=>c!==a)||cols[1]||a;
  $('view').innerHTML=cards(data)+`
  <div class="plots"><section><div class="row"><h2>Measure by group</h2><div class="flex">
  ${select('op','Operation',nums.length?['sum','mean','median','min','max','count']:['count'])}
  ${nums.length?select('measure','Measure',nums,field):''}${select('axis','Horizontal axis',cols,a)}</div></div><div id="trend"></div></section>
  <section><div class="row"><h2 id="ranking">Top groups</h2>${select('split','Rank groups',cols,b)}</div><div id="compare"></div></section></div>
  <div class="callout">${icon('Ask DataPilot',23)}<div><strong>Data quality check</strong><br>${data.dupes||data.missing?`Found ${fmt(data.dupes)} duplicate rows and ${fmt(data.missing)} blank cells. Review them before you use these totals.`:'No blank cells or duplicate rows detected. Check unusual values before modeling.'}</div><button id="review">Review data →</button></div>
  <section><div class="row"><h2>Data preview</h2><span class="sub">First ${data.preview.length} of ${fmt(data.n)} rows</span></div>${table(cols,data.preview)}</section>`;
  $('review').onclick=()=>{active=1;render();window.scrollTo(0,0)};
  document.querySelectorAll('.plots select').forEach(el=>el.onchange=charts);
  charts();
}
async function charts(){
  const version=++chartVersion,op=$('op').value,metric=op==='count'?'':$('measure').value;
  if($('measure'))$('measure').hidden=op==='count';
  try{
    const [a,b]=await Promise.all([run('chart',{op,metric,group:$('axis').value,order:'key'}),run('chart',{op,metric,group:$('split').value})]);
    if(version!==chartVersion)return;
    const label=op==='count'?'Row count':op+' '+metric;
    $('trend').innerHTML=`<div class="big">${demo&&['Sales','Profit'].includes(metric)?'₹':''}${fmt(a.value)}</div><span class="sub">Overall ${esc(label)} · first ${a.points.length} of ${a.groups} groups in key order</span>`+line(a.points);
    $('ranking').textContent=op==='count'?'Rows by group':metric+' by group';
    $('compare').innerHTML=`<p class="sub">Top ${b.points.length} of ${b.groups} · ${esc(label)} · bars show magnitude</p>`+bars(b.points);
  }catch(e){message(e.message)}
}
function quality(){
  const steps=[['trim','Trim surrounding spaces'],['dedup','Remove exact duplicate rows'],['median','Fill numeric blanks with the median'],['mode','Fill text blanks with the most common value']];
  $('view').innerHTML=cards(data)+`<section><h2>Cleaning steps</h2>
  <p>Each run starts from the original CSV and applies the checked steps in order. Entirely empty columns stay blank. A common value can distort group totals, so check the columns below first.</p>
  <div class="two gap">${steps.map(([id,t])=>`<label class="check"><input type="checkbox" value="${id}" ${actions.includes(id)?'checked':''}>${t}</label>`).join('')}</div>
  <div class="gap flex"><button class="primary" id="apply">Apply selected steps</button><button id="reset">Restore original</button></div>
  <p id="diff">${actions.length?`Original had ${fmt(raw.n)} rows and ${fmt(raw.missing)} blank cells. Applied ${actions.length} steps.`:'Viewing the original data.'}</p></section>
  <section><h2>Column profile</h2><p>Flags mark numeric values beyond 1.5 times the interquartile range from the nearest quartile. These values are kept.</p>
  ${table(['Column','Type','Distinct','Missing','Missing %','Min','Q1','Median','Mean','Q3','Max','Flags'],data.cols.map(c=>[c.name,c.num?'Number':'Text',fmt(c.unique),fmt(c.missing),fmt(c.missing_pct),fmt(c.low),fmt(c.q1),fmt(c.median),fmt(c.mean),fmt(c.q3),fmt(c.high),fmt(c.flags)]))}</section>`;
  $('reset').onclick=()=>{data=raw;actions=[];history=[];quality();render()};
  $('apply').onclick=()=>busy($('apply'),async()=>{
    const selected=[...document.querySelectorAll('.check input:checked')].map(c=>c.value);
    const key=raw.key,next=await run('profile',{actions:selected});
    if(key!==raw.key)return;
    data=next;actions=selected;history=[];render();message('Working copy updated. Your original CSV is unchanged.');
  });
}
function ask(){
  const m=data.cols.find(c=>c.num)?.name,g=data.cols.find(c=>!c.num&&c.unique>1&&c.unique<=30)?.name;
  const prompts=m?[`Sum ${m}${g?' by '+g:''}`,`Average ${m}`,g?'Count rows by '+g:'Count rows']:['Count rows',...(g?['Count rows by '+g]:[])];
  $('view').innerHTML=`<section><div class="row"><h2>Ask a question</h2>${select('engine','Query mode',['Quick queries','Local Ollama'],model?'Local Ollama':'Quick queries')}</div>
  <p id="guide">Quick queries use exact column names and simple rules. Try sum, average, min, max, median or count rows, optionally followed by “by” and a group.</p>
  <div id="llm" hidden><p>Use an installed local model. The question and column names go to Ollama on this computer. Check the proposed operation in the answer.</p><label class="gap">Local model name<input id="model" placeholder="Enter the name from ollama list" value="${esc(model)}"></label></div>
  <form class="flex gap" id="askform"><input id="question" aria-label="Question" maxlength="500" required placeholder="Ask about your data"><button class="primary" id="submit">${icon('Ask DataPilot')} Ask</button></form>
  <div class="flex gap" id="prompts">${prompts.map(p=>'<button>'+esc(p)+'</button>').join('')}</div><p class="sub">All calculations use the entire working copy. Filters and causal questions are unsupported.</p></section>
  <div id="answers"></div>`;
  $('engine').onchange=()=>{const ai=$('engine').selectedIndex===1;$('llm').hidden=!ai;$('guide').hidden=ai;if(!ai)model=''};
  $('engine').onchange();
  [...$('prompts').children].forEach((b,i)=>b.onclick=()=>{$('question').value=prompts[i];$('askform').requestSubmit()});
  $('askform').onsubmit=e=>{
    e.preventDefault();if($('submit').disabled)return;
    const q=$('question').value.trim(),ai=$('engine').selectedIndex===1;
    model=ai?$('model').value.trim():'';
    if(ai&&!model)return message('Enter a local Ollama model name.');
    const prev=history;
    busy($('submit'),async()=>{
      const res=await run('ask',{q,model});
      if(prev!==history)return;
      history.unshift({res,q,ai});history.length=Math.min(6,history.length);
      if(active===2){$('question').value='';answers()}
    });
  };
  answers();
}
function answers(){
  $('answers').innerHTML=history.map(({res:r,q,ai})=>`<section><div class="row"><h2>${esc(q)}</h2><span class="tag">${ai?'Ollama plan':'Quick query'}</span></div>
    <p>Calculated with pandas · ${esc(r.op)} ${esc(r.metric)} ${r.group?'by '+esc(r.group)+' · '+(r.order==='asc'?'ascending':'descending'):''} · ${fmt(r.used)} valid rows</p>
    ${r.group?bars(r.points)+`<p class="sub">Showing ${r.points.length} of ${r.groups} groups. Bars show magnitude.</p>`:''}
    <div class="big">${fmt(r.value,5)}</div><span class="sub">Overall ${esc(r.op)} ${esc(r.metric)} across all groups</span></section>`).join('');
}
function lab(){
  const cols=raw.cols.map(c=>c.name);
  $('view').innerHTML=`<section><h2>Set up an experiment</h2>
  <p>Uses the original CSV, removes exact duplicate rows and skips blank targets. Preprocessing learns from the training split only. For independent rows only. Use a separate time or group split for forecasts or repeated customers.</p>
  <div class="two gap"><label>Target column${select('target','Target',cols,testResult?.target||cols.at(-1))}</label>
  <label>Prediction type${select('task','Task',['classification','regression'])}</label></div>
  <h3 class="gap">Predictor columns</h3><p>Use only fields available at prediction time. Exclude IDs, outcomes and fields calculated from your target.</p>
  <div id="features" class="features gap"></div>
  <div class="flex gap"><button class="primary" id="train">Train & compare</button><span class="sub">80% training · 20% test · up to 10,000 rows</span></div></section>
  <div id="scores"></div>`;
  function prepare(prior){
    const t=raw.cols.find(c=>c.name===$('target').value);
    $('task').value=prior?.task||(t.num&&t.unique>10?'regression':'classification');
    let n=0;
    $('features').innerHTML=raw.cols.filter(c=>c!==t).map(c=>{
      const good=prior?prior.features.includes(c.name):c.unique>1&&(c.num||c.unique<=50)&&!/(^|[ _])(id|uuid|date|month)($|[ _])/i.test(c.name)&&!(demo&&c.name==='Profit')&&++n<=25;
      return `<label class="check"><input type="checkbox" value="${esc(c.name)}" ${good?'checked':''}>${esc(c.name)}</label>`;
    }).join('');
  }
  const clear=()=>{testResult=null;$('scores').innerHTML=''};
  $('target').onchange=()=>{clear();prepare()};$('features').onchange=clear;$('task').onchange=clear;
  prepare(testResult);scores();
  $('train').onclick=()=>busy($('train'),async()=>{
    const key=raw.key;
    const features=[...document.querySelectorAll('#features input:checked')].map(el=>el.value);
    const config={target:$('target').value,features,task:$('task').value};
    const result=await run('train',config);
    if(key!==raw.key)return;
    testResult=result;
    if(active===3){lab();$('scores').scrollIntoView({behavior:'smooth',block:'nearest'})}
  });
}
function scores(){
  const r=testResult;if(!r)return;
  const cls=r.task==='classification';
  $('scores').innerHTML=`<section><div class="row"><h2>Results for ${esc(r.target)}</h2><span class="tag">${fmt(r.train)} training · ${fmt(r.test)} test</span></div>
   <p>${cls?'Higher balanced accuracy is better. It gives equal weight to recall for each class.':'Lower mean absolute error is better. It measures the typical absolute miss in target units.'} This is one holdout comparison. Validate again before deployment.</p>
   ${table(['Model',...(cls?['Balanced accuracy','Macro F1']:['Mean absolute error','R²'])],r.scores.map(([name,a,b])=>[name,cls?fmt(a*100,2)+'%':fmt(a,4),fmt(b,4)]))}</section>`;
}
load();
