
"use strict";
const $=id=>document.getElementById(id);
const esc=x=>String(x??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const fmt=(q,d=1)=>q==null||!Number.isFinite(+q)?"—":Number(q).toLocaleString("en-US",{maximumFractionDigits:d});
// Round displayed rates upward. All solver inputs and exported values retain precision.
function compactRate(q){
  if(q==null||!Number.isFinite(+q))return "—";
  const mag=Math.abs(q),factor=mag>=1e6?1e6:mag>=1000?1000:1;
  const n=Math.ceil((+q*10)/factor)/10;
  if(n>=1000&&factor===1000)return "1M";
  return fmt(n,1)+(factor===1e6?"M":factor===1000?"K":"");
}

const cap=k=>String(k??"").replaceAll("-"," ").replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
const clean=k=>cap(k?.split("/")[0]).replace(" science pack"," science");
const clamp=(v,a,b)=>Math.min(b,Math.max(v,a));
const paths={
  water:"M12 2C10 6 5 11 5 15a7 7 0 0 0 14 0c0-4-5-9-7-13zM8 15q0 3 3 3",plus:"M12 5v14M5 12h14", minus:"M5 12h14", close:"M6 6l12 12M6 18 18 6",chev:"m9 5 7 7-7 7",right:"M4 12h16m-7-7 7 7-7 7",
  download:"M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",upload:"M12 15V3m-5 5 5-5 5 5M4 15v5h16v-5",
  external:"M14 4h6v6m0-6L10 14M9 5H4v15h15v-5",library:"M3 3h7v7H3zm11 0h7v7h-7zM3 14h7v7H3zm11 0h7v7h-7z",
  replay:"M4 12a8 8 0 1 1 2 5M4 6v6h6m1-3 4 3-4 3z",folder:"M3 7V4h6l3 3h8v3M3 7v12h16l3-9H6l-3 9",
  layers:"M12 3 2 8l10 5 10-5zM2 12l10 5 10-5M2 16l10 5 10-5",edit:"M4 16 16 4l4 4L8 20H4zM13 7l4 4",
  search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",map:"m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2zM9 3v16m6-14v16",
  play:"M6 4v16l13-8z",pause:"M9 5v14m6-14v14",stop:"M6 6h12v12H6z",fast:"M3 5v14l9-7zM12 5v14l9-7z",
  check:"m4 12 5 5L20 6",loader:"M20 12a8 8 0 1 1-8-8",alert:"M12 4 2 20h20zM12 10v4m0 3v.1",
  fit:"M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5M9 9h6v6H9z",
  expand:"M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6",
  reset:"M4 11a8 8 0 1 1 2 6M4 5v6h6",pin:"M12 22s7-7 7-13a7 7 0 1 0-14 0c0 6 7 13 7 13zm3-13a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  dice:"M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M8 8v.1m4 3.9v.1m4 3.9v.1"
};
const icon=(k,cls="")=>`<svg aria-hidden="true" class="ui-icon ${cls}" viewBox="0 0 24 24"><path d="${paths[k]}"/></svg>`;
document.querySelectorAll("[data-i]").forEach(el=>el.outerHTML=icon(el.dataset.i,el.className));
const assets=JSON.parse($("icons").textContent);
const images={};
const abbrev=key=>cap(key).split(" ").map(k=>k[0]).join("").toUpperCase().slice(0,3);
function image(k){
  const url=assets[k];
  if(typeof url!=="string"||!(url.startsWith("data:image/")||url.startsWith("/api/game-icon/")))return `<span class="iconFallback" title="${esc(cap(k))}" aria-label="${esc(cap(k))}">${esc(abbrev(k))}</span>`;
  return `<img src="${esc(url)}" title="${esc(cap(k))}" alt="${esc(cap(k))}">`;
}
const stages=["map","planning","synthesis","floorplan","placement","routing","refinement","export"];
const names=["Map","Planning","Synthesis","Floorplan","Placement","Routing","Refinement","Export"];
const workspaceStages=[...stages,"simulation","replay"];
const stageTitle=k=>names[stages.indexOf(k)]||cap(k);
const packs=["automation","logistic","military","chemical","production","utility"].map(k=>k+"-science-pack");
const presets={
  science:Object.fromEntries(packs.map(k=>[k,60])),
  early:{[packs[0]]:60,[packs[1]]:90,[packs[2]]:60},
  modules:{...Object.fromEntries(packs.slice(0,5).map(k=>[k,60])),"speed-module-2":60},
  circuits:{"electronic-circuit":240,"advanced-circuit":60,"processing-unit":15},
  steel:{"steel-plate":180}
};
const vulcanusPresets={
  metallurgy:{"metallurgic-science-pack":60},
  logistics:{"turbo-transport-belt":60},
  casting:{"iron-plate":120,"copper-plate":120},
  tungsten:{"tungsten-plate":60,"tungsten-carbide":60}
};
const defaults={
  map:{seed:78,surface:"nauvis",world:null,worldName:""},planning:{targets:presets.science,inputs:{},macros:[]},
  synthesis:{transport:"belts",assembler:3,beacons:"shared",speed:3,productivity:3,locked:[],template:null,overrides:{}},
  floorplan:{center:null,nearest:true,width:null,height:null,density:0.8,objective:"efficiency",drill:"mixed",pins:{},inputPins:{},snap:false},
  placement:{seed:45,iterations:80000,gap:4,vertical:0,balance:0.18,trials:1,reduceCongestion:false},
  routing:{retries:60,repair:true},
  refinement:{objective:"balanced",repair:true,cleanup:true,aesthetic:false,downgrade:false,generation:false},
  export:{verify:false},simulation:{warmup:8,minutes:4}
};
const clone=data=>JSON.parse(JSON.stringify(data));
const stamp=time=>new Date(+time*1000).toLocaleString([],{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
let config={items:[],fluids:[],designs:[],surveys:[],export:false,nextName:"Factory 1"},job=null,options=clone(defaults),name="Factory 1";
let stage="map",running=false,started="",active="",halt=false,connection=null,loading=false;
let progress={},stats={},trace=null,layer="",pin=null,chosen=null,historyLog=[],activity="",lastError="",errorStage="";
let estimateData=null,estimateError="",estimatePending=false,estimateTimer,estimateTicket=0;
let runTimes={},stageTime=0,toastTimer,selectFile;
const substeps={
  floorplan:[["bounds","Production window"],["discovery","Extraction discovery"],["pins","Pins and collectors"]],
};
let substate={},subFocus="",requestedStep="",resnap=false;
const blankMap=()=>options.map.terrain?!!options.map.terrain.blank:!options.map.world&&!options.map.generate&&(job?.mapSource==="blank"||!!results().map?.blank);
const detachedWorld=()=>job?.mapSource==="snapshot"&&!options.map.world&&!options.map.generate&&!options.map.terrain;
const blankPlanning=()=>({...clone(defaults.planning),targets:{"iron-gear-wheel":120},inputs:{"iron-plate":null}});
const planet=()=>options.map.surface||"nauvis";
const onVulcanus=()=>planet()==="vulcanus";
const canVerify=()=>config.export&&!detachedWorld();
const transportName=()=>options.synthesis.transport==="robots"?"Logistic robots":"Belts";
function stageDefaults(key){
  const value=clone(defaults[key]);
  if(key==="map"&&job?.settings?.map)return clone(job.settings.map);
  if(key==="map"&&options.map.terrain?.blank)return clone(options.map);
  if(onVulcanus()){
    if(key==="map")value.surface=planet();
    if(key==="planning")value.targets={...vulcanusPresets.metallurgy};
  }else if(key==="planning"&&blankMap())return blankPlanning();
  return value;
}
const results=()=>job?.results||{};
const firstMissing=()=>stages.find(k=>!results()[k]);
const lastStep=()=>stages.filter(k=>results()[k]).at(-1);
const index=k=>workspaceStages.indexOf(k);
const activeResult=key=>progress[key]??results()[key];
function equalSettings(a,b){
  if(a===b)return true;
  if(!a||!b||typeof a!=="object"||typeof b!=="object")return false;
  return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&equalSettings(a[k],b[k]));
}
function firstDirty(){
  const original=job?.settings||{};
  return stages.find(k=>results()[k]&&(k==="floorplan"&&resnap||Object.entries(options[k]).some(([n,v])=>{
    const old=Object.hasOwn(original[k]||{},n)?original[k][n]:defaults[k][n];
    if(k==="map"&&n==="terrain")return true;
    return !equalSettings(old,v);
  })));
}
function notice(msg){
  clearTimeout(toastTimer);
  $("toast").textContent=msg;$("toast").hidden=false;
  toastTimer=setTimeout(()=>$("toast").hidden=true,5200);
}
function log(msg){
  if(!msg||msg===activity)return;
  activity=msg;
  historyLog.unshift({time:new Date().toLocaleTimeString([], {hour12:false}),text:msg});
  if(historyLog.length>500)historyLog.pop();
  $("events").innerHTML=historyLog.slice(0,4).map(logRow).join("");
  $("activity").textContent=msg;$("activity").title=msg;
}
const stepFields={
  bounds:["width","height","density","center","nearest"],discovery:["drill","objective"],pins:["inputPins","pins","snap"],
};
const stepList=(key=stage)=>substeps[key]||[];
const stepIndex=id=>stepList().findIndex(([key])=>key===id);
const stepTitle=id=>stepList()[stepIndex(id)]?.[1]||stageTitle(stage);
function stepCount(){
  const steps=stepList(),prior=job?.settings?.[stage]||{};
  let n=results()[stage]?steps.length:job?.preview&&firstMissing()===stage?stepIndex(job.previewStep)+1:0;
  for(let i=0;i<n;i++){
    if(steps[i][0]==="pins"&&resnap)return i;
    if(stepFields[steps[i][0]].some(k=>!equalSettings(options[stage][k],prior[k]??defaults[stage][k])))return i;
  }
  return n;
}
function showSubsteps(){
  const list=$("substages"),steps=stepList(),count=stepCount(),busy=running||loading;
  list.hidden=!steps.length;
  list.setAttribute("aria-label",stageTitle(stage)+" steps");
  list.innerHTML=steps.map(([id,label],i)=>{
    const selected=id===subFocus,finished=i<count;
    const status=running&&active===stage?substate[id]:null;
    const state=status||(finished?"complete":i===count?"ready":"pending");
    const mark=state==="complete"?icon("check"):state==="running"?icon("loader","spin"):state==="skipped"?"–":i+1;
    return `<li class="${state}"><button type="button" data-step="${id}" ${selected?'aria-current="step"':""} ${busy||i>count?"disabled":""}>
      <span class="stageMark">${mark}</span>${label}<small>${state==="pending"?"Locked":cap(state)}</small></button></li>`;
  }).join("");
}
function stepLayer(id){
  return id==="discovery"&&!blankMap()&&!onVulcanus()?(options.floorplan.drill==="electric"?"Electric":"Mixed"):"Map";
}
function focusStep(id){
  if(stepIndex(id)<0||stepIndex(id)>stepCount())return;
  stopReplay();subFocus=id;pin=null;chosen=null;layer=stepLayer(id);
  $("inspector").scrollTop=0;
  resetScene();controls();renderSettings();renderLayers();redraw(true);inspect();
  $("substages").querySelector("[aria-current]")?.scrollIntoView?.({block:"nearest",inline:"nearest"});
}
function runStep(id){
  if(running||loading||stepIndex(id)<0||stepIndex(id)>stepCount())return;
  const repin=id==="pins"&&pinOnlyEdit();
  const through=repin?(results().refinement?"refinement":results().routing?"routing":"placement"):stage;
  run(through,id);
}
$("substages").onclick=ev=>{
  const b=ev.target.closest("[data-step]");
  if(b&&!b.disabled&&!running&&!loading)focusStep(b.dataset.step);
};
function showElapsed(){
  $("elapsed").textContent=running&&stageTime?duration(performance.now()-stageTime):"";
}
setInterval(showElapsed,500);
const logRow=r=>`<div class="progressRow" title="${esc(r.text)}"><time>${esc(r.time)}</time><span>${esc(r.text)}</span></div>`;
function modal(title,body,wide=false){
  const d=$("popup");
  d.className=wide?"wide":"";
  $("modalBody").innerHTML=`<div class="modalHead"><h2>${esc(title)}</h2><button class="square" type="button" aria-label="Close">${icon("close")}</button></div>${body}`;
  $("modalBody").querySelector(".modalHead button").onclick=()=>d.close();
  if(!d.open)d.showModal();
}
function formModal(title,body,submit,onSubmit){
  modal(title,`<form id="modalForm">${body}<div class="dialogActions"><button type="button" id="dismiss">Cancel</button><button type="submit" class="primary">${esc(submit)} ${icon("right")}</button></div></form>`);
  $("dismiss").onclick=()=>$("popup").close();
  $("modalForm").onsubmit=e=>{
    e.preventDefault();
    const values=new FormData(e.target);
    $("popup").close();onSubmit(values);
  };
}
$("eventsButton").onclick=()=>modal("Activity log",`<div id="fullLog">${historyLog.map(logRow).join("")||"No activity yet."}</div>`,true);
async function request(path,data,signal){
  const upload=path==="/api/worlds";
  const opts=data!=null?{method:"POST",headers:{"Content-Type":upload?"application/zip":"application/json","X-Factorio-EDA":"1"},body:upload?data:JSON.stringify(data)}:{cache:"no-store"};
  const res=await fetch(path,{...opts,signal});
  if(!res.ok){
    const error=await res.json().catch(()=>({}));
    throw new Error(error.message||error.error||`Request failed (${res.status})`);
  }
  return res;
}
const get=async(path,data)=> (await request(path,data)).json();
async function refresh(){
  try{
    config=await get("/api/config");
    if(config.synthesis?.defaults)Object.assign(defaults.synthesis,config.synthesis.defaults);
    $("connection").textContent=!config.blueprint?"Server update required":config.active?"Compiler busy":"Compiler connected";
    $("connection").className=config.blueprint?"ready":"error";
    if(!config.blueprint&&!job){
      modal("Studio server needs a restart",help("This server predates blueprint export and the new step controls. Restart the server from the project directory and reload this page to use them. Your saved revisions will remain available."));
    }
    document.querySelectorAll(".tile").forEach(el=>el.disabled=false);
    const newMap=document.querySelector('.tile[data-action="new"]');
    newMap.querySelector("b").textContent=config.export?"Generate a map":"Cached maps";
    newMap.querySelector("span").textContent=config.export?"Choose a planet and a seed to generate a new map.":config.surveys?.length?"Open a cached map without launching Factorio.":"No cached maps. Create a blank factory to start.";
    const world=document.querySelector('.tile[data-action="world"]');
    world.disabled=false;
    world.querySelector("span").textContent=config.export?"Open a local Factorio save or drop a .zip here.":"Connect a local Factorio installation to load saves.";
    newMap.disabled=!config.export&&!config.surveys?.length;
    listRecent();
  }catch(err){
    $("connection").textContent="Compiler offline";
    $("connection").className="error";
    document.querySelectorAll(".tile").forEach(el=>el.disabled=true);
    $("recent").innerHTML='<p class="emptyRow">Run <code>make serve</code> in the project directory, then open the forwarded port.</p>';
    throw err;
  }
}
function outputBadges(targets){
  return Object.entries(targets||{}).map(([key,rate])=>{
    const label=cap(key)+" · "+compactRate(rate)+" "+unit(key);
    return `<span class="output-badge" title="${esc(label)}" aria-label="${esc(label)}">${image(key)}<b>${compactRate(rate)}</b></span>`;
  }).join("");
}
function recentRow(d,title=d.name){
  const surfaces=d.planetTargets||{[d.surface||"nauvis"]:d.targets};
  const outputs=Object.entries(surfaces).map(([k,targets])=>`<span class="planet-outputs" title="${esc(cap(k))}">${image(k)}<span class="output-list">${outputBadges(targets)}</span></span>`).join("");
  return `<button class="recentRow" data-job="${esc(d.id)}">
    <span class="recent-title-cell"><span>${esc(title)}</span>${outputs}</span>
    <small>${esc(stageTitle(d.stage)||"Starting")}</small>
    <span class="pill ${esc(d.state)}">${esc(cap(d.state))}</span><small>${stamp(d.time)}</small>${icon("chev")}</button>`;
}
function listRecent(host=$("recent"),query=$("recentSearch").value){
  const rows=config.designs.filter(d=>[d.name,d.stage,d.surface,d.id,...Object.keys(d.planets||{}),...Object.values(d.planetTargets||{current:d.targets}).flatMap(t=>Object.keys(t||{}).map(cap))]
    .join(" ").toLowerCase().replaceAll("-"," ").includes(query.toLowerCase().replaceAll("-"," ")));
  host.innerHTML=rows.map(d=>recentRow(d)).join("")+
    (rows.length?"":`<p class="emptyRow">${query?"No matching designs.":"Completed stages and paused runs will appear here."}</p>`);
}
$("recentSearch").oninput=()=>listRecent();
$("installation").onclick=()=>chooseWorld("setup",true);
function upload(kind){
  selectFile=kind;
  const picker=$("pickFile");
  picker.accept=kind==="import"?".json,application/json":".zip,application/zip,application/x-zip-compressed";
  picker.value="";picker.click();
}
async function storeWorld(file){
  if(loading||running)throw new Error("Wait for the current run to finish.");
  loading=true;
  $("drop-world").hidden=false;
  $("drop-world").classList.add("busy");
  $("drop-world").querySelector("strong").textContent="Importing world…";
  $("drop-world").querySelector("span").textContent=file.name;
  try{
    const saved=file.localId?await get("/api/worlds/local",{id:file.localId}):await get("/api/worlds",file);
    if(!saved.id)throw new Error("The compiler did not return a world ID.");
    return {world:saved.id,worldName:file.name};
  }finally{
    loading=false;
    $("drop-world").hidden=true;
    $("drop-world").classList.remove("busy");
    $("drop-world").querySelector("strong").textContent="Drop a Factorio save here";
    $("drop-world").querySelector("span").textContent="Choose a .zip file from your saves folder.";
  }
}
async function readFile(file,kind){
  if(!file)return;
  try{
    if(kind==="import"){
      const res=await get("/api/import",JSON.parse(await file.text()));
      $("popup").close();await openJob(res.id);await refresh();
    }else{
      if(!config.export)throw new Error("World imports require a local Factorio installation.");
      if(!/\.zip$/i.test(file.name)||!file.size)throw new Error("Choose a Factorio save (.zip).");
      const limit=config.mapLimits?.uploadBytes||536870912;
      if(file.size>limit)throw new Error("Choose a save up to "+fmt(limit/1048576)+" MiB.");
      if(kind==="replace"){
        const saved=await storeWorld(file);
        setMapSource("world",saved);
      }else newDialog({file});
    }
  }catch(err){notice(err.message);}
}
$("pickFile").onchange=e=>readFile(e.target.files[0],selectFile);
const draggingFiles=e=>e.dataTransfer?.types?.includes("Files");
document.addEventListener("dragover",e=>{
  if(!draggingFiles(e))return;
  e.preventDefault();
  if(loading||running||$("popup").open||$("space-age").open){e.dataTransfer.dropEffect="none";return;}
  e.dataTransfer.dropEffect="copy";$("drop-world").hidden=false;
});
document.addEventListener("dragleave",e=>{
  if(!e.relatedTarget&&!loading)$("drop-world").hidden=true;
});
document.addEventListener("drop",e=>{
  if(!draggingFiles(e))return;
  e.preventDefault();
  if(loading||running||$("popup").open||$("space-age").open)return;
  $("drop-world").hidden=true;
  const files=e.dataTransfer.files;
  if(files.length!==1){notice("Drop one Factorio save at a time.");return;}
  const kind=!$("workspace").hidden&&stage==="map"?"replace":"world";
  readFile(files[0],kind);
});
function newDialog(source,initial=source?.surface||"nauvis",targets=null){
  const file=source?.file,terrain=source?.blank?source:null;
  if(!["nauvis","vulcanus"].includes(initial))throw new Error("This planet is available for recipe planning only.");
  const maps=config.surveys||[];
  const cached=!source&&!config.export;
  if(cached&&!maps.length){notice("Create a blank factory or install Factorio to generate a map.");return;}
  const title=file?"Import a world":terrain?"Blank factory":cached?"Open a cached map":"Generate a map";
  const planets=!cached&&Object.keys(config.vulcanus?.products||{}).length?["nauvis","vulcanus"]:[initial];
  const selectPlanet=`<fieldset class="planet-picker control"><legend class="caption">Planet</legend>
    ${planets.map(k=>`<label><input type="radio" name="surface" value="${k}" ${k===initial?"checked":""}>${image(k)}${cap(k)}</label>`).join("")}</fieldset>`;
  formModal(title,`<label class="control"><span class="caption">Design name</span>
    <input name="name" maxlength="100" required value="${esc(config.nextName||"Factory 1")}" autofocus></label>
    ${selectPlanet}
    ${file?`<div class="world-file">${icon("folder")}${esc(file.name)}</div>`:terrain?"":cached?`<label class="control"><span class="caption">Cached map seed</span><select id="newSeed" name="seed">${maps.map(s=>`<option value="${s.seed}" ${s.seed===78?"selected":""}>${s.seed} · ${fmt(2*s.radius)} tiles</option>`).join("")}</select></label>`:
    `<label class="control"><span class="caption">Map seed</span><div class="between"><input type="number" id="newSeed" name="seed" min="1" max="4294967295" required value="78"><button type="button" class="secondary" id="random" title="Random seed">${icon("dice")}</button></div></label>`}
    ${!source&&!cached&&maps.length?`<div id="cachedMaps" class="formGroup"><span class="caption">Cached maps</span><div class="choices">${maps.slice(0,8).map(s=>`<button class="secondary" type="button" data-seed="${esc(s.seed)}">${esc(s.seed)}</button>`).join("")}</div></div>`:""}
    <div class="help" id="newMapInfo"></div>`,
    file?"Import world":terrain?"Create factory":cached?"Open map":"Generate map",async v=>{
      const surface=v.get("surface");
      let world;
      try{if(file)world=await storeWorld(file);}catch(err){notice(err.message);return;}
      reset();name=String(v.get("name")).trim()||config.nextName;
      options.map={surface,seed:terrain?.seed||+v.get("seed")||defaults.map.seed,...world,...(terrain?{terrain:{...terrain,surface}}:{})};
      options.planning=stageDefaults("planning");options.synthesis=stageDefaults("synthesis");
      if(targets&&initial===surface)options.planning.targets={...targets};
      showWorkspace();selectStage("map");run("map");
    });
  const describe=k=>{
    if($("cachedMaps"))$("cachedMaps").hidden=k!=="nauvis";
    $("newMapInfo").innerHTML=(terrain?"Start on empty land. ":cached?"Use this cached map without launching Factorio. ":
      (file?"The compiler reads a copy of your save. ":"")+"The map opens around the origin. Click nearby chunks to load more land. ")+
      (targets&&initial===k?`<div class="strip">${itemStrip(targets)} / min</div>`:k==="vulcanus"?"Start with 60 metallurgic science packs per minute. Change the outputs in Planning.":terrain?"Start with 120 iron gears per minute from an external iron plate supply.":"");
  };
  $("modalForm").onchange=ev=>{if(ev.target.name==="surface")describe(ev.target.value);};
  describe(initial);
  if($("random"))$("random").onclick=()=>$("newSeed").value=Math.floor(Math.random()*4294967294)+1;
}
function showWorkspace(){
  $("welcome").hidden=true;$("workspace").hidden=false;
  $("designTitle").hidden=false;$("fileActions").hidden=false;
  $("designPlanet").innerHTML=image(planet());$("designPlanet").title=cap(planet());
  $("rename").innerHTML=`<span>${esc(name)}</span>${icon("edit")}`;
  document.title=name+" · "+cap(planet())+" · Factorio EDA";
}
function reset(){
  clearSimulation();stopReplay();snapshots=[];artwork=null;resetScene();clearExploration();
  substate={};subFocus=requestedStep="";resnap=false;stageTime=0;
  connection?.abort();connection=null;
  cameraViews.clear();cameraMode="";camera.ready=false;
  layer="";selectedCell=0;hover=null;$("cell-search").value="";
  clearTimeout(estimateTimer);estimateTicket++;
  running=false;job=null;options=clone(defaults);progress={};stats={};trace=null;runTimes={};
  estimateData=null;estimateError="";estimatePending=false;lastError="";errorStage="";
  pin=null;chosen=null;historyLog=[];activity="";active="";started="";halt=false;
  $("events").replaceChildren();$("activity").textContent="";
  document.querySelector(".desktop").classList.remove("expanded");
}
function goHome(){
  reset();window.history.replaceState(null,"",location.pathname);
  $("workspace").hidden=true;$("welcome").hidden=false;$("designTitle").hidden=true;$("fileActions").hidden=true;
  document.title="Factorio EDA · Workspace";
  refresh().catch(err=>notice(err.message));
}
$("home").onclick=goHome;
function editName(copy){
  const title=copy?"Save as a separate design":"Rename design";
  const value=copy?config.nextName:name;
  const summary=copy?help("Copies all completed stages. Any unrun edits remain open in the new design."):"";
  formModal(title,`<label class="control"><span class="caption">Design name</span>
    <input name="name" required maxlength="100" value="${esc(value)}" autofocus></label>${summary}`,copy?"Save as":"Rename",async v=>{
    const requested=String(v.get("name")).trim();
    if(!requested){notice("Enter a design name.");return;}
    if(!job?.id){name=requested;showWorkspace();return;}
    const id=job.id;
    try{
      const response=await get("/api/designs/"+id+(copy?"/save-as":"/rename"),{name:requested});
      if(job?.id!==id)return;
      if(copy){
        const edits=options,view=stage;
        await openJob(response.id);options=edits;
        selectStage(view);
      }else{
        name=job.name=response.name;showWorkspace();
      }
      notice((copy?"Saved as ":"Renamed to ")+name);
      await refresh();
    }catch(err){notice(err.message);}
  });
}
$("rename").onclick=()=>editName(false);
$("save-as").onclick=()=>editName(true);
const blankTerrain=(radius=384)=>({blank:true,seed:1,radius,peaceful:true,resources:{},water:[],cliffs:[],nests:[]});
function reusableRevision(){
  if(!job?.id||!results().refinement)return null;
  return results().refinement.macro||job.macro||macroSpec({id:job.id});
}
function extendFactory(){
  if(!results().refinement||running||loading)return;
  const spec=reusableRevision();
  const fixed=spec&&spec.width<=2043&&spec.height<=2046;
  const id=job.id,dirty=firstDirty();
  formModal("Extend factory",`<label class="control"><span class="caption">New design name</span>
    <input name="name" required maxlength="100" value="${esc(config.nextName)}" autofocus></label>`+
    group(`<div class="card">${row(esc(name),fixed?spec.width+" × "+spec.height+" tiles":"Saved design")}<div class="strip">${itemStrip(spec?.outputs||results().planning.targets)} / min</div></div>`)+
    detail(fixed?"Start on a blank map with the saved production machinery fixed. Connecting new equipment may reroute terminal belts and move solar panels or storage. The original factory stays unchanged.":
      "Copy the saved map and design into a new factory. Add outputs in Planning. Rerunning can move existing equipment. The original factory stays unchanged.")+
    (dirty?help("Creating the new design will discard any edits you haven’t run."):""),
    "Create and open Planning",async values=>{
      if(job?.id!==id||running||loading)return;
      const requested=String(values.get("name")).trim()||config.nextName;
      loading=true;controls();
      try{
        let created;
        if(fixed){
          // Leave space for new production near the origin.
          const terrain=blankTerrain(Math.min(1024,Math.max(384,spec.width+64,Math.ceil(spec.height/2)+16)));
          const x=Math.max(2-terrain.radius,-48-spec.width),y=-Math.floor(spec.height/2);
          const inputs=Object.fromEntries(Object.keys(spec.inputs).map(port=>[port.split("#")[0],null]));
          const settings={map:{seed:terrain.seed,terrain},planning:{targets:{},inputs,macros:[{id,x,y}]}};
          created=await get("/api/designs",{name:requested,stage:"map",until:"planning",settings});
        }else created=await get("/api/designs/"+id+"/save-as",{name:requested});
        if(job?.id!==id)return;
        loading=false;
        await openJob(created.id);
        if(job?.id===created.id&&job.state==="complete"){
          if(stage!=="planning")selectStage("planning");
          notice("New design ready. Add outputs in Planning.");
        }
        await refresh();
      }catch(err){notice(err.message);}
      finally{loading=false;controls();}
    });
}
$("open").onclick=async()=>{
  await refresh().catch(err=>notice(err.message));
  modal("Open a design",`<div class="choices"><button class="secondary" data-action="new">${icon("plus")}New map</button><button class="secondary" data-action="blank">${icon("library")}Blank factory</button><button class="secondary" data-action="world">${icon("map")}Import world</button><button class="secondary" data-action="import">${icon("upload")}Import checkpoint</button></div><hr class="rule"><div id="otherDesigns" class="recent"></div>`,true);
  listRecent($("otherDesigns"),"");
};
document.addEventListener("click",e=>{
  const b=e.target.closest("button");
  if(!b)return;
  if(b.dataset.job){$("popup").close();openJob(b.dataset.job).catch(err=>notice(err.message));}
  if(b.dataset.action==="new")newDialog();
  if(b.dataset.action==="blank")newDialog(blankTerrain());
  if(b.dataset.action==="extend")extendFactory();
  if(b.dataset.action==="world")chooseWorld("world");
  if(b.dataset.action==="import")upload("import");
  if(b.dataset.seed)$("newSeed").value=b.dataset.seed;
});

function numeric(k,label,min,max,step=1,optional=false){
  const value=options[stage][k];
  return `<label class="control"><span class="caption">${label}</span><input data-option="${k}" type="number" min="${min}" max="${max}" step="${step}" value="${esc(value??"")}" ${optional?'placeholder="Auto"':"required"}></label>`;
}
const group=content=>`<div class="formGroup">${content}</div>`;
const pair=(...content)=>group(`<div class="pair">${content.join("")}</div>`);
const check=(key,label)=>group(`<label class="switch"><input type="checkbox" data-option="${key}" ${options[stage][key]?"checked":""}>${label}</label>`);
const select=(key,label,values)=>group(`<label><span class="caption">${label}</span><select data-option="${key}">${Object.entries(values).map(([v,text])=>`<option value="${esc(v)}" ${String(options[stage][key])===v?"selected":""}>${esc(text)}</option>`).join("")}</select></label>`);
const detail=msg=>`<p class="detail">${msg}</p>`;
const help=msg=>`<p class="help">${msg}</p>`;
const row=(k,v)=>`<div class="row"><span>${k}</span><b>${v}</b></div>`;
const resource=k=>`<span class="rowIcon" title="${esc(cap(k))}">${image(k.split("#")[0])}</span>`;
const itemGrid=body=>body?`<div class="item-grid">${body}</div>`:"";
const inventory=obj=>itemGrid(Object.entries(obj||{}).map(([k,v])=>
  `<span title="${esc(cap(k))} · ${esc(v)}">${resource(k)}<b>${compactRate(v)}</b></span>`).join(""));
const statsGrid=pairs=>`<div class="statgrid">${pairs.map(([k,v])=>`<div class="stat">${k}<b>${v}</b></div>`).join("")}</div>`;
const rule='<hr class="rule">';
const isFluid=key=>config.fluids?.includes(key)||config.inputFluids?.includes(key)||config.vulcanus?.fluids?.includes(key)||key==="lava";
const unit=key=>isFluid(key)?"fluid/min":"items/min";
const capRate=key=>isFluid(key)?72000:1500;
const startingPoints=()=>onVulcanus()?vulcanusPresets:presets;
function shipmentChoices(targets){
  const products=Object.keys(targets);
  return [...new Set(products.flatMap(k=>config.vulcanus?.sources?.[k]||[]))].filter(k=>!products.includes(k)).sort();
}
function allProducts(input=false){
  if(onVulcanus())return input?shipmentChoices(options.planning.targets):Object.keys(config.vulcanus.products);
  return input&&config.inputItems?[...config.inputItems,...(config.inputFluids||[])]:Array.from(new Set([...config.items,...(config.fluids||[])]));
}
const targetsValid=()=>(Object.keys(options.planning.targets).length||options.planning.macros.length)&&
  Object.entries(options.planning.targets).every(([k,v])=>(onVulcanus()?v>0:Number.isInteger(v)&&v>=1)&&v<=capRate(k));
function productIcon(k){
  const [key,port]=k.split("#");
  return image(key)+(isFluid(key)?`<span class="drop">${icon("water")}</span>`:port?`<span class="drop">${esc(port)}</span>`:"");
}
const tag=key=>`<button type="button" class="itemBtn ${isFluid(key)?"fluid":""}" title="${esc(cap(key))}" aria-label="${esc(cap(key))}" data-product="${esc(key)}">${productIcon(key)}</button>`;
function centerForm(){
  const c=options.floorplan.center;
  const actual=results().floorplan?.center;
  const title=pin==="center"?"Cancel":c?"Move pin":"Pin on map";
  const hint=onVulcanus()&&!blankMap()?"Choose clear ground away from cliffs and lava. Clear the center to let Floorplan find a site.":c?"Clear to restore automatic placement.":"Click a tile on the site map or enter X and Y. Leave both empty for automatic placement.";
  return `<section class="center-tool">
    <div class="between"><h3>Factory center</h3>
      <button type="button" id="pick-center" class="${pin==="center"?"armed":""}" aria-pressed="${pin==="center"}">${icon("pin")}${title}</button>
    </div>
    <div class="center-fields">${["X","Y"].map((label,i)=>`<label>${label}<input type="number" step="1" data-center="${i}" aria-label="Factory center ${label}" value="${esc(c?.[i]??"")}" placeholder="${esc(actual?.[i]??"Auto")}"></label>`).join("")}
      <button type="button" class="square" id="free-center" aria-label="Unpin factory center" title="Restore automatic center" ${!c?"disabled":""}>${icon("close")}</button>
    </div>${help(hint)}${onVulcanus()?"":check("nearest","Use nearest clear center if blocked")}</section>`;
}
function planningForm(){
  const target=options.planning.targets,keys=Object.keys(target);
  const presets=startingPoints();
  const preset=Object.keys(presets).find(k=>JSON.stringify(presets[k])===JSON.stringify(target))||"custom";
  const menu=onVulcanus()?{metallurgy:"Metallurgic science",logistics:"Turbo belts",casting:"Metal casting",tungsten:"Tungsten production",custom:"Custom order"}:{science:"Six sciences",early:"Early science",modules:"Sciences + speed modules",circuits:"Circuit production",steel:"Steel smelting",custom:"Custom order"};
  return `<label><span class="caption">Starting point</span><select id="preset">${Object.entries(menu).map(([k,s])=>`<option value="${k}" ${preset===k?"selected":""}>${s}</option>`).join("")}</select></label>`+
    `<div class="between outputs-head"><h3>Outputs <small>${keys.length}</small></h3>
      <button type="button" class="secondary" id="add" ${keys.length>=allProducts().length?"disabled":""}>${icon("plus")}Add output</button>
    </div><div id="outputs-list">${keys.map(k=>`<div class="selected">
      ${tag(k)}
      <label class="rate-field ${isFluid(k)?"fluid":""}">
        <input type="number" data-rate="${esc(k)}" min="${onVulcanus()?0.000001:1}" max="${capRate(k)}" step="${onVulcanus()?"any":1}" value="${esc(Number.isFinite(target[k])?target[k]:"")}" aria-label="${esc(cap(k))} ${unit(k)}" required>
        <span>${unit(k)}</span>
      </label>
      <button type="button" class="square remove" data-remove="${esc(k)}" title="Remove ${esc(cap(k))}" aria-label="Remove ${esc(cap(k))}">${icon("close")}</button>
    </div>`).join("")||(options.planning.macros.length?"":help(onVulcanus()?"Add an output to plan production.":"Add an output or a macro to plan production."))}</div>
    <div id="macro-outputs"></div>`+
    (onVulcanus()?shipmentForm():inputForm()+macroForm());
}
function shipmentForm(){
  const choices=allProducts(true);
  return rule+"<h3>Cargo landing pad</h3>"+help("Unavailable ingredients arrive automatically. Select any other items to ship in and skip their local production.")+
    `<div class="shipments">${choices.map(k=>`<label class="switch"><input type="checkbox" data-ship="${esc(k)}" ${Object.hasOwn(options.planning.inputs,k)?"checked":""}>${resource(k)}</label>`).join("")}</div>`;
}
function inputForm(){
  const items=Object.entries(options.planning.inputs);
  return rule+`<div class="between outputs-head"><h3>Inputs <small>${items.length}</small></h3>
    <button type="button" class="secondary" id="add-input">${icon("plus")}Add input</button></div>`+
    items.map(([k,rate])=>`<div class="selected external">
      <button type="button" class="itemBtn" data-input="${esc(k)}" title="Replace ${esc(cap(k))}">${productIcon(k)}</button>
      <label class="rate-field" title="Optional supply limit">
        <input type="number" min="0.001" max="1000000" step="any" data-supply="${esc(k)}" value="${esc(rate??"")}" placeholder="Auto" aria-label="Maximum ${esc(cap(k))} per minute">
        <span>${unit(k)}</span>
      </label>
      <button type="button" class="square remove" data-drop-input="${esc(k)}" title="Remove ${esc(cap(k))} input" aria-label="Remove ${esc(cap(k))} input">${icon("close")}</button>
    </div>`).join("")+
    (blankMap()?`<button type="button" id="direct-inputs" class="mini">Use recipe ingredients as inputs</button>`:"")+
    help(items.length?"Enter an optional supply limit. The order determines the required rate. Set pin locations in Floorplan.":"Supply ingredients from outside the factory to skip local production.");
}
const macroSpec=m=>config.macros?.find(spec=>spec.id===m.id)||
  config.macroRevisions?.[m.id]||
  results().planning?.macros?.find(spec=>spec.id===m.id);
const itemStrip=obj=>Object.entries(obj||{}).map(([k,q])=>`<span title="${esc(cap(k))} · ${fmt(q)} / min">${image(k.split("#")[0])} ${compactRate(q)}</span>`).join("");
function macroForm(){
  const macros=options.planning.macros;
  return rule+`<div class="between outputs-head"><h3>Macros <small>${macros.length}</small></h3>
    <button type="button" class="secondary" id="add-macro">${icon("plus")}Add macro</button></div>`+
    macros.map((m,i)=>{
      const spec=macroSpec(m);
      return `<div class="card macro">
        <div class="between"><b>${esc(spec?.name||m.id)}</b>
          <button type="button" class="square remove" aria-label="Remove macro" data-drop-macro="${i}">${icon("close")}</button></div>
        <div class="strip">${itemStrip(spec?.outputs)}</div>
        <div class="center-fields">${["x","y"].map(a=>`<label>${a.toUpperCase()}<input type="number" data-macro="${i}" data-coordinate="${a}" value="${esc(m[a])}" required step="1"></label>`).join("")}
          <button type="button" aria-label="Position macro on map" title="Position top left on map" class="square ${pin==="macro:"+i?"armed":""}" data-move-macro="${i}">${icon("pin")}</button>
        </div></div>`;
    }).join("")+
    help(macros.length?"Coordinates mark the top left of each macro. Rates are per minute.":"Reuse a completed design as a source for this order.");
}
const pinKey=(k,input)=>input?"input:"+k:"output:"+k;
function pinOnlyEdit(){
  const prior=job?.settings?.floorplan;
  if(!prior||!results().placement||firstDirty()!=="floorplan")return false;
  return Object.keys(options.floorplan).every(k=>["pins","inputPins","snap"].includes(k)||equalSettings(options.floorplan[k],prior[k]??defaults.floorplan[k]))
    &&equalSettings(options.placement,job.settings.placement);
}
function displayedPlacement(){
  return results().refinement||results().routing||results().placement;
}
function adjustedSite(fl){
  const settings=options.floorplan;
  return !!(fl?.requestedCenter&&settings.nearest&&equalSettings(fl.requestedCenter,settings.center)
    &&(!settings.width||settings.width===fl.width)&&(!settings.height||settings.height===fl.height)
    &&(fl.density==null||settings.density===fl.density));
}
function siteAdjustment(fl){
  if(!adjustedSite(fl))return "";
  const [x,y]=fl.requestedCenter,[u,v]=fl.center;
  const moved=(n,pos,neg)=>n?(Math.abs(n)+" tile"+(Math.abs(n)===1?"":"s")+" "+(n>0?pos:neg)):"";
  const delta=[moved(u-x,"east","west"),moved(v-y,"south","north")].filter(Boolean).join(" and ");
  return '<div class="site-adjustment">'+row("Requested",esc(x+", "+y))+row("Placed",esc(u+", "+v))+
    help("Moved "+delta+" to clear "+esc(fl.shiftReason||"an obstruction")+".")+"</div>";
}
function previewWindow(fl){
  const placed=displayedPlacement();
  if(stage==="floorplan"&&subFocus==="pins"){
    if(!running&&placed)return placed.extraction?.interfaceBounds||placed.regions?.core||fl?.bounds;
    return fl?.interfaceBounds||fl?.fixedCore||fl?.bounds;
  }
  if(stage!=="floorplan")return fl?.interfaceBounds||fl?.bounds;
  if(running||adjustedSite(fl))return fl?.bounds;
  const center=options.floorplan.center||fl?.center;
  const width=options.floorplan.width||fl?.width,height=options.floorplan.height||fl?.height;
  if(!center?.every(Number.isInteger)||!width||!height)return fl?.bounds;
  return {x:center[0]-Math.floor(width/2),y:center[1]-Math.floor(height/2),width,height};
}
function previewPins(fl,kind){
  const source=onVulcanus()?fl:displayedPlacement()?.extraction||fl;
  const pins=source?.[kind]||{},b=previewWindow(fl);
  if(onVulcanus()||!b||!options.floorplan.snap||running||source?.snap&&!resnap)return pins;
  const ports=kind==="inputPins"?(activeResult("synthesis")?.inputs||options.planning.inputs):{...effectiveTargets(),...planning()?.byproducts};
  const keys=Object.keys(ports);
  const x=kind==="inputPins"?b.x-1:b.x+b.width;
  return Object.fromEntries(keys.map((key,i)=>[key,[x,b.y+Math.floor(b.height*(i+1)/(keys.length+1))]]));
}
function pinRow(k,input=false){
  const kind=input?"inputPins":"pins";
  const coords=options.floorplan[kind][k]||[];
  const fallback=previewPins(activeResult("floorplan"),kind)[k]||[];
  const title=(input?"Input ":"Output ")+cap(k);
  return `<div class="selected ${pin===pinKey(k,input)?"picked":""}" data-pin-row="${esc(k)}" data-kind="${kind}">${tag(k)}`+
    [0,1].map(i=>`<input type="number" class="pin-input" data-axis="${i}" step="1" placeholder="${esc(fallback[i]??"")}" value="${esc(coords[i]??"")}" aria-label="${esc(title)} ${i?"Y":"X"}">`).join("")+
    `<button class="square" type="button" data-unpin="${esc(k)}" title="Restore automatic position" aria-label="Unpin ${esc(title)}">${icon("close")}</button></div>`;
}
function pinForm(){
  const ins=Object.keys(activeResult("synthesis")?.inputs||options.planning.inputs),outs=Object.keys(effectiveTargets());
  const rows=(keys,input)=>group(`<div class="pin-caption caption"><span>${input?"Input":"Output"}</span><span>X</span><span>Y</span></div>`+keys.map(k=>pinRow(k,input)).join(""));
  return `<div class="sectiontitle"><h3>Interface pins</h3><button type="button" id="clearPins">Clear all</button></div>`+
    group(`<button type="button" class="secondary" id="snapPins" aria-pressed="${options.floorplan.snap}">${icon(options.floorplan.snap?"check":"fit")}Snap to edges</button>`)+
    help(options.floorplan.snap?"Inputs touch the west edge and outputs touch the east. Snap again to reset manual pins.":"Snap all inputs west and outputs east, replacing manual positions. Select an icon to move one pin.")+
    (ins.length?rows(ins,true):"")+rows(outs,false)+byproductList(planning(),true)+
    (options.planning.macros.length?rule+"<h3>Macros</h3>"+options.planning.macros.map((m,i)=>`<button type="button" class="jump" data-edit-macro="${i}">${esc(macroSpec(m)?.name||m.id)}<b>${m.x}, ${m.y} ${icon("edit")}</b></button>`).join("")+help("Edit positions in Planning."):"");
}
function byproductList(p,withPorts=false){
  const rows=Object.entries(p?.byproducts||{}).filter(([,q])=>q>0);
  if(!rows.length)return "";
  return rule+"<h3>Co-product drains</h3>"+help("Remove surplus products to keep production running.")+
    rows.map(([key,q])=>{
      const xy=previewPins(activeResult("floorplan"),"pins")[key];
      const port=withPorts&&xy?" · "+xy.join(", "):"";
      return row(resource(key),compactRate(q)+" / min"+esc(port));
    }).join("");
}
const technologies=()=>config.synthesis?.technologies||[];
function researchState(locked){
  const catalog=new Map(technologies().map(t=>[t.name,t])),blocked=new Set(locked);
  const visited=new Set();
  const unavailable=name=>{
    if(visited.has(name)||blocked.has(name))return blocked.has(name);
    visited.add(name);
    if(catalog.get(name)?.prerequisites?.some(unavailable))blocked.add(name);
    return blocked.has(name);
  };
  if(blocked.size)for(const name of catalog.keys())unavailable(name);
  return blocked;
}
function synthesisForm(){
  const research=onVulcanus()?"":`<div class="sectiontitle"><h3>Research</h3><button type="button" id="technologies">${icon("layers")}Technology tree</button></div>`+
    help(`${fmt(technologies().length-researchState(options.synthesis.locked).size)} of ${fmt(technologies().length)} technologies unlocked`)+rule;
  return research+equipmentUI.defaultsPanel();
}
function technologyGraph(catalog){
  // Longest prerequisite chain sets the level. Group siblings around their parents.
  const depth=new Map(),levels=[],positions=new Map();
  function level(key){
    if(!depth.has(key)){
      const d=1+Math.max(-1,...catalog.get(key).prerequisites.map(level));
      depth.set(key,d);(levels[d]??=[]).push(key);
    }
    return depth.get(key);
  }
  for(const key of catalog.keys())level(key);
  const width=56*Math.max(...levels.map(r=>r.length))+14,height=78*levels.length;
  function barycenter(key){
    const parents=catalog.get(key).prerequisites;
    return parents.reduce((n,p)=>n+positions.get(p).x,0)/Math.max(1,parents.length);
  }
  const paths=[];
  levels.forEach((keys,d)=>{
    keys.sort((a,b)=>barycenter(a)-barycenter(b));
    keys.forEach((key,i)=>{
      const x=width/2+56*(i-(keys.length-1)/2),y=d*78+39;
      positions.set(key,{x,y});
      for(const parent of catalog.get(key).prerequisites){
        const p=positions.get(parent);
        paths.push(`<path data-from="${esc(parent)}" data-to="${esc(key)}" d="M${p.x} ${p.y+22}C${p.x} ${p.y+46} ${x} ${y-46} ${x} ${y-22}"/>`);
      }
    });
  });
  const art=new Set(config.researchIcons);
  const nodes=Array.from(positions,([key,{x,y}])=>{
    const fallback=[key,...catalog.get(key).unlocks].find(k=>assets[k])||key;
    const graphic=art.has(key)?`<img loading="lazy" src="/api/research-icon/${encodeURIComponent(key)}.png" alt="">`:image(fallback);
    return `<button data-tech="${esc(key)}" style="left:${x}px;top:${y}px">${graphic}</button>`;
  }).join("");
  return `<div id="tech-graph" style="width:${width}px;height:${height}px"><svg width="${width}" height="${height}" aria-hidden="true">${paths.join("")}</svg>${nodes}</div>`;
}
function chooseTechnologies(){
  const locked=new Set(options.synthesis.locked),required=new Set(results().synthesis?.technologies||[]);
  const catalog=new Map(technologies().map(t=>[t.name,t]));
  if(!catalog.size){notice("No research data in the installed technology library.");return;}
  modal("Technology tree",
    `<div class="research-filter">
      <label class="search">${icon("search")}<input type="search" id="tech-query" aria-label="Find research" placeholder="Technology, recipe or building" autofocus></label>
      <button id="tech-match" class="mini" title="Next match (Enter)"></button>
      <div class="segment" id="tech-filter"><button data-tech-filter="all">All</button><button data-tech-filter="locked">Locked</button>
       <button data-tech-filter="required" ${required.size?"":"disabled"}>Required</button></div>
      <button class="mini" id="unlock-all">Unlock all</button><button class="mini" id="lock-all">Lock all</button>
     </div>
     <div id="research">
       <div id="tech-tree" aria-label="Research prerequisites">${technologyGraph(catalog)}</div>
       <section id="tech-details"></section>
     </div>
     ${help("Select an icon to inspect its branch. Unlocking includes prerequisites. Locking a technology blocks dependent research.")}
     <div class="dialogActions"><span class="detail" id="tech-count"></span><span class="spacer"></span>
       <button id="cancel-tech">Cancel</button><button class="primary" id="apply-tech">Apply research</button></div>`,true);
  const nodes=Array.from($("tech-graph").querySelectorAll("button"));
  let filter="all",selected=catalog.has("automation")?"automation":nodes[0].dataset.tech,matches=[];
  function render(search=false,scroll=false){
    const query=$("tech-query").value.trim().toLowerCase().replaceAll("-"," ");
    const blocked=researchState(locked);
    matches=nodes.map(b=>b.dataset.tech).filter(k=>(filter==="all"||(filter==="locked"?blocked:required).has(k))&&
      [k,...catalog.get(k).unlocks].some(v=>v.replaceAll("-"," ").includes(query)));
    if(search&&matches.length)selected=matches[0];
    for(const el of $("tech-filter").children)el.classList.toggle("on",el.dataset.techFilter===filter);
    const t=catalog.get(selected);
    const children=technologies().filter(v=>v.prerequisites.includes(selected)).map(v=>v.name);
    const related=new Set([...children,...t.prerequisites]);
    for(const el of nodes){
      const key=el.dataset.tech;
      el.classList.toggle("locked",blocked.has(key));
      el.classList.toggle("dim",!matches.includes(key));
      el.classList.toggle("related",related.has(key));
      el.setAttribute("aria-pressed",String(key===selected));
      el.title=cap(key)+" · "+(blocked.has(key)?"Locked":"Unlocked")+(required.has(key)?" · Required":"");
      el.setAttribute("aria-label",el.title);
      if(key===selected&&scroll){
        const tree=$("tech-tree");
        tree.scrollTo(el.offsetLeft-tree.clientWidth/2,el.offsetTop-tree.clientHeight/2);
      }
    }
    for(const path of $("tech-graph").querySelectorAll("path"))
      path.classList.toggle("active",path.dataset.from===selected||path.dataset.to===selected);
    const jump=keys=>keys.map(k=>`<button data-branch="${esc(k)}" class="${blocked.has(k)?"locked":""}">${esc(cap(k))}${icon("chev")}</button>`).join("");
    $("tech-details").innerHTML=`<h3>${esc(cap(selected))}</h3>`+
      detail((locked.has(selected)?"Locked":blocked.has(selected)?"Blocked by prerequisite":"Unlocked")+(required.has(selected)?" · Required by this design":""))+
      `<button class="secondary" id="toggle-tech">${blocked.has(selected)?"Unlock":"Lock"} technology</button>`+
      (t.prerequisites.length?`<h4>Prerequisites</h4>${jump(t.prerequisites)}`:"")+
      (t.unlocks.length?`<h4>Unlocks</h4>${t.unlocks.map(k=>`<div>${resource(k)}</div>`).join("")}`:"")+
      (children.length?`<h4>Leads to</h4>${jump(children)}`:"");
    $("tech-details").scrollTop=0;
    $("toggle-tech").onclick=()=>{
      if(blocked.has(selected))unlock(selected);else locked.add(selected);
      render();$("toggle-tech").focus({preventScroll:true});
    };
    $("tech-match").textContent=matches.length?`${matches.indexOf(selected)+1} / ${matches.length} ›`:"No matches";
    $("tech-match").disabled=!matches.length;
    $("tech-count").textContent=fmt(catalog.size-blocked.size)+" / "+fmt(catalog.size)+" unlocked";
  }
  function unlock(name,visited=new Set()){
    if(visited.has(name))return;
    visited.add(name);locked.delete(name);
    for(const k of catalog.get(name).prerequisites)unlock(k,visited);
  }
  $("research").onclick=e=>{
    const b=e.target.closest("button");
    if(!b?.dataset.tech&&!b?.dataset.branch)return;
    selected=b.dataset.tech||b.dataset.branch;render(false,!!b.dataset.branch);
  };
  $("tech-match").onclick=()=>{selected=matches[(matches.indexOf(selected)+1)%matches.length];render(false,true);};
  $("tech-query").onkeydown=e=>{if(e.key==="Enter")$("tech-match").click();};
  $("tech-query").oninput=()=>render(true,true);
  $("tech-filter").onclick=e=>{if(e.target.dataset.techFilter){filter=e.target.dataset.techFilter;render(true,true);}};
  $("unlock-all").onclick=()=>{locked.clear();render();};
  $("lock-all").onclick=()=>{for(const key of catalog.keys())locked.add(key);render();};
  $("cancel-tech").onclick=()=>$("popup").close();
  $("apply-tech").onclick=()=>{
    options.synthesis.locked=[...locked].sort();$("popup").close();renderSettings();changed();
  };
  render(false,true);
}
// Switching planets keeps unsaved controls with the revision they edit. Each
// planet then continues from its own last completed compiler stage.
const pendingSettings=new Map();
function planetMenu(){
  if(!Object.keys(config.vulcanus?.products||{}).length)return "";
  const title="Each planet keeps its own map, targets and stage history.";
  return group(`<label title="${title}"><span class="caption">Planet</span><div class="between">${image(planet())}
    <select id="planet" aria-label="Planet">${["nauvis","vulcanus"].map(k=>
      `<option value="${k}" ${k===planet()?"selected":""}>${cap(k)}${job?.planets?.[k]||k===planet()?"":" · New"}</option>`).join("")}</select></div></label>`);
}
async function switchPlanet(surface){
  if(!["nauvis","vulcanus"].includes(surface)||surface===planet()||loading||running)return;
  const target=job?.planets?.[surface],view=stage;
  const design=job?.design||job?.id;
  if(design)pendingSettings.set(job.id||design+"/"+planet(),options);
  if(target){
    loading=true;controls();
    try{
      await openJob(target);
      if(running)return;
      const edits=pendingSettings.get(target);
      if(edits){options=edits;pendingSettings.delete(target);}
      selectStage(results().map&&firstDirty()!=="map"?view:"map");
    }catch(e){notice(e.message);renderSettings();}
    finally{loading=false;drawStages();controls();renderSettings();renderLayers();}
  }else{
    const planets=job?.planets||{},source=job?.id||job?.planetParent;
    const blank=blankMap()||!config.export;
    const {world,worldName,seed}=options.map;
    reset();
    job={name,design,planets,planetParent:source,state:"draft",results:{}};
    options.map.surface=surface;
    if(world)options.map={surface,world,worldName,seed};
    else if(blank)options.map={surface,seed:1,terrain:{...blankTerrain(),surface}};
    options.planning=stageDefaults("planning");
    options=pendingSettings.get(design+"/"+surface)||options;
    pendingSettings.delete(design+"/"+surface);
    showWorkspace();selectStage("map");
    log("Run Map to start "+cap(surface)+" in this design.");
  }
}
function shipmentRates(){
  const incoming=inventory(planning()?.inputs);
  return incoming?rule+"<h3>Cargo landing pad / min</h3>"+incoming+help("Deliver these items at the listed rates."):"";
}
function extractors(units){
  if(!units?.length)return "";
  return rule+"<h3>Extraction blueprints</h3>"+help("Build the listed number of copies separately on resource patches.")+
    units.map(unit=>`<details><summary>${resource(unit.name)} × ${fmt(unit.count)}</summary>
      ${help(esc(unit.description))}
      <a class="secondary" download="Vulcanus-${esc(unit.name)}.txt" href="data:text/plain;charset=utf-8,${encodeURIComponent(unit.blueprint)}">${icon("download")}One ${esc(clean(unit.machine))}</a></details>`).join("");
}
function setMapSource(type,world={}){
  const surface=planet(),start=job?.state==="draft"||!results().map;
  clearExploration();
  options.map={surface,seed:defaults.map.seed,world:null,worldName:"",...world};
  if(type==="blank")Object.assign(options.map,{seed:1,terrain:{...blankTerrain(),surface}});
  if(type==="generate"&&job?.mapSource&&job.mapSource!=="factorio")options.map.generate=true;
  if(start)options.planning=stageDefaults("planning");
  chosen=null;renderSettings();changed();inspect();
  if(type==="world")log("Ready to load "+world.worldName+". Run Map to use this save.");
}
function mapForm(){
  const m=results().map,world=options.map.world,detached=detachedWorld();
  const type=blankMap()?"blank":world||detached?"world":"generate";
  const choices=[["generate","Generate"],["world","Import"],["blank","Blank"]];
  const source=group(`<span class="caption">Map source</span><div class="segment supply">${choices.map(([key,title])=>
    `<button type="button" data-map-type="${key}" aria-pressed="${key===type}">${title}</button>`).join("")}</div>`);
  const previous=m&&firstDirty()==="map";
  const warning=previous?help("The preview shows your current map. Run Map to replace it. Earlier revisions stay in History."):"";
  let body="";
  if(type==="blank"){
    body=help(onVulcanus()?"Supply local resources at the factory boundary and deliver imported items to the landing pad.":"Plan on empty land with external inputs. Refine the layout to reuse it as a macro.");
  }else if(type==="world"){
    const file=previous?options.map.worldName:m?.worldName||options.map.worldName;
    body=`<div class="world-file">${icon("folder")}<span>${esc(file||"Factorio world")}</span></div>`+
      (detached?help("This checkpoint contains the mapped area. Reimport the original save to explore further or test in Factorio."):help("The compiler reads a copy. Your original save stays unchanged."));
  }else{
    const maps=onVulcanus()?[]:config.surveys||[];
    const original=!previous&&m&&maps.find(s=>s.seed===m.seed)?.world;
    body=group(numeric("seed","Map seed",1,4294967295))+
      (!config.export&&maps.length?group(`<div class="choices">${maps.map(s=>`<button type="button" class="secondary" data-cached="${s.seed}">${s.seed}</button>`).join("")}</div>`):"")+
      (original?`<div class="links"><a download href="${esc(original)}">${icon("download")}Original world · seed ${m.seed}</a></div>`:"");
  }
  const drop=group(`<button class="save-drop" type="button" id="replaceMap">${icon("upload")}${world?"Replace world":"Choose a save"}<small>or drop a .zip here</small></button>`);
  return source+body+drop+warning+
    (!previous&&m&&canExplore()?rule+"<h3>Explore more land</h3>"+help("Click any shaded chunk to load it. Shift-drag to select a group. Each chunk adds 32 × 32 tiles without moving the factory."):"");
}
function parameterMarkup(){
  switch(stage){
    case "map":return mapForm();
    case "planning":return planningForm();
    case "synthesis":return synthesisForm();
    case "floorplan":
      if(onVulcanus()){
        if(subFocus==="pins")return detail("Inspect the supply and delivery points for the production rows.")+
          rule+"<h3>Local inputs / min</h3>"+inventory(planning().demand)+
          rule+"<h3>Outputs / min</h3>"+inventory(effectiveTargets())+byproductList(planning(),true);
        if(subFocus==="discovery")return detail("Size the drills and pumps for local inputs. Place these units separately on the matching resources.")+
          rule+"<h3>Local supply / min</h3>"+(inventory(planning().demand)||help("No extraction required."));
        return centerForm()+rule+
          group(`<div class="card">${row("Center",options.floorplan.center?.join(", ")||"Automatic")}${row("Item transport",transportName())}</div>`)+
          help("Leave the center empty to find a clear site. A landing pad may shift the center by a tile to meet its grid.");
      }
      if(subFocus==="pins")return pinForm();
      if(subFocus==="discovery")return blankMap()?detail("This map has no deposits or wells. Check the external supplies before assigning pins.")+
        group(itemStrip(activeResult("synthesis")?.inputs||planning()?.inputs)):
        select("objective","Extraction objective",{efficiency:"Resource efficiency",capacity:"Maximum capacity"})+
        select("drill","Mining drills",{mixed:"Mixed",electric:"Electric only"})+
        help("Inspect available drilling capacity and pumpjack sites before choosing the active collectors.");
      return centerForm()+rule+pair(numeric("width","Width · tiles",8,300,1,true),numeric("height","Height · tiles",8,500,1,true))+
        group(`<label><span class="between caption"><span>Target density</span><b id="densityLabel">${fmt(options.floorplan.density*100)}%</b></span><input type="range" min=".2" max=".95" step=".01" data-option="density" value="${options.floorplan.density}"></label>`)+
        help("Size the production rows. Leave dimensions empty to fit the requested output rates automatically.");
    case "placement":
      if(onVulcanus())return detail("Place the production rows and reserve space for item and fluid connections.")+
        rule+"<h3>Production buildings</h3>"+inventory(activeResult("synthesis")?.buildings);
      return group(numeric("seed","Placement seed",1,999999))+pair(numeric("trials","Candidates",1,4),numeric("iterations","Iterations",1,500000))+
      pair(numeric("gap","Horizontal gap",2,16),numeric("vertical","Vertical gap",0,8))+
      group(numeric("balance","Row balance weight",0,1,.01))+help("The annealer moves blocks to reduce connection cost and unused space. Greater balance weights spread free space across rows.")+
      rule+`<h3>Routability</h3>`+check("reduceCongestion","Reduce routing congestion")+
      help("Repack rows around contested routes and keep the result if the forecast improves. This adds placement time.");
    case "routing":
      if(onVulcanus())return row("Item transport",transportName())+row("Fluids","Pipes")+
        rule+"<h3>Local inputs / min</h3>"+inventory(planning().demand)+shipmentRates();
      return group(numeric("retries","Negotiation retries",0,150))+check("repair","Repair contested paths")+
      help("The router charges more for contested tiles on each pass. Underground directions use separate routing layers.")+rule+`<h3>Before routing</h3><div id="precheck"></div>`;
    case "simulation":return simulationSettings();
    case "replay":return replaySettings();
    case "refinement":{
      const option=(key,label,description)=>`<label class="refine-option"><input type="checkbox" data-option="${key}" ${options.refinement[key]?"checked":""}><span><b>${label}</b><small>${description}</small></span></label>`;
      return "<h3>Connections &amp; equipment</h3>"+
        option("cleanup","Clean up connections","Remove unused belts and pipes. Group equal-length routes and reduce turns.")+
        option("downgrade","Downgrade equipment","Use cheaper equipment where it still meets the required rates.")+
        rule+"<h3>Power</h3>"+option("generation","Solar + storage","Generate power locally. Leave off to connect the grid to external power.")+
        (onVulcanus()?"":rule+'<details class="scope"><summary>Optimization settings</summary>'+
        group(select("objective","Rank layouts by",{balanced:"Balanced",area:"Minimum core area",materials:"Minimum build cost"}))+
        check("repair","Repair local conflicts")+"</details>")+
        rule+'<details class="scope"><summary>Design checks</summary><div id="precheck"></div></details>';
    }
    case "export":{
      const spec=reusableRevision();
      const output=results().export;
      const module=spec?rule+`<h3>Reusable macro</h3>`+
        help("Available in Planning and Synthesis. Select an ingredient to connect this design.")+
        group(`<div class="card">${row("Size",spec.width+" × "+spec.height)}<div class="strip">${itemStrip(spec.inputs)}${icon("right")}${itemStrip(spec.outputs)}</div></div>`)+
        `<div class="links"><button type="button" class="secondary" data-action="extend">${icon("layers")}Extend factory</button>
        <a download href="/api/designs/${job.id}/checkpoint/refinement">${icon("download")}Download macro</a></div>`+
        help("Import this checkpoint to reuse its layout, ports and rates in another workspace."):
        rule+`<button type="button" class="secondary" data-action="extend">${icon("layers")}Extend factory</button>`+
        help("Start a new design with a copy of the saved map and production plan.");
      return `<h3>Factorio blueprint</h3>`+detail("Import the blueprint string into Factorio to place this layout.")+
        group(`<div class="card">${row("Planet",cap(planet()))}${row("Entities",fmt(results().refinement?.stats?.entities))}${row("Power",results().refinement?.refinement?.power?.panels?"Solar + storage":"External")}</div>`)+
        `<div id="downloads" class="links"></div>`+
        (onVulcanus()?shipmentRates()+extractors(output?.extraction):"")+module;
    }
  }
}
function renderSettings(){
  $("index").textContent=subFocus?stageTitle(stage)+" · "+(stepIndex(subFocus)+1)+" of "+stepList().length:"Stage "+String(index(stage)+1).padStart(2,"0");
  $("stageTitle").textContent=stepTitle(subFocus);
  $("reset").hidden=stage==="replay";
  $("parameters").dataset.stage=stage;
  $("parameters").innerHTML=(["map","planning"].includes(stage)?planetMenu():"")+parameterMarkup();
  $("parameters").scrollTop=0;
  if(stage==="export"){
    const result=results().export;
    if(result?.blueprint)$("downloads").innerHTML+=`<a download href="/designs/${job.id}/blueprint.txt">${icon("download")} Blueprint</a>`;

  }
  if(stage==="planning")showDemand();
  if($("precheck")){
    const data=activeResult("routing")?.estimate||activeResult("placement")?.estimate;
    $("precheck").innerHTML=data?estimateRows(data):help("Complete placement for estimates.");
  }
  for(const el of $("parameters").querySelectorAll("input,select,button")){
    if(running||loading)el.disabled=true;
  }
}
function chooseProduct(replace,input=false){
  const selected=input?options.planning.inputs:options.planning.targets;
  const keys=Object.keys(selected);
  const blocked=new Set([...Object.keys(options.planning.targets),...(onVulcanus()?[]:Object.keys(options.planning.inputs)),...(input?macroProducts():[])]);
  const products=allProducts(input);
  const noun=input?"input":"output";
  let mode="All";
  modal(replace?"Replace "+cap(replace):"Add "+noun,
    `<label class="search">${icon("search")}<input id="findItem" type="search" placeholder="Search ${products.length} items and fluids" aria-label="Search ${noun}s" autofocus></label>
    <div id="filter-output" class="segment">${["All","Items","Fluids"].map(k=>`<button data-filter="${k}">${k==="Fluids"?icon("water"):""}${k}</button>`).join("")}</div>
    <div id="picker"></div><div id="choiceInfo"></div>`,true);
  const list=()=>{
    const text=$("findItem").value.trim().toLowerCase().replaceAll("-"," ");
    const items=products.filter(k=>k.replaceAll("-"," ").includes(text)&&(mode==="All"||(mode==="Fluids")===isFluid(k)));
    for(const b of $("filter-output").children){
      b.classList.toggle("on",mode===b.dataset.filter);b.setAttribute("aria-pressed",mode===b.dataset.filter);
    }
    $("picker").innerHTML=items.map(k=>`<button class="chooser ${isFluid(k)?"fluid":""} ${replace===k?"chosen":""}" data-choose="${esc(k)}" title="${esc(cap(k))}" aria-label="${esc(cap(k))}" ${blocked.has(k)&&replace!==k?"disabled":""}>${productIcon(k)}</button>`).join("")||
      '<p style="grid-column:1/-1" class="emptyRow">No matches</p>';
    $("picker").scrollTop=0;
    $("choiceInfo").textContent=fmt(items.length)+" available in this category. Hover over an icon to identify it.";
  };
  list();$("findItem").oninput=list;$("findItem").focus();
  $("filter-output").onclick=e=>{
    const b=e.target.closest("[data-filter]");if(!b)return;
    mode=b.dataset.filter;list();$("findItem").focus();
  };
  $("findItem").onkeydown=ev=>{if(ev.key==="Enter")$("picker").querySelector("button:enabled")?.click();};
  $("picker").onpointerover=$("picker").onfocusin=e=>{
    const b=e.target.closest("[data-choose]");
    if(b)$("choiceInfo").textContent=cap(b.dataset.choose)+" · "+unit(b.dataset.choose)+(b.disabled?" · already selected":"");
  };
  $("picker").onclick=e=>{
    const k=e.target.closest("button")?.dataset.choose;
    if(!k)return;
    $("popup").close();
    const entries=Object.entries(selected);
    if(replace){
      const i=keys.indexOf(replace);
      entries[i]=[k,input?entries[i][1]:Math.min(capRate(k),entries[i][1]||60)];
    }else{
      const expensive=onVulcanus()&&["foundry","big-mining-drill","artillery-wagon","artillery-turret","turbo-underground-belt","turbo-splitter"].includes(k);
      entries.push([k,input?null:isFluid(k)?600:expensive?1:60]);
    }
    if(input)options.planning.inputs=Object.fromEntries(entries);
    updateProducts(input?options.planning.targets:Object.fromEntries(entries));
    const field=Array.from($("parameters").querySelectorAll(input?"[data-supply]":"[data-rate]")).find(el=>(el.dataset.supply||el.dataset.rate)===k);
    field?.focus({preventScroll:true});field?.select();
    field?.scrollIntoView({block:"nearest",inline:"nearest"});
  };
}
const assignedProducts=m=>m.outputs||Object.keys(macroSpec(m)?.outputs||{});
const macroProducts=()=>options.planning.macros.flatMap(assignedProducts);
function ingredientInputs(targets){
  const supplied=new Set(macroProducts());
  const supplies=options.planning.inputs,keys=new Set(Object.keys(targets).filter(k=>!supplied.has(k)).flatMap(k=>config.recipeInputs?.[k]||[]));
  for(const m of options.planning.macros){
    for(const key of Object.keys(macroSpec(m)?.inputs||{}))keys.add(key.split("#")[0]);
  }
  for(const key of [...Object.keys(targets),...macroProducts()])keys.delete(key);
  return Object.fromEntries([...keys].filter(k=>config.inputItems?.includes(k)||config.inputFluids?.includes(k)).map(k=>[k,supplies[k]??null]));
}
const matchingMacros=key=>onVulcanus()?[]:(config.macros||[]).filter(m=>Object.hasOwn(m.outputs,key));
function macroSuggestions(){
  if(layer!=="Flow"||running||onVulcanus())return "";
  const candidates=(flowGraph()?.list||[]).filter(n=>!n.material&&matchingMacros(n.key).length);
  return (candidates.length?`<h3>Items with saved macros</h3>`+candidates.map(n=>
    `<button class="jump ${n.key===selectedRecipe?"on":""}" data-recipe="${esc(n.key)}">${resource(n.material||n.key)}<b>${matchingMacros(n.material||n.key).length} ${icon("chev")}</b></button>`).join(""):
    help("Click any item in the graph to check for saved macros."))+rule;
}
function macroMatches(node){
  const key=node.material||node.key,matches=matchingMacros(key),plan=planning();
  if(onVulcanus()){
    const fromPad=Object.hasOwn(plan?.inputs||{},key),ship=allProducts(true).includes(key);
    return `<div class="between"><h3>${resource(key)}</h3>
      <button type="button" class="square" data-dismiss aria-label="Close item details">${icon("close")}</button></div>`+
      row(fromPad?"Landing pad / min":"Required / min",compactRate(node.rate))+equipmentUI.flow(node)+
      (ship?`<button type="button" class="secondary" data-shipment="${esc(key)}">${fromPad?"Produce locally":"Import at landing pad"}</button>`:"")+
      `<button type="button" class="secondary" data-planner="${esc(key)}">${icon("layers")}Explore production recipes</button>`;
  }
  const current=options.planning.macros.find(m=>assignedProducts(m).includes(key));
  const supplied=plan?.macros?.find(m=>m.rates?.[key])?.rates[key];
  const extra=plan?.macroOutputs?.[key]||0,missing=plan?.macroShortfalls?.[key]||0;
  const rate=supplied!=null?supplied+missing-extra:node.rate;
  const exported=effectiveTargets()[key]||0,internal=supplied+missing-exported;
  const cards=matches.map(m=>{
    const used=current?.id===m.id,delta=m.outputs[key]-rate;
    const balance=used||rate==null||Math.abs(delta)<1e-8?"":delta>0?
      `<small>${fmt(delta,2)} / min surplus goes to output</small>`:
      `<small>Import ${fmt(-delta,2)} / min to cover demand</small>`;
    return `<button type="button" class="macro-match" data-connect="${esc(m.id)}" ${used?"disabled":""}>
      <span><b>${esc(m.name)}</b><small>${used?"Connected":current?"Replace":"Add macro"}</small></span>
      <span class="strip">${itemStrip(m.inputs)}${icon("right")}${itemStrip(m.outputs)}</span>
      <small>${fmt(m.outputs[key])} / min capacity · ${m.width} × ${m.height} tiles</small>${balance}</button>`;
  }).join("");
  return `<div class="between"><span class="caption">Matching macros · ${matches.length}</span>
    <button type="button" class="square" data-dismiss aria-label="Close macro suggestions">${icon("close")}</button></div>
    <h3>${resource(key)}</h3>`+
    (supplied!=null?
      row("Macro production / min",fmt(supplied,2))+
      (missing?row("Additional input / min",fmt(missing,2)):"")+
      (internal>0?row("Used inside / min",fmt(internal,2)):"")+
      (exported?row("Factory output / min",fmt(exported,2)):""):
      rate==null?"":row("Required / min",compactRate(rate)))+
    (current&&!matches.some(m=>m.id===current.id)?row("Connected macro",esc(macroSpec(current)?.name||current.id)):"")+
    equipmentUI.flow(node)+
    (cards||help(`No saved macro produces ${esc(clean(key))}. Refine a factory with this output and external inputs to add one.`))+
    `<button type="button" class="secondary" data-planner="${esc(key)}">${icon("layers")}Explore production recipes</button>`;
}
let lastMatches="";
function showMacroMatches(node,width){
  const panel=$("flow-macros");
  panel.hidden=!node||layer!=="Flow"||running;
  if(panel.hidden){lastMatches="";return;}
  const markup=macroMatches(node);
  if(lastMatches!==markup){
    panel.innerHTML=lastMatches=markup;
    panel.scrollTop=0;
  }
  const {w,h,x,y,z}=camera,pw=panel.offsetWidth,ph=panel.offsetHeight;
  const left=(node.x-x)*z+w/2,right=left+width*z,mid=(node.y-y)*z+h/2;
  const beside=w-right>=left?right+12:left-pw-12;
  panel.style.left=clamp(beside,8,w-pw-8)+"px";
  panel.style.top=clamp(mid-ph/2,8,h-ph-8)+"px";
}
function selectFlowItem(key){
  selectedRecipe=key;
  $("inspector").scrollTop=0;
  inspect();draw();
}
$("flow-macros").onclick=ev=>{
  const b=ev.target.closest("button");
  if(!b||b.disabled||b.dataset.planner!=null||b.dataset.equip!=null)return;
  if(b.dataset.shipment){
    const key=b.dataset.shipment;
    if(stage!=="planning")selectStage("planning");
    if(Object.hasOwn(options.planning.inputs,key))delete options.planning.inputs[key];
    else options.planning.inputs[key]=null;
    preserveScroll();changed();return;
  }
  if(b.dataset.connect!=null)connectMacro(config.macros.findIndex(m=>m.id===b.dataset.connect));
  else selectFlowItem("");
};
let requestedProduct="";
function blankMacroSite(spec){
  const [cx,cy]=options.floorplan.center||[0,0],r=results().map.radius;
  const {width:w,height:h}=spec;
  // Match reserve_macros: two west, three east and one tile above and below.
  const left=2-r,right=r-w-3,top=1-r,bottom=r-h-1;
  if(left>right||top>bottom)return;
  const x0=clamp(cx-48-w,left,right),y0=clamp(cy-Math.floor(h/2),top,bottom);
  const fixed=options.planning.macros.filter(m=>m.id!==spec.id).map(m=>{
    const size=macroSpec(m);
    return {x:m.x,y:m.y,w:size.width,h:size.height};
  });
  // A free rectangle can slide to the preferred position, the map boundary
  // or an existing module. Search both directions before changing columns.
  const xs=new Set([x0,left,right]),ys=new Set([y0,top,bottom]);
  for(const m of fixed){
    xs.add(m.x-w-5).add(m.x+m.w+5);
    ys.add(m.y+m.h+2).add(m.y-h-2);
  }
  const nearest=(set,lo,hi,origin)=>[...set].filter(v=>v>=lo&&v<=hi)
    .sort((a,b)=>Math.abs(a-origin)-Math.abs(b-origin));
  const rows=nearest(ys,top,bottom,y0);
  for(const x of nearest(xs,left,right,x0))for(const y of rows){
    if(!fixed.some(m=>x<m.x+m.w+5&&x+w+5>m.x&&y<m.y+m.h+2&&y+h+2>m.y))return {x,y};
  }
}
function connectMacro(index){
  requestedProduct=selectedRecipe.replace(/^(target|drain|supplement)\//,"");
  const spec=config.macros[index];
  if(!spec)return;
  if(stage!=="planning")selectStage("planning");
  if(blankMap()){
    const site=blankMacroSite(spec);
    if(site){placeMacro(spec,site.x,site.y);return;}
  }
  pickLocation("new:"+index);
}
function placeMacro(spec,x,y){
  const products=Object.keys(spec.outputs),p=options.planning;
  const key=products.includes(requestedProduct)?requestedProduct:products.find(k=>k in p.inputs||k in p.targets)||products[0];
  requestedProduct="";
  // Connect every compatible output from the same fixed module once. Existing
  // suppliers keep their other products when replacing a single connection.
  p.macros=p.macros.filter(m=>m.id!==spec.id).flatMap(m=>{
    if(!assignedProducts(m).includes(key))return [m];
    const outputs=assignedProducts(m).filter(k=>k!==key);
    return outputs.length?[{...m,outputs}]:[];
  });
  const taken=new Set(macroProducts());
  const outputs=products.filter(k=>!taken.has(k));
  p.macros.push({id:spec.id,x,y,...(outputs.length===products.length?{}:{outputs})});
  for(const item of outputs)delete p.inputs[item];
  if(blankMap())p.inputs=ingredientInputs(p.targets);
  for(const k of Object.keys(options.floorplan.inputPins))if(!Object.hasOwn(p.inputs,k.split("#")[0]))delete options.floorplan.inputPins[k];
  pin=null;layer="Flow";preserveScroll();renderLayers();changed();redraw(true);
  notice(spec.name+" connected to "+clean(key)+". Run Planning to save the updated flow.");
}
function chooseMacro(){
  const macros=config.macros||[];
  const reserved=new Set(macroProducts());
  const conflicts=spec=>Object.keys(spec.outputs).every(name=>reserved.has(name));
  modal("Add a macro",detail(blankMap()?"Select a macro to place it automatically. Rates are per minute.":"Choose a reusable design, then click the map to place its top left corner. Rates are per minute.")+
    (macros.length?`<div class="macro-list">${macros.map((spec,i)=>`<button data-add-macro="${i}" ${conflicts(spec)?"disabled":""}>
        <span><b>${esc(spec.name)}</b><small>${spec.width} × ${spec.height} tiles${conflicts(spec)?" · Product already assigned":""}</small></span>
        <span class="strip">${itemStrip(spec.inputs)}${icon("right")}${itemStrip(spec.outputs)}</span></button>`).join("")}</div>`:
      help("No macros yet. Refine a factory with external inputs to add it here.")),true);
  $("modalBody").querySelectorAll("[data-add-macro]").forEach(el=>el.onclick=()=>{
    $("popup").close();connectMacro(+el.dataset.addMacro);
  });
}
function updateProducts(targets){
  if(onVulcanus()){
    const valid=new Set(shipmentChoices(targets));
    for(const key of Object.keys(options.planning.inputs))if(!valid.has(key))delete options.planning.inputs[key];
  }else if(blankMap()&&!equalSettings(Object.keys(targets),Object.keys(options.planning.targets)))options.planning.inputs=ingredientInputs(targets);
  options.planning.targets={...targets};
  for(const k of Object.keys(targets))delete options.planning.inputs[k];
  pruneOutputPins([...Object.keys(targets),...macroProducts()]);
  for(const key of Object.keys(options.floorplan.inputPins))if(!(key.split("#")[0] in options.planning.inputs))delete options.floorplan.inputPins[key];
  pin=null;selectedRecipe="";renderSettings();changed();
}
function pruneOutputPins(keys){
  for(const key of Object.keys(options.floorplan.pins))if(!keys.includes(key))delete options.floorplan.pins[key];
}
function preserveScroll(){
  const top=$("parameters").scrollTop;
  renderSettings();$("parameters").scrollTop=top;
}
function setCenter(xy){
  options.floorplan.center=xy;
  pin=null;chosen=null;
  preserveScroll();drawStages();controls();renderLayers();redraw();inspect();
}
function pickLocation(key){
  if(key.startsWith("macro:")&&stage!=="planning")selectStage("planning");
  if(stage==="floorplan"&&subFocus!==(key==="center"?"bounds":"pins"))return;
  pin=pin===key?null:key;
  chosen=null;layer="Map";
  renderLayers();preserveScroll();redraw();inspect();
}
function changed(){
  if(stage==="planning"){selectedRecipe="";$("inspector").scrollTop=0;estimate();inspect();}
  if(stage==="floorplan"||stage==="planning"){scheduleDraw();if(stage==="floorplan")inspect();}
  if(stage==="synthesis"||stage==="refinement")inspect();
  if(stage==="map"){renderLayers();redraw();}
  drawStages();controls();
}
$("parameters").oninput=ev=>{
  const el=ev.target,{option,rate,axis,center,supply,macro,coordinate}=el.dataset;
  if(el.dataset.ship){
    if(el.checked)options.planning.inputs[el.dataset.ship]=null;
    else delete options.planning.inputs[el.dataset.ship];
    changed();return;
  }
  if(macro!=null){
    options.planning.macros[+macro][coordinate]=el.valueAsNumber;
    if(layer!=="Map"){layer="Map";renderLayers();}
    drawStages();controls();redraw();return;
  }
  if(center!=null){
    const xy=Array.from($("parameters").querySelectorAll("[data-center]"),n=>n.value===""?null:n.valueAsNumber);
    options.floorplan.center=xy.every(v=>v===null)?null:xy;
    $("free-center").disabled=!options.floorplan.center;
    layer="Map";renderLayers();
    drawStages();controls();redraw();inspect();return;
  }
  if(option){
    options[stage][option]=el.type==="checkbox"?el.checked:el.tagName==="SELECT"?el.value:el.value===""?null:Number(el.value);
    if(stage==="synthesis"&&typeof defaults.synthesis[option]==="number")options.synthesis[option]=Number(el.value);
    if(option==="cleanup"&&stage==="refinement")options.refinement.aesthetic=el.checked;
    if(stage==="simulation"){simulationSettingsChanged();return;}
    if(option==="seed"&&stage==="map"){delete options.map.terrain;clearExploration();}
    if(option==="transport")preserveScroll();
    if(option==="density")$("densityLabel").textContent=fmt(el.value*100)+"%";
  }else if(supply){
    options.planning.inputs[supply]=el.value===""?null:el.valueAsNumber;
  }else if(rate){
    options.planning.targets[rate]=el.valueAsNumber;
    $("preset").value="custom";
  }else if(axis!=null){
    const box=el.closest("[data-pin-row]"),key=box.dataset.pinRow;
    const pair=Array.from(box.querySelectorAll("input"),i=>i.value===""?null:i.valueAsNumber);
    const pins=options.floorplan[box.dataset.kind];
    if(pair.every(v=>v===null))delete pins[key];else pins[key]=pair;
  }else return;
  changed();
};
$("parameters").onchange=ev=>{
  if(ev.target.id==="planet"){switchPlanet(ev.target.value);return;}
  if(ev.target.id==="preset"&&ev.target.value!=="custom")updateProducts(startingPoints()[ev.target.value]);
};
$("parameters").onclick=ev=>{
  const b=ev.target.closest("button");if(!b)return;
  if(b.id==="setup-game"){chooseWorld("setup",true);return;}
  if(b.dataset.chapter!=null){seekStep(+b.dataset.chapter);return;}
  if(b.dataset.mapType){
    if(b.dataset.mapType==="world")chooseWorld("replace");
    else if(b.getAttribute("aria-pressed")!=="true")setMapSource(b.dataset.mapType);
    return;
  }
  if(b.dataset.solar){
    options.refinement.generation=b.dataset.solar==="on";
    preserveScroll();changed();return;
  }
  const {product,remove,unpin,input,dropInput,moveMacro,dropMacro,editMacro}=b.dataset;
  if(b.id==="replaceMap")chooseWorld("replace");
  if(b.dataset.cached){options.map.seed=Number(b.dataset.cached);clearExploration();renderSettings();changed();}
  if(b.id==="pick-center"){pickLocation("center");if(pin==="center")fit(mapArea(results().map));scheduleDraw();return;}
  if(b.id==="free-center"){setCenter(null);redraw(true);return;}
  if(b.id==="add")chooseProduct();
  if(b.id==="add-input"||input)chooseProduct(input,true);
  if(b.id==="direct-inputs"){options.planning.inputs=ingredientInputs(options.planning.targets);updateProducts(options.planning.targets);}
  if(b.id==="add-macro")chooseMacro();
  if(b.id==="technologies")chooseTechnologies();
  if(dropInput){delete options.planning.inputs[dropInput];updateProducts(options.planning.targets);}
  if(dropMacro!=null){
    options.planning.macros.splice(+dropMacro,1);pin=null;
    pruneOutputPins([...Object.keys(options.planning.targets),...macroProducts()]);
    if(blankMap())options.planning.inputs=ingredientInputs(options.planning.targets);
    preserveScroll();renderLayers();changed();
  }
  if(moveMacro!=null||editMacro!=null){pickLocation("macro:"+(moveMacro??editMacro));return;}
  if(product&&stage==="planning")chooseProduct(product);
  if(remove)updateProducts(Object.fromEntries(Object.entries(options.planning.targets).filter(([key])=>key!==remove)));
  if(stage==="floorplan"){
    const kind=b.closest("[data-kind]")?.dataset.kind;
    if(product){pickLocation(pinKey(product,kind==="inputPins"));return;}
    if(unpin){delete options.floorplan[kind][unpin];pin=null;}
    if(b.id==="clearPins"||b.id==="snapPins"){
      Object.assign(options.floorplan,{pins:{},inputPins:{},snap:b.id==="snapPins"});
      resnap=b.id==="snapPins";
      pin=null;layer="Map";subFocus="pins";renderLayers();preserveScroll();changed();redraw(true);
      if(resnap)runStep("pins");
      return;
    }
    preserveScroll();changed();
  }
};
$("reset").onclick=()=>{
  if(stage==="floorplan")resnap=false;
  if(stage==="simulation")return resetSimulationSettings();
  if(subFocus){
    for(const key of stepFields[subFocus])options[stage][key]=clone(defaults[stage][key]);
  }else options[stage]=stageDefaults(stage);
  if(stage==="map")clearExploration();
  if(stage==="planning")updateProducts(options.planning.targets);
  else{pin=null;renderSettings();changed();}
  renderLayers();
};
function showDemand(){
  const extra=Object.entries(planning()?.macroOutputs||{}),missing=Object.entries(planning()?.macroShortfalls||{});
  if($("macro-outputs"))$("macro-outputs").innerHTML=
    (extra.length?"<h3>Surplus outputs</h3>"+extra.map(([k,q])=>{
      const requested=options.planning.targets[k]||0;
      return row(resource(k),requested?`+${compactRate(q)} · ${compactRate(q+requested)} total / min`:compactRate(q)+" / min");
    }).join("")+help("Internal production takes priority. The remaining supply goes to the output pins."):"")+
    (missing.length?"<h3>Additional inputs</h3>"+missing.map(([k,q])=>row(resource(k),compactRate(q)+" / min")).join("")+
      help("These input pins supply the difference between macro capacity and demand."):"");
  if(!$("demand"))return;
  const data=estimateData||progress.planning||results().planning;
  const raw=data?.demand;
  const external=Object.entries(data?.inputs||{});
  $("demand").innerHTML=estimateError?`<p class="error help">${esc(estimateError)}</p>`:
    (estimatePending?help("Updating requirements…"):"")+
    (raw&&Object.keys(raw).length?inventory(raw):"")+
    (external.length?(onVulcanus()?rule+"<h3>Cargo landing pad</h3>":Object.keys(raw||{}).length?rule+"<h3>External inputs / min</h3>":detail("External inputs"))+inventory(data.inputs):"")+
    (data?.macros?.length?rule+"<h3>Macro use / min</h3>"+data.macros.flatMap(m=>Object.entries(m.rates||{[m.product]:m.rate}).filter(([,q])=>q>0).map(([k,q])=>row(resource(k),compactRate(q)+" / "+compactRate(m.outputs?.[k]??m.capacity)))).join(""):"");
}
function estimate(){
  clearTimeout(estimateTimer);
  const ticket=++estimateTicket;
  const previous=planning();
  if(!targetsValid()){
    estimateData={recipes:[],rows:[],demand:{}};
    estimatePending=false;
    estimateError=onVulcanus()?"Choose at least one positive rate up to 1,500 items/min or 72,000 fluid/min.":Object.keys(options.planning.targets).length?"Use whole rates of 1–1,500 items/min or 1–72,000 fluid/min.":"Select at least one output or macro to run Planning.";
    showDemand();inspect();redraw();return;
  }
  estimatePending=true;estimateError="";showDemand();
  estimateTimer=setTimeout(async()=>{
    try{
      const data=await get("/api/estimate",{...options.planning,surface:planet()});
      if(ticket!==estimateTicket)return;
      estimateData=data;
      pruneOutputPins(Object.keys(effectiveTargets()));
    }catch(err){
      if(ticket===estimateTicket){estimateData={recipes:[],rows:[],demand:{}};estimateError=err.message;}
    }
    finally{
      if(ticket===estimateTicket){
        estimatePending=false;
        const graphChanged=!previous||!equalSettings(Object.keys(previous.targets||{}),Object.keys(estimateData.targets||{}))||
          !equalSettings(previous.macros?.map(m=>m.id),estimateData.macros?.map(m=>m.id))||
          previous.recipes?.length!==estimateData.recipes?.length;
        if(graphChanged)cameraViews.delete("flow");
        if(stage==="planning"){controls();redraw(graphChanged&&layer==="Flow");inspect();}
      }
    }
  },220);
}

function currentStatus(k){
  if(k==="simulation")return simulationStatus();
  if(k==="replay")return results().placement?"ready":"pending";
  if(running&&k===active)return "running";
  if(lastError&&k===errorStage)return "error";
  if(index(firstDirty())>=0&&index(k)>=index(firstDirty())&&results()[k])return "edited";
  if(results()[k])return "complete";
  return k===firstMissing()?"ready":"pending";
}
function drawStages(){
  $("stages").innerHTML=workspaceStages.map((k,i)=>{
    const state=currentStatus(k),dirty=firstDirty();
    const disabled=running||loading||(k==="replay"?!results().placement:k==="simulation"?!results().refinement||dirty&&index(dirty)<=index("refinement"):
      (firstMissing()&&i>index(firstMissing()))||(dirty&&i>index(dirty)));
    const symbol=state==="complete"?icon("check"):state==="running"?icon("loader","spin"):state==="error"?icon("alert"):i+1;
    const text=state==="complete"&&runTimes[k]?duration(runTimes[k]):cap(state);
    return `<button data-stage="${k}" ${stepList(k).length?'aria-expanded="'+(k===stage)+'" aria-controls="substages"':""} class="${state} ${k===stage?"active":""}" ${k===stage?'aria-current="step"':""} ${disabled?"disabled":""}><span class="stageMark">${symbol}</span><span class="stageName">${stageTitle(k)}<small>${text}</small></span></button>`;
  }).join("");
}
const duration=ms=>ms<1000?Math.round(ms)+" ms":(ms/1000).toFixed(1)+" s";
$("stages").onclick=ev=>{
  const k=ev.target.closest("button")?.dataset.stage;
  if(k)selectStage(k);
};
const previousResult=k=>results()[stages[index(k)-1]];
function controls(){
  const targets=effectiveTargets(),outputKey=JSON.stringify(targets);
  if($("designOutputs").dataset.targets!==outputKey){
    $("designOutputs").dataset.targets=outputKey;
    $("designOutputs").innerHTML=outputBadges(targets);
  }
  const status=currentStatus(stage),dirty=firstDirty(),done=!!results()[stage];
  showSubsteps();showElapsed();
  const editable=!running&&!loading&&(!dirty||index(dirty)>=index(stage));
  const allowed=editable&&(stage!=="planning"||targetsValid());
  const repin=stage==="floorplan"&&pinOnlyEdit();
  const steps=stepList(),i=stepIndex(subFocus),count=stepCount();
  const nextStep=steps[i+1]?.[0],stepDone=i>=0&&i<count;
  const next=workspaceStages[index(stage)+1];
  const edited=dirty&&index(stage)>=index(dirty);
  $("reset").disabled=!editable;
  $("run").disabled=!allowed;
  $("run").hidden=running;
  $("run").innerHTML=done?`${icon("reset")}Rerun ${stageTitle(stage)}`:`${icon("play")}Run ${stageTitle(stage)}`;
  if(i>=0)$("run").innerHTML=icon(stepDone?"reset":"play")+(stepDone?"Rerun ":"Run ")+stepTitle(subFocus);
  if(repin&&subFocus==="pins")$("run").innerHTML=icon("play")+(results().routing?"Apply pins and reroute":"Apply pins");
  if(stage==="export")$("run").innerHTML=icon("download")+"Export blueprint";
  $("next").hidden=running||(nextStep?!stepDone:!done||!next||edited);
  $("next").disabled=loading;
  $("run").classList.toggle("again",!$("next").hidden);
  $("next").innerHTML=nextStep?`Continue to ${stepTitle(nextStep)} ${icon("right")}`:next?`${results()[next]?"View":"Continue to"} ${stageTitle(next)} ${icon("right")}`:"";

  $("runAll").hidden=running||batchStages().length<2;
  $("runAll").innerHTML=icon("fast")+"Run through";
  $("runAll").disabled=!allowed;
  $("cancel").hidden=$("pause").hidden=!running;
  $("pause").disabled=halt||active==="export";
  $("pause").innerHTML=icon("pause")+(halt?"Pausing…":"Pause after stage");
  $("dirty").hidden=running||!edited;
  $("dirty").textContent=!edited?"":repin?"Machine positions stay fixed. Only connections and downstream results will update.":dirty==="planning"?
    "Live planning preview. Rerun to update the saved design.":"Rerun "+stageTitle(dirty)+" to save changes and update later stages.";
  $("warning").hidden=!lastError||errorStage!==stage;
  $("warning").textContent=lastError;
  $("badge").textContent=cap(status);
  $("badge").className=status;
  $("state").textContent=running?"Running":status==="error"?"Stopped":job?.state==="paused"?"Paused":cap(status);
  $("state").className=status;
  const checkpoint=done?stage:lastStep();
  $("save").hidden=!checkpoint||!job?.id;
  if(checkpoint){
    $("save").href="/api/designs/"+job.id+"/checkpoint/"+checkpoint;
    $("save").title="Download the completed "+stageTitle(checkpoint)+" checkpoint";
  }
  $("parent-version").hidden=job?.revisions?job.revisions.length<2:!job?.parent;
  $("parent-version").disabled=loading||running;
  $("save-as").hidden=!job?.id||!lastStep();
  $("save-as").disabled=loading||running;
  $("extend").hidden=!results().refinement;
  $("extend").disabled=loading||running;
  $("rename").disabled=loading||running||!!job?.planetParent;
  $("open").disabled=loading;
  $("library").disabled=running||loading;
  if(stage==="replay"){
    $("run").hidden=$("next").hidden=$("runAll").hidden=true;
    $("dirty").hidden=true;
  }
  if(stage==="simulation"){simulationControls();$("library").disabled=true;}
  if(stage==="replay")$("library").disabled=true;
  updateExplore();
}
$("parent-version").onclick=()=>{
  if(!job.revisions){if(job.parent)openJob(job.parent).catch(err=>notice(err.message));return;}
  const entries=job.revisions.map((d,i)=>{
    const label=d.id===job.id?" · Current":d.id===job.parent?" · Parent":i===0?" · Latest":"";
    return recentRow(d,"Revision "+(job.revisions.length-i)+label);
  });
  modal(name+" · Revision history",`<div id="revision-list" class="recent">${entries.join("")}</div>`,true);
  $("revision-list").querySelector(`[data-job="${job.id}"]`).disabled=true;
};
$("next").onclick=()=>{
  const step=stepList()[stepIndex(subFocus)+1];
  if(step)focusStep(step[0]);else selectStage(workspaceStages[index(stage)+1]);
};
$("settings").onsubmit=ev=>{
  ev.preventDefault();
  if(stage==="simulation")return runSimulation();
  if(stage==="replay")return;
  if(exploring&&selectedChunks.size)loadSelectedChunks();else if(subFocus)runStep(subFocus);else run(stage);
};
// Batches stop before the first interactive stage. Its settings and previews
// depend on the user's decisions at each preceding step.
function batchStages(){
  const choices=[];
  for(const key of stages.slice(index(stage))){
    if(stepList(key).length)break;
    choices.push(key);
  }
  return choices;
}
$("runAll").onclick=()=>{
  if(!$("settings").reportValidity())return;
  const choices=batchStages();
  const last=job?.state==="paused"&&choices.includes(job.until)?job.until:choices.at(-1);
  const picker=`<label class="control"><span class="caption">Stop after</span><select name="until">${choices.map(k=>`<option value="${k}" ${k===last?"selected":""}>${stageTitle(k)}</option>`).join("")}</select></label>`;
  const summary=Object.entries(effectiveTargets()).map(([k,v])=>row(resource(k),compactRate(v)+" "+unit(k))).join("");
  const schedule=onVulcanus()?row("Item transport",transportName()):row("Placement seed",options.placement.seed)+row("Candidates",options.placement.trials)+row("Refinement",cap(options.refinement.objective));
  formModal("Run from "+stageTitle(stage),picker+group(`<div class="card">${summary}${rule}${row("Planet",cap(planet()))}${schedule}</div>`)+help("The compiler saves a checkpoint at each completed stage. You can pause between stages."),"Start run",v=>{
    run(v.get("until"));
  });
};
function validationError(){
  const center=options.floorplan.center;
  if(center){
    if(!center.every(Number.isInteger))return "Set both factory center coordinates or unpin the center.";
    const m=results().map;
    if(m&&!knownTile(m,...center))return "Place the factory center on loaded land.";
  }
  for(const [key,xy] of [...Object.entries(options.floorplan.pins),...Object.entries(options.floorplan.inputPins)]){
    if(!xy.every(Number.isInteger))return "Set both coordinates for "+cap(key)+" or clear the pin.";
    if(results().map&&!knownTile(results().map,...xy))return "Place pins on loaded land.";
  }
  return "";
}
async function run(until,step="",expand=null){
  if(running||loading||!$("settings").reportValidity())return;
  if(!config.previewSteps||!config.blueprint&&(stage==="export"||resnap)){notice("Restart this Studio server to load the new export and step controls.");return;}
  const msg=validationError();
  if(msg&&index(stage)<=index("floorplan")&&index(until)>=index("floorplan")){notice(msg);return;}
  const {seed,world,worldName,generate,terrain}=options.map;
  const map={seed,surface:planet(),world:world||null,worldName:worldName||""};
  if(stage==="map"&&!expand&&!generate&&!world){
    if(terrain)map.terrain=terrain;
    else if(blankMap()&&results().map?.seed===map.seed)map.terrain=results().map;
  }
  const submitted=Object.fromEntries(stages.map(k=>[k,options[k]]));
  submitted.map=map;
  submitted.refinement={...options.refinement,aesthetic:!!options.refinement.cleanup};
  if(index(stage)<=index("floorplan")&&["auto","big"].includes(options.floorplan.drill))
    submitted.floorplan={...options.floorplan,drill:"mixed"};
  const requestData={name,stage,until,settings:submitted,parent:job?.id||job?.planetParent};
  if(generate&&stage==="map")requestData.generate=true;
  if(expand){
    requestData.expand=expand;
    requestData.settings=job.settings;
  }
  if(config.previewSteps[stage]?.includes(step))requestData.previewStep=step;
  if(resnap&&stage==="floorplan"&&step==="pins")requestData.resnap=true;
  submitted.export={verify:false};
  requestedStep=step;
  loading=true;lastError="";started=stage;controls();
  try{
    const response=await get("/api/designs",requestData);
    if(expand){
      const prior={job,options,runTimes};
      runTimes={...runTimes};
      job={...job,id:response.id,results:{...job.results},state:"running",until};
      loading=false;
      await follow(job.id,prior);
      return;
    }
    if(stage==="map"){clearExploration();cameraViews.delete("terrain");camera.ready=false;chosen=null;}
    pendingSettings.delete(job?.id||job?.design+"/"+planet());
    name=response.name||name;showWorkspace();
    if(index(stage)<=index("floorplan")){
      cameraViews.delete("factory");cameraViews.delete("mines");
    }
    const keep=Object.fromEntries(Object.entries(results()).filter(([k])=>index(k)<index(stage)));
    runTimes=Object.fromEntries(Object.entries(runTimes).filter(([k])=>index(k)<index(stage)));
    options.floorplan=submitted.floorplan;resnap=false;
    job={id:response.id,name,results:keep,settings:clone(options),state:"running",until};
    window.history.replaceState(null,"","#design/"+job.id);
    loading=false;
    await follow(job.id);
  }catch(err){
    lastError=err.message;errorStage=stage;loading=false;running=false;controls();drawStages();log(err.message);
  }
}
function setOptions(settings){
  options=clone(defaults);
  for(const k of stages)Object.assign(options[k],clone(settings?.[k]||{}));
  options.floorplan.center??=options.planning.center??null;
  delete options.planning.center;
  options.floorplan.pins??={};options.floorplan.inputPins??={};
  options.planning.inputs??={};options.planning.macros??=[];
}
async function openJob(id){
  if(!/^[0-9a-f]{32}$/i.test(id))throw new Error("Invalid design ID");
  const loaded=await get("/api/designs/"+id);
  reset();
  job=loaded;runTimes=Object.fromEntries(Object.entries(job.times||{}).map(([k,v])=>[k,v*1000]));name=job.name||config.nextName;setOptions(job.settings);
  window.history.replaceState(null,"","#design/"+id);
  showWorkspace();
  const k=firstMissing()==="synthesis"&&results().floorplan?"synthesis":lastStep()||"map";
  if(job.state==="running"){started=firstMissing()||k;await follow(id);return;}
  if(job.preview&&job.previewStep&&stepList(firstMissing()).length){
    for(const [kind,data] of job.preview)receive(kind,data);
    selectStage(firstMissing());focusStep(job.previewStep);return;
  }
  if(job.state==="error"){
    lastError=job.message||"This stage stopped before completion.";
    errorStage=firstMissing()||k;
  }
  log(job.message||("Opened "+stageTitle(k)+" checkpoint"));
  selectStage(job.state==="error"||job.state==="paused"?firstMissing()||k:k);
}
async function command(action){
  if(!job?.id||!running)return;
  try{
    await get("/api/designs/"+job.id+"/"+action,{});
    if(action==="pause"){halt=true;controls();log("Pausing after "+stageTitle(active));}
    else log("Cancel requested");
  }catch(err){notice(err.message);}
}
$("pause").onclick=()=>command("pause");
$("cancel").onclick=()=>command("cancel");
function receive(kind,data){
  if(kind==="start"){
    active=data.stage;stageTime=performance.now();substate={};
    if(active==="planning"){
      estimateData=null;progress.planning={recipes:[],demand:{},dependencies:{},rows:[]};
    }
    if(active==="synthesis")progress.synthesis={recipes:[],cells:[]};
    if(active==="floorplan")progress.floorplan={patches:[]};
    if(["placement","routing","refinement"].includes(active)){
      const prev=previousResult(active);
      trace=prev?.trace?clone(prev.trace):null;
      progress[active]={trace,estimate:prev?.estimate,regions:prev?.regions,stats:prev?.stats||{},trials:[]};
    }
    log("Running "+stageTitle(active));selectStage(active);return;
  }
  if(kind==="substage"){
    substate[data.id]=data.state;
    if(data.state==="running"&&stepIndex(data.id)>=0){
      subFocus=data.id;
      layer=stepLayer(data.id);
      renderSettings();renderLayers();scheduleProgress();
    }
    showSubsteps();
    const label=substeps[active]?.find(([id])=>id===data.id)?.[1];
    if(label)log(label+(data.state==="complete"?" finished":"…"));
    return;
  }
  if(kind==="refinement_stats"){progress.refinement.refinement=data;scheduleProgress();return;}
  if(kind==="window"){
    Object.assign(progress.floorplan,data);
    if(data.requestedCenter)log("Center adjusted to "+data.center.join(", ")+" to clear "+data.shiftReason);
    scheduleProgress();return;
  }
  if(kind==="verification"){log(data.passed?"All planned rates met":"Measured output below target");return;}
  if(kind==="result"){
    job.results[data.stage]=data.result;
    delete progress[data.stage];
    runTimes[data.stage]=data.seconds==null?performance.now()-stageTime:data.seconds*1000;
    log(stageTitle(data.stage)+" finished in "+duration(runTimes[data.stage]));
    if(data.stage==="floorplan"&&stats.patches?.length)job.results.floorplan.fullPatches=stats.patches;
    if(data.stage==="planning"){
      estimateData=data.result;
      pruneOutputPins(Object.keys(effectiveTargets()));
    }
    if(data.stage==="synthesis"){
      if(data.result.cells?.length){
        selectedCell=0;layer="Cells";$("cell-search").value="";renderLayers();
      }
      const names=Object.keys(data.result.inputs||options.planning.inputs);
      for(const key of Object.keys(options.floorplan.inputPins))if(!names.includes(key))delete options.floorplan.inputPins[key];
    }
    if(data.result?.trace){trace=data.result.trace;resetScene();}
    drawStages();controls();redraw(data.stage==="planning"&&layer==="Flow");inspect();return;
  }
  if(kind==="stage"){log(data);return;}
  if(kind==="end"){
    const report=results().export?.verification;
    if(report&&active==="export"&&data.state==="complete")log(report.passed?"Export complete · all planned rates met":"Export complete · production test missed target");
    else log(data.message||cap(data.state));
    return;
  }
  if(kind==="dependency"){
    progress.planning.dependencies[data.key]=data.inputs;
    log("Resolving "+clean(data.key));
  }
  if(kind==="recipe"){
    progress.planning.recipes.push(data);
    log(`Sized ${clean(data.key)} · ${fmt(data.machines)} machines`);
  }
  if(kind==="row"){
    progress.planning.rows.push(data);
    log("Mapped "+clean(data.key)+" · "+fmt(data.rate)+" / min");
  }
  if(kind==="demand"){
    progress.planning.demand=data;showDemand();
  }
  if(kind==="cell"){
    progress.synthesis.cells.push(data);
    if(layer==="Cells")renderCells();
    log("Generated "+clean(data.recipe)+" · "+data.width+" × "+data.height+" tiles");
  }
  if(kind==="synthesized"){
    progress.synthesis.recipes.push(data);
    log("Mapped "+clean(data.recipe)+" · "+fmt(data.count)+" "+clean(data.building));
  }
  if(kind==="shortages"){
    progress.floorplan.shortages=data;
    log("Insufficient free deposits · "+data.map(r=>cap(r.key)).join(", "));
    scheduleProgress();return;
  }
  if(kind==="patch"){
    stats.patches??=[];
    const match=stats.patches.findIndex(p=>p.id===data.id);
    if(match<0)stats.patches.push(data);else stats.patches[match]=data;
    progress.floorplan.patches=stats.patches;
    log(`${clean(data.key)} · ${fmt(data.mixedCapacity??data.capacity)} / min`);
  }
  if(kind==="extraction"){progress.floorplan={...data,fullPatches:stats.patches};log("Selected extraction rows");}
  if(kind==="oil"){progress.floorplan.oil=data;log("Found "+fmt(data.wells.length)+" clear pumpjack sites");}
  const current=progress[active];
  if(kind==="candidate"){
    if(current){current.candidate=(current.candidate||0)+1;current.seed=data.seed;}
    substate={};showSubsteps();
    log(stageTitle(active)+" · seed "+data.seed);
  }
  if(kind==="trial"&&current){current.trials.push(data);log(data.reason||data.rejected||"Candidate complete");}
  if(kind==="floorplan"&&current){
    current.trace=trace=data;resetScene();
    log((active==="placement"?"Annealing ":"Loaded ")+data.keys.length+" blocks");
  }
  if(kind==="sample"&&trace){
    trace.annealing??=[];trace.annealing.push(data);
    log(`Annealing · ${fmt(data.step)} / ${fmt(trace.iterations)} · best ${fmt(data.best)}`);
  }
  if(kind==="resources"&&trace)trace.resources=data;
  if(kind==="collectors"&&trace){
    trace.collectors=data.collectors;trace.resources=data.resources;
    if(data.anchors)trace.anchors=data.anchors;
    resetScene();log("Selected extraction sites during placement");
  }
  if(kind==="nets"&&trace){trace.nets??=[];trace.nets.splice(0,trace.nets.length,...data);}
  if(kind==="estimate"&&current){current.estimate=data;log("Estimated "+fmt(data.congested)+" congested regions");}
  if(kind==="repairs"&&current){current.repairs=data;log("Local repairs · "+data.length);}
  if(kind==="geometry"&&trace){trace.wires=data.wires;current.regions=data.regions;current.finished=true;}
  if(kind==="actual"&&current)current.routing={...current.routing,actual:data};
  if(kind==="event"&&trace){
    trace.events.push(data);
    if(data.kind==="place")log("Placement "+fmt(data.step)+" · cost "+fmt(data.score));
    else if(data.kind==="block")log("Placed "+clean(data.key));
    else if(data.kind==="conflicts")log("Round "+data.round+" · "+fmt(data.conflicts.length)+" contested tiles");
    else if(data.net!=null)log(cap(data.kind)+" · "+clean(trace.nets?.[data.net]?.item||"belt"));
    else log(cap(data.kind));
  }
  scheduleProgress();
}
async function follow(id,priorMap=null){
  connection?.abort();
  const controller=connection=new AbortController();
  running=true;halt=false;active=started;progress={};stats={};substate={};stageTime=performance.now();
  clearTimeout(estimateTimer);estimateTicket++;estimatePending=false;estimateError="";
  selectStage(active);log("Starting compiler");
  try{
    const response=await request("/api/designs/"+id+"/events",null,controller.signal);
    const reader=response.body.getReader(),decoder=new TextDecoder();
    let text="";
    while(true){
      const {done,value}=await reader.read();
      if(done)break;
      if(connection!==controller)return;
      text+=decoder.decode(value,{stream:true});
      const lines=text.split("\n");text=lines.pop();
      for(const line of lines)if(line.trim())receive(...JSON.parse(line));
    }
    if(text.trim())receive(...JSON.parse(text));
    const data=await get("/api/designs/"+id);
    if(connection!==controller)return;
    if(priorMap){
      if(data.state!=="complete"||!data.results?.map)throw new Error(data.message||"Could not load those chunks.");
      job=data;running=false;halt=false;
      window.history.replaceState(null,"","#design/"+id);
      log("Loaded "+fmt(selectedChunks.size)+(selectedChunks.size===1?" more chunk":" more chunks")+" on "+cap(planet()));
      selectedChunks.clear();
      runTimes=Object.fromEntries(Object.entries(job.times||{}).map(([k,v])=>[k,v*1000]));
      cameraViews.delete("terrain");
      selectStage("map");refresh().catch(()=>{});return;
    }
    job=data;setOptions(data.settings);
    if(job.results.floorplan&&stats.patches?.length)job.results.floorplan.fullPatches=stats.patches;
    if(job.state==="error"){
      lastError=job.message||"The compiler could not complete this stage.";
      errorStage=active;
    }
    running=false;halt=false;
    if(!job.preview)substate={};
    runTimes=Object.fromEntries(Object.entries(job.times||{}).map(([k,v])=>[k,v*1000]));
    const next=job.state==="complete"?lastStep():firstMissing();
    selectStage(next||active||"map");
    if(job.preview)focusStep(job.previewStep);
    else if(job.state==="complete"&&requestedStep==="pins"&&results().placement){
      selectStage("floorplan");focusStep("pins");
    }
    else if(job.state==="complete"&&stage===started&&requestedStep)focusStep(requestedStep);
    else if(layer==="Power"&&stage==="refinement"){layer="Layout";renderLayers();redraw();inspect();}
    requestedStep="";
    refresh().catch(()=>{});
  }catch(err){
    if(controller.signal.aborted)return;
    if(priorMap){
      ({job,options,runTimes}=priorMap);running=false;halt=false;
      lastError=err.message;errorStage="map";progress={};log(lastError);selectStage("map");return;
    }
    running=false;lastError=err.message+" Reopen the design to reconnect.";errorStage=active;
    drawStages();controls();log(lastError);
  }
}
let progressFrame;
function scheduleProgress(){
  if(progressFrame)return;
  progressFrame=requestAnimationFrame(()=>{
    progressFrame=0;
    if(running){redraw(false);inspect();}
  });
}

const layerSets={
  simulation:["Delivery","Simulation"],replay:["Replay"],
  map:["Map"],planning:["Flow","Map"],synthesis:["Flow","Cells","Library"],floorplan:["Map","Mixed","Electric"],
  placement:["Layout","Connections","Mines","Congestion","Power"],routing:["Layout","Congestion","Power"],
  refinement:["Layout","Power","Congestion"],export:["Layout","Power","Congestion"]
};
function availableLayers(){
  if(stage==="simulation"&&simulationId===job?.id&&simulationData?.samples?.length&&!simulationData.samples[0].produced)return ["Delivery"];
  if(stage==="replay"||stage==="simulation")return [...layerSets[stage]];
  if(stage==="floorplan"&&(subFocus!=="discovery"||blankMap()||onVulcanus()))return ["Map"];
  if(onVulcanus()&&index(stage)>=index("placement"))return index(stage)>=index("refinement")&&results().refinement?["Layout","Power"]:["Layout"];
  return [...layerSets[stage]];
}
let heatMode="actual";
const widthLabel=k=>k==="Simulation"?"Produced":k==="Delivery"?"Delivered":k==="Library"?"Cell library":stage==="floorplan"?({Map:"Proposed",Mixed:"Mixed max",Electric:"Electric max"})[k]:k==="Cells"?"Mapped rows":stage==="planning"&&k==="Map"?"Site map":k;
let selectedRecipe="";
function selectStage(k){
  if(stage==="simulation"&&k!=="simulation")pauseSimulationView();
  if(k!=="map")clearExploration();
  stopReplay();subFocus="";
  if(layer==="Replay"||layer==="Render")layer="";
  const same=k===stage&&layer&&layer!=="Library";
  stage=k;
  if(stepList(k).length){
    const count=stepCount();
    subFocus=running&&requestedStep&&started===stage?requestedStep:stepList()[Math.max(0,count-1)][0];
  }
  if(!same){
    if(!(index(stage)>=index("placement")&&layerSets[k].includes(layer)))layer=layerSets[k][0];
    if(stage==="synthesis"&&results().synthesis?.cells?.length)layer="Cells";
    chosen=null;selectedRecipe="";
  }
  if(subFocus)layer=stepLayer(subFocus);
  pin=null;hover=null;
  trace=activeResult(k)?.trace||previousResult(k)?.trace||activeResult("refinement")?.trace||null;
  if(stage==="replay"){
    trace=displayedPlacement()?.trace;
    if(!trace?.events?.length){notice("Complete placement to replay the factory.");return selectStage("placement");}
    resetScene();startReplay();
  }
  if(!running&&stage==="planning"){
    if(!results().planning||firstDirty()==="planning")estimate();
    else{estimateData=results().planning;estimateError="";}
  }
  $("inspector").scrollTop=0;
  drawStages();controls();renderSettings();renderLayers();resetScene();redraw(!!subFocus&&!running);inspect();
  if(stage==="simulation")openSimulation();
  const selected=$("stages").querySelector(".active");
  if(selected&&$("stages").scrollWidth>$("stages").clientWidth)
    $("stages").scrollLeft=selected.offsetLeft-$("stages").offsetLeft-30;
}
function renderLayers(){
  $("simulation-chart").hidden=stage!=="simulation";
  $("viewport").classList.toggle("simulating",stage==="simulation");
  $("zoomControls").hidden=stage==="simulation";
  const views=availableLayers();
  if(layer==="Library"&&stage!=="synthesis")views.push("Library");
  if(!running&&["refinement","export"].includes(stage)&&results().refinement)views.push("Render");
  if(!views.includes(layer))layer=views[0];
  $("replay-tools").hidden=layer!=="Replay";
  $("render-tools").hidden=layer!=="Render";
  if(layer!=="Replay")stopReplay();
  if(layer==="Render")loadArtwork();
  $("layers").innerHTML=views.map(k=>`<button data-layer="${k}" class="${k===layer?"on":""}">${widthLabel(k)}</button>`).join("");
  $("layers").hidden=views.length<2;
  updateExplore();
  $("cell-title").hidden=$("cell-browser").hidden=!cellView();
  $("cell-catalogs").hidden=layer!=="Library";
  if(cellView())renderCells();
  if(layer==="Library"&&!catalogs&&!libraryLoading)loadCatalogs();
  updateHeatTools();
  $("site-fit").hidden=cellView()||index(stage)<index("placement");
}
$("layers").onclick=ev=>{
  const to=ev.target.closest("[data-layer]")?.dataset.layer;
  if(!to)return;
  if(to==="Library"){openCells();return;}
  if(cellView()||to==="Cells")$("cell-search").value="";
  layer=to;showSubsteps();if(stage!=="floorplan")chosen=null;
  if(layer!=="Map"&&pin){pin=null;renderSettings();}
  renderLayers();redraw();inspect();
};
const planning=()=>onVulcanus()&&!["map","planning"].includes(stage)&&results().synthesis?.flow||
  estimateData||activeResult("planning");
function effectiveTargets(){
  const targets={...options.planning.targets};
  for(const [key,extra] of Object.entries(planning()?.macroOutputs||{}))targets[key]=(targets[key]||0)+extra;
  return targets;
}
const cells=()=>activeResult("synthesis")?.cells||[];
let selectedCell=0,catalogs=null,selectedCatalog=0,libraryCell=0,libraryLoading=false,libraryError="";
const cellView=()=>layer==="Cells"||layer==="Library";
const library=()=>catalogs?.[selectedCatalog];
const cell=()=>layer==="Library"?library()?.cells[libraryCell]:cells()[selectedCell];
async function loadCatalogs(){
  libraryLoading=true;libraryError="";
  try{
    catalogs=await get("/api/cells");
    selectedCatalog=libraryCell=0;
  }catch(err){libraryError=err.message;}
  finally{
    libraryLoading=false;
    if(layer==="Library"){renderCells();redraw(true);inspect();}
  }
}
function openCells(){
  if(!config.previewSteps){notice("Restart the studio server to load the cell library.");return;}
  if(pin){pin=null;renderSettings();}
  $("cell-search").value="";$("inspector").scrollTop=0;
  clearExploration();layer="Library";controls();renderLayers();redraw();inspect();
}
$("library").onclick=openCells;
$("cell-catalogs").onclick=e=>{
  const btn=e.target.closest("button");if(!btn)return;
  selectedCatalog=Number(btn.dataset.catalog);libraryCell=0;
  $("cell-search").value="";$("cell-rows").scrollTop=$("inspector").scrollTop=0;
  renderCells();redraw(true);inspect();
};
function cellEquipment(c){
  const buildings=c.buildings||{};
  if(Object.keys(buildings).length)return buildings;
  const counts={};
  for(const [key] of c.entities)if(machineColors[key]||key==="beacon")counts[key]=(counts[key]||0)+1;
  return counts;
}
function cellDescription(c){
  const equipment=Object.entries(cellEquipment(c)).filter(([key])=>key!=="beacon");
  return equipment.map(([k,n])=>fmt(n)+" × "+clean(k)).join(", ")||fmt(c.machines)+" × "+clean(c.machine);
}
function renderCells(){
  const browsing=layer==="Library",source=library(),all=browsing?(source?.cells||[]):cells();
  if(browsing){
    $("cell-catalogs").innerHTML=(catalogs||[]).map((lib,i)=>
      `<button data-catalog="${i}" aria-pressed="${i===selectedCatalog}">${esc(cap(lib.name))}<span>${lib.cells.length}</span></button>`).join("");
    $("cell-catalogs").querySelector("[aria-pressed=true]")?.scrollIntoView({block:"nearest",inline:"nearest"});
  }
  const query=$("cell-search").value.trim().toLowerCase().replaceAll("-"," ");
  const list=all.map((c,i)=>({c,i})).filter(({c})=>
    [c.recipe,c.machine,c.kind,c.id,...(c.recipes||[]),...Object.keys(c.buildings||{}),...Object.keys(c.inputs||{}),...Object.keys(c.outputs||{})]
      .some(v=>v&&v.toLowerCase().replaceAll("-"," ").includes(query)));
  if(browsing&&!list.some(({i})=>i===libraryCell))libraryCell=list[0]?.i??-1;
  $("cell-count").textContent=String(list.length);
  $("cell-heading").textContent=browsing?(source?.templates?"Row templates":"Discovered cells"):"Mapped rows";
  $("cell-browser").classList.toggle("single",all.length===1);
  $("cell-rows").innerHTML=list.length?
    `<div class="cell-head"><span>${browsing?"Cell":"Recipe"}</span><span>Equipment</span><span>Tiles</span><span>${browsing?"Entities":"/ min"}</span></div>`+
    list.map(({c,i})=>`<button data-cell="${i}" aria-pressed="${c===cell()}" title="${esc(c.id)}">
        ${browsing?`<span class="rowIcon">${image(c.recipe)}${esc(cap(c.id))}</span>`:resource(c.recipe)}
        <span title="${esc(cellDescription(c))}">${esc(cellDescription(c))}</span>
        <span>${fmt(c.width)} × ${fmt(c.height)}</span><span>${browsing?fmt(c.entities.length):compactRate(c.rate)+(c.kind==="refinery"?" crafts":"")}</span></button>`).join("") :
    `<div class="emptyRow">${all.length?"No cells match this filter.":browsing?esc(libraryError||"Loading libraries…"):"No mapped rows yet."}</div>`;
  const c=cell();
  $("cell-title").innerHTML=c?`${resource(c.recipe)}<span class="spacer"></span><span class="detail">${esc(cap(c.id))} · ${fmt(c.width)} × ${fmt(c.height)} tiles</span>`:"";
}
$("cell-search").oninput=()=>{renderCells();redraw(true);inspect();};
$("cell-rows").onclick=e=>{
  const btn=e.target.closest("button");if(!btn)return;
  if(layer==="Library")libraryCell=Number(btn.dataset.cell);else selectedCell=Number(btn.dataset.cell);
  $("inspector").scrollTop=0;
  renderCells();redraw(true);inspect();
};
function libraryInfo(){
  const source=library(),c=cell();
  if(!source)return detail(esc(libraryError||"Loading available cell libraries…"));
  let html=`<h3>${esc(cap(source.name))}</h3>`+row("Profile",esc(cap(source.profile)))+
    row("Available cells",fmt(source.cells.length));
  if(source.viewer)html+=`<a class="catalog-link" href="${esc(source.viewer)}" target="_blank" rel="noopener">${icon("external")}Catalog &amp; blueprints</a>`;
  if(!c)return html;
  html+=rule+`<h3>${esc(cap(c.id))}</h3>`+row("Footprint",fmt(c.width)+" × "+fmt(c.height))+
    row("Entities",fmt(c.entities.length))+inventory(cellEquipment(c))+inventory(c.modules);
  if(source.templates)html+=help("Example loadout with default research. The compiler sizes each row for your order.");
  if(c.recipes?.length)html+=group(`<h3>${source.templates?"Recipes using this layout":"Recipes"}</h3>
    <div class="catalog-recipes">${c.recipes.map(k=>`<span title="${esc(cap(k))}">${image(k)}</span>`).join("")}</div>`);
  return html+rule+`<h3>${source.templates?"Example inputs":"Inputs"} / min</h3>`+inventory(c.inputs)+
    rule+`<h3>${source.templates?"Example outputs":"Outputs"} / min</h3>`+inventory(c.outputs);
}
function synthesisInfo(){
  const data=activeResult("synthesis"),records=data?.recipes||[],c=layer==="Cells"&&cell();
  if(data?.legacy)return detail("This design predates separate synthesis. Run Synthesis to create its equipment report and mapped rows.");
  if(!data)return detail("Run Synthesis to size the production buildings, assign modules and map production rows.")+
    rule+"<h3>Planned recipes / min</h3>"+itemGrid((planning()?.recipes||[]).map(r=>
      `<button data-equip="open" data-value="${esc(r.key)}" title="Edit ${esc(cap(r.key))}">${resource(r.key)}<b>${compactRate(r.rate)}</b></button>`).join(""));
  const count=obj=>Object.values(obj||{}).reduce((a,b)=>a+b,0);
  const beacons=data.buildings?.beacon??records.reduce((n,r)=>n+r.beacons,0);
  const counts=data.buildings?count(data.buildings)-beacons:records.reduce((n,r)=>n+r.count,0);
  let html=(firstDirty()==="synthesis"?help("Showing the last synthesis. Rerun to apply these constraints.")+rule:"")+
    statsGrid([["Machines",fmt(counts)],["Beacons",fmt(beacons)],["Modules",fmt(count(data.modules))],["Cells",fmt(cells().length)]]);
  if(c){
    html+=`<h3>${resource(c.recipe)}</h3>`+row("Cell",esc(c.id))+
      inventory(cellEquipment(c))+row("Entities",fmt(c.entities.length))+
      (c.kind==="refinery"?row("Crafts / min",compactRate(c.rate)):"")+
      (Object.keys(c.inputs||{}).length?group("<h3>Cell inputs / min</h3>"+inventory(c.inputs)):"")+
      (Object.keys(c.outputs||{}).length?group("<h3>Cell outputs / min</h3>"+inventory(c.outputs)):row("Output / min",compactRate(c.rate)))+rule;
  }
  html+="<h3>Buildings</h3>"+inventory(data.buildings)+rule+"<h3>Modules</h3>"+(inventory(data.modules)||detail("No modules assigned."));
  if(data.effective)html+=row("Beacon layout",esc(cap(data.effective.beacons)))+
    (data.policy?.template!=null?row("Factory modules","Fixed slots"):
    row("Speed limit",data.effective.speed?resource(data.effective.speed):"Off")+row("Productivity limit",data.effective.productivity?resource(data.effective.productivity):"Off"));
  if(data.flow)html+=rule+"<h3>Local inputs / min</h3>"+inventory(data.flow.demand)+shipmentRates();
  html+=rule+"<h3>Recipe assignments</h3>";
  for(const r of records){
    const product=onVulcanus()?planning()?.recipes?.find(item=>item.recipe===r.recipe)?.key||r.recipe:r.recipe;
    html+=`<details class="assignment"><summary>${resource(product)}${r.custom?'<small>Custom</small>':""}<b>${fmt(r.count)} × ${image(r.building)}</b></summary>`+
      row("Crafts / min",compactRate(r.crafts))+row("Beacons",fmt(r.beacons))+inventory(r.modules)+
      equipmentUI.button("open",product,"Edit "+cap(product),icon("edit")+"Edit in Flow")+"</details>";
  }
  if(data.technologies?.length)html+=rule+`<details><summary>${data.technologies.length} required technologies</summary>${data.technologies.map(k=>help(esc(cap(k)))).join("")}</details>`;
  return html;
}
function physical(){
  if(stage==="replay")return displayedPlacement();
  return activeResult(stage)?.trace?activeResult(stage):previousResult(stage)?.trace?previousResult(stage):activeResult("refinement");
}
function placementProgress(samples,v){
  const last=samples.at(-1),done=!!results().placement&&!running;
  const total=trace?.iterations||options.placement.iterations;
  const trial=v?.candidate||1,candidates=options.placement.trials;
  const title=candidates>1?"Placing candidate "+trial+" of "+candidates:"Placing production rows";
  const progress=done?1:((trial-1)+(last?.step||0)/total)/candidates;
  return progressMeter(done?"Placement complete":title,progress,1,done?"Selected seed "+v.seed:fmt(last?.step||0)+" / "+fmt(total)+" proposals")+
    (last?.proposed?row("Moves accepted",fmt(100*last.accepted/last.proposed)+"%"):"")+rule;
}
function routingProgress(parts,v){
  const summary=v?.routing,done=!!results().routing&&!running;
  const routed=parts.routes.size+parts.groups,total=trace?.nets?.length||v?.stats?.nets||0;
  const count=done?summary?.remaining_conflicts:parts.round?parts.conflicts.length:null;
  const round=summary?.rounds??parts.round, negotiating=!done&&parts.conflicts.length>0;
  const meter=done?progressMeter("Routing complete",1,1,fmt(v?.stats?.nets??routed)+" connections"):
    negotiating?progressMeter("Resolving conflicts",round,options.routing.retries+1,"Round "+round+" of "+(options.routing.retries+1)+" allowed"):
      progressMeter("Tracing connections",routed,total,fmt(routed)+(total?" / "+fmt(total):"")+" routed");
  if(onVulcanus())return meter+rule;
  const measured=parts.routes.size?pressure(parts,v):null;
  const current=measured||v?.estimate;
  return meter+rule+"<h3>"+(measured?"Live congestion":"Predicted congestion")+"</h3>"+
    statsGrid([["Conflicts left",fmt(count)],["Round",fmt(round||0)],["Overloaded regions",fmt(current?.hot??current?.congested)],["Peak demand",current?.peak!=null?fmt(current.peak,2)+"×":"—"]])+
    (summary?.initial_conflicts!=null?row("First pass conflicts",fmt(summary.initial_conflicts)):"")+
    (parts.historic.length?row("Total conflict claims",fmt(parts.historic.length)):"")+rule;
}
function curve(samples){
  if(!samples?.length)return help("The curve appears as the annealer samples placements.");
  if(samples.at(-1).reason==="fixed")return help("Production rows stayed fixed while the compiler reconnected the interface pins.");
  if(samples.at(-1).reason==="fluid")return help("This order only needs fluid equipment and pipes. No item rows require annealing.");
  const end=samples.at(-1);
  const hi=Math.max(...samples.map(p=>p.current)),lo=end.best;
  const x=v=>3+244*v/Math.max(1,end.step), y=v=>6+78*(hi-v)/Math.max(hi-lo,.01);
  const path=key=>samples.map(p=>x(p.step)+","+y(p[key])).join(" ");
  return `<svg viewBox="0 0 250 92" class="curve" aria-label="Current and best placement cost">
    <path d="M3 8H247M3 45H247M3 84H247" stroke="#303b48"/>
    <polyline points="${path("current")}" fill="none" stroke="#739fd3" stroke-width="1.5"/>
    <polyline points="${path("best")}" fill="none" stroke="#ffb35a" stroke-width="2"/>
    <circle cx="${x(end.step)}" cy="${y(end.best)}" r="3" fill="#ffb35a"/></svg>
    <div class="between detail"><span class="orange">Best ${fmt(end.best)}</span><span style="color:var(--blue)">Current ${fmt(end.current)}</span></div>`+

    row("Temperature",fmt(end.temperature,2))+
    row("Cost reduction",samples[0].best?fmt((1-end.best/samples[0].best)*100,2)+"%":"—")+
    (end.reason&&end.reason!=="search"?row("Stop condition",cap(end.reason)):"");
}
function estimateRows(a){
  if(!a)return help("Run placement for a congestion estimate.");
  const change=a.feedback;
  const relative=(k,d=0)=>(change?.accepted?fmt(change.before[k],d)+" → ":"")+fmt(a[k],d);
  const status=change?.accepted?"Repacked to reduce congestion":change?.regions?"Kept original placement":"No contested routes";
  return (change?help(status):"")+row("Peak demand",relative("peak",2)+"×")+row("Overloaded regions",relative("congested"))+
    (a.probed!=null?row("Detailed probes",fmt(a.probed)+" / "+fmt(a.nets))+row("Projected conflicts",relative("contested")):"")+
    row("Blocked belt pins",fmt(a.blocked_pins?.length))+row("Uncovered loads",fmt(a.blocked_power?.length))+
    row("Tight power sites",fmt(a.tight_power))+(a.issues||[]).map(msg=>help(esc(msg))).join("");
}
function mineLayout(){
  const plan=activeResult("floorplan");
  if(layer!=="Mines"||!trace)return plan;
  const v=physical();
  const mine=v?.extraction||{};
  const placed={...plan,...mine};
  placed.pumpjacks=(trace.resources||[]).filter(site=>site.key==="crude-oil").map(s=>[s.x,s.y,s.capacity]);
  const entities=trace.collectors||[];
  const drills=entities.filter(p=>p[0].endsWith("mining-drill"));
  const asTile=p=>[Math.floor(p[1]),Math.floor(p[2]),p[5]];
  placed.drills=drills.map(p=>[...asTile(p),p[3]]);
  placed.belts=entities.filter(p=>p[0].includes("belt")||p[0].endsWith("splitter")).map(asTile);
  if(!placed.drill){
    placed.drillSize=drills[0]?.[3]||5;
    placed.drill=placed.drillSize===3?"electric":"big";
  }
  const rows=trace.resources?.filter(r=>r.patch)||[];
  if(rows.length){
    placed.patches=(placed.patches||[]).map(p=>{
      const sites=rows.filter(row=>row.patch===p.id);
      const sum=k=>sites.reduce((n,row)=>n+(row[k]||0),0);
      return {...p,selectedDrills:sum("drills"),selectedCapacity:sum("capacity"),selectedCost:sum("cost"),demand:sum("demand")};
    });
    placed.selectedCost=rows.reduce((n,row)=>n+(row.cost||0),0);
  }
  return placed;
}
function drillMode(plan){
  const kind=({Electric:"electric",Mixed:"mixed"})[layer]||plan?.drill||options.floorplan.drill;
  return kind==="auto"?"mixed":kind;
}
function extractionStats(extraction){
  if(!extraction?.movedCollectors)return "";
  return row("Mining rows moved",fmt(extraction.movedCollectors.length))+
    (extraction.travelBefore!=null?row("Est. feeder travel",fmt(extraction.travelBefore,0)+" → "+fmt(extraction.travelAfter,0)):"");
}
function refinementDetails(report){
  const {removed,aligned,downgraded,downgrades=[],power:p,turnsSaved}=report;
  const describe=({machine,modules={}})=>[cap(machine),...Object.entries(modules).map(([k,n])=>n+" × "+cap(k))].join(" + ");
  const hardware=({machine,modules={}})=>`<span class="loadout" title="${esc(describe({machine,modules}))}">${image(machine)}${Object.entries(modules).map(([k,n])=>image(k)+fmt(n)).join("")}</span>`;
  const changes=downgrades.map(d=>`<div class="substitution"><span>${image(d.recipe)} <b>×${fmt(d.count)}</b></span>
    <span>${hardware(d.before)} ${icon("right")} ${hardware(d.after)}</span></div>`).join("");
  const selected=job?.settings?.refinement||options.refinement;
  const metrics="<h3>Connection cleanup</h3>"+(selected.cleanup||selected.aesthetic?
    statsGrid([["Belts removed",fmt(report.beltsRemoved??removed)],["Pipes removed",fmt(report.pipesRemoved??0)],
      ["Belts aligned",fmt(report.beltsAligned??aligned)],["Pipes aligned",fmt(report.pipesAligned??0)]])+
    row("Turns removed",fmt(turnsSaved??0)):help("Skipped"))+rule+
    "<h3>Equipment</h3>"+(selected.downgrade?row("Downgraded",fmt(downgraded)):help("Skipped"));
  const list=changes?`<details class="changes" open><summary>Equipment changes by recipe</summary>${changes}</details>`:
    selected.downgrade&&!downgraded&&p?help("No cheaper eligible equipment met the required rates."):"";
  const kw=q=>q>=1000?fmt(q/1000,2)+" MW":fmt(q,2)+" kW";
  const power=p?`<h3>Power · ${p.panels?"Solar + storage":"External supply"}</h3>`+row("Wired poles",fmt(p.poles))+row("Estimated load",kw(p.loadKW))+
    (p.panels?row(resource("solar-panel"),fmt(p.panels))+row(resource("accumulator"),fmt(p.accumulators))+
     row("Average / peak",kw(p.averageKW??p.peakKW*.7)+" / "+kw(p.peakKW))+(p.storageMJ!=null?row("Stored energy",fmt(p.storageMJ)+" MJ"):""):"")+rule:"";
  if(stage!=="refinement")return power;
  return metrics+list+rule+power;
}
function siteInfo(fl){
  const b=previewWindow(fl);
  let html=b?statsGrid([["Width",fmt(b.width)],["Height",fmt(b.height)],["Area",fmt(b.width*b.height)+" tiles"],["Center",esc(fl.center?.join(", ")||"Auto")]]):"";
  if(fl?.territoryOverlap)html+=help("Part of this site enters demolisher territory. Clear it before building.");
  if(subFocus==="discovery"){
    const deposits=Object.entries(results().map?.resources||{});
    html+=extractors(fl?.extraction);
    if(deposits.length)html+=rule+"<h3>Resource tiles</h3>"+resourceList(results().map);
    else html+=help("Connect the local supplies at the factory boundary.");
  }
  if(subFocus==="pins")html+=terminalInfo(fl);
  return html||help("Run this step to inspect the site.");
}
function terminalInfo(fl){
  let html="";
  for(const [kind,title] of [["inputPins","Input pins"],["pins","Output pins"]]){
    const points=Object.entries(fl?.[kind]||{});
    if(points.length)html+=rule+`<h3>${title}</h3>`+points.map(([key,xy])=>
      `<button class="jump" data-point="${esc(xy.join(","))}">${resource(key)}<b>${esc(xy.join(", "))}</b></button>`).join("");
  }
  return html;
}
function resourceList(m){
  const used=m.occupiedResources||{},rows=Object.entries(m.resources);
  const header='<div class="deposit-line"><small>Resource</small><small>Free</small><small>In use</small></div>';
  return header+rows.map(([k,pts])=>{
    const count=used[k]?.length||0;
    return `<button class="deposit-line jump ${chosen===k?"on":""}" data-ore="${esc(k)}"
      title="${esc(cap(k))} · ${fmt(pts.length-count)} free · ${fmt(count)} in use">${resource(k)}
      <b class="${count&&count===pts.length?"error":""}">${fmt(pts.length-count)}</b><span>${fmt(count)}</span></button>`;
  }).join("");
}
function shortageSummary(shortages){
  if(!shortages?.length)return "";
  return '<h3 class="error">Resource shortfall / min</h3>'+
    '<div class="deposit-line"><small>Resource</small><small>Free</small><small>Needed</small></div>'+
    shortages.map(r=>`<div class="deposit-line">${resource(r.key)}<b>${compactRate(r.available)}</b><span>${compactRate(r.required)}</span></div>`).join("")+
    help("Needed includes an 18% reserve. Load more land or supply these resources entirely through input pins.")+
    `<div class="between"><button type="button" class="secondary" data-shortage="map">View map</button>
    <button type="button" class="secondary" data-shortage="inputs">Add as inputs</button></div>`+rule;
}
function existingStructures(m){
  if(!m.buildings?.length)return "";
  const counts=new Map();
  for(const row of m.buildings)counts.set(row[4],(counts.get(row[4])||0)+1);
  const machines=Object.fromEntries([...counts].sort((a,b)=>b[1]-a[1]));
  return rule+'<details><summary>Existing buildings · '+fmt(counts.size)+' types</summary>'+inventory(machines)+'</details>';
}
function inspect(){
  if(stage==="simulation"&&layer!=="Library"){renderSimulation();return;}
  if(layer==="Library"){$("inspector").innerHTML=libraryInfo();return;}
  if(layer==="Replay"){
    const snapshot=replaySnapshot();
    if(snapshot){
      $("inspector").innerHTML=`<h3>${esc(snapshot.label)}</h3>`+snapshot.description+
        rule+help("Use the arrow keys to step through the saved design, or choose a phase below the drawing.");
      return;
    }
    const s=sceneData(),e=s.active,net=trace.nets?.[e.net];
    $("inspector").innerHTML=`<h3>${esc(eventName(e))}</h3>`+
      (e.score!=null?row("Placement cost",fmt(e.score,2)):"")+
      (e.add?row("Added",fmt(e.add.length)):"")+(e.remove?row("Removed",fmt(e.remove.length)):"")+
      (net?row("From",esc(cap(net.source)))+row("To",esc(cap(net.consumer)))+row("Rate / min",compactRate(net.rate))+row("Belt pieces",fmt(e.path.length)):"")+
      rule+statsGrid([["Blocks",fmt(s.blocks)],["Routed nets",fmt(s.routes.size+s.groups)],["Entities",fmt(s.count)],["Contested tiles",fmt(s.conflicts.length)]])+
      help("Use ← and → to step, Space to play or pause, and Home or End to jump.")+
      `<a class="secondary" target="_blank" rel="noopener" href="/replay.html?job=${job.id}#replay/${s.i}/focus">${icon("external")}Inspect this step</a>`;
    return;
  }
  const m=results().map,p=planning(),fl=mineLayout(),v=physical(),s=v?.stats||{};
  let html="";
  if(stage==="map"){
    if(m?.blank){
      html=statsGrid([["Map","Blank"],["Width",fmt(m.radius*2)+" tiles"]])+
        (onVulcanus()?"<h3>Vulcanus</h3>":"<h3>Macro design</h3>")+help("Set your production rate and external supplies in Planning. Placement can use the entire map.");
    }else if(m){
      const resources=Object.entries(m.resources),all=resources.reduce((sum,[k,pts])=>sum+pts.length,0);
      const used=Object.values(m.occupiedResources||{}).reduce((n,pts)=>n+pts.length,0);
      const count=loadedArea(m)/chunkSize**2;
      html=statsGrid([["Map seed",fmt(m.seed)],["Loaded chunks",fmt(count)],["Free deposits",fmt(all-used)],["Existing buildings",fmt(m.buildings?.length||0)]])+
        row("Loaded area",fmt(loadedArea(m))+" tiles")+row("Cliff sections",fmt(m.cliffs.length))+
        (job.settings?.map?.worldName?row("World",esc(job.settings.map.worldName)):"")+
        (typeof m.worldPeaceful==="boolean"?row("Peaceful mode",m.worldPeaceful?"On":"Off"):"")+
        rule+"<h3>Resource tiles</h3>"+help(used?"Existing miners and pumps reserve "+fmt(used)+" tiles. Free tiles still need space for new drills and connections.":"Select a resource to focus the map.")+
        resourceList(m)+existingStructures(m)+
        rule+(onVulcanus()?row("Lava tiles",fmt(m.water.length))+row("Demolisher territory",fmt((m.obstacles?.territory||[]).reduce((sum,p)=>sum+p[2],0))+" tiles"):
          row("Water tiles",fmt(m.water.length))+row("Enemy structures",fmt(m.nests.length)));
    }else html=detail("Resource deposits and terrain constraints will appear here when the map loads.");
  }else if(stage==="planning"){
    const rows=p?.recipes||[], counts=rows.reduce((sum,r)=>sum+(+r.machines||0),0);
    const active=rows.find(r=>r.key===selectedRecipe);
    html=statsGrid([["Products",Object.keys(effectiveTargets()).length],["Recipes",rows.length],["Base machines",fmt(counts)],["Production rows",fmt(p?.rows?.length)]]);
    if(active){
      html+=`<h3>${resource(active.key)}</h3>`+row("Output / min",compactRate(active.rate))+row("Equipment",resource(active.machine))+
        row("Base machines",fmt(active.machines))+rule+"<h3>Input / min</h3>"+inventory(active.inputs)+rule;
    }
    html+='<h3>Material demand / min</h3><div id="demand"></div>'+byproductList(p)+rule+"<h3>Recipe rates</h3>"+help("Base counts are estimated before modules. Select a recipe to trace its inputs.")+
      itemGrid(rows.map(r=>`<button class="jump ${selectedRecipe===r.key?"on":""}" data-recipe="${esc(r.key)}" title="${esc(cap(r.key))}">${resource(r.key)}<b>${compactRate(r.rate)}</b></button>`).join(""));
  }else if(stage==="synthesis"){
    html=synthesisInfo();
  }else if(stage==="floorplan"||layer==="Mines"){
    if(onVulcanus()){
      $("inspector").innerHTML=siteInfo(fl);return;
    }
    if(subFocus==="discovery"||fl?.shortages?.length)html+=shortageSummary(fl?.shortages);
    const patches=fl?.patches||[];
    const selected=patches.find(r=>r.id===chosen);

    const label=layer==="Mines"?"Placed":"Proposed";
    const patchName=p=>cap(p.key)+" "+(+p.id.split("/").at(-1)+1);
    const available=fl?.fullPatches||patches;
    const mode=drillMode(fl),electric=mode==="electric",mixed=mode==="mixed";
    const fullCount=p=>mixed?p.mixedDrills:electric?p.electricDrills:Array.isArray(p.drills)?p.drills.length:p.drills;
    const capacity=p=>mixed?p.mixedCapacity:electric?p.electricCapacity:p.capacity;
    const fullTotal=patches.reduce((sum,p)=>sum+(fullCount(p)||0),0);
    const b=previewWindow(fl);
    if(subFocus==="discovery"&&blankMap()){
      $("inspector").innerHTML="<h3>External supply</h3>"+inventory(activeResult("synthesis")?.inputs)+rule+help("All materials enter through input pins. No extraction sites are required.");
      return;
    }
    if(layer==="Map"&&b&&subFocus!=="discovery"){
      html+=(subFocus==="pins"?"<h3>Core boundary</h3>":"<h3>Production window</h3>")+row("Dimensions",b.width+" × "+b.height)+
        (siteAdjustment(fl)||row("Center",(subFocus==="pins"&&fl?.center||[b.x+Math.floor(b.width/2),b.y+Math.floor(b.height/2)]).join(", ")))+
        row("Target density",fmt(options.floorplan.density*100)+"%")+(fl?.productionTiles?row("Minimum row area",fmt(fl.productionTiles)):"")+rule;
      if(subFocus==="bounds"){
        $("inspector").innerHTML=html+help(fl?.pinnedCenter&&stepCount()>0?"Window and pin clearance checked. Continue to discover extraction sites.":"Run this step to check the window and pin approaches against the map.");return;
      }
      for(const [kind,title] of [["inputPins","Input pins"],["pins","Output pins"]]){
        const coords={...previewPins(fl,kind),...options.floorplan[kind]};
        if(Object.keys(coords).length)html+=`<h3>${title}</h3>`+Object.entries(coords).map(([key,xy])=>
          `<button class="jump" data-point="${esc(xy.join(","))}">${resource(key)}<b>${options.floorplan[kind][key]?"● ":""}${esc(xy.join(", "))}</b></button>`).join("")+rule;
      }
    }
    if(stage==="floorplan"&&subFocus==="pins"&&blankMap()){$("inspector").innerHTML=html;return;}
    if(subFocus==="discovery")html+=siteAdjustment(fl);
    html+=statsGrid([["Patches",patches.length],[label+" drills",fmt(fl?.drills?.length)],["Floorplan",fl?.width?fl.width+"×"+fl.height:"Auto"],["Target density",fl?.density?fmt(fl.density*100)+"%":"—"]]);
    if(fl?.drill){
      const sizes=(fl.drills||[]).map(p=>p[3]||fl.drillSize);
      const bigCount=sizes.filter(v=>v===5).length;
      html+=row(label+" layout",cap(fl.drill))+row("Big / electric",fmt(bigCount)+" / "+fmt(sizes.length-bigCount))+row(label+" cost",fmt(fl.selectedCost,0));
      if(fl.allowedDrills?.length===1)html+=row("Unlocked drill",fl.allowedDrills[0]==="big-mining-drill"?"Big":"Electric");
      if(layer==="Mines")html+=extractionStats(v?.extraction);
      else html+=help("Drills are provisional until placement chooses sites near the production rows.");
      if(fl.alternatives&&options.floorplan.drill==="auto")
        for(const [key,cost] of Object.entries(fl.alternatives))if(key!==fl.drill)html+=row(cap(key)+" alternative",fmt(cost,0));
      html+=rule;
    }
    if(fl?.oil){
      const wells=fl.pumpjacks||fl.oil.wells;
      const rate=fl.pumpjacks?wells.reduce((sum,w)=>sum+w[2],0):fl.oil.capacity;
      html+=`<button class="jump ${chosen==="oil"?"on":""}" data-patch="oil" ${wells.length?"":"disabled"}>${resource("pumpjack")}<b>${fmt(wells.length)} ${fl.pumpjacks?"placed":"sites"}</b></button>`+
        row("Crude / min with reserve",fmt(fl.oil.required))+
        row(fl.pumpjacks?"Installed / min":"Map maximum / min",compactRate(rate))+
        (fl.pumpjacks?"":help("Placement checks pipe access and selects wells after fitting the refinery."))+rule;
    }
    if(selected){
      const availableLayout=available.find(p=>p.id===selected.id);
      const n=Array.isArray(selected.drills)?selected.drills.length:selected.drills;
      const count=selected.selectedDrills||0;
      const max=fl.drill==="mixed"?selected.mixedDrills:fl.drill==="electric"?selected.electricDrills:n;
      const installFraction=clamp(count/Math.max(1,max),0,1);
      const tableRow=(key,n,rate,cost)=>`<tr><th>${key}</th><td>${fmt(n,0)}</td><td>${compactRate(rate)}</td><td>${fmt(cost,0)}</td></tr>`;
      html+=`<div class="between"><h3>${image(selected.key)} ${esc(patchName(selected))}</h3><button class="mini" data-patch="${esc(selected.id)}">All patches</button></div>`+
        row("Deposit",fmt(selected.amount))+row("Requested / min",fmt(selected.demand))+
        `<table class="patch-cap"><thead><tr><th>Layout</th><th>Drills</th><th>/ min</th><th>Cost</th></tr></thead><tbody>
        ${selected.mixedCapacity!=null?tableRow("Mixed",selected.mixedDrills,selected.mixedCapacity,selected.mixedCost):""}
        ${fl.drill==="big"?tableRow("Big",n,selected.capacity,selected.cost):""}
        ${tableRow("Electric",selected.electricDrills,selected.electricCapacity,selected.electricCost)}
        ${tableRow(label,selected.selectedDrills,selected.selectedCapacity,selected.selectedCost)}</tbody></table>`+
        (mixed&&availableLayout?.mixedLayout?row("Full · big / electric",fmt(availableLayout.mixedLayout.bigDrills)+" / "+fmt(availableLayout.mixedLayout.electricDrills)):"")+
        row("Selected from "+cap(fl.drill||mode),fmt(installFraction*100,1)+"%")+
        `<span class="bar"><i style="--w:${100*installFraction}%"></i></span>`+
        row("Full-layout coverage",fmt((mixed?selected.mixedCoverage:electric?selected.electricCoverage:selected.coverage)*100,1)+"%")+
        help(availableLayout&&Array.isArray(availableLayout.drills)?`Compare all tracks with the ${label.toLowerCase()} subset. Costs are nominal raw inputs.`:"Rerun Floorplan to view full drill placements for this checkpoint.")+rule;
    }
    html+=`<h3>${cap(mode)} drill capacity</h3>`+
      row("Full layout",fmt(fullTotal)+" drills")+
      (fl?.capacityScope?`<details class="scope"><summary>What is optimized?</summary>${help(esc(fl.capacityScope))}</details>`:"")+
      help(`Choose a patch. Columns show ${label.toLowerCase()} / full drill counts and maximum units per minute.`)+
      patches.map(r=>`<button data-patch="${esc(r.id)}" class="patch-row jump ${r.id===chosen?"on":""}"><span class="rowIcon">${image(r.key)}${esc(patchName(r))}</span><small>${fmt(r.selectedDrills??0)} / ${fmt(fullCount(r))}</small><b>${compactRate(capacity(r))}</b></button>`).join("");
    if(!patches.length)html+=help(fl?.bounds?"This design has no mining rows.":"Choose the output locations, then run the floorplan to discover mining rows.");
  }else{
    const a=v?.estimate,parts=sceneData();
    const elapsed=trace?.annealing||[];
    if(stage==="routing")html+=routingProgress(parts,v);
    if(stage==="placement"&&onVulcanus())html+=progressMeter("Production rows",parts.blocks,results().placement?.stats?.blocks||0,fmt(parts.blocks)+" blocks placed")+rule;
    if(stage==="placement"&&!onVulcanus()){
      html=placementProgress(elapsed,v)+`<h3>Placement loss</h3>${curve(elapsed)}${rule}`;
      if(v?.settings)html+=row("Horizontal / vertical gap",v.settings.gap+" / "+v.settings.vertical+" tiles")+extractionStats(v.extraction);
      if(fl?.center&&job?.settings?.floorplan?.center)html+=siteAdjustment(fl)||row("Pinned center",fl.center.join(", "));
    }

    if(onVulcanus()){
      const box=v?.bounds||fl?.bounds;
      html+=row("Item transport",transportName())+(box?row("Footprint",box.width+" × "+box.height):"");
      if(v?.power)html+=row("Load",fmt(v.power.loadKW/1000,2)+" MW");
      if(v?.bill?.roboport)html+=row("Roboports",fmt(v.bill.roboport));
      if(fl?.territoryOverlap)html+=help("Clear demolisher territory before construction.");
      html+=rule;
    }
    if(v?.refinement)html+=refinementDetails(v.refinement);
    const module=v?.macro||job?.macro||macroSpec({id:job?.id});
    if(stage==="refinement"&&module){
      const spec=module;
      html+=`<h3 class="portable">${icon("library")}Reusable macro</h3>`+
        row("Footprint",spec.width+" × "+spec.height)+
        help("Available in Planning and Synthesis. Supply inputs for the busiest output’s share of capacity.")+
        `<div class="links"><a download href="/api/designs/${job.id}/checkpoint/refinement">${icon("download")}Download macro</a></div>`+rule;
    }
    if(stage==="refinement"&&v?.cleanup&&job?.settings?.refinement?.cleanup){
      const saved=v.cleanup;
      html+="<h3>Route savings</h3>"+row(saved.beltsRemoved<0?"Belt entities added":"Belt entities saved",fmt(Math.abs(saved.beltsRemoved)))+
        row("Tunnel pairs removed",fmt(saved.pairsRemoved))+row("Travel saved",fmt(saved.tilesSaved)+" tiles")+row("Raw materials saved",fmt(saved.costSaved,3))+rule;
    }
    if(layer==="Congestion")html+=heatStats(parts,v)+rule;
    else if(!onVulcanus()&&((layer==="Power"&&!v?.refinement)||stage==="placement"))html+="<h3>Pre-route estimate</h3>"+estimateRows(a)+rule;
    const live=(running||job?.preview)&&stage===active;
    const placed=live?parts.blocks:s.blocks??parts.blocks;
    const routed=live?parts.routes.size+parts.groups:s.nets??parts.routes.size;
    if(onVulcanus()){
      html+=statsGrid([["Blocks",fmt(placed)],["Entities",fmt(live?parts.count:s.entities)],["Pipes",fmt((v?.bill?.pipe||0)+(v?.bill?.["pipe-to-ground"]||0))],["Belts",fmt(s.belts||0)]])+
        terminalInfo(fl)+byproductList(p,true);
    }else html+=statsGrid([["Blocks",fmt(placed)],[live?"Routed nets":"Connections",fmt(routed)],["Entities",fmt(live?parts.count:s.entities)],stage==="placement"?["Est. length",fmt(a?.manhattan)]:["Belt travel",fmt(s.travel)]]);
    const inputs=activeResult("synthesis")?.inputs||planning()?.inputs||{};
    if(!onVulcanus()&&Object.keys(inputs).length){
      html+=rule+"<h3>Input pins / min</h3>"+Object.entries(inputs).map(([key,rate])=>`<button class="jump" data-focus-input="${esc(key)}">${resource(key)}<b>${compactRate(rate)}</b></button>`).join("");
    }
    const ports=trace?.sinks?.filter(sink=>sink.kind==="fluid"||isFluid(sink.name))||[];
    if(!onVulcanus()&&ports.length){
      html+=rule+"<h3>Pipe outlets</h3>"+help("Select an outlet to focus its terminal. Drain the full flow, including co-products.")+
        ports.map((sink,i)=>{
          const extra=planning()?.byproducts?.[sink.name];
          const hint=sink.byproduct?" · drain":extra?" · surplus":"";
          return `<button class="jump" data-port="${i}" title="${sink.x}, ${sink.y}"><span class="rowIcon">${image(sink.name)}${esc(hint)}</span><b>${compactRate(sink.rate??effectiveTargets()[sink.name])}/min</b></button>`;
        }).join("")+rule;
    }
    if(v?.stats){
      html+=(onVulcanus()?"":row("Belt entities",fmt(s.belts))+row("Beacons",fmt(s.beacons)))+row("Tunnel pairs",fmt(s.tunnels))+row("Power poles",fmt(s.poles))+row("Core area",fmt(s.area))+
        (s.cost?row("Build cost",fmt(s.cost)):"");
    }
    if(stage!=="routing"&&!live&&v?.routing?.rounds){
      html+=row("Routing rounds",fmt(v.routing.rounds))+row("Conflicts · first → final",fmt(v.routing.initial_conflicts)+" → "+fmt(v.routing.remaining_conflicts));
      if(v.routing.refined_tiles!=null)html+=row("Belt pieces saved",fmt(v.routing.route_tiles-v.routing.refined_tiles));
    }
    if(v?.repairs?.length)html+=rule+"<h3>Local repairs</h3>"+v.repairs.map((r,i)=>`<button class="jump" data-repair="${i}">${esc(r.detail||r.kind)} ${icon("chev")}</button>`).join("");
    if(v?.trials?.length)html+=rule+"<h3>Candidate scores</h3>"+v.trials.map(r=>row("Seed "+esc(r.seed),r.reason?"Rejected":fmt(r.score))+(r.reason?help(esc(r.reason)):"")).join("");
    if(onVulcanus()&&v?.routing?.pickups)html+=rule+`<details><summary>Verified belt pickups</summary>${inventory(v.routing.pickups)}</details>`;
    if(v?.bill)html+=rule+`<details><summary>Construction · ${Object.keys(v.bill).length} items</summary>`+inventory(Object.fromEntries(Object.entries(v.bill).sort((a,b)=>b[1]-a[1])))+"</details>";
  }
  const scroll=$("inspector").scrollTop;
  $("inspector").innerHTML=(stage==="planning"||stage==="synthesis"?macroSuggestions():"")+html;
  if(stage==="planning")showDemand();
  $("inspector").scrollTop=scroll;
}
$("inspector").onclick=ev=>{
  const b=ev.target.closest("button");if(!b)return;
  const {ore,recipe,patch,repair}=b.dataset;
  if(b.dataset.shortage){
    if(running||loading)return;
    const missing=activeResult("floorplan")?.shortages||[];
    if(b.dataset.shortage==="map"){selectStage("map");return;}
    for(const {key} of missing)options.planning.inputs[key]=null;
    selectStage("planning");
    return;
  }
  if(b.dataset.point){
    const [x,y]=b.dataset.point.split(",").map(Number);
    fit({x:x-12,y:y-9,width:25,height:19});draw();return;
  }
  if(ore){chosen=chosen===ore?null:ore;redraw(true);}
  if(recipe){$("inspector").scrollTop=0;selectedRecipe=selectedRecipe===recipe?"":recipe;layer="Flow";renderLayers();redraw();}
  if(patch){$("inspector").scrollTop=0;chosen=chosen===patch?null:patch;redraw(true);}
  if(b.dataset.focusInput){
    const port=(physical()?.extraction?.inputPins||activeResult("floorplan")?.inputPins)?.[b.dataset.focusInput];
    if(port){fit({x:port[0]-10,y:port[1]-10,width:27,height:21});draw();}
  }
  if(b.dataset.port!=null){
    const sink=trace.sinks.filter(s=>s.kind==="fluid"||isFluid(s.name))[+b.dataset.port];
    fit({x:sink.x-16,y:sink.y-12,width:28,height:24});draw();
  }
  if(b.dataset.hotspot){
    const [x,y,pitch]=b.dataset.hotspot.split(",").map(Number);
    fit({x:x-2*pitch,y:y-2*pitch,width:5*pitch,height:5*pitch});
    draw();
  }
  if(repair!=null){
    const p=physical().repairs[+repair];
    if(Number.isFinite(p.x)&&Number.isFinite(p.y)){fit({x:p.x-12,y:p.y-12,width:24,height:24});draw();}
  }
  inspect();
};
const map=$("view"),ctx=map.getContext("2d");
// Store transforms in world units. Incoming stream frames, reruns and
// rendering-layer changes must not change the part of the drawing under inspection.
const camera={x:0,y:0,z:1,w:1,h:1,base:1,ready:false};
const cameraViews=new Map();
let cameraMode="";
function enterView(){
  const key=replaySnapshot()?"snapshot":exploring?"explore":cellView()?layer:layer==="Flow"?"flow":layer==="Power"?"power":layer==="Mines"?"mines":index(stage)>=index("placement")?"factory":"terrain";
  if(key===cameraMode)return;
  const {x,y,z,base,ready}=camera;
  if(ready&&cameraMode)cameraViews.set(cameraMode,{x,y,z,base,ready});
  Object.assign(camera,cameraViews.get(key)||{x:0,y:0,z:1,base:1,ready:false});
  cameraMode=key;
}
const colors={"iron-ore":"#86b4e5","copper-ore":"#de8f57",stone:"#cab491",coal:"#778699","crude-oil":"#cb93f7","uranium-ore":"#a3cd4f",water:"#325f82"};
Object.assign(colors,{lava:"#ff6c37",calcite:"#ece5d9","tungsten-ore":"#d39bdd","sulfuric-acid-geyser":"#e6da48",territory:"#663c49"});
const mint="#64d7bc",amber="#ffb35a",blue="#88b9f8",red="#ff8576";
let cachedMap=null,ground=null,drawFrame=0,hits=[],hover=null,grab=null;
const fill=(x,y,w,h,c)=>{ctx.fillStyle=c;ctx.fillRect(x,y,w,h);};
function outline(x,y,w,h,c,px=1){
  ctx.strokeStyle=c;ctx.lineWidth=px/camera.z;ctx.strokeRect(x,y,w,h);
}
function line(x,y,u,v,c,width){
  ctx.strokeStyle=c;ctx.lineWidth=width;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();
}
function dot(x,y,r,c){
  ctx.fillStyle=c;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
}
function stampIcon(key,x,y,size){
  if(!images[key]&&assets[key]){
    const img=images[key]=new Image();img.onload=scheduleDraw;img.src=assets[key];
  }
  const img=images[key];
  if(img?.naturalWidth){
    const side=Math.min(img.naturalWidth,img.naturalHeight);
    ctx.drawImage(img,0,0,side,side,x-size/2,y-size/2,size,size);
  }else{
    ctx.font="600 "+Math.min(size*.4,12/camera.z)+"px monospace";ctx.fillStyle="#f8f9fa";ctx.textAlign="center";ctx.textBaseline="middle";
    ctx.fillText(abbrev(key),x,y);
  }
}
function label(x,y,text,c="#c6d4df",align="center",background="#151c24ec"){
  const z=camera.z;
  ctx.font="500 "+11/z+"px system-ui";ctx.textAlign=align;ctx.textBaseline="middle";
  const w=ctx.measureText(text).width;
  if(background)fill(x-(align==="center"?w/2:align==="right"?w:0)-5/z,y-9/z,w+10/z,18/z,background);
  ctx.fillStyle=c;ctx.fillText(text,x,y);
}
function extent(points,pad=0){
  let x=Infinity,y=Infinity,u=-Infinity,v=-Infinity;
  for(const p of points){
    if(!p)continue;
    x=Math.min(x,p[0]);y=Math.min(y,p[1]);u=Math.max(u,p[0]);v=Math.max(v,p[1]);
  }
  return Number.isFinite(x)?{x:x-pad,y:y-pad,width:u-x+2*pad+1,height:v-y+2*pad+1}:null;
}
function fit(rect){
  const {w,h}=camera;
  if(!rect||!w||!h)return;
  camera.x=rect.x+rect.width/2;camera.y=rect.y+rect.height/2;
  camera.z=clamp(Math.min((w-52)/rect.width,(h-78)/rect.height),.1,48);
  camera.y+=10/camera.z;
  camera.base=camera.z;camera.ready=true;
}
// The loaded map is a square around the origin plus individually selected
// chunks. Its bounding radius alone does not tell us whether a tile is known.
const chunkSize=32,selectedChunks=new Map(),loadedChunks=new WeakMap();
let exploring=false;
const chunkRadius=()=>Math.floor((config.mapLimits?.radius||1024)/chunkSize);
const chunkLimit=()=>config.mapLimits?.chunks||256;
const chunkAt=(x,y)=>[Math.floor(x/chunkSize),Math.floor(y/chunkSize)];
const loadedArea=m=>(2*(m.initialRadius||m.radius))**2+(m.chunks?.length||0)*chunkSize**2;
const canExplore=()=>config.export&&results().map&&["world","factorio"].includes(job?.mapSource)&&firstDirty()!=="map";
function knownTile(m,x,y){
  const initial=m.initialRadius||m.radius;
  if(x>=-initial&&x<initial&&y>=-initial&&y<initial)return true;
  if(!m.chunks?.length)return false;
  if(!loadedChunks.has(m))loadedChunks.set(m,new Set(m.chunks.map(pair=>pair.join(","))));
  return loadedChunks.get(m).has(chunkAt(x,y).join(","));
}
function knownRect(m,x,y,w,h){
  const [left,top]=chunkAt(x,y),[right,bottom]=chunkAt(x+w-1,y+h-1);
  for(let cx=left;cx<=right;cx++)for(let cy=top;cy<=bottom;cy++)
    if(!knownTile(m,Math.max(x,cx*chunkSize),Math.max(y,cy*chunkSize)))return false;
  return knownTile(m,x+w-1,y+h-1);
}
function mapArea(m,pad=0){
  const r=m.initialRadius||m.radius;
  const points=[[-r,-r],[r-1,r-1]];
  for(const [x,y] of m.chunks||[])points.push([x*chunkSize,y*chunkSize],[(x+1)*chunkSize-1,(y+1)*chunkSize-1]);
  return extent(points,pad);
}
function clearExploration(){
  exploring=false;selectedChunks.clear();cameraViews.delete("explore");
}
function updateExplore(){
  const show=stage==="map"&&layer==="Map"&&canExplore();
  const busy=running||loading;
  exploring=!!show;
  $("explore").hidden=!show;
  $("explore-tools").hidden=!show||!selectedChunks.size;
  $("chunk-count").textContent=selectedChunks.size+" / "+chunkLimit()+" chunks selected";
  $("clear-chunks").disabled=$("load-chunks").disabled=busy||!selectedChunks.size;
  $("load-chunks").textContent=busy?"Loading…":"Load selected";
}
$("clear-chunks").onclick=()=>{selectedChunks.clear();updateExplore();draw();};
function loadSelectedChunks(){
  if(!exploring||!selectedChunks.size||!canExplore())return;
  return run("map","",[...selectedChunks.values()]);
}
$("load-chunks").onclick=loadSelectedChunks;
function selectChunks(first,last){
  const r=chunkRadius(),[a,b]=first,[c,d]=last,m=results().map;
  const remove=selectedChunks.has(first.join(","));
  const next=new Map(selectedChunks);
  for(let x=Math.max(-r,Math.min(a,c));x<=Math.min(r-1,Math.max(a,c));x++){
    for(let y=Math.max(-r,Math.min(b,d));y<=Math.min(r-1,Math.max(b,d));y++){
      if(knownTile(m,x*chunkSize,y*chunkSize))continue;
      const key=x+","+y;
      if(remove)next.delete(key);else next.set(key,[x,y]);
      if(next.size>chunkLimit()){
        notice("Select up to "+chunkLimit()+" chunks per load. Try a smaller area.");draw();return;
      }
    }
  }
  if(next.size===selectedChunks.size){
    const outside=a< -r||b< -r||a>=r||b>=r;
    notice(outside?"Choose a chunk inside the outlined grid.":"These chunks are already on the map.");
  }
  selectedChunks.clear();
  for(const [key,pair] of next)selectedChunks.set(key,pair);
  updateExplore();draw();
}
function drawExploration(m){
  const {x,y,z,w,h}=camera,s=chunkSize,r=chunkRadius();
  const [left,top]=chunkAt(x-w/2/z,y-h/2/z),[right,bottom]=chunkAt(x+w/2/z,y+h/2/z);
  const hovered=hover&&!grab&&!running?chunkAt(x+(hover[0]-w/2)/z,y+(hover[1]-h/2)/z):null;
  const box=grab?.start&&grab.end,remove=box&&selectedChunks.has(grab.start.join(","));
  for(let cx=Math.max(-r,left);cx<=Math.min(r-1,right);cx++){
    for(let cy=Math.max(-r,top);cy<=Math.min(r-1,bottom);cy++){
      const u=cx*s,v=cy*s;
      if(knownTile(m,u,v)){
        outline(u,v,s,s,"#99c8e922");continue;
      }
      const pending=box&&cx>=Math.min(grab.start[0],box[0])&&cx<=Math.max(grab.start[0],box[0])&&cy>=Math.min(grab.start[1],box[1])&&cy<=Math.max(grab.start[1],box[1]);
      const hot=hovered&&hovered[0]===cx&&hovered[1]===cy;
      const selected=pending?!remove:selectedChunks.has(cx+","+cy);
      fill(u,v,s,s,selected?"#ffb35a45":hot?"#88b9f839":"#0c1018");
      outline(u,v,s,s,selected?amber:hot?blue:"#47617a78",hot?2:1);
      if(s*z>=16&&(selected||hot)){
        const l=4/z;
        line(u+s/2-l,v+s/2,u+s/2+l,v+s/2,selected?amber:blue,1.6/z);
        if(!selected||!hot)line(u+s/2,v+s/2-l,u+s/2,v+s/2+l,selected?amber:blue,1.6/z);
      }
    }
  }
  outline(-r*s,-r*s,2*r*s,2*r*s,blue,1.5);
  if(running)guide("Loading the selected chunks…");
}
function terrain(){
  const m=results().map;
  if(!m)return;
  const r=m.radius,initial=m.initialRadius||r;
  if(m!==cachedMap){
    cachedMap=m;
    ground=document.createElement("canvas");ground.width=ground.height=2*r;
    const c=ground.getContext("2d");
    c.fillStyle=onVulcanus()?"#2a2425":"#17222a";
    c.fillRect(r-initial,r-initial,2*initial,2*initial);
    for(const [cx,cy] of m.chunks||[])c.fillRect(r+cx*chunkSize,r+cy*chunkSize,chunkSize,chunkSize);
    c.fillStyle=colors.territory;
    for(const [x,y,length] of m.obstacles?.territory||[])c.fillRect(x+r,y+r,length,1);
    for(const [key,pts] of Object.entries({...m.resources,[onVulcanus()?"lava":"water"]:m.water})){
      c.fillStyle=colors[key]||"#939ba5";
      for(const [x,y] of pts)c.fillRect(x+r,y+r,1,1);
    }
    c.fillStyle="#a16d60";for(const [x,y,u,v] of m.cliffs)c.fillRect(x+r,y+r,u-x,v-y);
    c.fillStyle="#a54848";for(const [x,y] of m.nests)c.fillRect(x+r-2,y+r-2,5,5);
    c.fillStyle="#a55778";
    for(const pts of Object.values(m.occupiedResources||{}))for(const [x,y] of pts)c.fillRect(x+r,y+r,1,1);
    c.fillStyle="#d6b381";for(const [x,y,w,h] of m.buildings||[])c.fillRect(x+r,y+r,w,h);
  }
  ctx.imageSmoothingEnabled=false;ctx.drawImage(ground,-r,-r);ctx.imageSmoothingEnabled=true;
  {
    outline(-initial,-initial,2*initial,2*initial,"#516679");
    for(const [cx,cy] of m.chunks||[]){
      if(visible(cx*chunkSize,cy*chunkSize,chunkSize))outline(cx*chunkSize,cy*chunkSize,chunkSize,chunkSize,"#51667988");
    }
    if(layer==="Map"&&camera.z>=2){
      for(const [x,y,w,h,key] of m.buildings||[]){
        const u=x+w/2,v=y+h/2,size=Math.min(w,h);
        if(!visible(u,v,Math.max(w,h)))continue;
        outline(x,y,w,h,"#2e271e");
        if(size*camera.z>=14)stampIcon(key,u,v,.9*size);
        hits.push({x,y,w,h,label:cap(key)+" · "+x+", "+y});
      }
    }
  }
  if(["Layout","Power","Connections","Congestion","Replay"].includes(layer))fill(-r,-r,2*r,2*r,"#080e15af");
}
function grid(){
  const {x,y,z,w,h}=camera;
  const left=x-w/2/z,top=y-h/2/z;
  const step=z>=10?1:z>=3?4:z>=1?16:32;
  for(let a=Math.ceil(left/step)*step;a<x+w/2/z;a+=step)
    line(a,top,a,top+h/z,a% (8*step)===0?"#8098b423":"#8098b40e",1/z);
  for(let b=Math.ceil(top/step)*step;b<y+h/2/z;b+=step)
    line(left,b,left+w/z,b,b% (8*step)===0?"#8098b423":"#8098b40e",1/z);
}
const legend=labels=>{$("legend").innerHTML=labels.map(([k,c])=>`<span class="legendKey"><b style="--c:${c}"></b>${esc(k)}</span>`).join("");};
function guide(msg=""){
  $("mapGuide").hidden=!msg;$("mapGuide").textContent=msg;
}
function empty(title,text,mark="layers"){
  $("empty").hidden=false;
  $("empty").innerHTML=icon(mark)+`<strong>${esc(title)}</strong><span>${esc(text)}</span>`;
}
function mapBox(){
  const frame=replaySnapshot();
  if(frame?.stage==="planning"||frame?.stage==="synthesis")return flowGraph()?.box;
  if(frame)return mapArea(results().map);
  if(cellView())return cell()?{x:-1,y:-1,width:cell().width+2,height:cell().height+2}:null;
  if(layer==="Flow"){
    // Wait for a resolved graph on first load. A partially visited recipe
    // tree may contain only two nodes and would make later stages overflow.
    if(!camera.ready&&progress.planning&&!estimateData&&!results().planning)return {x:0,y:-15,width:1160,height:600};
    return flowGraph()?.box;
  }
  const m=results().map,fl=mineLayout();
  if(!m)return null;
  if(layer==="Power"&&physical()?.regions?.site)return physical().regions.site;
  if(stage==="floorplan"&&(subFocus==="pins"||subFocus==="bounds"||blankMap())&&previewWindow(fl)){
    const b=previewWindow(fl),ports=subFocus==="pins"?["pins","inputPins"].flatMap(k=>Object.values({...previewPins(fl,k),...options.floorplan[k]})):[];
    return extent([[b.x,b.y],[b.x+b.width,b.y+b.height],...ports.filter(p=>p?.every(Number.isFinite))],Math.max(7,Math.ceil(b.width*.14)));
  }
  if((stage==="map"||stage==="floorplan"&&onVulcanus()&&subFocus==="discovery")&&chosen)return extent(m.resources[chosen]||[],12);
  if(stage==="floorplan"||layer==="Mines"){
    if(chosen==="oil")return extent(fl?.pumpjacks||fl?.oil?.wells||[],12);
    const patch=fl?.patches?.find(p=>p.id===chosen);
    if(patch)return {x:patch.bounds.x-7,y:patch.bounds.y-7,width:patch.bounds.width+14,height:patch.bounds.height+14};
  }
  if(layer==="Mines"&&(fl?.drills?.length||fl?.pumpjacks?.length))return extent([...(fl.drills||[]),...(fl.pumpjacks||[])],16);
  if(layer==="Map"||layer==="Electric"||layer==="Mixed")return mapArea(m,exploring?96:0);
  const b=physical()?.extraction?.interfaceBounds||physical()?.regions?.core||fl?.bounds||{x:-128,y:-150,width:175,height:154};
  const ports=Object.values(physical()?.extraction?.inputPins||fl?.inputPins||{}).map(([x,y])=>[x-4,y]);
  for(const sink of trace?.sinks||[])ports.push([sink.x+5,sink.y]);
  for(const m of planning()?.macros||[])ports.push([m.x,m.y],[m.x+m.width,m.y+m.height]);
  if(ports.length)return extent([[b.x,b.y],[b.x+b.width,b.y+b.height],...ports],4);
  return {x:b.x-2,y:b.y-2,width:b.width+4,height:b.height+4};
}
function paintMap(){
  const m=results().map;
  if(!m){
    empty(running?"Loading "+cap(planet()):"No map loaded",running?"Waiting for terrain from Factorio.":"Run Map to explore this world.","map");return;
  }
  const z=camera.z;
  terrain();
  if(exploring)drawExploration(m);
  grid();
  const discovery=onVulcanus()&&stage==="floorplan"&&subFocus==="discovery";
  if(!discovery&&(stage==="floorplan"||layer!=="Map"&&replaySnapshot()?.stage!=="map")){
    drawFloorplan();
    return;
  }
  const key=(stage==="map"||discovery)&&chosen&&m.resources[chosen];
  if(key){
    fill(-m.radius,-m.radius,2*m.radius,2*m.radius,"#070d14b5");
    ctx.fillStyle=colors[chosen];for(const [x,y] of key)ctx.fillRect(x,y,1,1);
    ctx.fillStyle="#a55778";for(const [x,y] of m.occupiedResources?.[chosen]||[])ctx.fillRect(x,y,1,1);
  }
  for(const [k,pts] of Object.entries(m.resources)){
    if(key&&chosen!==k)continue;
    const bins=new Map();
    for(const [x,y] of pts){
      const id=Math.floor(x/75)+","+Math.floor(y/75);
      if(!bins.has(id))bins.set(id,[]);
      bins.get(id).push([x,y]);
    }
    const taken=[];
    for(const group of Array.from(bins.values()).sort((a,b)=>b.length-a.length)){
      if(group.length<(k==="crude-oil"||k==="sulfuric-acid-geyser"?1:80))continue;
      const box=extent(group);
      const x=box.x+box.width/2,y=box.y+box.height/2;
      if(taken.some(p=>Math.hypot(p[0]-x,p[1]-y)<50))continue;
      taken.push([x,y]);dot(x,y,11/z,"#141b23d0");stampIcon(k,x,y,19/z);
      hits.push({x,y,r:15/z,label:cap(k),ore:k});
    }
  }
  line(-7/z,0,7/z,0,"#d9e6f2",1.5/z);line(0,-7/z,0,7/z,"#d9e6f2",1.5/z);
  drawCenter();
  if(stage==="planning"){
    drawMacros();
    if(pin&&isMacroAction())guide("Click the top left tile of the macro. Esc cancels.");
    else if(!running)guide("Select a placed macro to move it. Set the factory center in Floorplan.");
  }
  if(discovery&&previewWindow(mineLayout())){
    const b=previewWindow(mineLayout());
    outline(b.x,b.y,b.width,b.height,blue,2);
  }
  legend([...Object.keys(m.resources).map(k=>[clean(k),colors[k]]),...(onVulcanus()?[["Lava",colors.lava],["Territory",colors.territory]]:[["Water",colors.water]]),["Cliffs","#a16d60"],...(Object.keys(m.occupiedResources||{}).length?[["In use","#a55778"]]:[]),...(m.buildings?.length?[["Existing buildings","#d6b381"]]:[])]);
}

function isMacroAction(){return pin?.startsWith("macro:")||pin?.startsWith("new:");}
function drawMacro(spec,i,x,y,preview=false){
  if(!spec||!Number.isInteger(x)||!Number.isInteger(y))return;
  const color=preview?amber:"#ca97ee",w=spec.width,h=spec.height;
  fill(x,y,w,h,preview?"#ffb35a28":"#915fca40");
  outline(x,y,w,h,color,1.5);
  const name=spec.name||cap(spec.product);
  label(x+w/2,y-13/camera.z,name+" · "+w+" × "+h,color);
  if(!preview){
    const m=planning()?.macros?.find(m=>m.id===spec.id);
    if(m?.outlet){
      const ports=[...Object.values(m.inlets),...Object.values(m.outlets||{[m.product]:m.outlet})];
      for(const [u,v] of ports)dot(x+u-m.x+.5,y+v-m.y+.5,Math.max(.4,2.5/camera.z),color);
    }
  }
  if(!preview)hits.push({x,y,w,h,label:name+" · "+x+", "+y,macro:i});
}
function drawMacros(){
  options.planning.macros.forEach((m,i)=>drawMacro(macroSpec(m),i,m.x,m.y));
}
function drawCenter(){
  const fl=activeResult("floorplan"),shifted=adjustedSite(fl);
  const center=shifted?fl.center:options.floorplan.center||fl?.center;
  if(!center?.every(Number.isFinite))return;
  const [u,v]=center,x=u+.5,y=v+.5,z=camera.z;
  const color=options.floorplan.center?amber:blue;
  if(shifted&&stage==="floorplan"){
    const [a,b]=fl.requestedCenter;
    ctx.setLineDash([3/z,3/z]);line(a+.5,b+.5,x,y,"#b4bec9",1.5/z);ctx.setLineDash([]);
    dot(a+.5,b+.5,4/z,"#b4bec9");
    hits.push({x:a+.5,y:b+.5,r:6/z,label:"Requested center · "+a+", "+b});
  }
  if(stage==="planning"){
    const w=options.floorplan.width||fl?.width,h=options.floorplan.height||fl?.height;
    if(w&&h){
      const left=u-Math.floor(w/2),top=v-Math.floor(h/2);
      fill(left,top,w,h,"#ffb35a18");ctx.setLineDash([5/z,4/z]);
      outline(left,top,w,h,color,1.6);ctx.setLineDash([]);
    }
  }
  dot(x,y,8/z,"#131c23");
  ctx.strokeStyle=color;ctx.lineWidth=1.7/z;ctx.beginPath();ctx.arc(x,y,8/z,0,2*Math.PI);ctx.stroke();
  line(x-13/z,y,x+13/z,y,color,1.7/z);line(x,y-13/z,x,y+13/z,color,1.7/z);
  if(stage==="floorplan"||stage==="map")label(x,y+24/z,(shifted?"Placed":options.floorplan.center?"Pinned":"Auto")+" · "+u+", "+v,color);
  hits.push({x,y,r:12/z,label:"Factory center · "+u+", "+v,center:true});
}
let replayStep=0,replayTimer=0,chapters=[],snapshots=[];
const replaySnapshot=()=>layer==="Replay"?snapshots[replayStep]:null;
const lastFrame=()=>snapshots.length+trace.events.length-1;
function stopReplay(){
  clearInterval(replayTimer);replayTimer=0;
  $("play").innerHTML=icon("play");$("play").setAttribute("aria-label","Play");
}
function startReplay(){
  stopReplay();
  const {map,planning,synthesis,floorplan}=results();
  snapshots=[
    {stage:"map",label:map.blank?"Blank factory":"Load "+cap(planet()),description:(map.blank?"":row("Map seed",fmt(map.seed)))+row("Loaded area",fmt(loadedArea(map))+" tiles")},
    {stage:"planning",label:"Balance production",description:Object.entries(planning.targets||job.settings.planning.targets).map(([k,v])=>row(resource(k),compactRate(v)+" / min")).join("")},
    {stage:"synthesis",label:"Synthesize production rows",
      description:row("Mapped rows",fmt(synthesis?.cells?.length||0))+inventory(synthesis?.buildings||{})},
    {stage:"floorplan",label:"Place pins and discover extraction",description:row("Window",floorplan.width+" × "+floorplan.height)+
      (onVulcanus()?inventory(planning.demand):row("Proposed drills",fmt(floorplan.drills?.length))+row("Oil sites",fmt(floorplan.oil?.wells?.length||0)))}
  ];
  const groups={
    Placement:["place","settled","legalize"],Blocks:["block","merge","fluids"],
    Routing:["route"],Negotiation:["reroute","conflicts"],Refinement:["cleanup","trim","sweep","align"],
    Utilities:["controls","pipes","beacons"],Downgrades:["downgrade"],Power:["power"]
  };
  chapters=snapshots.flatMap((f,i)=>snapshots[i-1]?.stage===f.stage?[]:[[stageTitle(f.stage),i]]);
  for(const [name,kinds] of Object.entries(groups)){
    const first=trace.events.findIndex(e=>kinds.includes(e.kind));
    if(first>=0)chapters.push([name,first+snapshots.length]);
  }
  chapters.sort((a,b)=>a[1]-b[1]);
  $("chapter").innerHTML=chapters.map(([name,i])=>`<option value="${i}">${name}</option>`).join("");
  $("timeline").max=lastFrame()+1;
  seekStep(0);
}
function eventName(e){
  if(e.kind==="route"&&e.item)return "Route "+clean(e.item);
  if(e.kind==="pipes"&&onVulcanus())return "Connect fluid lines";
  if(e.kind==="place")return "Placement · iteration "+fmt(e.step);
  if(e.kind==="conflicts")return fmt(e.conflicts.length)+" contested tiles · round "+e.round;
  if(e.net!=null)return cap(e.kind)+" · "+clean(trace.nets[e.net].item);
  if(e.kind==="block")return "Place "+clean(e.key);
  if(e.kind==="cleanup")return "Remove "+fmt(e.remove.length)+" unused connections";
  if(e.kind==="downgrade")return "Downgrade "+fmt(e.remove.length)+" components";
  return ({power:"Connect power grid",settled:"Placement settled",pipes:"Bury pipes",fluids:"Connect fluids",
    merge:"Merge outputs",beacons:"Fit beacons",controls:"Add flow controls",legalize:"Finalize block positions"})[e.kind]||cap(e.kind);
}
function seekStep(i,manual=true){
  const last=lastFrame(),previous=replaySnapshot();
  replayStep=clamp(i,0,last);
  if(manual||replayStep===last)stopReplay();
  const frame=replaySnapshot();
  const label=frame?.label||eventName(trace.events[replayStep-snapshots.length]);
  $("step-label").title=$("step-label").textContent=label;
  $("step-count").textContent=fmt(replayStep+1)+" / "+fmt(last+1);
  $("timeline").value=replayStep+1;
  $("timeline").setAttribute("aria-valuetext",label);
  $("step-back").disabled=replayStep===0;
  $("step-forward").disabled=replayStep===last;
  $("chapter").value=chapters.findLast(([,start])=>start<=replayStep)?.[1]??0;
  $("parameters").querySelectorAll("[data-chapter]").forEach(b=>b.classList.toggle("on",b.dataset.chapter===$("chapter").value));
  if(previous||frame)redraw(!!frame);
  else scheduleDraw();
  inspect();
}
function playSteps(){
  if(replayStep===lastFrame())seekStep(0);
  $("play").innerHTML=icon("pause");$("play").setAttribute("aria-label","Pause");
  replayTimer=setInterval(()=>seekStep(replayStep+1,false),1000/Number($("speed").value));
}
$("play").onclick=()=>replayTimer?stopReplay():playSteps();
$("step-back").onclick=()=>seekStep(replayStep-1);
$("step-forward").onclick=()=>seekStep(replayStep+1);
$("timeline").oninput=e=>seekStep(e.target.valueAsNumber-1);
$("chapter").onchange=e=>seekStep(+e.target.value);
$("speed").onchange=()=>{if(replayTimer){stopReplay();playSteps();}};
let scene=null;
function resetScene(){scene=null;}
function sceneData(){
  let limit=layer==="Replay"?Math.max(0,replayStep+1-snapshots.length):trace?.events?.length||0;
  if(scene?.i>limit)resetScene();
  if(!scene||scene.trace!==trace)scene={trace,historic:[],parts:[...(trace?.collectors||[])],blocks:0,groups:0,routes:new Map(),conflicts:[],round:0,i:0};
  while(scene.i<limit){
    const e=trace.events[scene.i++];
    if(e.coords){scene.previous=scene.pose;scene.pose=e.coords;}
    if(e.kind==="block")scene.blocks++;
    if(e.kind==="route"&&e.add&&e.net==null)scene.groups++;
    if(e.kind==="pipes")scene.parts=scene.parts.filter(p=>!p[0].startsWith("pipe"));
    if(e.remove){
      const removed=new Set(e.remove.map(p=>p.join(",")));
      scene.parts=scene.parts.filter(p=>!removed.has(p[1]+","+p[2]));
    }
    if(e.add)scene.parts.push(...e.add);
    if(e.net!=null){
      scene.routes.set(e.net,e);scene.round=e.round||scene.round;
      if(e.kind!=="reroute")scene.conflicts=[];
    }
    if(e.kind==="conflicts"){
      scene.round=e.round;scene.conflicts=e.conflicts;
      scene.historic.push(...e.conflicts);
    }
    scene.active=e;
  }
  if(layer!=="Replay"&&(physical()?.finished||physical()?.routing?.remaining_conflicts===0))scene.conflicts=[];
  scene.count=scene.parts.length+Array.from(scene.routes.values()).reduce((n,e)=>n+e.path.length,0);
  return scene;
}

function extractionDrill([x,y,d,size],side,installed){
  side=size||side;
  if(!visible(x,y))return;
  const z=camera.z,offset=Math.floor(side/2),c=installed?mint:blue;
  const l=x-offset,t=y-offset,cx=x+.5,cy=y+.5;
  fill(l+.05,t+.05,side-.1,side-.1,installed?"#25645d":"#29466a");
  outline(l+.17,t+.17,side-.34,side-.34,c,Math.min(1.5,z*.15));
  if(z*side>=13){
    stampIcon(side===5?"big-mining-drill":"electric-mining-drill",cx,cy,side*.62);
    const [u,v]=directions[d];
    arrow(cx+u*side*.37,cy+v*side*.37,d,side*.104,c);
  }
}
function extractionBelt([x,y,d]){
  if(!visible(x,y))return;
  fill(x,y,1,1,amber);
  if(camera.z>=3.7)arrow(x+.5,y+.5,d,.34,"#482a14");
}
function drawFloorplan(){
  const fl=mineLayout()||{},z=camera.z;
  const physicalStage=index(stage)>=index("placement")&&trace&&layer!=="Mines"&&!replaySnapshot();
  const patches=fl.patches||[],full=fl.fullPatches||patches;
  if(physicalStage){physicalDrawing(sceneData());return;}
  if(stage==="floorplan"&&subFocus==="bounds"){
    if(!running)guide(pin==="center"?"Click a loaded tile to pin the center · Esc cancels":"Click to set the factory center · Drag to pan");
    if(!previewWindow(fl)){drawCenter();drawMacros();return;}
    const b=previewWindow(fl);
    fill(b.x,b.y,b.width,b.height,"#7faedf1d");outline(b.x,b.y,b.width,b.height,blue,2);
    drawCenter();drawMacros();
    label(b.x+b.width/2,b.y+b.height/2-28/z,b.width+" × "+b.height+" tiles",blue);
    legend([["Production window",blue],["Center",amber],...(adjustedSite(fl)?[["Requested","#b4bec9"]]:[])]);return;
  }
  const scanning=running&&stage==="floorplan"&&!fl.drills;
  const capacity=scanning||layer!=="Map"&&layer!=="Replay";
  const mode=drillMode(fl),electric=mode==="electric",mixed=mode==="mixed";
  const selected=new Set((fl.drills||[]).map(([x,y])=>x+","+y));
  const matchDrill=mode===fl.drill;
  const labels=[];
  const activeBelts=new Set((fl.belts||[]).map(([x,y])=>x+","+y));
  for(const p of patches){
    const b=p.bounds,active=chosen===p.id||scanning&&p.id===patches.at(-1)?.id;
    const color=active?amber:p.selectedDrills?mint:colors[p.key]||blue;
    outline(b.x,b.y,b.width,b.height,color,active?2.5:1.2);
    const rate=mixed?p.mixedCapacity:electric?p.electricCapacity:p.capacity;
    const text=cap(p.key)+" · "+(+p.id.split("/").at(-1)+1);
    hits.push({x:b.x,y:b.y,w:b.width,h:b.height,patch:p.id,label:text+"\n"+fmt(rate)+" / min"});
    const big=full.find(r=>r.id===p.id);
    const positions=mixed?big?.mixedLayout:electric?big?.electricLayout:big;
    if((capacity||active)&&Array.isArray(positions?.drills)){
      for(const drill of positions.drills){
        const [x,y]=drill;
        const installed=matchDrill&&selected.has(x+","+y);
        ctx.globalAlpha=installed||capacity?1:.48;
        extractionDrill(drill,electric?3:5,installed);
        ctx.globalAlpha=1;
      }
      for(const belt of positions.belts||[]){
        ctx.globalAlpha=capacity||matchDrill&&activeBelts.has(belt[0]+","+belt[1])?1:.42;
        extractionBelt(belt);
      }
      ctx.globalAlpha=1;
    }
    if(active||(!chosen&&b.width*z>=84&&rate>0)){
      labels.push([b.x+b.width/2,b.y-12/z,(active?text+" · ":"")+compactRate(rate)+"/min",color]);
    }
  }
  for(const args of labels)label(...args);
  const b=previewWindow(fl);
  if(b){
    fill(b.x,b.y,b.width,b.height,"#7faedf1d");
    if(stage==="floorplan"&&subFocus==="pins"&&!running){
      // Keep placed rows visible while moving just the interface, without
      // showing the old routes that are about to be replaced.
      const events=displayedPlacement()?.trace?.events||[];
      for(const e of events){
        if(e.kind!=="block"&&e.kind!=="fluids")continue;
        for(const [name,x,y,w,h] of e.add||[]){
          if(!visible(x,y))continue;
          const c=machineColors[name]?.[1]||"#7290aa";
          fill(x-w/2+.05,y-h/2+.05,w-.1,h-.1,c+(w>1?"69":"35"));
          if(w>1&&z>=6)stampIcon(e.key?.split("/")[0]||name,x,y,Math.min(w,h)*.66);
        }
      }
    }
    outline(b.x,b.y,b.width,b.height,blue,1.6);
    label(b.x+b.width/2,b.y-14/z,(subFocus==="pins"?"Core · ":"")+b.width+" × "+b.height+" tiles",blue);
  }
  if(!capacity){
    for(const drill of fl.drills||[])extractionDrill(drill,fl.drillSize||5,true);
    for(const belt of fl.belts||[])extractionBelt(belt);
  }
  const wells=fl.pumpjacks||fl.oil?.wells||[];
  for(const [x,y,rate] of wells){
    if(!visible(x,y))continue;
    const c=fl.pumpjacks?mint:colors["crude-oil"];
    outline(x-1,y-1,3,3,c,1.5);
    if(z>4)stampIcon("pumpjack",x+.5,y+.5,2.8);
    hits.push({x:x+.5,y:y+.5,r:Math.max(1.5,4/z),label:"Pumpjack "+(fl.pumpjacks?"":"site ")+x+", "+y+" · "+fmt(rate)+" / min"+(fl.pumpjacks?"":" base")});
  }
  if(layer!=="Mines"){
    drawMacros();
    if(subFocus!=="discovery")drawPins(fl);
  }
  if(subFocus!=="pins")drawCenter();
  if(subFocus==="pins"||blankMap()&&subFocus==="discovery"||onVulcanus()){
    legend(subFocus==="pins"||onVulcanus()?[["Core",blue],["Inputs","#64daf9"],["Outputs",blue]]:[["Production window",blue]]);
    guide(pin?"Click a tile for "+clean(pin.split(":")[1])+". Esc cancels.":subFocus==="discovery"?"Blank map · all supplies arrive at the interface":"");
    return;
  }
  const keys=capacity||chosen?[[mixed?"Available mixed drills":electric?"Available electric":"Available big drills",blue],...(matchDrill&&selected.size?[[layer==="Mines"?"Placed drills":"Proposed drills",mint]]:[])]:[["Production",blue],["Proposed drills",mint]];
  if(wells.length)keys.push(fl.pumpjacks?["Pumpjacks",mint]:["Oil wells",colors["crude-oil"]]);
  legend([...keys,["Belts",amber],...(Object.keys(options.planning.inputs).length?[["Input pins","#64daf9"]]:[])]);
  guide(pin?"Click a tile for "+clean(pin.split(":")[1])+" "+pin.split(":")[0]+". Esc cancels.":running&&stage==="floorplan"?patches.length+" patches evaluated":"");
}
function drawPins(fl){
  const b=previewWindow(fl),z=camera.z,previous={};
  // Use one list so neighbouring inlets and outlets on the same side
  // share label space. The marker itself stays on its real terminal.
  const items=["inputPins","pins"].flatMap(kind=>
    Object.entries({...previewPins(fl,kind),...options.floorplan[kind]}).map(([key,p])=>({key,p,kind}))
  ).filter(({p})=>Array.isArray(p)&&p.every(Number.isFinite)).sort((a,b)=>a.p[1]-b.p[1]);
  for(const {key,p,kind} of items){
    const input=kind==="inputPins";
    const dir=onVulcanus()&&b?(p[0]<b.x+b.width/2?-1:1):input?-1:1;
    const heading=(input?-dir:dir)===1?1:3;
    const byproduct=!input&&!(key in effectiveTargets()),excess=!input&&planning()?.byproducts?.[key];
    const value=pinKey(key,input);
    const x=p[0]+.5,y=p[1]+.5,c=pin===value?amber:input?"#64daf9":byproduct||excess?"#ca97ee":options.floorplan[kind][key]?mint:blue;
    const onTile=z>=14;
    const ly=onTile?y:Math.max(y,(previous[dir]??-Infinity)+23/z),lx=onTile?x:x+dir*29/z;previous[dir]=ly;
    fill(p[0],p[1],1,1,c+"40");outline(p[0],p[1],1,1,c,1.6);
    hits.push({x:p[0],y:p[1],w:1,h:1,label:cap(key)+(input?" input":" output")+" · "+p.join(", "),pin:byproduct?null:value});
    if(!onTile){
      line(x,y,lx-dir*8/z,ly,c,1.4/z);
      dot(x,y,3.2/z,c);dot(lx,ly,10.5/z,"#101820");
    }
    stampIcon(key.split("#")[0],lx,ly,onTile?.93:20/z);
    arrow(onTile?x+dir*(.5+6/z):lx-dir*14/z,ly,heading,3.4/z,c);
    if(key.includes("#"))label(lx-19/z,ly,"#"+key.split("#")[1],c,"right");
    if(isFluid(key)){
      dot(lx+7/z,ly+6/z,4/z,c);
      if(byproduct||excess)label(lx+19/z,ly,byproduct?"Drain":"+"+fmt(excess)+"/min",c,"left");
    }
    if(!onTile)hits.push({x:lx,y:ly,r:12/z,label:cap(key)+(input?" input":byproduct?" drain":" output")+" · "+p.join(", "),pin:byproduct?null:value});
  }
}
const directions=[[0,-1],[1,0],[0,1],[-1,0]];
const machineColors={
  foundry:["#874933","#ff9558"],
  "cargo-landing-pad":["#355744","#98cf8e"],
  roboport:["#525f7a","#abbbda"],
  "electric-furnace":["#865d43","#d39a6d"],
  "assembling-machine-1":["#535e6e","#91a7b7"],
  "assembling-machine-2":["#365e84","#87b8f5"],
  "assembling-machine-3":["#2f686d","#77c7bf"],
  "chemical-plant":["#534782","#a495e6"],
  "oil-refinery":["#605680","#b6a5dc"],
  "big-mining-drill":["#465c78","#94b5d6"],
  "electric-mining-drill":["#465c78","#94b5d6"],
  pumpjack:["#645675","#c0a6d2"]
};
function arrow(x,y,d,r,c){
  const [u,v]=directions[d];
  ctx.fillStyle=c;ctx.beginPath();ctx.moveTo(x+r*u,y+r*v);
  ctx.lineTo(x-r*(u*.8-v*.9),y-r*(v*.8+u*.9));
  ctx.lineTo(x-r*(u*.8+v*.9),y-r*(v*.8-u*.9));ctx.fill();
}
function visible(x,y,pad=3){
  return Math.abs(x-camera.x)<=camera.w/(2*camera.z)+pad&&Math.abs(y-camera.y)<=camera.h/(2*camera.z)+pad;
}
function entity(p){
  const [name,x,y,w,h,d,item,role]=p;
  if(!visible(x,y))return;
  const z=camera.z,l=x-w/2,t=y-h/2;
  if(machineColors[name]){
    const [base,edge]=machineColors[name];
    fill(l+.07,t+.07,w-.14,h-.14,base);outline(l+.2,t+.2,w-.4,h-.4,edge,clamp(.18*z,1,3));
    fill(l+.46,t+.46,w-.92,h-.92,"#10212c66");
    if(["cargo-landing-pad","roboport"].includes(name))stampIcon(name,x,y,w*.65);
    else if(item&&z>=8)stampIcon(item,x,y,2.17);
    if(item&&z<8&&name==="oil-refinery")stampIcon(item,x,y,3.3);
    if(z>13)for(const i of [l+.36,l+w-.36])for(const j of [t+.36,t+h-.36])dot(i,j,.085,"#0b1b25");
    hits.push({x:l,y:t,w,h,label:cap(name)+(item?"\n"+cap(item):"")});
  }else if(name==="solar-panel"||name==="accumulator"){
    const panel=name==="solar-panel";
    fill(l+.05,t+.05,w-.1,h-.1,panel?"#295e97":"#66847e");
    if(z>=4){
      outline(l+.12,t+.12,w-.24,h-.24,panel?"#88b9f8":"#bce4dc");
      if(panel)for(let i=1;i<3;i++){
        line(l+i,t,l+i,t+h,"#649ad6",.06);line(l,t+i,l+w,t+i,"#649ad6",.06);
      }
      else for(const i of [-.4,.4])dot(x+i,y,.27,"#bce4dc");
    }
    hits.push({x:l,y:t,w,h,label:cap(name)});
  }else if(name==="beacon"){
    fill(l+.1,t+.1,w-.2,h-.2,"#4f4763");
    dot(x,y,1.22,"#b297d7");dot(x,y,.9,"#514566");dot(x,y,.43,"#ccb8eb");
    hits.push({x:l,y:t,w,h,label:"Beacon"});
  }else if(name.includes("belt")||name.endsWith("splitter")){
    fill(l+.05,t+.05,w-.1,h-.1,role?"#7ab9b0":"#366663");
    if(name.endsWith("splitter"))fill(l+.18,t+.18,w-.36,h-.36,"#c4c997");
    if(z>=4)arrow(x,y,d,.32,role?"#132b32":"#acd0c7");
  }else if(name.endsWith("inserter")){
    const [a,b]=directions[d],c=name.startsWith("long")?"#e18170":"#c3c69b";
    line(x-.47*a,y-.47*b,x+.47*a,y+.47*b,c,.25);dot(x,y,.32,c);
    if(z>=12)arrow(x,y,(d+2)%4,.2,"#20272c");
  }else if(name.startsWith("pipe")){
    fill(l+.05,t+.05,.9,.9,"#627b97");
    if(name==="pipe-to-ground")arrow(x,y,d,.37,"#bccfe5");
    hits.push({x:l,y:t,w,h,label:cap(name)+(item?"\n"+cap(item):"")});
  }else if(name.endsWith("pump")){
    fill(l+.05,t+.05,w-.1,h-.1,"#67b7ca");arrow(x,y,d,.37,"#203a46");
  }else if(name==="substation"){
    fill(l+.1,t+.1,w-.2,h-.2,"#736446");
    outline(l+.15,t+.15,w-.3,h-.3,amber,1);
    dot(x,y,.42,amber);
  }else if(name.endsWith("pole")){
    dot(x,y,.48,"#ffcb80");
  }else fill(l+.05,t+.05,w-.1,h-.1,"#8c97a3");
}
function drawPath(e,hot){
  const path=e.path,z=camera.z;
  const color=hot?amber:"#4db2a1",width=hot?Math.max(3.2/z,.87):Math.max(1.25/z,.62);
  ctx.strokeStyle=color;ctx.lineWidth=width;ctx.lineJoin="round";ctx.lineCap="round";
  ctx.beginPath();
  for(let i=1;i<path.length;i++){
    const [x,y,,kind]=path[i-1],[u,v]=path[i];
    if(kind==="input")continue;
    ctx.moveTo(x+.5,y+.5);ctx.lineTo(u+.5,v+.5);
  }
  ctx.stroke();ctx.lineCap="butt";
  for(let i=0;i<path.length;i++){
    const [u,v,d,role]=path[i],x=u+.5,y=v+.5;
    if(role==="input"&&path[i+1]){
      const [a,b]=path[i+1];
      ctx.setLineDash([Math.max(3/z,.55),Math.max(3/z,.4)]);
      line(x,y,a+.5,b+.5,color,width*.68);ctx.setLineDash([]);
    }
    if(!visible(x,y))continue;
    if(role){fill(u+.04,v+.04,.92,.92,color);arrow(x,y,d,.39,"#1b3034");}
    else if(z>=8||(hot&&i%6===1))arrow(x,y,d,hot?Math.max(.33,1.5/z):.26,hot?"#583318":"#1a4c4b");
    if(z>3)hits.push({x:u,y:v,w:1,h:1,label:cap(trace.nets[e.net]?.item||"belt")+"\nConnection "+(e.net+1)});
  }
  if(hot)for(const [x,y] of [path[0],path.at(-1)])dot(x+.5,y+.5,Math.max(4/z,.5),amber);
}
function positions(s,i){
  const [w,lo,hi]=trace.rows[i];
  const [x,y,flip]=s.pose.slice(3*i,3*i+3);
  return [x,y+(flip===1?lo:-hi),w,hi-lo+1];
}
const pressureModes={forecast:"Forecast",actual:"Actual",delta:"Difference",conflicts:"Conflicts"};
function updateHeatTools(){
  const host=$("heat-tools");
  host.hidden=layer!=="Congestion";
  if(host.hidden)return;
  const hasRoutes=!!sceneData().routes.size;
  const current=hasRoutes||heatMode==="conflicts"?heatMode:"forecast";
  const signature=String(hasRoutes)+current;
  if(host.dataset.signature===signature)return;
  host.dataset.signature=signature;
  host.innerHTML=Object.entries(pressureModes).map(([id,title])=>
    `<button data-heat="${id}" class="${id===current?"on":""}" aria-pressed="${id===current}" ${!hasRoutes&&id!=="forecast"&&id!=="conflicts"?"disabled":""}>${title}</button>`).join("");
}
$("heat-tools").onclick=e=>{
  const b=e.target.closest("[data-heat]");if(!b)return;
  heatMode=b.dataset.heat;updateHeatTools();draw();inspect();
};
function pressure(s,v){
  const a=v?.estimate,actual=v?.routing?.actual,pitch=actual?.pitch||a?.pitch||8;
  if(s.pressure&&s.pressure.events===s.i&&s.pressure.report===actual&&s.pressure.estimate===a)return s.pressure;
  const bins=new Map();
  function bin(x,y){
    const u=Math.floor(x/pitch)*pitch,w=Math.floor(y/pitch)*pitch;
    const key=u+","+w;
    if(!bins.has(key))bins.set(key,{x:u,y:w,capacity:null,estimated:0,used:0,historic:0,current:0});
    return bins.get(key);
  }
  for(const [x,y,capacity] of a?.capacity||[])bin(x,y).capacity=capacity;
  for(const [x,y,value,capacity,conflicts] of a?.tiles||[]){
    const b=bin(x,y);b.estimated=value;b.capacity=capacity;b.predicted=conflicts||0;
  }
  if(actual?.tiles){
    for(const [x,y,used,capacity,claims] of actual.tiles){
      const b=bin(x,y);b.used=used;b.capacity=capacity;b.historic=claims||0;
    }
  }else{
    // Each path is the latest revision for this net. A surface footprint and
    // a buried crossing consume independent resources. Count the full span.
    for(const e of s.routes.values()){
      const path=e.path;
      for(let i=0;i<path.length;i++){
        const [x,y,d,role]=path[i];
        bin(x,y).used+=1/pitch;
        if(role!=="input"||!path[i+1])continue;
        const [u,w]=path[i+1],[dx,dy]=directions[d];
        for(let j=0;j<=Math.abs(x-u)+Math.abs(y-w);j++)bin(x+j*dx,y+j*dy).used+=1/pitch;
      }
    }
    for(const [x,y] of s.historic)bin(x,y).historic++;
  }
  for(const [x,y] of s.conflicts)bin(x,y).current++;
  let peak=0,hot=0,claims=0;
  const cells=Array.from(bins.values());
  for(const b of cells){
    const capacity=b.capacity==null?pitch:Math.max(.25,b.capacity);
    b.forecast=b.estimated/capacity;
    b.actual=b.used/capacity;
    b.delta=b.actual-b.forecast;
    peak=Math.max(peak,b.actual);
    hot+=b.used>(b.capacity??pitch)?1:0;
    claims+=b.historic;
  }
  return s.pressure={events:s.i,report:actual,estimate:a,cells,pitch,claims,peak:actual?.peak??peak,hot:actual?.congested??hot};
}
function heatStats(s,v){
  updateHeatTools();
  const a=v?.estimate;
  if(!a)return help("The forecast is available after placement.");
  if(!s.routes.size)return "<h3>Pre-route forecast</h3>"+estimateRows(a)+help(heatMode==="conflicts"?"Projected conflicts are shared tiles in the first search pass.":"Run routing to compare the estimate with actual paths.");
  const p=pressure(s,v);
  const live=running&&stage===active&&!v.routing?.actual;
  const top=p.cells.filter(c=>c.historic).sort((a,b)=>b.historic-a.historic).slice(0,5);
  const notes={
    forecast:"Projected connections per region, before routing.",
    actual:"Path usage includes buried spans. A load above capacity indicates pressure on local lanes.",
    delta:"Actual usage minus forecast. Orange regions carried more traffic than estimated.",
    conflicts:"Contested locations accumulated across router rounds. Resolved locations stay visible here."
  };
  return `<h3>${live?"Live":"Routed"} congestion</h3>
    <table class="patch-cap heat-table"><thead><tr><th>${p.pitch}×${p.pitch} tiles</th><th>Forecast</th><th>${live?"Live":"Actual"}</th></tr></thead>
    <tbody><tr><th>Peak load</th><td>${fmt(a.peak,2)}×</td><td>${fmt(p.peak,2)}×</td></tr>
    <tr><th>Overloaded</th><td>${fmt(a.congested)}</td><td>${fmt(p.hot)}</td></tr></tbody></table>`+
    detail(notes[heatMode])+
    (a.contested!=null?row("First pass · projected",fmt(a.contested)):"")+
    (v?.routing?.initial_conflicts!=null?row("First pass · observed",fmt(v.routing.initial_conflicts)):"")+
    row("Contested now",fmt(s.conflicts.length))+row("Claims across rounds",fmt(p.claims))+
    (top.length?rule+"<h3>Most contested regions</h3>"+help("Select a region to zoom in.")+top.map(b=>
      `<button class="jump" data-hotspot="${b.x},${b.y},${p.pitch}">${icon("pin")} ${b.x}, ${b.y}<b>${fmt(b.historic)} claims</b></button>`).join(""):"");
}
function paintPressure(s,v){
  const p=pressure(s,v),side=p.pitch,mode=s.routes.size||heatMode==="conflicts"?heatMode:"forecast";
  const claim=b=>s.routes.size?b.historic:b.predicted||0;
  const top=Math.max(1,...p.cells.map(claim));
  for(const b of p.cells){
    const value=mode==="conflicts"?claim(b):b[mode];
    const {x,y}=b;
    if(!visible(x+side/2,y+side/2,side))continue;
    let c;
    if(mode==="delta"){
      if(Math.abs(value)<.025)continue;
      c=value<=-.5?"#498ff3bc":value<0?"#79b9f679":value<.5?"#ffc06f93":"#ff824abd";
    }else if(mode==="conflicts"){
      if(!value)continue;
      const t=Math.log1p(value)/Math.log1p(top);
      c=t>.72?"#f95e58c3":t>.4?"#f29b56b8":"#e4c46b91";
    }else{
      if(!value)continue;
      c=value>1.5?"#fc6d64ae":value>1?"#ec9e50a1":value>.7?"#ddd57885":"#49b8b74e";
    }
    fill(x,y,side-.1,side-.1,c);
    if(mode==="conflicts"&&claim(b)>=top*.5&&camera.z*side>35)label(x+side/2,y+side/2,fmt(claim(b)),"#fff");
    const suffix=b.capacity==null?" · estimated capacity":"";
    hits.push({x,y,w:side,h:side,label:`Tile region ${x}, ${y}\nForecast ${fmt(b.forecast,2)}×`+
      (s.routes.size?`\nActual ${fmt(b.actual,2)}×${suffix}\nDemand ${fmt(b.used,2)} · capacity ${fmt(b.capacity??side,2)}\n${fmt(b.historic)} conflict claims`:`\n${fmt(b.predicted||0)} projected conflicts`)});
  }
  const colors=mode==="delta"?[["≤ −0.5×","#498ff3"],["Below forecast","#79b9f6"],["Above forecast","#ffc06f"],["≥ +0.5×","#ff824a"]]:
    mode==="conflicts"?[["Fewer claims","#e4c46b"],["Repeated","#f29b56"],["Most claims","#f95e58"]]:
    [["≤ 70%","#49b8b7"],["70–100%","#ddd578"],["Over 100%","#ec9e50"],["Over 150%",red]];
  if(mode==="forecast"&&v.estimate.blocked_pins.length){
    for(const [x,y] of v.estimate.blocked_pins)dot(x+.5,y+.5,3.7/camera.z,red);
    colors.push(["Blocked pins",red]);
  }
  if(mode!=="forecast"&&s.conflicts.length){
    for(const [x,y] of s.conflicts)dot(x+.5,y+.5,3/camera.z,"#ffd3cd");
    colors.push(["Contested now","#ffd3cd"]);
  }
  legend(colors);
}
function physicalDrawing(s){
  const z=camera.z,a=physical()?.estimate;
  const planningPose=s.pose&&(s.active?.coords||s.active?.kind==="block");
  if(s.pose&&(planningPose||layer==="Connections")){
    const anchors=Object.values(trace.anchors);
    const center=i=>{
      if(i>=trace.keys.length)return anchors[i-trace.keys.length];
      const [x,y,w,h]=positions(s,i);
      return [x+w/2,y+h/2];
    };
    if(layer==="Connections"||s.active?.coords){
      const actual=trace.nets?.filter(n=>n.start&&n.end);
      if(actual?.length&&layer!=="Replay"){
        for(const n of actual)line(n.start[0]+.5,n.start[1]+.5,n.end[0]+.5,n.end[1]+.5,"#a8c8ef8f",1.5/z);
      }else for(const [u,v] of trace.edges)line(...center(u),...center(v),"#88baff88",1.3/z);
    }
    for(const [i,key] of trace.keys.entries()){
      if(layer!=="Connections"&&i<s.blocks)continue;
      const [x,y,w,h]=positions(s,i);
      const changed=s.active?.coords&&(!s.previous||[0,1,2].some(d=>s.previous[3*i+d]!==s.pose[3*i+d]));
      fill(x,y,w,h,changed?"#48341f":"#1d3441");
      outline(x,y,w,h,changed?amber:"#6596ad",changed?2:1);
      if(Math.min(w,h)*z>8)stampIcon(key.split("/")[0],x+w/2,y+h/2,Math.min(w-.4,h-.4,Math.max(2.8,22/z)));
      hits.push({x,y,w,h,label:cap(key)});
    }
  }
  const bounds=physical()?.extraction?.interfaceBounds;
  if(bounds&&["Connections","Layout"].includes(layer)){
    const {x,y,width,height}=bounds;
    ctx.setLineDash([5/z,3/z]);outline(x,y,width,height,blue,1.5);ctx.setLineDash([]);
    label(x+width/2,y-12/z,"Core · "+width+" × "+height,blue);
  }
  const inputs=physical()?.extraction?.inputPins||activeResult("floorplan")?.inputPins||{};
  const inputMarkers=()=>{
    for(const [key,[x,y]] of Object.entries(inputs)){
      if(!visible(x,y,10))continue;
      const size=clamp(21/z,1.2,6),at=x-.35-size/2;
      if(bounds)outline(x,y,1,1,"#64daf9",1.7);
      dot(x+.5,y+.5,Math.max(.28,3/z),"#64daf9");stampIcon(key.split("#")[0],at,y+.5,size);
      hits.push({x:at,y:y+.5,r:size/2,label:cap(key)+" input · "+x+", "+y});
    }
  };
  if(layer==="Connections"&&s.pose){
    drawMacros();inputMarkers();
    if(options.floorplan.center)drawCenter();
    for(const sink of trace.sinks||[])stampIcon(sink.name,sink.x+2,sink.y,Math.max(2,18/z));
    legend([["Production blocks","#6596ad"],["Material connections",blue]]);
    return;
  }
  // Join buried pipe mouths even when the camera is zoomed out.
  if(!s.tunnels||s.tunnels.parts!==s.parts||s.tunnels.size!==s.parts.length){
    const ends=new Map(),spans=[];
    for(const p of s.parts)if(p[0]==="pipe-to-ground")ends.set(p[1]+","+p[2],p);
    for(const [,x,y,,,d,key] of ends.values()){
      if(d>1)continue;
      const [dx,dy]=directions[d];
      for(let i=1;i<=11;i++){
        const u=x-dx*i,v=y-dy*i,other=ends.get(u+","+v);
        if(other?.[5]===d+2&&other[6]===key){spans.push([x,y,u,v]);break;}
      }
    }
    s.tunnels={spans,parts:s.parts,size:s.parts.length};
  }
  ctx.setLineDash([3/z,2/z]);
  for(const span of s.tunnels.spans)line(...span,"#829abaaf",Math.max(.32,1.25/z));
  ctx.setLineDash([]);
  for(const p of s.parts)entity(p);
  if(z<8){
    for(let i=0;i<s.i;i++){
      const b=trace.events[i];
      if(b.kind!=="block")continue;
      const key=b.key.split("/")[0];
      const machines=b.add.filter(p=>p[6]===key&&machineColors[p[0]]);
      if(machines.length){
        const [,x,y]=machines[Math.floor(machines.length/2)];
        if(visible(x,y))stampIcon(key,x,y,Math.min(4.2,Math.max(2.7,19/z)));
      }
    }
  }
  for(const e of s.routes.values())if(e!==s.active)drawPath(e,false);
  if(s.active?.path)drawPath(s.active,true);
  if(layer==="Replay"){
    if(s.active?.kind==="route"&&s.active?.add)for(const [,x,y,w,h] of s.active.add)outline(x-w/2,y-h/2,w,h,amber,1.5);
    if(s.active?.kind==="power")for(const wire of trace.wires||[])line(...wire,"#f2b665bb",Math.max(.15,1.1/z));
    for(const [x,y] of s.active?.remove||[])outline(x-.5,y-.5,1,1,amber,1.5);
  }
  if(s.active?.kind==="block"&&s.pose){
    const r=positions(s,trace.keys.indexOf(s.active.key));
    outline(...r,amber,2.2);
  }
  if(onVulcanus())drawPins(physical()?.extraction||activeResult("floorplan"));
  else for(const sink of trace.sinks||[]){
    const fluid=sink.kind==="fluid"||isFluid(sink.name);
    const color=sink.byproduct||planning()?.byproducts?.[sink.name]?"#ca97ee":fluid?"#64daf9":"#9ac6e3";
    if(bounds)outline(sink.x,sink.y,1,1,color,1.7);
    dot(sink.x+.5,sink.y+.5,Math.max(.42,3/z),color);
    if(fluid){
      outline(sink.x-.2,sink.y-.2,1.4,1.4,color,1.5);
      hits.push({x:sink.x+.5,y:sink.y+.5,r:Math.max(1.5,9/z),label:cap(sink.name)+(sink.byproduct?" co-product drain":" pipe port")+(sink.rate!=null?" · "+compactRate(sink.rate)+" fluid/min":"")});
    }
    stampIcon(sink.name,sink.x+3,sink.y+.5,Math.max(2.5,17/z));
  }
  if(!onVulcanus())inputMarkers();
  for(const m of planning()?.macros||[]){
    const color="#ca97ee";
    outline(m.x,m.y,m.width,m.height,color,1.5);
    if(m.width*z>45)label(m.x+m.width/2,m.y-12/z,macroSpec(m)?.name||cap(m.product),color);
  }
  if(layer==="Congestion"||layer==="Power"){
    const wired=trace.wires||[];
    const powered=wired.length||s.parts.some(p=>p[0].endsWith("pole")||p[0]==="substation");
    if(!a&&!(layer==="Power"&&powered)){guide("Run placement to estimate routing demand and power access.");return;}
    const {w,h,x,y}=camera;
    fill(x-w/2/z,y-h/2/z,w/z,h/z,"#0b131bc7");
    if(layer==="Congestion"){
      paintPressure(s,physical());
    }else{
      if(powered){
        for(const wire of wired)line(...wire,"#f2b665bb",Math.max(.15,1.1/z));
        for(const [name,x,y] of s.parts){
          if(name.endsWith("pole")||name==="substation"){
            if(onVulcanus()){
              const size=name==="substation"?18:7;
              fill(x-size/2,y-size/2,size,size,"#ffb35a15");
              outline(x-size/2,y-size/2,size,size,"#ffb35a80");
            }
            dot(x,y,Math.max(.49,2/z),amber);
          }
          if(name==="solar-panel"||name==="accumulator")dot(x,y,1,name==="solar-panel"?blue:mint);
        }
      }else{
        for(const [x,y] of a.power_sites){
          fill(x-3,y-3,7,7,"#67c9bb22");dot(x+.5,y+.5,Math.max(.5,2.2/z),mint);
        }
      }
      for(const [x,y] of a?.blocked_power||[])dot(x+.5,y+.5,4/z,red);
      legend([[powered?"Power poles":"Estimated poles",powered?amber:mint],...(physical()?.refinement?.power?.panels?[["Solar",blue],["Storage",mint]]:[]),...(a?.blocked_power?.length?[["Initially blocked",red]]:[])]);
    }
  }else{
    for(const [x,y] of s.conflicts)dot(x+.5,y+.5,Math.max(2.8/z,.5),red);
    legend([["Assemblers","#77c7bf"],...(onVulcanus()?[["Foundries","#ff9558"],["Power",amber]]:[["Furnaces","#d39a6d"],["Beacons","#b297d7"]]),["Belts",mint],["Pipes","#819aba"],...(s.conflicts.length?[["Conflicts",red]]:[])]);
  }
}
function flowGraph(){
  const plan=planning()||{},records=plan.recipes||[],targets=effectiveTargets();
  const dependencies={...plan.dependencies};
  // Keep items selectable when the order has no valid estimate yet.
  if(!running&&!records.length&&!plan.macros?.length){
    for(const key of Object.keys(targets))dependencies[key]=config.recipeInputs?.[key]||[];
  }
  const nodes=new Map(),parents=new Map(),edges=[];
  function node(key,kind,rate){
    if(!nodes.has(key))nodes.set(key,{key,kind,rate,inputs:new Set(),outputs:new Set(),level:0});
    return nodes.get(key);
  }
  for(const [k,v] of Object.entries(plan.demand||{}))node(k,"source",v);
  function mergedPorts(inputs){
    const rates={};
    for(const [port,rate] of Object.entries(inputs||{})){
      const k=port.split("#")[0];
      rates[k]=(rates[k]||0)+rate;
    }
    return rates;
  }
  const macroItems=new Map();
  for(const m of plan.macros||[]){
    for(const [key,rate] of Object.entries(m.rates||{[m.product]:m.rate??m.capacity})){
      if(!rate)continue;
      macroItems.set(key,m);
      const total=rate+(plan.macroShortfalls?.[key]||0);
      node(key,key in targets&&Math.abs(targets[key]-total)<1e-8?"target":"macro",total).macro=true;
    }
  }
  for(const [k,v] of Object.entries(mergedPorts(plan.inputs))){
    // Keep the external belt distinct from the fixed producer, even if
    // both introduce the same item into the rest of the factory.
    if(macroItems.has(k)){
      const src=node("supplement/"+k,"external",v),dst=nodes.get(k);
      src.material=k;
      src.outputs.add(dst);dst.inputs.add(src);
      edges.push({src,dst,material:k,q:v});
    }else node(k,"external",v);
  }
  for(const key of new Set([...Object.keys(dependencies),...records.map(r=>r.key)])){
    const r=records.find(item=>item.key===key);
    node(key,key in targets&&!isFluid(key)?"target":"recipe",r?.rate??targets[key]);
    for(const material of Object.keys(r?.outputs||{[key]:1})){
      if(!parents.has(material))parents.set(material,[]);
      parents.get(material).push(key);
    }
  }
  for(const key of [...nodes.keys()]){
    const row=records.find(r=>r.key===key),macro=macroItems.get(key);
    const inputs=macro?mergedPorts(macro.inputs):row?.inputs||Object.fromEntries((dependencies[key]||[]).map(k=>[k,0]));
    for(const [material,q] of Object.entries(inputs)){
      const sameMacro=macro&&macroItems.get(material)===macro;
      for(const name of sameMacro?["supplement/"+material]:parents.get(material)||[material]){
        if(name===key||nodes.get(name)?.outputs.has(nodes.get(key)))continue;
        const src=node(name,"source",plan.demand?.[name]),dst=nodes.get(key);
        src.outputs.add(dst);dst.inputs.add(src);
        edges.push({src,dst,material,q});
      }
    }
  }
  const addOutput=(key,q,kind)=>{
    const target=node(kind+"/"+key,kind,q);
    target.material=key;
    for(const srcKey of parents.get(key)||[key]){
      const src=node(srcKey,"source",plan.demand?.[srcKey]);
      src.outputs.add(target);target.inputs.add(src);
      edges.push({src,dst:target,material:key,q});
    }
  };
  for(const [key,q] of Object.entries(targets)){
    if(isFluid(key)||nodes.get(key)?.kind==="macro")addOutput(key,q,"target");
  }
  for(const [key,q] of Object.entries(plan.byproducts||{}))if(q>0)addOutput(key,q,"drain");
  if(!nodes.size)return null;
  const stack=new Set(),seen=new Set();
  function depth(n){
    if(seen.has(n))return n.level;
    if(stack.has(n))return 0;
    stack.add(n);
    for(const p of n.inputs)n.level=Math.max(n.level,depth(p)+1);
    seen.add(n);stack.delete(n);return n.level;
  }
  const list=[...nodes.values()];
  const depthMax=Math.max(1,...list.map(depth));
  for(const n of list)if((n.kind==="target"||n.kind==="drain")&&!n.outputs.size)n.level=depthMax;
  const cols=Array.from({length:depthMax+1},()=>[]);
  for(const n of list)cols[n.level].push(n);
  const maxCount=Math.max(...cols.map(col=>col.length));
  const width=100,height=40,dx=132,dy=56;
  const spanX=depthMax*dx+width,spanY=Math.max(2,maxCount)*dy;
  function place(col,i){
    const step=Math.min(dy*1.65,spanY/col.length);
    col.forEach((n,j)=>{n.x=i*dx;n.y=spanY/2+(j-(col.length-1)/2)*step;});
  }
  cols.forEach(place);
  // Alternate crossing minimisation passes so the live graph stays legible.
  for(let pass=0;pass<6;pass++){
    const reverse=pass%2===1;
    for(let i=0;i<cols.length;i++){
      const j=reverse?depthMax-i:i,col=cols[j];
      const median=n=>{
        const points=Array.from(reverse?n.outputs:n.inputs,k=>k.y).sort((a,b)=>a-b);
        return points.length?(points[Math.floor(points.length/2)]+points[Math.floor((points.length-1)/2)])/2:n.y;
      };
      col.sort((a,b)=>median(a)-median(b));place(col,j);
    }
  }
  return {list,edges,cols,width,height,box:{x:0,y:-15,width:spanX,height:spanY+22}};
}
function paintFlow(){
  const data=flowGraph();
  grid();
  if(!data){
    showMacroMatches(null);
    empty(estimatePending?"Calculating requirements":"Production flow",estimateError||"Choose outputs to see their upstream ingredients.","layers");return;
  }
  const {list,edges,cols,width,height}=data;
  const selected=list.find(n=>n.key===selectedRecipe);
  const related=new Set(),active=new Set();
  if(selected){
    related.add(selected);
    for(const dir of ["inputs","outputs"]){
      const pending=[selected],visited=new Set();
      while(pending.length){
        const n=pending.shift();if(visited.has(n))continue;visited.add(n);
        for(const m of n[dir]){
          active.add(dir==="inputs"?m.key+"|"+n.key:n.key+"|"+m.key);
          related.add(m);pending.push(m);
        }
      }
    }
  }
  for(const highlighted of [false,true])for(const e of edges){
    if(highlighted!==active.has(e.src.key+"|"+e.dst.key))continue;
    const {src,dst}=e;
    const x=src.x+width,y=src.y,u=dst.x,v=dst.y;
    const color=highlighted?"#f3b564":selected?"#202c36":"#50677d";
    ctx.beginPath();ctx.moveTo(x,y);
    const d=Math.min(Math.abs(u-x)*.53,49);
    ctx.bezierCurveTo(x+d,y,u-d,v,u,v);
    ctx.lineWidth=highlighted?2.5:1.55;ctx.strokeStyle=color;ctx.stroke();
    ctx.fillStyle=color;ctx.beginPath();ctx.moveTo(u,v);ctx.lineTo(u-5,v-3.5);ctx.lineTo(u-5,v+3.5);ctx.fill();
  }
  for(const n of list){
    const {x,y,kind,key,rate}=n;
    const valueKey=n.material||key;
    const c=kind==="macro"?"#d6a5fa":kind==="external"?"#64daf9":kind==="drain"?"#ca97ee":kind==="target"?amber:kind==="source"?mint:blue;
    ctx.globalAlpha=selected&&!related.has(n)?.32:1;
    fill(x,y-height/2,width,height,kind==="target"?"#382a20":kind==="source"?"#153430":"#203043");
    outline(x,y-height/2,width,height,key===selectedRecipe?"#fff":c,key===selectedRecipe?2.5:1);
    stampIcon(valueKey,x+19,y,30);
    if(isFluid(valueKey))dot(x+30,y+10,4,"#64daf9");
    const offers=!running&&layer==="Flow"&&matchingMacros(valueKey).length;
    const custom=options.synthesis.overrides?.[onVulcanus()?config.vulcanus?.products?.[key]:key];
    if(custom&&!running&&layer==="Flow"){
      dot(x+2,y-height/2+2,8,"#ffb35a");
      stampIcon(custom.building||custom.modules?.[0]||"assembling-machine-3",x+2,y-height/2+2,13);
    }
    if(offers){
      dot(x+width-3,y-height/2+2,9,"#ba96ec");
      line(x+width-7,y-height/2+2,x+width+1,y-height/2+2,"#261637",1.7);
      line(x+width-3,y-height/2-2,x+width-3,y-height/2+6,"#261637",1.7);
    }
    ctx.font="600 15px monospace";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillStyle="#e4f0f8";
    const val=compactRate(rate);
    ctx.fillText(val,x+66,y,60);
    ctx.globalAlpha=1;
    const pad=offers?7:0;
    hits.push({x,y:y-height/2-pad,w:width+pad,h:height+pad,recipe:key,
      label:cap(valueKey)+(kind==="target"?" · Factory output":n.macro?" · Macro":kind==="drain"?" · Surplus":kind==="external"?(onVulcanus()?" · Cargo landing pad":" · External input"):"")+
        (rate!=null?"\n"+compactRate(rate)+" "+unit(valueKey):"")+
        (offers?"\nClick to see matching macros":"")});
  }
  showMacroMatches(selected,width);
  legend([["Raw inputs",mint],...(list.some(n=>n.kind==="macro")?[["Macro","#d6a5fa"]]:[]),...(list.some(n=>n.kind==="external")?[[onVulcanus()?"Landing pad":"External","#64daf9"]]:[]),["Recipes",blue],["Outputs",amber],...(list.some(n=>n.kind==="drain")?[["Drains","#ca97ee"]]:[]),...(list.some(n=>isFluid(n.material||n.key))?[["Fluids","#64daf9"]]:[])]);
  guide(estimatePending?"Updating requirements…":layer==="Flow"&&!running&&!selected?onVulcanus()?"Click an item to set equipment or imports":"Click an item to set equipment or connect a macro":"");
}
function paintCell(c=cell()){
  grid();
  if(!c){
    if(layer==="Library")empty("Cell library",libraryError||(catalogs?"No matching cells.":"Loading available libraries…"),"library");
    else empty("Mapped rows",results().synthesis&&!results().synthesis.legacy?"No item rows in this design.":"Run Synthesis to generate physical rows for this order.","library");
    return;
  }
  fill(0,0,c.width,c.height,"#20314166");
  ctx.setLineDash([5/camera.z,4/camera.z]);outline(0,0,c.width,c.height,"#6483a3");ctx.setLineDash([]);
  for(const p of c.entities){
    const [name,x,y,w,h]=p;
    const before=hits.length;entity(p);
    if(hits.length===before)hits.push({x:x-w/2,y:y-h/2,w,h,label:cap(name)+(p[6]?" · "+cap(p[6]):"")});
  }
  // Bank-local rail endpoints carry the material names in the emitted geometry.
  // Leave the approach tile clear and keep the marker outside the footprint.
  if(camera.z>=7){
    for(const [x,y,side,key,rate] of c.ports||[]){
      const dx=x===0?-1:x===c.width-1?1:0,dy=dx?0:y===0?-1:1;
      const u=x+.5+1.1*dx,v=y+.5+1.1*dy;
      const color=side==="in"?blue:amber;
      line(x+.5,y+.5,u,v,color,1.5/camera.z);
      dot(u,v,.47,color);dot(u,v,.39,"#222d37");stampIcon(key.split("#")[0],u,v,.73);
      hits.push({x:u,y:v,r:.48,label:cap(key.replace("#"," · "))+" · "+compactRate(rate)+" / min "+side});
    }
    for(const [name,x,y,,,d,item] of c.entities){
      if(!item||!name.includes("belt")||d%2!==1)continue;
      const side=x===.5?-1:x===c.width-.5?1:0;
      if(!side)continue;
      // Output rails leave the row. Ingredient rails enter it.
      const forward=d===1?1:-1;
      if(item===c.recipe?forward!==side:forward===side)continue;
      const end=x+1.17*side;
      line(x+.5*side,y,end,y,"#8eb6b8",1/camera.z);
      dot(end,y,.46,"#222d37");stampIcon(item,end,y,.78);
      hits.push({x:end,y,r:.45,label:cap(item)+(side<0?" · Left rail":" · Right rail")});
    }
  }
  const present=token=>c.entities.some(([name])=>name.includes(token));
  const keys=[["Machines","#77c7bf"]];
  if(present("beacon"))keys.push(["Beacons","#b297d7"]);
  if(present("belt"))keys.push(["Belts",mint]);
  if(present("inserter"))keys.push(["Inserters","#c3c69b"]);
  if(present("pipe"))keys.push(["Pipes","#819aba"]);
  if(c.ports?.length)keys.push(["Inputs",blue],["Outputs",amber]);
  legend(keys);
}
let artwork=null;
async function loadArtwork(){
  if(artwork?.id===job.id)return;
  const current=artwork={id:job.id};
  $("png").disabled=true;
  $("art-status").textContent="Loading local artwork…";
  try{
    const d=await get("/api/designs/"+job.id+"/render");
    if(current!==artwork)return;
    const sprites={};
    await Promise.all(Object.entries(d.files).map(async ([name,url])=>{
      const img=new Image();img.src=url;
      await img.decode();sprites[name]=img;
    }));
    if(current!==artwork)return;
    const terrain=results().map;
    Object.assign(d,{ores:terrain.resources,water:terrain.water,colors});
    const fallback=e=>{
      const [w,h]=d.sizes[e.name],turn=e.direction/4;
      if(assets[e.name]&&w>1&&h>1){
        stampIcon(e.name,e.x,e.y,Math.min(w,h)*.96);
      }else entity([e.name,e.x,e.y,turn%2?h:w,turn%2?w:h,turn,e.recipe||e.item||e.fluid,e.underground]);
    };
    current.paint=factoryPainter(d,sprites,fallback);
    const missing=Object.keys(d.sizes).filter(name=>!d.art[name]);
    const title=Object.keys(d.art).length?(d.spaceAge?"Local game art":"Local art · express belt sprites"):"Schematic symbols";
    $("art-status").textContent=title+(missing.length&&Object.keys(d.art).length?" + symbols":"");
    $("art-status").title=missing.length?"Symbols for "+missing.map(cap).join(", "):title;
  }catch(err){
    if(current!==artwork)return;
    $("art-status").textContent="Schematic view · local art unavailable";
    $("art-status").title=err.message;
  }
  $("png").disabled=false;scheduleDraw();
}
function paintRender(){
  const {x,y,z,w,h}=camera,r=results().map.radius;
  const l=Math.max(-r,Math.floor(x-w/2/z)),t=Math.max(-r,Math.floor(y-h/2/z));
  const u=Math.min(r,Math.ceil(x+w/2/z)),v=Math.min(r,Math.ceil(y+h/2/z));
  if(l>=u||t>=v)return;
  fill(l,t,u-l,v-t,"#504f34");
  artwork.paint(ctx,[l,t,u-l,v-t],z);
}
$("png").onclick=()=>{
  const id=job.id;
  map.toBlob(blob=>{
    if(!blob){notice("Couldn't create the PNG.");return;}
    const a=document.createElement("a");
    a.download="factory-"+id.slice(0,8)+".png";a.href=URL.createObjectURL(blob);
    a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  });
};
function draw(){
  if(stage==="simulation"&&layer!=="Library")return;
  const {x,y,z,w,h}=camera;
  if($("workspace").hidden||!w||!h)return;
  const dpr=window.devicePixelRatio||1;
  ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);ctx.translate(w/2-z*x,h/2-z*y);ctx.scale(z,z);
  $("empty").hidden=true;$("tip").hidden=true;hits=[];legend([]);guide();
  if(layer!=="Flow"){showMacroMatches(null);map.classList.remove("flow-item");}
  map.classList.toggle("pinning",!running&&(exploring||pin||stage==="floorplan"&&subFocus==="bounds")&&layer==="Map");
  $("zoom").textContent=fmt(100*z/camera.base,0)+"%";
  const snapshot=replaySnapshot();
  if(snapshot?.stage==="planning"||snapshot?.stage==="synthesis")paintFlow();
  else if(layer==="Render"&&artwork?.paint)paintRender();
  else if(layer==="Flow")paintFlow();else if(cellView())paintCell();else paintMap();
  if(hover&&layer==="Map"&&!grab&&!running&&(pin||stage==="floorplan"&&subFocus==="bounds")){
    const [px,py]=hover;
    const x=Math.floor(camera.x+(px-camera.w/2)/camera.z),y=Math.floor(camera.y+(py-camera.h/2)/camera.z);
    if(!results().map||!knownTile(results().map,x,y))return;
    if(isMacroAction()){
      const [kind,key]=pin.split(":");
      const spec=kind==="new"?config.macros[+key]:macroSpec(options.planning.macros[+key]);
      drawMacro(spec,null,x,y,true);
    }
    outline(x,y,1,1,amber,1.5);
    label(x+.5,y+1+20/z,x+", "+y,amber);
  }
}
function scheduleDraw(){
  if(drawFrame)return;
  drawFrame=requestAnimationFrame(()=>{drawFrame=0;draw();});
}
function redraw(refit=false){
  if($("workspace").hidden)return;
  const {clientWidth:w,clientHeight:h}=map,dpr=window.devicePixelRatio||1;
  if(!w||!h)return;
  if(map.width!==Math.round(w*dpr)||map.height!==Math.round(h*dpr)){
    map.width=Math.round(w*dpr);map.height=Math.round(h*dpr);
  }
  camera.w=w;camera.h=h;
  enterView();
  if(refit||!camera.ready)fit(mapBox());
  draw();
}
const coords=ev=>{
  const rect=map.getBoundingClientRect(),u=ev.clientX-rect.left,v=ev.clientY-rect.top;
  return [camera.x+(u-camera.w/2)/camera.z,camera.y+(v-camera.h/2)/camera.z,u,v];
};
const hit=(x,y)=>hits.findLast(h=>h.w?x>=h.x&&x<=h.x+h.w&&y>=h.y&&y<=h.y+h.h:Math.hypot(h.x-x,h.y-y)<h.r);
function zoom(factor,dx=0,dy=0){
  const z=clamp(camera.z*factor,.08,75);
  camera.x+=dx*(1/camera.z-1/z);camera.y+=dy*(1/camera.z-1/z);camera.z=z;
  camera.ready=true;scheduleDraw();
}
$("fit").onclick=$("zoom").onclick=()=>redraw(true);
$("site-fit").onclick=()=>{
  const r=physical()?.regions?.site,m=results().map;
  fit(r||mapArea(m));
  camera.ready=true;draw();
};
$("zoomIn").onclick=()=>zoom(1.35);$("zoomOut").onclick=()=>zoom(1/1.35);
$("expand").onclick=()=>{document.querySelector(".desktop").classList.toggle("expanded");redraw();};
map.onwheel=ev=>{
  ev.preventDefault();$("tip").hidden=true;
  if(typeof isPan==="function"&&isPan(ev)){
    camera.x+=ev.deltaX/camera.z;camera.y+=ev.deltaY/camera.z;
    camera.ready=true;scheduleDraw();return;
  }
  const [,,u,v]=coords(ev);
  zoom(Math.exp(-clamp(ev.deltaY,-120,120)*(ev.ctrlKey?.012:.0028)),u-camera.w/2,v-camera.h/2);
};
if(typeof pinch==="function")pinch(map,zoom);
map.onpointerdown=ev=>{
  if(ev.button!==0)return;
  map.setPointerCapture(ev.pointerId);
  grab={u:ev.clientX,v:ev.clientY,x:camera.x,y:camera.y};
  if(exploring&&ev.shiftKey&&!running&&!loading)grab.start=grab.end=chunkAt(...coords(ev));
  $("tip").hidden=true;
};
map.onpointermove=ev=>{
  const [x,y,u,v]=coords(ev),tip=$("tip");
  $("coords").textContent=layer==="Flow"?"":exploring?"Chunk "+chunkAt(x,y).join(", "):Math.floor(x)+", "+Math.floor(y);
  if(grab?.start){grab.end=chunkAt(x,y);scheduleDraw();return;}
  if(grab){
    if(Math.hypot(grab.u-ev.clientX,grab.v-ev.clientY)>4)grab.moved=true;
    if(grab.moved){
      camera.x=grab.x+(grab.u-ev.clientX)/camera.z;camera.y=grab.y+(grab.v-ev.clientY)/camera.z;
      camera.ready=true;scheduleDraw();
    }
    return;
  }
  if(layer==="Map"&&!running&&((exploring&&!knownTile(results().map,Math.floor(x),Math.floor(y)))||pin||stage==="floorplan"&&subFocus==="bounds")){hover=[u,v];scheduleDraw();return;}
  if(exploring&&hover){hover=null;scheduleDraw();}
  const target=hit(x,y);
  map.classList.toggle("flow-item",layer==="Flow"&&!!target?.recipe&&!running);
  tip.hidden=!target||!$("flow-macros").hidden;
  if(!tip.hidden){
    tip.textContent=target.label;tip.style.left=Math.max(0,Math.min(camera.w-tip.offsetWidth-6,u+15))+"px";
    tip.style.top=Math.max(0,Math.min(camera.h-tip.offsetHeight-6,v+13))+"px";
  }
};
map.onpointerup=ev=>{
  const {moved,start}=grab||{};grab=null;hover=null;
  if(moved||ev.button!==0)return;
  const [x,y]=coords(ev),target=hit(x,y);
  if(exploring&&!running&&!loading&&(start||!knownTile(results().map,Math.floor(x),Math.floor(y)))){
    const end=chunkAt(x,y);
    selectChunks(start||end,end);
    if(!start&&!ev.shiftKey&&selectedChunks.size===1&&selectedChunks.has(end.join(",")))loadSelectedChunks();
    return;
  }
  if(!running&&!loading&&layer==="Map"&&stage==="floorplan"&&subFocus==="bounds"){
    const xy=[Math.floor(x),Math.floor(y)];
    if(!knownTile(results().map,...xy)){notice("Load this area in Map before placing the factory.");return;}
    setCenter(xy);notice("Factory center set to "+xy.join(", "));return;
  }
  if(!running&&!loading&&layer==="Map"&&(stage==="planning"||pin)){
    const mapData=results().map,xy=[Math.floor(x),Math.floor(y)];
    if(!mapData||!knownTile(mapData,...xy)){notice("Choose a loaded tile or add more chunks in Map.");return;}
    if(stage==="planning"){
      if(!pin&&target?.macro!=null){pickLocation("macro:"+target.macro);return;}
      if(!isMacroAction())return;
      const [action,index]=pin.split(":"),macros=options.planning.macros;
      const spec=action==="new"?config.macros[+index]:macroSpec(macros[+index]);
      if(!spec){notice("This macro is no longer available.");return;}
      if(!knownRect(mapData,xy[0]-2,xy[1]-1,spec.width+5,spec.height+2)){
        notice("Place the macro and its ports on loaded land.");return;
      }
      const entry={id:spec.id,x:xy[0],y:xy[1]};
      if(action==="new"){placeMacro(spec,...xy);return;}
      macros[+index]={...macros[+index],...entry};
      pin=null;preserveScroll();renderLayers();changed();return;
    }
    const [side,key]=pin.split(":");
    options.floorplan[side==="input"?"inputPins":"pins"][key]=xy;
    pin=null;preserveScroll();changed();return;
  }
  if(target?.pin&&!running&&!onVulcanus()&&stage==="floorplan"){pickLocation(target.pin);return;}
  if(target?.ore&&(stage==="map"||stage==="floorplan"&&onVulcanus())){chosen=target.ore;redraw(true);inspect();}
  if(layer==="Flow"&&!running)selectFlowItem(target?.recipe||"");
  if(target?.patch){$("inspector").scrollTop=0;chosen=chosen===target.patch?null:target.patch;redraw(true);inspect();}
};
map.onpointercancel=()=>{grab=null;hover=null;scheduleDraw();};
map.onpointerleave=()=>{
  if(hover){hover=null;scheduleDraw();}
  $("tip").hidden=true;$("coords").textContent="";
};
new ResizeObserver(()=>redraw(false)).observe(map);
document.onkeydown=ev=>{
  if($("workspace").hidden||$("popup").open||$("space-age").open||ev.target.matches("input,select")||ev.ctrlKey||ev.metaKey)return;
  if(layer==="Replay"){
    const move={ArrowLeft:replayStep-1,ArrowRight:replayStep+1,Home:0,End:lastFrame()};
    if(Object.hasOwn(move,ev.key)){ev.preventDefault();seekStep(move[ev.key]);return;}
    if(ev.key===" "){ev.preventDefault();$("play").click();return;}
  }
  if(ev.key.toLowerCase()==="f")redraw(true);
  if(ev.key==="Escape"){
    if(exploring&&selectedChunks.size){$("clear-chunks").click();return;}
    if(layer==="Flow"&&selectedRecipe){selectFlowItem("");return;}
    if(pin){pin=null;hover=null;preserveScroll();renderLayers();draw();}
    else if(document.querySelector(".desktop").classList.contains("expanded"))$("expand").click();
  }
};
async function init(){
  await refresh();
  const m=location.hash.match(/^#design\/([0-9a-f]{32})/);
  if(m)await openJob(m[1]);
  else if(location.hash==="#vulcanus"&&config.vulcanus)newDialog(config.export?undefined:blankTerrain(),"vulcanus");
}
init().catch(e=>notice(e.message));
