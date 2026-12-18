
"use strict";
const $=id=>document.getElementById(id);
const esc=x=>String(x??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const fmt=(q,d=1)=>q==null||!Number.isFinite(+q)?"—":Number(q).toLocaleString("en-US",{maximumFractionDigits:d});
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
  if(!url||typeof url!=="string"||!url.startsWith("data:image/"))return `<span class="iconFallback">${esc(abbrev(k))}</span>`;
  return `<img src="${esc(url)}" alt="${esc(cap(k))}">`;
}
const stages=["map","planning","synthesis","floorplan","placement","routing","refinement","export"];
const names=["Map","Planning","Synthesis","Floorplan","Placement","Routing","Refinement","Export"];
const stageTitle=k=>names[stages.indexOf(k)]||cap(k);
const packs=["automation","logistic","military","chemical","production","utility"].map(k=>k+"-science-pack");
const presets={
  science:Object.fromEntries(packs.map(k=>[k,60])),
  early:{[packs[0]]:60,[packs[1]]:90,[packs[2]]:60},
  modules:{...Object.fromEntries(packs.slice(0,5).map(k=>[k,60])),"speed-module-2":60},
  circuits:{"electronic-circuit":240,"advanced-circuit":60,"processing-unit":15},
  steel:{"steel-plate":180}
};
const defaults={
  map:{seed:78},planning:{targets:presets.science,center:null,inputs:{},macros:[]},
  synthesis:{assembler:3,beacons:"shared",speed:3,productivity:3,locked:[]},
  floorplan:{width:null,height:null,density:0.8,objective:"efficiency",drill:"mixed",pins:{},inputPins:{}},
  placement:{seed:45,iterations:80000,gap:4,vertical:0,balance:0.18,trials:1},
  routing:{retries:60,repair:true},refinement:{objective:"balanced",repair:true,cleanup:true},export:{}
};
const clone=data=>JSON.parse(JSON.stringify(data));
const stamp=time=>new Date(+time*1000).toLocaleString([],{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
let config={items:[],fluids:[],designs:[],surveys:[],export:false},job=null,options=clone(defaults),name="Nauvis factory";
let stage="map",running=false,started="",active="",halt=false,connection=null,loading=false;
let progress={},stats={},trace=null,layer="",pin=null,chosen=null,historyLog=[],activity="",lastError="",errorStage="";
let estimateData=null,estimateError="",estimatePending=false,estimateTimer,estimateTicket=0;
let runTimes={},stageTime=0,toastTimer,selectFile;
const results=()=>job?.results||{};
const firstMissing=()=>stages.find(k=>!results()[k]);
const lastStep=()=>stages.filter(k=>results()[k]).at(-1);
const index=k=>stages.indexOf(k);
const activeResult=key=>progress[key]??results()[key];
function equalSettings(a,b){
  if(a===b)return true;
  if(!a||!b||typeof a!=="object"||typeof b!=="object")return false;
  return Object.keys(a).length===Object.keys(b).length&&Object.keys(a).every(k=>Object.hasOwn(b,k)&&equalSettings(a[k],b[k]));
}
function firstDirty(){
  const original=job?.settings||{};
  return stages.find(k=>results()[k]&&Object.entries(options[k]).some(([n,v])=>{
    const old=Object.hasOwn(original[k]||{},n)?original[k][n]:defaults[k][n];
    if(k==="map"&&n==="terrain")return true;
    return !equalSettings(old,v);
  }));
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
  const opts=data!=null?{method:"POST",headers:{"Content-Type":"application/json","X-Factorio-EDA":"1"},body:JSON.stringify(data)}:{cache:"no-store"};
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
    $("connection").textContent=config.active?"Compiler busy":"Compiler connected";
    $("connection").className="ready";
    document.querySelectorAll(".tile").forEach(el=>el.disabled=false);
    const newMap=document.querySelector('.tile[data-action="new"]');
    newMap.querySelector("b").textContent=config.export?"Generate a map":"Cached survey";
    newMap.querySelector("span").textContent=config.export?"Choose a seed for a new peaceful world.":config.surveys?.length?"Open a surveyed world without launching Factorio.":"No cached maps. Load a survey file to start.";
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
function listRecent(host=$("recent"),query=$("recentSearch").value){
  const rows=config.designs.filter(d=>(d.name+" "+d.stage+" "+d.id).toLowerCase().includes(query.toLowerCase()));
  host.innerHTML=rows.map(d=>`<button class="recentRow" data-job="${esc(d.id)}">
    <span>${esc(d.name||"Nauvis factory")}</span><small>${esc(stageTitle(d.stage)||"Starting")}</small>
    <span class="pill ${esc(d.state)}">${esc(cap(d.state))}</span><small>${stamp(d.time)}</small>${icon("chev")}</button>`).join("")+
    (rows.length?"":`<p class="emptyRow">${query?"No matching designs.":"Completed stages and paused runs will appear here."}</p>`);
}
$("recentSearch").oninput=()=>listRecent();
function upload(kind){
  selectFile=kind;$("pickFile").value="";$("pickFile").click();
}
$("pickFile").onchange=async ev=>{
  const file=ev.target.files[0];
  if(!file)return;
  try{
    const data=JSON.parse(await file.text());
    if(selectFile==="import"){
      const res=await get("/api/import",data);
      $("popup").close();await openJob(res.id);
    }else{
      if(!data.resources||!data.seed||!data.radius)throw new Error("Choose a surveyed terrain JSON with a map seed, radius and resources.");
      if(selectFile==="replace"){
        options.map={seed:data.seed,terrain:data};renderSettings();changed();redraw(true);
      }else newDialog(data);
    }
  }catch(err){notice(err.message);}
};
function newDialog(terrain){
  const surveys=config.surveys||[];
  const cached=!terrain&&!config.export;
  if(cached&&!surveys.length){upload("terrain");return;}
  const title=terrain?"Load map survey":cached?"Open a cached survey":"Generate a map";
  formModal(title,`<label class="control"><span class="caption">Design name</span>
    <input name="name" maxlength="80" required value="Nauvis factory" autofocus></label>
    ${cached?`<label class="control"><span class="caption">Cached map seed</span><select id="newSeed" name="seed">${surveys.map(s=>`<option value="${s.seed}" ${s.seed===78?"selected":""}>${s.seed} · ${fmt(2*s.radius)} tiles</option>`).join("")}</select></label>`:
    `<label class="control"><span class="caption">Map seed</span><div class="between"><input type="number" id="newSeed" name="seed" min="1" max="4294967295" required value="${esc(terrain?.seed||78)}" ${terrain?"readonly":""}>${terrain?"":`<button type="button" class="secondary" id="random" title="Random seed">${icon("dice")}</button>`}</div></label>`}
    ${!terrain&&!cached&&surveys.length?`<div class="formGroup"><span class="caption">Cached surveys</span><div class="choices">${surveys.slice(0,8).map(s=>`<button class="secondary" type="button" data-seed="${esc(s.seed)}">${esc(s.seed)}</button>`).join("")}</div></div>`:""}
    <p class="help">${terrain?"The survey supplies deposits, water and obstacles.":cached?"Cached surveys support planning through refinement. Generating a new world and exporting require the headless engine.":"The compiler uses a cached survey when available, or generates a peaceful map in Factorio."}</p>`,
    terrain?"Load survey":"Run map stage",v=>{
      reset();name=String(v.get("name")).trim()||"Nauvis factory";
      options.map={seed:+v.get("seed"),...(terrain?{terrain}:{})};
      showWorkspace();selectStage("map");run("map");
    });
  if($("random"))$("random").onclick=()=>$("newSeed").value=Math.floor(Math.random()*4294967294)+1;
}
function showWorkspace(){
  $("welcome").hidden=true;$("workspace").hidden=false;
  $("designTitle").hidden=false;$("fileActions").hidden=false;
  $("rename").innerHTML=`<span>${esc(name)}</span>${icon("edit")}`;
  document.title=name+" · Factorio EDA";
}
function reset(){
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
$("rename").onclick=()=>formModal("Rename design",`<label class="control"><span class="caption">Name for the next run</span><input name="name" required maxlength="80" value="${esc(name)}"></label>`,"Apply",v=>{name=String(v.get("name")).trim()||name;showWorkspace();});
$("open").onclick=async()=>{
  await refresh().catch(err=>notice(err.message));
  modal("Open a design",`<div class="choices"><button class="secondary" data-action="new">${icon("plus")}New map</button><button class="secondary" data-action="terrain">${icon("map")}Load survey</button><button class="secondary" data-action="import">${icon("upload")}Import checkpoint</button></div><hr class="rule"><div id="otherDesigns" class="recent"></div>`,true);
  listRecent($("otherDesigns"),"");
};
document.addEventListener("click",e=>{
  const b=e.target.closest("button");
  if(!b)return;
  if(b.dataset.job){$("popup").close();openJob(b.dataset.job).catch(err=>notice(err.message));}
  if(b.dataset.action==="new")newDialog();
  if(["terrain","import"].includes(b.dataset.action))upload(b.dataset.action);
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
const resource=k=>`<span class="rowIcon">${image(k.split("#")[0])}${esc(clean(k))}</span>`;
const statsGrid=pairs=>`<div class="statgrid">${pairs.map(([k,v])=>`<div class="stat">${k}<b>${v}</b></div>`).join("")}</div>`;
const rule='<hr class="rule">';
const isFluid=key=>config.fluids?.includes(key)||config.inputFluids?.includes(key);
const unit=key=>isFluid(key)?"fluid/min":"items/min";
const capRate=key=>isFluid(key)?72000:1500;
const allProducts=(input=false)=>input&&config.inputItems?[...config.inputItems,...(config.inputFluids||[])]:Array.from(new Set([...config.items,...(config.fluids||[])]));
const targetsValid=()=>Object.keys(options.planning.targets).length&&
  Object.entries(options.planning.targets).every(([k,v])=>Number.isInteger(v)&&v>=1&&v<=capRate(k));
function productIcon(k){
  const [key,port]=k.split("#");
  return image(key)+(isFluid(key)?`<span class="drop">${icon("water")}</span>`:port?`<span class="drop">${esc(port)}</span>`:"");
}
const tag=key=>`<button type="button" class="itemBtn ${isFluid(key)?"fluid":""}" title="${esc(cap(key))}" aria-label="${esc(cap(key))}" data-product="${esc(key)}">${productIcon(key)}</button>`;
function centerForm(){
  const c=options.planning.center;
  const actual=results().floorplan?.center;
  const title=pin==="center"?"Cancel":c?"Move pin":"Pin on map";
  return `<section class="center-tool">
    <div class="between"><h3>Factory center</h3>
      <button type="button" id="pick-center" class="${pin==="center"?"armed":""}" aria-pressed="${pin==="center"}">${icon("pin")}${title}</button>
    </div>
    <div class="center-fields">${["X","Y"].map((label,i)=>`<label>${label}<input type="number" step="1" data-center="${i}" aria-label="Factory center ${label}" value="${esc(c?.[i]??"")}" placeholder="${esc(actual?.[i]??"Auto")}"></label>`).join("")}
      <button type="button" class="square" id="free-center" aria-label="Unpin factory center" title="Restore automatic center" ${!c?"disabled":""}>${icon("close")}</button>
    </div>${help(c?"Clear to restore automatic placement.":"Click a tile on the site map or enter X and Y. Leave both empty for automatic placement.")}</section>`;
}
function planningForm(){
  const target=options.planning.targets,keys=Object.keys(target);
  const preset=Object.keys(presets).find(k=>JSON.stringify(presets[k])===JSON.stringify(target))||"custom";
  const menu={science:"Six sciences",early:"Early science",modules:"Sciences + speed modules",circuits:"Circuit production",steel:"Steel smelting",custom:"Custom order"};
  return `<label><span class="caption">Starting point</span><select id="preset">${Object.entries(menu).map(([k,s])=>`<option value="${k}" ${preset===k?"selected":""}>${s}</option>`).join("")}</select></label>`+
    centerForm()+
    `<div class="between outputs-head"><h3>Outputs <small>${keys.length}</small></h3>
      <button type="button" class="secondary" id="add" ${keys.length>=allProducts().length?"disabled":""}>${icon("plus")}Add output</button>
    </div><div id="outputs-list">${keys.map(k=>`<div class="selected">
      ${tag(k)}
      <label class="rate-field ${isFluid(k)?"fluid":""}">
        <input type="number" data-rate="${esc(k)}" min="1" max="${capRate(k)}" step="1" value="${esc(Number.isFinite(target[k])?target[k]:"")}" aria-label="${esc(cap(k))} ${unit(k)}" required>
        <span>${unit(k)}</span>
      </label>
      <button type="button" class="square remove" data-remove="${esc(k)}" title="Remove ${esc(cap(k))}" aria-label="Remove ${esc(cap(k))}">${icon("close")}</button>
    </div>`).join("")||help("Add a product or fluid to plan production.")}</div>`+
    inputForm()+macroForm();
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
    help(items.length?"Enter an optional supply limit. The order determines the required rate. Set pin locations in Floorplan.":"Supply ingredients from outside the factory to skip local production.");
}
const macroSpec=m=>config.macros?.find(spec=>spec.id===m.id)||
  results().planning?.macros?.find(spec=>spec.id===m.id);
const itemStrip=obj=>Object.entries(obj||{}).map(([k,q])=>`<span title="${esc(cap(k))} · ${fmt(q)} / min">${image(k.split("#")[0])} ${fmt(q)}</span>`).join("");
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
function pinRow(k,input=false){
  const kind=input?"inputPins":"pins";
  const coords=options.floorplan[kind][k]||[];
  const fallback=activeResult("floorplan")?.[kind]?.[k]||[];
  const title=(input?"Input ":"Output ")+cap(k);
  return `<div class="selected ${pin===pinKey(k,input)?"picked":""}" data-pin-row="${esc(k)}" data-kind="${kind}">${tag(k)}`+
    [0,1].map(i=>`<input type="number" class="pin-input" data-axis="${i}" step="1" placeholder="${esc(fallback[i]??"")}" value="${esc(coords[i]??"")}" aria-label="${esc(title)} ${i?"Y":"X"}">`).join("")+
    `<button class="square" type="button" data-unpin="${esc(k)}" title="Restore automatic position" aria-label="Unpin ${esc(title)}">${icon("close")}</button></div>`;
}
function pinForm(){
  const ins=Object.keys(activeResult("synthesis")?.inputs||options.planning.inputs),outs=Object.keys(options.planning.targets);
  const rows=(keys,input)=>group(`<div class="pin-caption caption"><span>${input?"Input":"Output"}</span><span>X</span><span>Y</span></div>`+keys.map(k=>pinRow(k,input)).join(""));
  return `<div class="sectiontitle"><h3>Interface pins</h3><button type="button" id="clearPins">Clear all</button></div>`+
    help("Select an icon and click the map, or enter coordinates. Empty pairs are automatic.")+
    (ins.length?rows(ins,true):"")+rows(outs,false)+byproductList(planning(),true)+
    (options.planning.macros.length?rule+"<h3>Macros</h3>"+options.planning.macros.map((m,i)=>`<button type="button" class="jump" data-edit-macro="${i}">${esc(macroSpec(m)?.name||m.id)}<b>${m.x}, ${m.y} ${icon("edit")}</b></button>`).join("")+help("Edit positions in Planning."):"");
}
function byproductList(p,withPorts=false){
  const rows=Object.entries(p?.byproducts||{}).filter(([,q])=>q>0);
  if(!rows.length)return "";
  return rule+"<h3>Co-product drains</h3>"+help("Drain excess fluids to keep production running.")+
    rows.map(([key,q])=>{
      const xy=activeResult("floorplan")?.pins?.[key];
      const port=withPorts&&xy?" · "+xy.join(", "):"";
      return row(resource(key),fmt(q)+" / min"+esc(port));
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
  const unavailable=researchState(options.synthesis.locked);
  const tiers={0:"Off",1:"Tier 1",2:"Tier 2",3:"Tier 3"};
  return `<div class="sectiontitle"><h3>Research</h3><button type="button" id="technologies">${icon("edit")}Select tech</button></div>`+
    help(`${fmt(technologies().length-unavailable.size)} of ${fmt(technologies().length)} technologies unlocked`)+rule+
    `<h3>Production equipment</h3>`+help("Select the highest tiers available. Locked equipment falls back to a compatible lower tier.")+
    select("assembler","Assembler limit",{1:"Assembling machine 1",2:"Assembling machine 2",3:"Assembling machine 3"})+
    select("beacons","Beacon layout",{shared:"Share between rows",rows:"Dedicated to each row",off:"No beacons"})+
    select("speed","Speed modules",tiers)+select("productivity","Productivity modules",tiers)+
    help("Beacons require speed modules. Placement can change how many beacons and modules the rows share.")+
    (results().synthesis?.cells?.length?"":rule+help("Run Synthesis to generate the rows available for placement."));
}
function chooseTechnologies(){
  const locked=new Set(options.synthesis.locked),required=new Set(results().synthesis?.technologies||[]);
  const catalog=new Map(technologies().map(t=>[t.name,t]));
  modal("Unlocked production technologies",detail("Choose research for recipes, production equipment, modules, beacons and drills. Routing infrastructure is supplied separately.")+
    `<label class="search">${icon("search")}<input type="search" id="tech-query" aria-label="Find research" placeholder="Find technology, recipe or building" autofocus></label>
     <div class="between research-filter"><div class="segment" id="tech-filter">
       <button data-tech-filter="all">All</button><button data-tech-filter="locked">Locked</button>
       <button data-tech-filter="required" ${required.size?"":"disabled"}>Required</button>
     </div><div><button class="mini" id="unlock-all">Unlock all</button><button class="mini" id="lock-all">Lock all</button></div></div>
     <div id="research-list"></div>
     ${help("Unlocking a technology also unlocks its prerequisites. Locking a prerequisite disables dependent technologies.")}
     <div class="dialogActions"><span class="detail" id="tech-count"></span><span class="spacer"></span>
       <button id="cancel-tech">Cancel</button><button class="primary" id="apply-tech">Apply research</button></div>`,true);
  let filter="all";
  function render(){
    const query=$("tech-query").value.trim().toLowerCase().replaceAll("-"," ");
    const disabled=researchState(locked);
    for(const el of $("tech-filter").children)el.classList.toggle("on",el.dataset.techFilter===filter);
    const rows=technologies().filter(t=>(filter==="all"||(filter==="locked"?disabled:required).has(t.name))&&
      [t.name,...t.unlocks].some(k=>k.replaceAll("-"," ").includes(query)));
    $("research-list").innerHTML=rows.map(t=>{
      const missing=t.prerequisites?.filter(k=>disabled.has(k));
      const detail=missing?.length?"Requires "+missing.map(cap).join(", "):t.unlocks.map(cap).join(", ");
      return `<label><input type="checkbox" data-tech="${esc(t.name)}" ${disabled.has(t.name)?"":"checked"}>
         <span>${esc(cap(t.name))}<small>${esc(detail)}</small></span>
         ${required.has(t.name)?'<span class="pill">Required</span>':""}</label>`;
    }).join("")||'<p class="emptyRow">No matching research.</p>';
    $("tech-count").textContent=fmt(catalog.size-disabled.size)+" / "+fmt(catalog.size)+" unlocked";
  }
  function unlock(name,visited=new Set()){
    if(visited.has(name))return;
    visited.add(name);locked.delete(name);
    for(const k of catalog.get(name)?.prerequisites||[])unlock(k,visited);
  }
  $("research-list").onchange=e=>{
    const key=e.target.dataset.tech;
    if(e.target.checked)unlock(key);else locked.add(key);
    render();
    Array.from($("research-list").querySelectorAll("input")).find(el=>el.dataset.tech===key)?.focus({preventScroll:true});
  };
  $("tech-query").oninput=render;
  $("tech-filter").onclick=e=>{if(e.target.dataset.techFilter){filter=e.target.dataset.techFilter;render();}};
  $("unlock-all").onclick=()=>{locked.clear();render();};
  $("lock-all").onclick=()=>{for(const key of catalog.keys())locked.add(key);render();};
  $("cancel-tech").onclick=()=>$("popup").close();
  $("apply-tech").onclick=()=>{
    options.synthesis.locked=[...locked].sort();$("popup").close();renderSettings();changed();
  };
  render();
}
function parameterMarkup(){
  const imported=options.map.terrain||job?.mapSource==="survey";
  switch(stage){
    case "map":return group(numeric("seed","Nauvis seed",1,4294967295))+help(!config.export?"Use a cached seed or import a survey. New worlds and export require Factorio.":imported?"Rerunning the same seed keeps the imported survey. Changing the seed replaces it with a generated map.":"Generates a peaceful map with the Space Age profile.")+
      (!config.export&&config.surveys.length?group(`<div class="choices">${config.surveys.map(s=>`<button type="button" class="secondary" data-cached="${s.seed}">${s.seed}</button>`).join("")}</div>`):"")+
      group(`<button class="secondary" type="button" id="replaceMap">${icon("upload")}Replace survey</button>`)+
      rule+`<h3>Map source</h3><div class="mapMeta">${row("Surface","Nauvis")}${row("Enemies","Peaceful")}${row("Source",imported?"Imported JSON":"Factorio")}</div>`;
    case "planning":return planningForm();
    case "synthesis":return synthesisForm();
    case "floorplan":return pair(numeric("width","Width · tiles",8,300,1,true),numeric("height","Height · tiles",8,500,1,true))+
      group(`<label><span class="between caption"><span>Target density</span><b id="densityLabel">${fmt(options.floorplan.density*100)}%</b></span><input type="range" min=".2" max=".95" step=".01" data-option="density" value="${options.floorplan.density}"></label>`)+
      select("objective","Extraction objective",{efficiency:"Resource efficiency",capacity:"Maximum capacity"})+
      select("drill","Mining drills",{mixed:"Mixed · big and electric",big:"Big only",electric:"Electric only",auto:"Compare all three"})+rule+
      pinForm();
    case "placement":return group(numeric("seed","Placement seed",1,999999))+pair(numeric("trials","Candidates",1,4),numeric("iterations","Iterations",1,500000))+
      pair(numeric("gap","Horizontal gap",2,16),numeric("vertical","Vertical gap",0,8))+
      group(numeric("balance","Row balance weight",0,1,.01))+help("The annealer moves blocks to reduce connection cost and unused space. Greater balance weights spread free space across rows.")+
      rule+`<h3>Routability</h3>`+detail("The first congestion and power estimates become available when pin assignment finishes.");
    case "routing":return group(numeric("retries","Negotiation retries",0,150))+check("repair","Repair contested paths")+
      help("The router charges more for contested tiles on each pass. Underground directions use separate routing layers.")+rule+`<h3>Before routing</h3><div id="precheck"></div>`;
    case "refinement":return select("objective","Rank layouts by",{balanced:"Balanced",area:"Minimum core area",materials:"Minimum build cost"})+
      check("repair","Attempt local repairs")+check("cleanup","Remove redundant connections")+help("Trim unnecessary belt segments and underground pairs before export.")+rule+
      `<h3>Design rule checks</h3><div id="precheck"></div>`;
    case "export":return `<h3>Factorio export</h3>`+detail("Build the selected design with the headless engine and collect its blueprint and save.")+
      group(`<div class="card">${row("Profile","Space Age")}${row("Quality","Normal")}${row("Logistics","Belts")}${row("Power","External")}</div>`) +
      `<div id="downloads" class="links"></div>`+help("Throughput values in the design are requested rates. Measuring delivery requires running the factory.")+
      (!config.export?'<p class="error">The headless engine is unavailable.</p>':"");
  }
}
function renderSettings(){
  $("index").textContent="Stage 0"+(index(stage)+1);
  $("stageTitle").textContent=stageTitle(stage);
  $("parameters").dataset.stage=stage;
  $("parameters").innerHTML=parameterMarkup();
  $("parameters").scrollTop=0;
  if(stage==="export"){
    const result=results().export;
    if(result?.blueprint)$("downloads").innerHTML+=`<a download href="/designs/${job.id}/blueprint.txt">${icon("download")} Blueprint</a>`;
    if(result?.save)$("downloads").innerHTML+=`<a download href="/designs/${job.id}/factory.zip">${icon("download")} Factory save</a>`;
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
  const blocked=new Set([...Object.keys(options.planning.targets),...Object.keys(options.planning.inputs),...macroProducts()]);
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
    }else entries.push([k,input?null:isFluid(k)?600:60]);
    if(input)options.planning.inputs=Object.fromEntries(entries);
    updateProducts(input?options.planning.targets:Object.fromEntries(entries));
    const field=Array.from($("parameters").querySelectorAll(input?"[data-supply]":"[data-rate]")).find(el=>(el.dataset.supply||el.dataset.rate)===k);
    field?.focus({preventScroll:true});field?.select();
    field?.scrollIntoView({block:"nearest",inline:"nearest"});
  };
}
const macroProducts=()=>options.planning.macros.flatMap(m=>Object.keys(macroSpec(m)?.outputs||{}));
function chooseMacro(){
  const macros=config.macros||[];
  const reserved=new Set([...Object.keys(options.planning.targets),...Object.keys(options.planning.inputs),...macroProducts()]);
  const conflicts=spec=>Object.keys(spec.outputs).some(name=>reserved.has(name));
  modal("Add a macro",detail("Choose a reusable design, then click the map to place its top left corner. Rates are per minute.")+
    (macros.length?`<div class="macro-list">${macros.map((spec,i)=>`<button data-add-macro="${i}" ${conflicts(spec)?"disabled":""}>
        <span><b>${esc(spec.name)}</b><small>${spec.width} × ${spec.height} tiles${conflicts(spec)?" · Product already assigned":""}</small></span>
        <span class="strip">${itemStrip(spec.inputs)}${icon("right")}${itemStrip(spec.outputs)}</span></button>`).join("")}</div>`:
      help("No macros yet. Refine a single item output supplied entirely by external belts, without mining or fluids.")),true);
  $("modalBody").querySelectorAll("[data-add-macro]").forEach(el=>el.onclick=()=>{
    $("popup").close();pickLocation("new:"+el.dataset.addMacro);
  });
}
function updateProducts(targets){
  options.planning.targets={...targets};
  for(const k of Object.keys(targets))delete options.planning.inputs[k];
  for(const key of Object.keys(options.floorplan.pins))if(!(key in targets))delete options.floorplan.pins[key];
  for(const key of Object.keys(options.floorplan.inputPins))if(!(key.split("#")[0] in options.planning.inputs))delete options.floorplan.inputPins[key];
  pin=null;selectedRecipe="";renderSettings();changed();
}
function preserveScroll(){
  const top=$("parameters").scrollTop;
  renderSettings();$("parameters").scrollTop=top;
}
function setCenter(xy){
  options.planning.center=xy;
  pin=null;chosen=null;
  preserveScroll();drawStages();controls();renderLayers();redraw();inspect();
}
function pickLocation(key){
  if((key==="center"||key.startsWith("macro:"))&&stage!=="planning")selectStage("planning");
  pin=pin===key?null:key;
  chosen=null;layer="Map";
  renderLayers();preserveScroll();redraw();inspect();
}
$("site-center").onclick=()=>pickLocation("center");
function changed(){
  if(stage==="planning"){selectedRecipe="";$("inspector").scrollTop=0;estimate();inspect();}
  if(stage==="floorplan"||stage==="planning")scheduleDraw();
  if(stage==="synthesis")inspect();
  if(stage==="map"){renderLayers();redraw();}
  drawStages();controls();
}
$("parameters").oninput=ev=>{
  const el=ev.target,{option,rate,axis,center,supply,macro,coordinate}=el.dataset;
  if(macro!=null){
    options.planning.macros[+macro][coordinate]=el.valueAsNumber;
    if(layer!=="Map"){layer="Map";renderLayers();}
    drawStages();controls();redraw();return;
  }
  if(center!=null){
    const xy=Array.from($("parameters").querySelectorAll("[data-center]"),n=>n.value===""?null:n.valueAsNumber);
    options.planning.center=xy.every(v=>v===null)?null:xy;
    $("free-center").disabled=!options.planning.center;
    layer="Map";renderLayers();
    drawStages();controls();redraw();inspect();return;
  }
  if(option){
    options[stage][option]=el.type==="checkbox"?el.checked:el.tagName==="SELECT"?el.value:el.value===""?null:Number(el.value);
    if(stage==="synthesis"&&typeof defaults.synthesis[option]==="number")options.synthesis[option]=Number(el.value);
    if(option==="seed"&&stage==="map")delete options.map.terrain;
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
  if(ev.target.id==="preset"&&ev.target.value!=="custom")updateProducts(presets[ev.target.value]);
};
$("parameters").onclick=ev=>{
  const b=ev.target.closest("button");if(!b)return;
  const {product,remove,unpin,input,dropInput,moveMacro,dropMacro,editMacro}=b.dataset;
  if(b.id==="replaceMap")upload("replace");
  if(b.dataset.cached){options.map={seed:Number(b.dataset.cached)};renderSettings();changed();}
  if(b.id==="pick-center")pickLocation("center");
  if(b.id==="free-center")setCenter(null);
  if(b.id==="add")chooseProduct();
  if(b.id==="add-input"||input)chooseProduct(input,true);
  if(b.id==="add-macro")chooseMacro();
  if(b.id==="technologies")chooseTechnologies();
  if(dropInput){delete options.planning.inputs[dropInput];updateProducts(options.planning.targets);}
  if(dropMacro!=null){
    options.planning.macros.splice(+dropMacro,1);pin=null;
    preserveScroll();renderLayers();changed();
  }
  if(moveMacro!=null||editMacro!=null){pickLocation("macro:"+(moveMacro??editMacro));return;}
  if(product&&stage==="planning")chooseProduct(product);
  if(remove)updateProducts(Object.fromEntries(Object.entries(options.planning.targets).filter(([key])=>key!==remove)));
  if(stage==="floorplan"){
    const kind=b.closest("[data-kind]")?.dataset.kind;
    if(product){pickLocation(pinKey(product,kind==="inputPins"));return;}
    if(unpin){delete options.floorplan[kind][unpin];pin=null;}
    if(b.id==="clearPins"){options.floorplan.pins={};options.floorplan.inputPins={};pin=null;}
    preserveScroll();changed();
  }
};
$("reset").onclick=()=>{
  options[stage]=clone(defaults[stage]);
  if(stage==="planning")updateProducts(options.planning.targets);
  else{pin=null;renderSettings();changed();}
  renderLayers();
};
function showDemand(){
  if(!$("demand"))return;
  const data=estimateData||progress.planning||results().planning;
  const raw=data?.demand;
  const external=Object.entries(data?.inputs||{});
  $("demand").innerHTML=estimateError?`<p class="error help">${esc(estimateError)}</p>`:
    (estimatePending?help("Updating requirements…"):"")+
    (raw&&Object.keys(raw).length?`<div class="rows">${Object.entries(raw).map(([k,v])=>row(resource(k),fmt(v)+" "+unit(k))).join("")}</div>`+help("Nominal inputs per minute for the full order."):"")+
    (external.length?(Object.keys(raw||{}).length?rule+"<h3>External inputs</h3>":detail("External inputs"))+external.map(([k,q])=>row(resource(k),fmt(q)+" "+unit(k))).join(""):"")+
    (data?.macros?.length?rule+"<h3>Macro use / min</h3>"+data.macros.map(m=>row(resource(m.product),fmt(m.rate)+" / "+fmt(m.capacity))).join(""):"");
}
function estimate(){
  clearTimeout(estimateTimer);
  const ticket=++estimateTicket;
  if(!targetsValid()){
    estimateData={recipes:[],rows:[],demand:{}};
    estimatePending=false;
    estimateError=Object.keys(options.planning.targets).length?"Use whole rates of 1–1,500 items/min or 1–72,000 fluid/min.":"Select at least one output to run Planning.";
    showDemand();inspect();redraw();return;
  }
  estimatePending=true;estimateError="";showDemand();
  estimateTimer=setTimeout(async()=>{
    try{
      const data=await get("/api/estimate",options.planning);
      if(ticket!==estimateTicket)return;
      estimateData=data;
    }catch(err){
      if(ticket===estimateTicket){estimateData={recipes:[],rows:[],demand:{}};estimateError=err.message;}
    }
    finally{
      if(ticket===estimateTicket){
        estimatePending=false;
        if(stage==="planning"){showDemand();redraw();inspect();}
      }
    }
  },220);
}

function currentStatus(k){
  if(running&&k===active)return "running";
  if(lastError&&k===errorStage)return "error";
  if(index(firstDirty())>=0&&index(k)>=index(firstDirty())&&results()[k])return "edited";
  if(results()[k])return "complete";
  return k===firstMissing()?"ready":"pending";
}
function drawStages(){
  $("stages").innerHTML=stages.map((k,i)=>{
    const state=currentStatus(k),dirty=firstDirty();
    const disabled=running||loading||(firstMissing()&&i>index(firstMissing()))||(dirty&&i>index(dirty));
    const symbol=state==="complete"?icon("check"):state==="running"?icon("loader","spin"):state==="error"?icon("alert"):i+1;
    const text=state==="complete"&&runTimes[k]?duration(runTimes[k]):cap(state);
    return `<button data-stage="${k}" class="${state} ${k===stage?"active":""}" ${k===stage?'aria-current="step"':""} ${disabled?"disabled":""}><span class="stageMark">${symbol}</span><span class="stageName">${names[i]}<small>${text}</small></span></button>`;
  }).join("");
}
const duration=ms=>ms<1000?Math.round(ms)+" ms":(ms/1000).toFixed(1)+" s";
$("stages").onclick=ev=>{
  const k=ev.target.closest("button")?.dataset.stage;
  if(k)selectStage(k);
};
const previousResult=k=>results()[stages[index(k)-1]];
function controls(){
  const status=currentStatus(stage),dirty=firstDirty(),done=!!results()[stage];
  const editable=!running&&!loading&&(!dirty||index(dirty)>=index(stage));
  const allowed=editable&&(stage!=="export"||config.export)&&(stage!=="planning"||targetsValid());
  const next=stages[index(stage)+1];
  const edited=dirty&&index(stage)>=index(dirty);
  $("reset").disabled=!editable||stage==="export";
  $("run").disabled=!allowed;
  $("run").hidden=running;
  $("run").innerHTML=done?`${icon("reset")}Rerun ${stageTitle(stage)}`:`${icon("play")}Run ${stageTitle(stage)}`;
  $("next").hidden=running||!done||!next||edited;
  $("run").classList.toggle("again",!$("next").hidden);
  $("next").innerHTML=next?`${results()[next]?"View":"Continue to"} ${stageTitle(next)} ${icon("right")}`:"";
  $("runAll").hidden=running;
  const resume=job?.state==="paused"&&firstMissing()===stage;
  $("runAll").innerHTML=icon("fast")+(resume?"Resume through":"Run through");
  $("runAll").disabled=!allowed||stage==="export";
  $("cancel").hidden=$("pause").hidden=!running;
  $("pause").disabled=halt||active==="export";
  $("pause").innerHTML=icon("pause")+(halt?"Pausing…":"Pause after stage");
  $("dirty").hidden=running||!edited;
  $("dirty").textContent=!edited?"":dirty==="planning"?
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
  $("playback").hidden=!results().placement;
  if(job?.id)$("playback").href="/replay.html?job="+job.id+(["placement","routing","refinement"].includes(stage)&&results()[stage]?"&stage="+stage:"");
  $("parent-version").hidden=!job?.parent;
  $("parent-version").disabled=loading||running;
  $("rename").disabled=running;
  $("open").disabled=loading;
  $("library").hidden=!results().synthesis?.cells?.length;
  $("library").disabled=running||loading||!!(dirty&&index(dirty)<index("synthesis"));
}
$("parent-version").onclick=()=>{if(job?.parent)openJob(job.parent).catch(err=>notice(err.message));};
$("next").onclick=()=>selectStage(stages[index(stage)+1]);
$("settings").onsubmit=ev=>{ev.preventDefault();run(stage);};
$("runAll").onclick=()=>{
  if(!$("settings").reportValidity())return;
  const choices=stages.slice(index(stage)).filter(k=>k!=="export"||config.export);
  const last=job?.state==="paused"&&choices.includes(job.until)?job.until:choices.at(-1);
  const picker=`<label class="control"><span class="caption">Stop after</span><select name="until">${choices.map(k=>`<option value="${k}" ${k===last?"selected":""}>${stageTitle(k)}</option>`).join("")}</select></label>`;
  const summary=Object.entries(options.planning.targets).map(([k,v])=>row(resource(k),fmt(v)+" "+unit(k))).join("");
  formModal("Run from "+stageTitle(stage),picker+group(`<div class="card">${summary}${rule}${row("Placement seed",options.placement.seed)}${row("Candidates",options.placement.trials)}${row("Refinement",cap(options.refinement.objective))}</div>`)+help("The compiler uses the current settings and saves a checkpoint at each completed stage. You can pause between stages."),"Start run",v=>run(v.get("until")));
};
function validationError(){
  const center=options.planning.center;
  if(center){
    if(!center.every(Number.isInteger))return "Set both factory center coordinates or unpin the center.";
    const m=results().map;
    if(m&&center.some(v=>v< -m.radius||v>=m.radius))return "Place the factory center within the survey boundary.";
  }
  for(const [key,xy] of [...Object.entries(options.floorplan.pins),...Object.entries(options.floorplan.inputPins)]){
    if(!xy.every(Number.isInteger))return "Set both coordinates for "+cap(key)+" or clear the pin.";
    if(results().map&&xy.some(v=>v< -results().map.radius||v>=results().map.radius))return "Place pins within the survey boundary.";
  }
  return "";
}
async function run(until){
  if(running||loading||!$("settings").reportValidity())return;
  const msg=validationError();
  if(msg&&index(stage)<=index("floorplan")&&index(until)>=index("planning")){notice(msg);return;}
  const map={seed:options.map.seed};
  if(stage==="map"){
    if(options.map.terrain)map.terrain=options.map.terrain;
    else if(job?.mapSource==="survey"&&results().map?.seed===map.seed)map.terrain=results().map;
  }
  const submitted={...options,map};
  const requestData={name,stage,until,settings:submitted,parent:stage==="map"?null:job?.id};
  loading=true;lastError="";started=stage;controls();
  try{
    const response=await get("/api/designs",requestData);
    const keep=Object.fromEntries(Object.entries(results()).filter(([k])=>index(k)<index(stage)));
    runTimes=Object.fromEntries(Object.entries(runTimes).filter(([k])=>index(k)<index(stage)));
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
  options.floorplan.pins??={};options.floorplan.inputPins??={};
  options.planning.inputs??={};options.planning.macros??=[];
}
async function openJob(id){
  if(!/^[0-9a-f]{32}$/i.test(id))throw new Error("Invalid design ID");
  const loaded=await get("/api/designs/"+id);
  reset();
  job=loaded;runTimes=Object.fromEntries(Object.entries(job.times||{}).map(([k,v])=>[k,v*1000]));name=job.name||"Nauvis factory";setOptions(job.settings);
  window.history.replaceState(null,"","#design/"+id);
  showWorkspace();
  const k=firstMissing()==="synthesis"&&results().floorplan?"synthesis":lastStep()||"map";
  if(job.state==="running"){started=firstMissing()||k;await follow(id);return;}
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
    active=data.stage;stageTime=performance.now();
    if(active==="planning"){
      estimateData=null;progress.planning={recipes:[],demand:{},dependencies:{},rows:[]};
    }
    if(active==="synthesis")progress.synthesis={recipes:[],cells:[]};
    if(active==="floorplan")progress.floorplan={patches:[]};
    if(["placement","routing","refinement"].includes(active)){
      const prev=previousResult(active);
      trace=prev?.trace?clone(prev.trace):null;
      progress[active]={trace,estimate:prev?.estimate,stats:prev?.stats||{},trials:[]};
    }
    log("Running "+stageTitle(active));selectStage(active);return;
  }
  if(kind==="result"){
    job.results[data.stage]=data.result;
    delete progress[data.stage];
    runTimes[data.stage]=data.seconds==null?performance.now()-stageTime:data.seconds*1000;
    log(stageTitle(data.stage)+" finished in "+duration(runTimes[data.stage]));
    if(data.stage==="floorplan"&&stats.patches?.length)job.results.floorplan.fullPatches=stats.patches;
    if(data.stage==="planning")estimateData=data.result;
    if(data.stage==="synthesis"){
      if(data.result.cells?.length){
        selectedCell=0;layer="Cells";$("cell-search").value="";renderLayers();
      }
      const names=Object.keys(data.result.inputs||options.planning.inputs);
      for(const key of Object.keys(options.floorplan.inputPins))if(!names.includes(key))delete options.floorplan.inputPins[key];
    }
    if(data.result?.trace){trace=data.result.trace;resetScene();}
    drawStages();controls();redraw();inspect();return;
  }
  if(kind==="stage"){log(data);return;}
  if(kind==="end"){log(data.message||cap(data.state));return;}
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
  if(kind==="patch"){
    stats.patches??=[];
    const match=stats.patches.findIndex(p=>p.id===data.id);
    if(match<0)stats.patches.push(data);else stats.patches[match]=data;
    progress.floorplan.patches=stats.patches;
    log(`${clean(data.key)} · ${fmt(data.mixedCapacity??data.capacity)} / min`);
  }
  if(kind==="extraction"){progress.floorplan={...data,fullPatches:stats.patches};log("Selected extraction rows");}
  const current=progress[active];
  if(kind==="candidate")log("Placing seed "+data.seed);
  if(kind==="trial"&&current){current.trials.push(data);log(data.reason||data.rejected||"Candidate complete");}
  if(kind==="floorplan"&&current){
    current.trace=trace=data;resetScene();
    log((active==="placement"?"Annealing ":"Loaded ")+data.keys.length+" blocks");
  }
  if(kind==="sample"&&trace){trace.annealing??=[];trace.annealing.push(data);}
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
async function follow(id){
  connection?.abort();
  const controller=connection=new AbortController();
  running=true;halt=false;active=started;progress={};stats={};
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
    job=data;setOptions(data.settings);
    if(job.results.floorplan&&stats.patches?.length)job.results.floorplan.fullPatches=stats.patches;
    if(job.state==="error"){
      lastError=job.message||"The compiler could not complete this stage.";
      errorStage=active;
    }
    running=false;halt=false;
    runTimes=Object.fromEntries(Object.entries(job.times||{}).map(([k,v])=>[k,v*1000]));
    const next=job.state==="complete"?lastStep():firstMissing();
    selectStage(next||active||"map");
    refresh().catch(()=>{});
  }catch(err){
    if(controller.signal.aborted)return;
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
  map:["Map"],planning:["Flow","Map"],synthesis:["Flow","Cells"],floorplan:["Map","Mixed","Capacity","Electric"],
  placement:["Layout","Connections","Mines","Congestion","Power"],routing:["Layout","Congestion","Power"],
  refinement:["Layout","Power","Congestion"],export:["Layout","Power","Congestion"]
};
let heatMode="actual";
const widthLabel=k=>stage==="floorplan"?({Map:"Proposed",Mixed:"Mixed max",Capacity:"Big max",Electric:"Electric max"})[k]:k==="Cells"?"Cell library":stage==="planning"&&k==="Map"?"Site map":k;
let selectedRecipe="";
function selectStage(k){
  const same=k===stage&&layer;
  stage=k;
  if(!same){
    if(!(index(stage)>=index("placement")&&layerSets[k].includes(layer)))layer=layerSets[k][0];
    if(stage==="synthesis"&&results().synthesis?.cells?.length)layer="Cells";
    chosen=null;selectedRecipe="";
  }
  pin=null;hover=null;
  trace=activeResult(k)?.trace||previousResult(k)?.trace||activeResult("refinement")?.trace||null;
  if(!running&&stage==="planning"){
    if(!results().planning||firstDirty()==="planning")estimate();
    else{estimateData=results().planning;estimateError="";}
  }
  $("inspector").scrollTop=0;
  drawStages();controls();renderSettings();renderLayers();resetScene();redraw();inspect();
  const selected=$("stages").querySelector(".active");
  if(selected&&$("stages").scrollWidth>$("stages").clientWidth)
    $("stages").scrollLeft=selected.offsetLeft-$("stages").offsetLeft-30;
}
function renderLayers(){
  $("layers").innerHTML=layerSets[stage].map(k=>`<button data-layer="${k}" class="${k===layer?"on":""}">${widthLabel(k)}</button>`).join("");
  $("layers").hidden=layerSets[stage].length<2;
  const center=$("site-center");
  center.hidden=running||loading||!results().map||!["map","planning","floorplan"].includes(stage);
  center.disabled=firstDirty()==="map";
  center.querySelector("span").textContent=pin==="center"?"Cancel":options.planning.center?"Move center":"Set center";
  center.classList.toggle("armed",pin==="center");
  center.title=stage==="planning"?"Click the site map to set the factory center":"Set the factory center in Planning";
  $("cell-title").hidden=$("cell-browser").hidden=layer!=="Cells";
  if(layer==="Cells")renderCells();
  updateHeatTools();
  $("site-fit").hidden=index(stage)<index("placement");
}
$("layers").onclick=ev=>{
  const to=ev.target.closest("[data-layer]")?.dataset.layer;
  if(!to)return;
  layer=to;if(stage!=="floorplan")chosen=null;
  if(layer!=="Map"&&pin){pin=null;renderSettings();}
  renderLayers();redraw();inspect();
};
const planning=()=>estimateData||activeResult("planning");
const cells=()=>activeResult("synthesis")?.cells||[];
let selectedCell=0;
const cell=()=>cells()[selectedCell];
function openCells(){
  if(stage!=="synthesis")selectStage("synthesis");
  layer="Cells";renderLayers();redraw();inspect();
}
$("library").onclick=openCells;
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
  const all=cells(),query=$("cell-search").value.trim().toLowerCase().replaceAll("-"," ");
  const list=all.map((c,i)=>({c,i})).filter(({c})=>[c.recipe,c.machine,c.kind,c.id].some(v=>String(v).replaceAll("-"," ").includes(query)));
  $("cell-count").textContent=String(list.length);
  $("cell-browser").classList.toggle("single",all.length===1);
  $("cell-rows").innerHTML=list.length?
    `<div class="cell-head"><span>Recipe</span><span>Equipment</span><span>Tiles</span><span>/ min</span></div>`+
    list.map(({c,i})=>`<button data-cell="${i}" aria-pressed="${i===selectedCell}" title="${esc(c.id)}">${resource(c.recipe)}
        <span title="${esc(cellDescription(c))}">${esc(cellDescription(c))}</span>
        <span>${fmt(c.width)} × ${fmt(c.height)}</span><span>${fmt(c.rate)}${c.kind==="refinery"?" crafts":""}</span></button>`).join("") :
    `<div class="emptyRow">${all.length?"No cells match this filter.":"No production rows in this library."}</div>`;
  const c=cell();
  $("cell-title").innerHTML=c?`${resource(c.recipe)}<span class="spacer"></span><span class="detail">${esc(cap(c.kind))} · ${fmt(c.width)} × ${fmt(c.height)} tiles</span>`:"";
}
$("cell-search").oninput=renderCells;
$("cell-rows").onclick=e=>{
  const btn=e.target.closest("button");if(!btn)return;
  selectedCell=Number(btn.dataset.cell);renderCells();redraw(true);inspect();
};
function synthesisInfo(){
  const data=activeResult("synthesis"),records=data?.recipes||[],c=layer==="Cells"&&cell();
  if(data?.legacy)return detail("This design predates separate synthesis. Run Synthesis to create its equipment report and cell library.");
  if(!data)return detail("Run Synthesis to size the production buildings, assign modules and generate the cell library.")+
    rule+"<h3>Planned recipes</h3>"+(planning()?.recipes||[]).map(r=>row(resource(r.key),fmt(r.rate)+" / min")).join("");
  const count=obj=>Object.values(obj||{}).reduce((a,b)=>a+b,0);
  const inventory=obj=>Object.entries(obj||{}).map(([k,v])=>row(resource(k),fmt(v))).join("");
  const beacons=data.buildings?.beacon??records.reduce((n,r)=>n+r.beacons,0);
  const counts=data.buildings?count(data.buildings)-beacons:records.reduce((n,r)=>n+r.count,0);
  let html=(firstDirty()==="synthesis"?help("Showing the last synthesis. Rerun to apply these constraints.")+rule:"")+
    statsGrid([["Machines",fmt(counts)],["Beacons",fmt(beacons)],["Modules",fmt(count(data.modules))],["Cells",fmt(cells().length)]]);
  if(c){
    html+=`<h3>${resource(c.recipe)}</h3>`+row("Cell",esc(c.id))+
      inventory(cellEquipment(c))+row("Entities",fmt(c.entities.length))+
      (c.kind==="refinery"?row("Crafts / min",fmt(c.rate)):"")+
      (Object.keys(c.inputs||{}).length?group("<h3>Cell inputs / min</h3>"+inventory(c.inputs)):"")+
      (Object.keys(c.outputs||{}).length?group("<h3>Cell outputs / min</h3>"+inventory(c.outputs)):row("Output / min",fmt(c.rate)))+rule;
  }
  html+="<h3>Buildings</h3>"+inventory(data.buildings)+rule+"<h3>Modules</h3>"+(inventory(data.modules)||detail("No modules assigned."));
  if(data.effective)html+=row("Beacon layout",esc(cap(data.effective.beacons)))+
    row("Speed limit",esc(cap(data.effective.speed||"Off")))+row("Productivity limit",esc(cap(data.effective.productivity||"Off")));
  html+=rule+"<h3>Recipe assignments</h3>";
  for(const r of records)html+=`<details class="assignment"><summary>${resource(r.recipe)}<b>${fmt(r.count)} × ${image(r.building)}</b></summary>`+
    row("Equipment",esc(clean(r.building)))+row("Crafts / min",fmt(r.crafts))+row("Beacons",fmt(r.beacons))+inventory(r.modules)+"</details>";
  if(data.technologies?.length)html+=rule+`<details><summary>${data.technologies.length} required technologies</summary>${data.technologies.map(k=>help(esc(cap(k)))).join("")}</details>`;
  return html;
}
function physical(){
  return activeResult(stage)?.trace?activeResult(stage):previousResult(stage)?.trace?previousResult(stage):activeResult("refinement");
}
function curve(samples){
  if(!samples?.length)return help("The curve appears as the annealer samples placements.");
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
    row("Proposals",fmt(end.step)+" / "+fmt(trace?.iterations||options.placement.iterations))+
    row("Temperature",fmt(end.temperature,2))+
    row("Cost reduction",samples[0].best?fmt((1-end.best/samples[0].best)*100,2)+"%":"—")+
    (end.reason&&end.reason!=="search"?row("Stop condition",cap(end.reason)):"");
}
function estimateRows(a){
  if(!a)return help("Run placement for a congestion estimate.");
  return row("Peak demand",fmt(a.peak,2)+"×")+row("Overloaded regions",fmt(a.congested))+
    (a.probed!=null?row("Detailed probes",fmt(a.probed)+" / "+fmt(a.nets))+row("Projected conflicts",fmt(a.contested)):"")+
    row("Blocked belt pins",fmt(a.blocked_pins?.length))+row("Uncovered loads",fmt(a.blocked_power?.length))+
    row("Tight power sites",fmt(a.tight_power))+(a.issues||[]).map(msg=>help(esc(msg))).join("");
}
function mineLayout(){
  const plan=activeResult("floorplan");
  if(layer!=="Mines"||!trace)return plan;
  const v=physical();
  const mine=v?.extraction||{};
  const placed={...plan,...mine};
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
  const kind=({Electric:"electric",Capacity:"big",Mixed:"mixed"})[layer]||plan?.drill||options.floorplan.drill;
  return kind==="auto"?"mixed":kind;
}
function extractionStats(extraction){
  if(!extraction?.movedCollectors)return "";
  return row("Mining rows moved",fmt(extraction.movedCollectors.length))+
    (extraction.travelBefore!=null?row("Est. feeder travel",fmt(extraction.travelBefore,0)+" → "+fmt(extraction.travelAfter,0)):"");
}
function inspect(){
  const m=results().map,p=planning(),fl=mineLayout(),v=physical(),s=v?.stats||{};
  let html="";
  if(stage==="map"){
    if(m){
      const resources=Object.entries(m.resources),all=resources.reduce((sum,[k,pts])=>sum+pts.length,0);
      html=statsGrid([["Map seed",fmt(m.seed)],["Survey width",fmt(2*m.radius)],["Ore tiles",fmt(all)],["Cliff sections",fmt(m.cliffs.length)]])+
        "<h3>Surveyed resources</h3>"+help("Select a deposit type to focus the map.")+
        resources.map(([k,pts])=>`<button class="jump ${chosen===k?"on":""}" data-ore="${esc(k)}">${resource(k)}<b>${fmt(pts.length)} tiles</b></button>`).join("")+
        rule+row("Water tiles",fmt(m.water.length))+row("Enemy structures",fmt(m.nests.length));
    }else html=detail("Resource deposits and terrain constraints will appear here during the survey.");
  }else if(stage==="planning"){
    const rows=p?.recipes||[], counts=rows.reduce((sum,r)=>sum+(+r.machines||0),0);
    const active=rows.find(r=>r.key===selectedRecipe);
    html=statsGrid([["Products",Object.keys(options.planning.targets).length],["Recipes",rows.length],["Base machines",fmt(counts)],["Production rows",fmt(p?.rows?.length)]]);
    if(active){
      html+=`<h3>${resource(active.key)}</h3>`+row("Output / min",fmt(active.rate))+row("Equipment",clean(active.machine))+
        row("Base machines",fmt(active.machines))+rule+"<h3>Input / min</h3>"+Object.entries(active.inputs).map(([k,q])=>row(resource(k),fmt(q))).join("")+rule;
    }
    html+='<h3>Material demand</h3><div id="demand"></div>'+byproductList(p)+rule+"<h3>Recipe rates</h3>"+help("Base counts are estimated before modules. Select a recipe to trace its inputs.")+
      rows.map(r=>`<button class="jump ${selectedRecipe===r.key?"on":""}" data-recipe="${esc(r.key)}">${resource(r.key)}<b>${fmt(r.rate)}</b></button>`).join("");
  }else if(stage==="synthesis"){
    html=synthesisInfo();
  }else if(stage==="floorplan"||layer==="Mines"){
    const patches=fl?.patches||[];
    const selected=patches.find(r=>r.id===chosen);

    const label=layer==="Mines"?"Placed":"Proposed";
    const patchName=p=>cap(p.key)+" "+(+p.id.split("/").at(-1)+1);
    const available=fl?.fullPatches||patches;
    const mode=drillMode(fl),electric=mode==="electric",mixed=mode==="mixed";
    const fullCount=p=>mixed?p.mixedDrills:electric?p.electricDrills:Array.isArray(p.drills)?p.drills.length:p.drills;
    const capacity=p=>mixed?p.mixedCapacity:electric?p.electricCapacity:p.capacity;
    const fullTotal=patches.reduce((sum,p)=>sum+(fullCount(p)||0),0);
    html=statsGrid([["Patches",patches.length],[label+" drills",fmt(fl?.drills?.length)],["Floorplan",fl?.width?fl.width+"×"+fl.height:"Auto"],["Target density",fl?.density?fmt(fl.density*100)+"%":"—"]]);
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
    if(selected){
      const availableLayout=available.find(p=>p.id===selected.id);
      const n=Array.isArray(selected.drills)?selected.drills.length:selected.drills;
      const count=selected.selectedDrills||0;
      const max=fl.drill==="mixed"?selected.mixedDrills:fl.drill==="electric"?selected.electricDrills:n;
      const installFraction=clamp(count/Math.max(1,max),0,1);
      const tableRow=(key,n,rate,cost)=>`<tr><th>${key}</th><td>${fmt(n,0)}</td><td>${fmt(rate,0)}</td><td>${fmt(cost,0)}</td></tr>`;
      html+=`<div class="between"><h3>${image(selected.key)} ${esc(patchName(selected))}</h3><button class="mini" data-patch="${esc(selected.id)}">All patches</button></div>`+
        row("Deposit",fmt(selected.amount))+row("Requested / min",fmt(selected.demand))+
        `<table class="patch-cap"><thead><tr><th>Layout</th><th>Drills</th><th>/ min</th><th>Cost</th></tr></thead><tbody>
        ${selected.mixedCapacity!=null?tableRow("Mixed",selected.mixedDrills,selected.mixedCapacity,selected.mixedCost):""}
        ${tableRow("Big",n,selected.capacity,selected.cost)}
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
      patches.map(r=>`<button data-patch="${esc(r.id)}" class="patch-row jump ${r.id===chosen?"on":""}"><span class="rowIcon">${image(r.key)}${esc(patchName(r))}</span><small>${fmt(r.selectedDrills??0)} / ${fmt(fullCount(r))}</small><b>${fmt(capacity(r),0)}</b></button>`).join("");
    if(!patches.length)html+=help(fl?.bounds?"This design has no mining rows.":"Choose the output locations, then run the floorplan to discover mining rows.");
  }else{
    const a=v?.estimate,parts=sceneData();
    const elapsed=trace?.annealing||[];
    if(stage==="placement"){
      html=`<h3>Placement cost</h3>${curve(elapsed)}${rule}`;
      if(v?.settings)html+=row("Selected seed",fmt(v.seed))+row("Horizontal / vertical gap",v.settings.gap+" / "+v.settings.vertical+" tiles")+extractionStats(v.extraction);
    }
    if(stage==="refinement"&&v?.macro){
      const spec=v.macro;
      html+=`<h3 class="portable">${icon("library")}Reusable macro</h3>`+
        row("Footprint",spec.width+" × "+spec.height)+
        help("Available in Planning under Add macro. Supply its belt inputs from the parent design.")+rule;
    }
    if(stage==="refinement"&&v?.cleanup){
      const saved=v.cleanup;
      html+="<h3>Connection cleanup</h3>"+row(saved.beltsRemoved<0?"Belt entities added":"Belt entities saved",fmt(Math.abs(saved.beltsRemoved)))+
        row("Tunnel pairs removed",fmt(saved.pairsRemoved))+row("Travel saved",fmt(saved.tilesSaved)+" tiles")+row("Raw materials saved",fmt(saved.costSaved,3))+rule;
    }
    if(layer==="Congestion")html+=heatStats(parts,v)+rule;
    else if(layer==="Power"||stage==="placement")html+="<h3>Pre-route estimate</h3>"+estimateRows(a)+rule;
    const live=running&&stage===active;
    const placed=live?parts.blocks:s.blocks??parts.blocks;
    const routed=live?parts.routes.size:s.nets??parts.routes.size;
    html+=statsGrid([["Blocks",fmt(placed)],[live?"Routed nets":"Connections",fmt(routed)],["Entities",fmt(live?parts.count:s.entities)],stage==="placement"?["Est. length",fmt(a?.manhattan)]:["Belt travel",fmt(s.travel)]]);
    const inputs=activeResult("synthesis")?.inputs||planning()?.inputs||{};
    if(Object.keys(inputs).length){
      html+=rule+"<h3>Input pins / min</h3>"+Object.entries(inputs).map(([key,rate])=>`<button class="jump" data-focus-input="${esc(key)}">${resource(key)}<b>${fmt(rate,3)}</b></button>`).join("");
    }
    const ports=trace?.sinks?.filter(sink=>sink.kind==="fluid"||isFluid(sink.name))||[];
    if(ports.length){
      html+=rule+"<h3>Pipe outlets</h3>"+help("Select an outlet to focus its terminal. Drain the full flow, including co-products.")+
        ports.map((sink,i)=>{
          const extra=planning()?.byproducts?.[sink.name];
          const hint=sink.byproduct?" · drain":extra?" · surplus":"";
          return `<button class="jump" data-port="${i}" title="${sink.x}, ${sink.y}"><span class="rowIcon">${image(sink.name)}${esc(clean(sink.name)+hint)}</span><b>${fmt(sink.rate??options.planning.targets[sink.name])}/min</b></button>`;
        }).join("")+rule;
    }
    if(v?.stats){
      html+=row("Belt entities",fmt(s.belts))+row("Tunnel pairs",fmt(s.tunnels))+row("Power poles",fmt(s.poles))+row("Beacons",fmt(s.beacons))+row("Core area",fmt(s.area))+
        (s.cost?row("Build cost",fmt(s.cost)):"");
    }
    if(!live&&v?.routing?.rounds){
      html+=row("Routing rounds",fmt(v.routing.rounds))+row("Conflicts · first → final",fmt(v.routing.initial_conflicts)+" → "+fmt(v.routing.remaining_conflicts));
      if(v.routing.refined_tiles!=null)html+=row("Belt pieces saved",fmt(v.routing.route_tiles-v.routing.refined_tiles));
    }else if(stage==="routing"&&parts.round)html+=row("Latest round",fmt(parts.round))+row("Contested tiles",fmt(parts.conflicts.length));
    if(v?.repairs?.length)html+=rule+"<h3>Local repairs</h3>"+v.repairs.map((r,i)=>`<button class="jump" data-repair="${i}">${esc(r.detail||r.kind)} ${icon("chev")}</button>`).join("");
    if(v?.trials?.length)html+=rule+"<h3>Candidate scores</h3>"+v.trials.map(r=>row("Seed "+esc(r.seed),r.reason?"Rejected":fmt(r.score))+(r.reason?help(esc(r.reason)):"")).join("");
    if(v?.bill)html+=rule+"<h3>Construction</h3>"+Object.entries(v.bill).sort((a,b)=>b[1]-a[1]).map(([k,n])=>row(resource(k),fmt(n))).join("");
  }
  const scroll=$("inspector").scrollTop;
  $("inspector").innerHTML=html;
  if(stage==="planning")showDemand();
  $("inspector").scrollTop=scroll;
}
$("inspector").onclick=ev=>{
  const b=ev.target.closest("button");if(!b)return;
  const {ore,recipe,patch,repair}=b.dataset;
  if(ore){chosen=chosen===ore?null:ore;redraw(true);}
  if(recipe){$("inspector").scrollTop=0;selectedRecipe=selectedRecipe===recipe?"":recipe;layer="Flow";renderLayers();redraw();}
  if(patch){$("inspector").scrollTop=0;chosen=chosen===patch?null:patch;redraw(true);}
  if(b.dataset.focusInput){
    const port=activeResult("floorplan")?.inputPins?.[b.dataset.focusInput];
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
  const key=layer==="Cells"?"cell":layer==="Flow"?"flow":layer==="Mines"?"mines":index(stage)>=index("placement")?"factory":"terrain";
  if(key===cameraMode)return;
  const {x,y,z,base,ready}=camera;
  if(ready&&cameraMode)cameraViews.set(cameraMode,{x,y,z,base,ready});
  Object.assign(camera,cameraViews.get(key)||{x:0,y:0,z:1,base:1,ready:false});
  cameraMode=key;
}
const colors={"iron-ore":"#86b4e5","copper-ore":"#de8f57",stone:"#cab491",coal:"#778699","crude-oil":"#cb93f7","uranium-ore":"#a3cd4f",water:"#325f82"};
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
function terrain(){
  const m=results().map;
  if(!m)return;
  const r=m.radius;
  if(m!==cachedMap){
    cachedMap=m;
    ground=document.createElement("canvas");ground.width=ground.height=2*r;
    const c=ground.getContext("2d");
    c.fillStyle="#17222a";c.fillRect(0,0,2*r,2*r);
    for(const [key,pts] of Object.entries({...m.resources,water:m.water})){
      c.fillStyle=colors[key]||"#939ba5";
      for(const [x,y] of pts)c.fillRect(x+r,y+r,1,1);
    }
    c.fillStyle="#a16d60";for(const [x,y,u,v] of m.cliffs)c.fillRect(x+r,y+r,u-x,v-y);
    c.fillStyle="#a54848";for(const [x,y] of m.nests)c.fillRect(x+r-2,y+r-2,5,5);
  }
  ctx.imageSmoothingEnabled=false;ctx.drawImage(ground,-r,-r);ctx.imageSmoothingEnabled=true;
  outline(-r,-r,2*r,2*r,"#516679");
  if(layer==="Layout"||layer==="Power"||layer==="Connections"||layer==="Congestion")fill(-r,-r,2*r,2*r,"#080e15af");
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
  if(layer==="Cells")return cell()?{x:-1,y:-1,width:cell().width+2,height:cell().height+2}:null;
  if(layer==="Flow"){
    // Wait for a resolved graph on first load. A partially visited recipe
    // tree may contain only two nodes and would make later stages overflow.
    if(!camera.ready&&progress.planning&&!estimateData&&!results().planning)return {x:0,y:-15,width:1160,height:600};
    return flowGraph()?.box;
  }
  const m=results().map,fl=mineLayout();
  if(!m)return null;
  if(stage==="map"&&chosen)return extent(m.resources[chosen]||[],12);
  if(stage==="floorplan"||layer==="Mines"){
    const patch=fl?.patches?.find(p=>p.id===chosen);
    if(patch)return {x:patch.bounds.x-7,y:patch.bounds.y-7,width:patch.bounds.width+14,height:patch.bounds.height+14};
  }
  if(layer==="Mines"&&fl?.drills?.length)return extent(fl.drills,16);
  if(layer==="Map"||layer==="Capacity"||layer==="Electric"||layer==="Mixed")return {x:-m.radius,y:-m.radius,width:2*m.radius,height:2*m.radius};
  const b=physical()?.regions?.core||fl?.bounds||{x:-128,y:-150,width:175,height:154};
  const ports=Object.values(fl?.inputPins||{}).map(([x,y])=>[x-4,y]);
  for(const sink of trace?.sinks||[])ports.push([sink.x+5,sink.y]);
  for(const m of planning()?.macros||[])ports.push([m.x,m.y],[m.x+m.width,m.y+m.height]);
  if(ports.length)return extent([[b.x,b.y],[b.x+b.width,b.y+b.height],...ports],4);
  return {x:b.x-2,y:b.y-2,width:b.width+4,height:b.height+4};
}
function paintMap(){
  const m=results().map;
  if(!m){
    empty(running?"Surveying Nauvis":"No survey loaded",running?"Waiting for terrain from Factorio.":"Run the map stage to view the survey.","map");return;
  }
  const z=camera.z;
  terrain();grid();
  if(stage==="floorplan"||layer!=="Map"){
    drawFloorplan();
    return;
  }
  const key=stage==="map"&&chosen&&m.resources[chosen];
  if(key){
    fill(-m.radius,-m.radius,2*m.radius,2*m.radius,"#070d14b5");
    ctx.fillStyle=colors[chosen];for(const [x,y] of key)ctx.fillRect(x,y,1,1);
  }
  for(const [k,pts] of Object.entries(m.resources)){
    if(stage==="map"&&chosen&&chosen!==k)continue;
    const bins=new Map();
    for(const [x,y] of pts){
      const id=Math.floor(x/75)+","+Math.floor(y/75);
      if(!bins.has(id))bins.set(id,[]);
      bins.get(id).push([x,y]);
    }
    const taken=[];
    for(const group of Array.from(bins.values()).sort((a,b)=>b.length-a.length)){
      if(group.length<(k==="crude-oil"?3:80))continue;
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
    else if(!running)guide(pin==="center"?"Click a tile to set the factory center. Esc cancels.":"Click a tile to "+(options.planning.center?"move":"set")+" the factory center.");
  }
  legend([...Object.keys(m.resources).map(k=>[clean(k),colors[k]]),["Water",colors.water],["Cliffs","#a16d60"]]);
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
      const ports=[...Object.values(m.inlets),m.outlet];
      for(const [u,v] of ports)dot(x+u-m.x+.5,y+v-m.y+.5,Math.max(.4,2.5/camera.z),color);
    }
  }
  if(!preview)hits.push({x,y,w,h,label:name+" · "+x+", "+y,macro:i});
}
function drawMacros(){
  options.planning.macros.forEach((m,i)=>drawMacro(macroSpec(m),i,m.x,m.y));
}
function drawCenter(){
  const center=options.planning.center||results().floorplan?.center;
  if(!center?.every(Number.isFinite))return;
  const [u,v]=center,x=u+.5,y=v+.5,z=camera.z;
  const color=options.planning.center?amber:blue;
  const fl=activeResult("floorplan");
  if(stage==="planning"){
    const w=options.floorplan.width||fl?.width,h=options.floorplan.height||fl?.height;
    if(w&&h){
      fill(x-w/2,y-h/2,w,h,"#ffb35a18");ctx.setLineDash([5/z,4/z]);
      outline(x-w/2,y-h/2,w,h,color,1.6);ctx.setLineDash([]);
    }
  }
  dot(x,y,8/z,"#131c23");
  ctx.strokeStyle=color;ctx.lineWidth=1.7/z;ctx.beginPath();ctx.arc(x,y,8/z,0,2*Math.PI);ctx.stroke();
  line(x-13/z,y,x+13/z,y,color,1.7/z);line(x,y-13/z,x,y+13/z,color,1.7/z);
  if(stage==="planning"||stage==="map")label(x,y-24/z,(options.planning.center?"Pinned":"Auto")+" · "+u+", "+v,color);
  hits.push({x,y,r:12/z,label:"Factory center · "+u+", "+v,center:true});
}
let scene=null;
function resetScene(){scene=null;}
function sceneData(){
  if(!scene||scene.trace!==trace)scene={trace,historic:[],parts:[...(trace?.collectors||[])],blocks:0,routes:new Map(),conflicts:[],round:0,i:0};
  while(scene.i<(trace?.events?.length||0)){
    const e=trace.events[scene.i++];
    if(e.coords){scene.previous=scene.pose;scene.pose=e.coords;}
    if(e.kind==="block")scene.blocks++;
    if(e.kind==="pipes")scene.parts=scene.parts.filter(p=>!p[0].startsWith("pipe"));
    if(e.add)scene.parts.push(...e.add);
    if(e.net!=null){
      scene.routes.set(e.net,e);scene.round=e.round||scene.round;
      if(e.kind!=="reroute")scene.conflicts=[];
    }
    if(e.kind==="conflicts"){
      scene.conflicts=e.conflicts;
      scene.historic.push(...e.conflicts);
    }
    scene.active=e;
  }
  if(physical()?.finished||physical()?.routing?.remaining_conflicts===0)scene.conflicts=[];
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
  const physicalStage=index(stage)>=index("placement")&&trace&&layer!=="Mines";
  const patches=fl.patches||[],full=fl.fullPatches||patches;
  if(physicalStage){physicalDrawing(sceneData());return;}
  const scanning=running&&stage==="floorplan"&&!fl.drills;
  const capacity=scanning||layer!=="Map";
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
      labels.push([b.x+b.width/2,b.y-12/z,(active?text+" · ":"")+fmt(rate)+"/min",color]);
    }
  }
  for(const args of labels)label(...args);
  const b=fl.bounds;
  if(b){
    fill(b.x,b.y,b.width,b.height,"#7faedf1d");
    outline(b.x,b.y,b.width,b.height,blue,1.6);
    label(b.x+b.width/2,b.y+b.height/2-24/z,b.width+" × "+b.height+" tiles",blue);
  }
  if(!capacity){
    for(const drill of fl.drills||[])extractionDrill(drill,fl.drillSize||5,true);
    for(const belt of fl.belts||[])extractionBelt(belt);
  }
  if(layer!=="Mines"){
    drawMacros();
    drawPins(fl,true);drawPins(fl,false);
  }
  drawCenter();
  const keys=capacity||chosen?[[mixed?"Available mixed drills":electric?"Available electric":"Available big drills",blue],...(matchDrill&&selected.size?[[layer==="Mines"?"Placed drills":"Proposed drills",mint]]:[])]:[["Production",blue],["Proposed drills",mint]];
  legend([...keys,["Belts",amber],...(Object.keys(options.planning.inputs).length?[["Input pins","#64daf9"]]:[])]);
  guide(pin?"Click a tile for "+clean(pin.split(":")[1])+" "+pin.split(":")[0]+". Esc cancels.":running&&stage==="floorplan"?patches.length+" patches evaluated":"");
}
function drawPins(fl,input){
  const kind=input?"inputPins":"pins",dir=input?-1:1,z=camera.z;
  const pins={...fl[kind],...options.floorplan[kind]};
  let previousY=-Infinity;
  for(const [key,p] of Object.entries(pins).filter(([,p])=>Array.isArray(p)&&p.every(Number.isFinite)).sort((a,b)=>a[1][1]-b[1][1])){
    const byproduct=!input&&!(key in options.planning.targets),excess=!input&&planning()?.byproducts?.[key];
    const value=pinKey(key,input);
    const x=p[0]+.5,y=p[1]+.5,c=pin===value?amber:input?"#64daf9":byproduct||excess?"#ca97ee":options.floorplan[kind][key]?mint:blue;
    const ly=Math.max(y,previousY+23/z),lx=x+dir*29/z;previousY=ly;
    line(x,y,lx-dir*8/z,ly,c,1.4/z);
    dot(x,y,3.2/z,c);dot(lx,ly,10.5/z,"#101820");stampIcon(key.split("#")[0],lx,ly,20/z);
    arrow(input?lx+14/z:lx-14/z,ly,1,3.4/z,c);
    if(key.includes("#"))label(lx-19/z,ly,"#"+key.split("#")[1],c,"right");
    if(isFluid(key)){
      dot(lx+7/z,ly+6/z,4/z,c);
      if(byproduct||excess)label(lx+19/z,ly,byproduct?"Drain":"+"+fmt(excess)+"/min",c,"left");
    }
    hits.push({x:lx,y:ly,r:12/z,label:cap(key)+(input?" input":byproduct?" drain":" output")+" · "+p.join(", "),pin:byproduct?null:value});
  }
}
const directions=[[0,-1],[1,0],[0,1],[-1,0]];
const machineColors={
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
    if(item&&z>=8)stampIcon(item,x,y,2.17);
    if(item&&z<8&&name==="oil-refinery")stampIcon(item,x,y,3.3);
    if(z>13)for(const i of [l+.36,l+w-.36])for(const j of [t+.36,t+h-.36])dot(i,j,.085,"#0b1b25");
    hits.push({x:l,y:t,w,h,label:cap(name)+(item?"\n"+cap(item):"")});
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
      if(actual?.length){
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
  const inputs=activeResult("floorplan")?.inputPins||{};
  const inputMarkers=()=>{
    for(const [key,[x,y]] of Object.entries(inputs)){
      if(!visible(x,y,10))continue;
      const size=clamp(21/z,1.2,6),at=x-.35-size/2;
      dot(x+.5,y+.5,Math.max(.28,3/z),"#64daf9");stampIcon(key.split("#")[0],at,y+.5,size);
      hits.push({x:at,y:y+.5,r:size/2,label:cap(key)+" input · "+x+", "+y});
    }
  };
  if(layer==="Connections"&&s.pose){
    drawMacros();inputMarkers();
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
    for(const b of trace.events){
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
  if(s.active?.kind==="block"&&s.pose){
    const r=positions(s,trace.keys.indexOf(s.active.key));
    outline(...r,amber,2.2);
  }
  for(const sink of trace.sinks||[]){
    const fluid=sink.kind==="fluid"||isFluid(sink.name);
    const color=sink.byproduct||planning()?.byproducts?.[sink.name]?"#ca97ee":fluid?"#64daf9":"#9ac6e3";
    dot(sink.x+.5,sink.y+.5,Math.max(.52,3/z),color);
    if(fluid){
      outline(sink.x-.2,sink.y-.2,1.4,1.4,color,1.5);
      hits.push({x:sink.x+.5,y:sink.y+.5,r:Math.max(1.5,9/z),label:cap(sink.name)+(sink.byproduct?" co-product drain":" pipe port")+(sink.rate!=null?" · "+fmt(sink.rate)+" fluid/min":"")});
    }
    stampIcon(sink.name,sink.x+3,sink.y+.5,Math.max(2.5,17/z));
  }
  inputMarkers();
  for(const m of planning()?.macros||[]){
    const color="#ca97ee";
    outline(m.x,m.y,m.width,m.height,color,1.5);
    if(m.width*z>45)label(m.x+m.width/2,m.y-12/z,cap(m.product)+" · "+fmt(m.rate)+"/min",color);
  }
  if(layer==="Congestion"||layer==="Power"){
    if(!a){guide("Run placement to estimate routing demand and power access.");return;}
    const {w,h,x,y}=camera;
    fill(x-w/2/z,y-h/2/z,w/z,h/z,"#0b131bc7");
    if(layer==="Congestion"){
      paintPressure(s,physical());
    }else{
      const wired=trace.wires||[];
      if(wired.length){
        for(const wire of wired)line(...wire,"#f2b665bb",Math.max(.15,1.1/z));
        for(const [name,x,y] of s.parts)if(name.endsWith("pole"))dot(x,y,Math.max(.49,2/z),amber);
      }else{
        for(const [x,y] of a.power_sites){
          fill(x-3,y-3,7,7,"#67c9bb22");dot(x+.5,y+.5,Math.max(.5,2.2/z),mint);
        }
      }
      for(const [x,y] of a.blocked_power)dot(x+.5,y+.5,4/z,red);
      legend([[wired.length?"Wired poles":"Estimated poles",wired.length?amber:mint],["Initially blocked",red]]);
    }
  }else{
    for(const [x,y] of s.conflicts)dot(x+.5,y+.5,Math.max(2.8/z,.5),red);
    legend([["Assemblers","#77c7bf"],["Furnaces","#d39a6d"],["Beacons","#b297d7"],["Belts",mint],["Pipes","#819aba"],...(s.conflicts.length?[["Conflicts",red]]:[])]);
  }
}
function flowGraph(){
  const plan=planning()||{},records=plan.recipes||[],targets=options.planning.targets;
  const dependencies=plan.dependencies||{};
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
  for(const [k,v] of Object.entries(mergedPorts(plan.inputs)))node(k,"external",v);
  const macroItems=new Map((plan.macros||[]).map(m=>[m.product,m]));
  for(const [key,m] of macroItems)node(key,"macro",m.rate??m.capacity);
  for(const key of new Set([...Object.keys(dependencies),...records.map(r=>r.key)])){
    const r=records.find(item=>item.key===key);
    node(key,key in targets&&!isFluid(key)?"target":"recipe",r?.rate);
    for(const material of Object.keys(r?.outputs||{[key]:1})){
      if(!parents.has(material))parents.set(material,[]);
      parents.get(material).push(key);
    }
  }
  for(const key of [...nodes.keys()]){
    const row=records.find(r=>r.key===key),macro=macroItems.get(key);
    const inputs=macro?mergedPorts(macro.inputs):row?.inputs||Object.fromEntries((dependencies[key]||[]).map(k=>[k,0]));
    for(const [material,q] of Object.entries(inputs)){
      for(const name of parents.get(material)||[material]){
        if(name===key)continue;
        const src=node(name,"source",plan.demand?.[name]),dst=nodes.get(key);
        src.outputs.add(dst);dst.inputs.add(src);
        edges.push({src,dst,material,q});
      }
    }
  }
  const addFluidOutput=(key,q,kind)=>{
    const target=node(kind+"/"+key,kind,q);
    target.material=key;
    for(const srcKey of parents.get(key)||[key]){
      const src=node(srcKey,"source",plan.demand?.[srcKey]);
      src.outputs.add(target);target.inputs.add(src);
      edges.push({src,dst:target,material:key,q});
    }
  };
  for(const [key,q] of Object.entries(targets))if(isFluid(key))addFluidOutput(key,q,"target");
  for(const [key,q] of Object.entries(plan.byproducts||{}))if(q>0)addFluidOutput(key,q,"drain");
  if(!edges.length)return null;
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
    ctx.font="600 15px monospace";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillStyle="#e4f0f8";
    const val=rate>=10000?fmt(rate/1000,1)+"k":fmt(rate,1);
    ctx.fillText(val,x+66,y,60);
    ctx.globalAlpha=1;
    hits.push({x,y:y-height/2,w:width,h:height,recipe:key,label:cap(valueKey)+(kind==="macro"?" · Macro":kind==="drain"?" · Excess fluid":"")+(rate!=null?"\n"+fmt(rate,2)+" "+unit(valueKey):"")});
  }
  legend([["Raw inputs",mint],...(list.some(n=>n.kind==="macro")?[["Macro","#d6a5fa"]]:[]),...(list.some(n=>n.kind==="external")?[["External","#64daf9"]]:[]),["Recipes",blue],["Outputs",amber],...(list.some(n=>n.kind==="drain")?[["Drains","#ca97ee"]]:[]),...(list.some(n=>isFluid(n.material||n.key))?[["Fluids","#64daf9"]]:[])]);
  guide(estimatePending?"Updating requirements…":"");
}
function paintCell(){
  const c=cell();
  grid();
  if(!c){
    empty("Cell library",results().synthesis&&!results().synthesis.legacy?"No item rows in this design.":"Run Synthesis to generate physical rows for this order.","library");return;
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
  legend(keys);
}
function draw(){
  const {x,y,z,w,h}=camera;
  if($("workspace").hidden||!w||!h)return;
  const dpr=window.devicePixelRatio||1;
  ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);ctx.translate(w/2-z*x,h/2-z*y);ctx.scale(z,z);
  $("empty").hidden=true;$("tip").hidden=true;hits=[];legend([]);guide();
  map.classList.toggle("pinning",!running&&(pin||stage==="planning")&&layer==="Map");
  $("zoom").textContent=fmt(100*z/camera.base,0)+"%";
  if(layer==="Flow")paintFlow();else if(layer==="Cells")paintCell();else paintMap();
  if(hover&&layer==="Map"&&!grab&&!running&&(pin||stage==="planning")){
    const [px,py]=hover;
    const x=Math.floor(camera.x+(px-camera.w/2)/camera.z),y=Math.floor(camera.y+(py-camera.h/2)/camera.z);
    const r=results().map?.radius;
    if(x< -r||x>=r||y< -r||y>=r)return;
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
  fit(r||{x:-m.radius,y:-m.radius,width:2*m.radius,height:2*m.radius});
  camera.ready=true;draw();
};
$("zoomIn").onclick=()=>zoom(1.35);$("zoomOut").onclick=()=>zoom(1/1.35);
$("expand").onclick=()=>{document.querySelector(".desktop").classList.toggle("expanded");redraw();};
map.onwheel=ev=>{
  ev.preventDefault();const [x,y,u,v]=coords(ev);
  zoom(Math.exp(-clamp(ev.deltaY,-120,120)*.0028),u-camera.w/2,v-camera.h/2);
};
map.onpointerdown=ev=>{if(ev.button!==0)return;map.setPointerCapture(ev.pointerId);grab={u:ev.clientX,v:ev.clientY,x:camera.x,y:camera.y};$("tip").hidden=true;};
map.onpointermove=ev=>{
  const [x,y,u,v]=coords(ev),tip=$("tip");
  $("coords").textContent=layer==="Flow"?"":Math.floor(x)+", "+Math.floor(y);
  if(grab){
    if(Math.hypot(grab.u-ev.clientX,grab.v-ev.clientY)>4)grab.moved=true;
    if(grab.moved){
      camera.x=grab.x+(grab.u-ev.clientX)/camera.z;camera.y=grab.y+(grab.v-ev.clientY)/camera.z;
      camera.ready=true;scheduleDraw();
    }
    return;
  }
  if(layer==="Map"&&!running&&(pin||stage==="planning")){hover=[u,v];scheduleDraw();return;}
  const target=hit(x,y);
  tip.hidden=!target;
  if(target){
    tip.textContent=target.label;tip.style.left=Math.max(0,Math.min(camera.w-tip.offsetWidth-6,u+15))+"px";
    tip.style.top=Math.max(0,Math.min(camera.h-tip.offsetHeight-6,v+13))+"px";
  }
};
map.onpointerup=ev=>{
  const moved=grab?.moved;grab=null;hover=null;
  if(moved||ev.button!==0)return;
  const [x,y]=coords(ev),target=hit(x,y);
  if(!running&&!loading&&layer==="Map"&&(stage==="planning"||pin)){
    const mapData=results().map,xy=[Math.floor(x),Math.floor(y)];
    if(!mapData||xy.some(v=>v< -mapData.radius||v>=mapData.radius)){notice("Choose a tile inside the survey.");return;}
    if(stage==="planning"){
      if(!pin&&target?.macro!=null){pickLocation("macro:"+target.macro);return;}
      if(!isMacroAction()){
        setCenter(xy);notice("Factory center pinned at "+xy.join(", "));return;
      }
      const [action,index]=pin.split(":"),macros=options.planning.macros;
      const spec=action==="new"?config.macros[+index]:macroSpec(macros[+index]);
      if(!spec){notice("This macro is no longer available.");return;}
      if(xy[0]<2-mapData.radius||xy[1]<1-mapData.radius||xy[0]+spec.width+3>mapData.radius||xy[1]+spec.height+1>mapData.radius){
        notice("Place the macro and its ports inside the survey.");return;
      }
      const entry={id:spec.id,x:xy[0],y:xy[1]};
      if(action==="new")macros.push(entry);else macros[+index]=entry;
      pin=null;preserveScroll();renderLayers();changed();return;
    }
    const [side,key]=pin.split(":");
    options.floorplan[side==="input"?"inputPins":"pins"][key]=xy;
    pin=null;preserveScroll();changed();return;
  }
  if(target?.pin&&!running&&stage==="floorplan"){pickLocation(target.pin);return;}
  if(target?.ore&&stage==="map"){chosen=target.ore;redraw(true);inspect();}
  if(target?.recipe){$("inspector").scrollTop=0;selectedRecipe=target.recipe===selectedRecipe?"":target.recipe;inspect();draw();}
  if(target?.patch){$("inspector").scrollTop=0;chosen=chosen===target.patch?null:target.patch;redraw(true);inspect();}
};
map.onpointercancel=()=>{grab=null;};
map.onpointerleave=()=>{
  if(hover){hover=null;scheduleDraw();}
  $("tip").hidden=true;$("coords").textContent="";
};
new ResizeObserver(()=>redraw(false)).observe(map);
document.onkeydown=ev=>{
  if($("workspace").hidden||$("popup").open||ev.target.matches("input,select")||ev.ctrlKey||ev.metaKey)return;
  if(ev.key.toLowerCase()==="f")redraw(true);
  if(ev.key==="Escape"){
    if(pin){pin=null;hover=null;preserveScroll();renderLayers();draw();}
    else if(document.querySelector(".desktop").classList.contains("expanded"))$("expand").click();
  }
};
async function init(){
  await refresh();
  const m=location.hash.match(/^#design\/([0-9a-f]{32})/);
  if(m)await openJob(m[1]);
}
init().catch(e=>notice(e.message));
