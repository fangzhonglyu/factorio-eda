// Run the same script tags as Studio with no browser, network or server.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const scripts = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const noop=()=>{};
const context=new Proxy({}, {get:()=>noop});
const elements=new Map();
function element(id){
  if (!elements.has(id)) elements.set(id,{
    id,dataset:{},textContent:id==="icons"?"{}":"",value:"",style:{},innerHTML:"",
    classList:{toggle:noop,add:noop,remove:noop,contains:()=>false},
    querySelector:child=>element(id+child),querySelectorAll:()=>[],setAttribute:noop,
    replaceChildren:noop,addEventListener:noop,getContext:()=>context,reportValidity:()=>true,
    clientWidth:0,clientHeight:0,scrollIntoView:noop,focus:noop,
  });
  return elements.get(id);
}
const sandbox=vm.createContext({
  assert, console, document:{getElementById:element,querySelector:element,
    createElement:element,querySelectorAll:()=>[],addEventListener:noop},
  window:{history:{replaceState:noop}},location:{hash:"",pathname:"/"},
  ResizeObserver:class {observe(){}},setTimeout:noop,clearTimeout:noop,
  setInterval:noop,clearInterval:noop,requestAnimationFrame:noop,Image:class{},
  AbortController,performance,
});
for(const tag of scripts)vm.runInContext(tag.replace("init().catch(e=>notice(e.message));",""),sandbox);
vm.runInContext(`
  config={...config, export:true,simulation:true,previewSteps:{},blueprint:true};
  job={state:"complete",id:"a".repeat(32),settings:clone(options),mapSource:"world",results:{
    map:{seed:78, radius:384,water:[],cliffs:[],resources:{},nests:[]},
    planning:{targets:options.planning.targets,recipes:[],rows:[]},
    synthesis:{cells:[],buildings:{}},floorplan:{width:40,height:50},
    placement:{trace:{events:[{kind:"block"}],nets:[]}},routing:{},
    refinement:{regions:{core:{x:0,y:0,width:40,height:50}},trace:{events:[{kind:"block"}],nets:[]},stats:{}}
  }};
  assert.equal(compactRate(1210),"1.3K");
  assert.equal(compactRate(1000001),"1.1M");
  assert.equal(compactRate(23.01),"23.1");
  assert.equal(compactRate(1000),"1K");
  assert.equal(compactRate(0),"0");
  selectStage("map");assert(exploring);
  assert(!$("run").hidden);
  const tiles=resourceList({resources:{stone:[[4,5,100],[6,7,75]]},occupiedResources:{stone:[[4,5]]}});
  assert(tiles.includes("1 free · 1 in use"));
  assert(shortageSummary([{key:"crude-oil",available:0,required:15128}]).includes("Add as inputs"));
  let requests=[];
  const oldRun=run;run=(...args)=>requests.push(args);
  camera.x=390;camera.y=0;camera.z=1;camera.w=camera.h=0;
  map.getBoundingClientRect=()=>({left:0,top:0});
  map.onpointerup({button:0,clientX:0,clientY:0});
  assert.equal(JSON.stringify(requests[0][2]),"[[12,0]]");
  run=oldRun;
  selectStage("planning");assert(!$("parameters").innerHTML.includes("Factory center"));
  selectStage("floorplan");focusStep("bounds");
  assert($("parameters").innerHTML.includes("Factory center"));
  assert($("parameters").innerHTML.includes("Use nearest clear center"));
  setCenter([-72,-251]);
  const shifted={requestedCenter:[-72,-251],center:[-72,-245],shiftReason:"cliffs",width:128,height:165,
    bounds:{x:-136,y:-327,width:128,height:165}};
  assert.equal(previewWindow(shifted).y,-327);
  assert(siteAdjustment(shifted).includes("6 tiles south to clear cliffs"));
  options.floorplan.nearest=false;
  assert.equal(previewWindow(shifted).y,-333);
  assert.equal(siteAdjustment(shifted),"");
  options.floorplan.nearest=true;
  setCenter([32,-5]);assert.equal(firstDirty(),"floorplan");
  assert.equal(siteAdjustment(shifted),"");
  setCenter(null);
  assert(!firstDirty());
  selectStage("refinement");
  assert.equal(stepList().length,0);
  assert($("parameters").innerHTML.includes("Clean up connections"));
  assert(!availableLayers().includes("Replay"));
  $("parameters").oninput({target:{dataset:{option:"cleanup"},type:"checkbox",checked:false}});
  assert(!options.refinement.cleanup&&!options.refinement.aesthetic);
  $("reset").onclick();
  selectStage("replay");assert.equal(layer,"Replay");assert(chapters.length>=4);
  selectStage("export");assert(!$("parameters").innerHTML.includes("Test in Factorio"));
  globalThis.fetch=async()=>({ok:true,json:async()=>({state:"idle",settings:{warmup:8,minutes:4},targets:{},samples:[]})});
  selectStage("simulation");
  assert.equal(layer,"Delivery");
  simulationData={state:"running",settings:{warmup:1,minutes:2},targets:{stone:1234},
    second:5,samples:[{second:5,rates:{stone:500},produced:{stone:789}}]};
  inspect();assert($("simulation-chart").innerHTML.includes("polyline"));
  assert($("simulation-chart").innerHTML.includes("789"));
  assert($("inspector").innerHTML.includes("500"));
  layer="Simulation";inspect();
  assert($("simulation-chart").innerHTML.includes("500"));
  assert($("simulation-chart").innerHTML.includes("Gross production"));
  simulationData.productionTargets={stone:1350};
  simulationData.samples[0].consumed={stone:116};
  inspect();
  assert($("simulation-chart").innerHTML.includes(">116<"));
  assert.equal(productionPlan(simulationData,simulationData.targets).stone,1350);
  assert($("simulation-chart").innerHTML.includes("1.4K"));
  assert($("simulation-chart").innerHTML.includes("1.3K"));
  delete simulationData.samples[0].produced;
  assert.equal(availableLayers().join(","),"Delivery");
  assert($("inspector").innerHTML.includes("1.3K"));
  assert($("inspector").innerHTML.includes("progress"));
  assert(curve([{step:1,current:10,best:9}]).includes("polyline"));
  assert(routingProgress({routes:new Map(),groups:0,round:3,conflicts:[[1,2]],historic:[]},{}).includes("Conflicts left"));
`,sandbox);
