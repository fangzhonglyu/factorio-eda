"use strict";
let simulationData=null, simulationId="", simTimer=0, simTicket=0, simBusy=false,simScale="relative", simCursor=null;
const simColors=["#64d7bc","#ffb35a","#87b8f5","#e2a0f5","#f5877f","#d7d877","#63caed","#b8b9ff"];
const simClock=second=>Math.floor(second/60)+":"+String(Math.floor(second%60)).padStart(2,"0");
function progressMeter(title,done,total,caption=""){
  const pct=total?clamp(100*done/total,0,100):0;
  return `<div class="progress-meter"><div class="between"><b>${esc(title)}</b><strong>${total?fmt(pct,0)+"%":"…"}</strong></div>
    <progress aria-label="${esc(title)}" max="100" ${total?'value="'+pct+'"':""}></progress>
    ${caption?`<small>${esc(caption)}</small>`:""}</div>`;
}
function simulationStatus(){
  if(!results().refinement)return "pending";
  const state=job?.id===simulationId&&simulationData?.state;
  return state==="failed"?"error":state&&state!=="idle"?state:"ready";
}
function pauseSimulationView(){
  clearTimeout(simTimer);simTicket++;simBusy=false;
}
function clearSimulation(){
  pauseSimulationView();simulationData=null;simulationId="";simCursor=null;
}
function simulationSettings(){
  const {warmup,minutes}=options.simulation;
  return "<h3>Test in Factorio</h3>"+help("Measure the refined factory in a temporary copy. The game supplies external inputs at the planned rates.")+
    rule+"<h3>Game minutes</h3>"+pair(numeric("warmup","Warm-up",0,30),numeric("minutes","Measurement",1,30))+
    '<div id="sim-duration">'+row("Total duration",fmt(warmup+minutes)+" min")+'</div>'+
    help("Warm-up lets belts and buffers fill. Only the measurement window counts toward the result.")+
    rule+"<h3>Delivery targets / min</h3>"+inventory(effectiveTargets())+
    group('<div class="card">'+row("Planet",cap(planet()))+row("Map",blankMap()?"Flat test site":esc(options.map.worldName||"Seed "+options.map.seed))+
      row("Sample interval","5 game seconds")+"</div>")+
    (detachedWorld()?help("Reimport the original world to run this test."):!config.export?'<button type="button" class="secondary" id="setup-game">Set up Factorio</button>':"");
}
function simulationSettingsChanged(){
  const {warmup,minutes}=options.simulation;
  $("sim-duration").innerHTML=row("Total duration",fmt(warmup+minutes)+" min");
  renderSimulation();
}
function resetSimulationSettings(){
  options.simulation=clone(defaults.simulation);renderSettings();simulationControls();renderSimulation();
}
function simulationControls(){
  const running=simulationStatus()==="running";
  $("runAll").hidden=$("next").hidden=true;
  $("run").hidden=false;
  $("run").disabled=simBusy||!canVerify()||!config.simulation;
  $("run").innerHTML=icon(running?"stop":"play")+(running?"Stop simulation":simulationStatus()==="complete"?"Run again":"Run simulation");
  $("run").classList.toggle("again",running);
  $("reset").disabled=simBusy||running;
  $("parameters").querySelectorAll("[data-option]").forEach(el=>el.disabled=running||simBusy);
  $("warning").hidden=!!config.simulation;
  if(!config.simulation)$("warning").textContent="Restart Studio to enable simulation.";
}
async function syncSimulation(action="status",initial=false){
  const id=job.id,ticket=++simTicket;
  clearTimeout(simTimer);
  simBusy=initial||action!=="status";simulationControls();
  try{
    const url="/api/designs/"+id+"/simulation"+(action==="cancel"?"/cancel":"");
    const data=await get(url,action==="status"?null:action==="cancel"?{}:options.simulation);
    if(ticket!==simTicket||job?.id!==id||stage!=="simulation")return;
    const priorViews=availableLayers().length;
    simulationId=id;simulationData=data;simBusy=false;
    if(initial||priorViews!==availableLayers().length)renderLayers();
    if((initial&&data.state!=="idle")||action==="start"){
      options.simulation={...data.settings};renderSettings();
    }
    if(data.message)log(data.message);
    if(data.report)log(data.report.passed?"Simulation complete · targets met":"Simulation complete · below target");
    drawStages();controls();renderSimulation();
    if(data.state==="running")simTimer=setTimeout(()=>syncSimulation(),400);
  }catch(e){
    if(ticket!==simTicket)return;
    simBusy=false;simulationControls();notice(e.message);
    if(simulationStatus()==="running")simTimer=setTimeout(()=>syncSimulation(),1500);
  }
}
function openSimulation(){
  simCursor=null;
  if(simulationId!==job.id){clearSimulation();simulationId=job.id;}
  if(config.simulation)syncSimulation("status",true);
}
function runSimulation(){
  if(!simBusy)return syncSimulation(simulationStatus()==="running"?"cancel":"start");
}
function productionPlan(data,targets){
  // A material can feed local recipes as well as an output. Use compiler
  // totals when available and the synthesis plan before the first run.
  const synthesis=results().synthesis;
  const recipes=synthesis?.flow?.recipes||synthesis?.recipes||[];
  const gross={...targets};
  for(const k of Object.keys(targets)){
    const planned=data?.productionTargets?.[k]??recipes.reduce((n,r)=>n+(r.outputs?.[k]||0),0);
    gross[k]=Math.max(targets[k],planned);
  }
  return gross;
}
function renderSimulation(){
  const data=job?.id===simulationId?simulationData:null;
  const rows=data?.samples||[],report=data?.report;
  const produced=layer==="Simulation"&&(!rows.length||!!rows[0].produced);
  const series=sample=>produced?sample.produced:sample.rates;
  const targets=data&&Object.keys(data.targets).length?data.targets:effectiveTargets();
  const keys=Object.keys(targets),settings=rows.length||data?.state==="running"?data.settings:options.simulation;
  const second=data?.second||0,total=60*Math.max(1,(settings.minutes||0)+(settings.warmup||0));
  const relative=simScale==="relative",warm=(settings.warmup||0)*60;
  const sample=simCursor===null?rows.at(-1):rows.find(r=>r.second>=simCursor)||rows.at(-1);
  const gross=productionPlan(data,targets),goals=produced?gross:targets;
  const level=(item,q)=>relative?100*q/Math.max(.000001,goals[item]):q;
  const color=i=>simColors[i]||'hsl('+((i*137)%360)+' 70% 68%)';
  let high=relative?100:Math.max(1,...Object.values(goals));
  for(const r of rows)for(const item of keys)high=Math.max(high,level(item,series(r)[item]||0));
  const top=Math.ceil(high/4)*4,left=59,right=698,height=298;
  const x=t=>left+(right-left)*t/total, y=q=>height+14-height*q/top;
  const grid=Array.from({length:5},(_,i)=>{
    const v=i*top/4,t=total*i/4;
    return `<path d="M${left} ${y(v)} H${right}" stroke="#34414e"/>
      <text text-anchor="end" x="${left-9}" y="${y(v)+4}">${compactRate(v)}${relative?"%":""}</text>
      <text text-anchor="middle" x="${x(t)}" y="338">${simClock(t)}</text>`;
  }).join("");
  const lines=keys.map((key,i)=>{
    const points=rows.map(r=>x(r.second)+","+y(level(key,series(r)[key]||0))).join(" ");
    const dot=sample?`<circle cx="${x(sample.second)}" cy="${y(level(key,series(sample)[key]||0))}" r="4" fill="${color(i)}"/>`:"";
    return `<polyline points="${points}" stroke="${color(i)}" fill="none" stroke-width="2.5" stroke-linejoin="round"/>${dot}`;
  }).join("");
  const heading=report?report.passed?"All targets met":"Below target":data?.state==="failed"?"Simulation failed":data?.message||"Ready to simulate";
  const cursor=sample?`<line x1="${x(sample.second)}" x2="${x(sample.second)}" y1="14" y2="312" stroke="#dbeaff70"/>`:"";
  const target=relative?`<path d="M${left} ${y(100)} H${right}" stroke="#eee" stroke-dasharray="6 6"/>`:"";
  const chart=$("simulation-chart");
  const actual=new Map((report?.outputs||[]).map(o=>[o.name,o]));
  const mean=!!report&&simCursor===null;
  const tally=keys.map((k,i)=>{
    const result=actual.get(k);
    const cell=(q,plan,highlight)=>{
      const hint=q==null?"No measurement":q+" / min measured";
      return `<td class="${highlight?"highlight":""}" title="${esc(hint+" · "+plan+" / min planned")}"><b>${compactRate(q)}</b> <span>/ ${compactRate(plan)}</span></td>`;
    };
    return `<tr><th style="--series:${color(i)}">${resource(k)}</th>
      ${cell(mean?result?.produced:sample?.produced?.[k],gross[k],produced)}
      ${cell(mean?result?.consumed:sample?.consumed?.[k],Math.max(0,gross[k]-targets[k]),false)}
      ${cell(mean?result?.average:sample?.rates[k],targets[k],!produced)}</tr>`;
  }).join("");
  const usePlan=keys.some(k=>gross[k]>targets[k]+1e-6);
  const noCounters=report?.outputs?.some(o=>o.consumed==null);
  chart.innerHTML=`<div class="between"><h2>${produced?"Gross production":"Delivery"}</h2><div class="segment">
    <button data-scale="relative" class="${relative?"on":""}">% of target</button><button data-scale="absolute" class="${relative?"":"on"}">Per minute</button></div></div>
    <p class="help">${produced?"Compared with total demand, including internal use":"Compared with requested deliveries"} · rolling 60 seconds · shaded warm-up</p>
    <svg viewBox="0 0 720 355" role="img" aria-label="${produced?"Gross production":"Delivery"} by game time">
      <rect x="${left}" y="14" width="${x(warm)-left}" height="${height}" fill="#ffb35a11"/>${grid}${target}${cursor}${lines}
    </svg><div class="between"><h3>Actual / planned per minute</h3><b>${mean?"Measurement average":simClock(sample?.second||0)}</b></div>
    <table class="sim-balance"><thead><tr><th>Item</th><th>Produced</th><th>Used here</th><th>Delivered</th></tr></thead>
      <tbody>${tally}</tbody></table>
    ${usePlan?help("Production covers both internal use and delivery. Items on belts or in buffers can make these rates differ."):""}
    ${noCounters?help("Run again to measure internal use for this design."):""}`;
  chart.onclick=e=>{if(e.target.dataset.scale){simScale=e.target.dataset.scale;renderSimulation();}};
  chart.onpointermove=e=>{
    if(!rows.length||!e.target.closest("svg"))return;
    const box=chart.querySelector("svg").getBoundingClientRect();
    const t=clamp(Math.round(((e.clientX-box.left)*720/box.width-left)/(right-left)*total/5)*5,5,second);
    if(simCursor!==t){simCursor=t;renderSimulation();}
  };
  chart.onpointerleave=()=>{if(simCursor!==null){simCursor=null;renderSimulation();}};
  const power=report?.power;
  const powerReport=power?.mode==="solar"?rule+"<h3>Solar grid</h3>"+row("Lowest charge",fmt(power.minimumMJ)+" MJ")+row("Highest charge",fmt(power.maximumMJ)+" MJ"):"";
  const table=keys.map(k=>{
    const row=actual.get(k),q=row?.average??rows.at(-1)?.rates[k];
    return `<div class="sim-row">${resource(k)}<span>${compactRate(targets[k])}</span><b title="${esc(q??"")}" class="${q==null?"":(row?row.passed:q>=targets[k])?"met":"error"}">${compactRate(q)}</b></div>`;
  }).join("");
  $("inspector").innerHTML=progressMeter(heading,second,total,simClock(second)+" / "+simClock(total)+" game time")+
    (data?.state==="failed"?`<p class="error">${esc(data.message)}</p>`:"")+
    rule+`<h3>Delivery / min</h3><div class="sim-row"><small>Item</small><small>Target</small><small>${report?"Mean":"Live"}</small></div>${table}`+
    (report?help("Average over "+settings.minutes+" measured game minutes.")+(report.explanation?help(esc(report.explanation)):""):"")+
    powerReport+(data&&data.state!=="idle"&&!equalSettings(data.settings,options.simulation)?rule+help("Settings changed. Run again to update the chart."):"");
}
function replaySettings(){
  return '<h3>Design history</h3>'+help("Jump to a phase or play the whole build. Use ← and → to step and Space to pause.")+
    '<div class="chapter-list">'+chapters.map(([title,i])=>`<button type="button" data-chapter="${i}" class="${i===0?"on":""}"><span>${esc(title)}</span><small>${fmt(i+1)}</small></button>`).join("")+"</div>"+
    rule+`<a class="secondary" href="/replay.html?job=${job.id}" target="_blank" rel="noopener">${icon("external")}Open full replay</a>`;
}
