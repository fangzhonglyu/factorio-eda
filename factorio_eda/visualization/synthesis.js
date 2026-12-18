"use strict";

// Recipe-specific equipment lives in the Synthesis settings even when the
// user edits a factory on the Planning graph. Never mutate the solved graph.
const equipmentUI=(()=>{
  const machines=[1,2,3].map(i=>"assembling-machine-"+i);
  const families=["speed","productivity","efficiency"];
  const tiers=family=>["","-2","-3"].map(s=>family+"-module"+s);
  const rules=()=>options.synthesis.overrides||{};
  const metadata=()=>config.synthesis?.equipment||{};
  const rows=()=>(stage==="planning"?planning():results().planning)?.recipes||[];
  const recipeKey=r=>r.recipe||r.key;
  const hint=(text)=>`title="${esc(text)}" aria-label="${esc(text)}"`;
  const picture=k=>`<span class="eq-picture" ${hint(cap(k))}>${image(k)}</span>`;
  function button(action,value,label,content,active=null,disabled=false){
    const pressed=active==null?"":` aria-pressed="${active}"`;
    return `<button type="button" data-equip="${action}" data-value="${esc(value)}" ${hint(label)}${pressed} ${disabled||running||loading?"disabled":""}>${content}</button>`;
  }
  function available(){
    const unavailable=researchState(options.synthesis.locked);
    const blocked=new Set(),unlocked=new Set();
    for(const t of technologies()){
      for(const k of t.unlocks)(unavailable.has(t.name)?blocked:unlocked).add(k);
    }
    return k=>!blocked.has(k)||unlocked.has(k);
  }
  function choice(r,can){
    const key=recipeKey(r),rule=rules()[key]||{},meta=metadata();
    const candidates=meta.assemblers?.[planet()]?.[key]||[];
    const assemblers=machines.includes(r.machine);
    const valid=assemblers?candidates:onVulcanus()?[...candidates,r.machine]:[r.machine];
    const highest=machines.slice(0,options.synthesis.assembler).filter(k=>valid.includes(k)&&can(k)).at(-1);
    const building=rule.building||(assemblers?highest:r.machine)||r.machine;
    const slots=meta.slots?.[building]||0;
    const compatible=k=>can(k)&&(!k.startsWith("productivity-")||meta.productivity?.includes(key));
    const template=options.synthesis.template?.filter(compatible).slice(0,slots);
    const modules=Object.hasOwn(rule,"modules")?rule.modules:template;
    return {key,rule,valid,building,slots,compatible,modules,missing:assemblers&&!rule.building&&!highest};
  }
  function tierControl(label,field,values,can){
    const settings=options.synthesis,n=+settings[field];
    const optionsHTML=values.map((k,i)=>{
      const title=cap(k)+(can(k)?"":" · Locked by research");
      return button(field,i+1,title,image(k),n===i+1,!can(k));
    }).join("");
    return `<div class="eq-line"><span>${label}</span><div class="eq-choices">${field==="assembler"?"":button(field,0,"Off",icon("close"),!n)}${optionsHTML}</div></div>`;
  }
  function palette(slots,modules,compatible){
    const selected=modules||[],meta=metadata();
    const values=Array.from({length:Math.max(slots,selected.length)},(_,i)=>{
      const k=selected[i];
      if(!k)return `<span class="eq-slot" title="Choose a module below">${i+1}</span>`;
      return button("remove",i,"Remove "+cap(k),image(k)+icon("close"),null);
    }).join("");
    const options=families.map(family=>{
      const buttons=tiers(family).map(k=>{
        const effect=meta.modules?.[k],enabled=compatible(k)&&!!effect;
        const impact=effect?Object.entries(effect).filter(([name])=>name!=="quality")
          .map(([name,value])=>(value>0?"+":"")+fmt(100*value)+"% "+name).join(" · "):"";
        const title=cap(k)+(enabled?" · "+impact:" · Unavailable for this recipe or research");
        return button("add",k,title,image(k),null,!enabled||selected.length>=slots);
      }).join("");
      return `<div class="eq-line"><span>${cap(family)}</span><div class="eq-choices">${buttons}</div></div>`;
    }).join("");
    const hint=selected.length?"Click a filled slot to remove its module.":"Click a module to fill the next slot.";
    return `<div class="eq-loadout"><div class="eq-slots">${values}${button("empty","","Clear module slots","Clear",null,!selected.length)}</div>${help(hint)}${options}</div>`;
  }
  function defaultsPanel(){
    const policy=options.synthesis,meta=metadata(),can=available(),custom=policy.template!=null;
    const selected=rows().filter(r=>rules()[recipeKey(r)]);
    const count=selected.length;
    const overrides=selected.map(r=>
      button("open",r.key,"Edit "+cap(r.key),image(r.key),r.key===selectedRecipe&&layer==="Flow")).join("");
    const transport=onVulcanus()?`<h3>Item transport</h3><div class="eq-switch">
      ${button("transport","belts","Belts and inserters",image("turbo-transport-belt")+"Belts",policy.transport!=="robots")}
      ${button("transport","robots","Logistic robots and chests",image("logistic-robot")+"Robots",policy.transport==="robots")}</div>`+
      (policy.transport==="robots"?help("Stock the roboports with logistic robots."):"")+rule:"";
    const beacons=onVulcanus()?"":`<div class="eq-line"><span>Beacons</span><div class="eq-switch">
      ${button("beacons","off","Disable beacons","Off",policy.beacons==="off")}
      ${button("beacons","rows","Dedicated row beacons",image("beacon")+"Row",policy.beacons==="rows")}
      ${button("beacons","shared","Share beacons between rows",image("beacon")+"Shared",policy.beacons==="shared")}
      </div></div>`;
    const strategy=`<div class="eq-line"><span>Modules</span><div class="eq-switch">
      ${button("mode","automatic",onVulcanus()?"Leave slots empty":"Let synthesis choose compatible modules",onVulcanus()?"Off":"Auto",!custom)}
      ${button("mode","fixed","Choose modules for each factory","Set slots",custom)}</div></div>`;
    const limits=(custom?palette(4,policy.template,k=>can(k)&&!!meta.modules?.[k])+
      help("Factories take compatible modules from left to right until their slots fill."):
      onVulcanus()?"":tierControl("Speed", "speed",tiers("speed"),can)+
        tierControl("Productivity","productivity",tiers("productivity"),can)+
        help("Automatic assignment uses up to the selected tiers."))+
      (custom&&!onVulcanus()?tierControl("Extraction","speed",tiers("speed"),can):"");
    return `<section class="equipment">${transport}<div class="between"><h3>Factory defaults</h3>
       ${button("apply","","Reset all recipe exceptions to these defaults","Apply to all")}</div>
       ${tierControl("Assembler","assembler",machines,can)}${strategy}${limits}${beacons}
       ${!onVulcanus()&&policy.beacons!=="off"&&(!policy.speed||!can("beacon"))?help("Enable speed modules and research effect transmission to use beacons."):""}
       ${rule}<div class="between"><h3>Recipe settings</h3><span class="pill">${count} custom</span></div>
       ${overrides?`<div class="eq-exceptions">${overrides}</div>`:""}
       ${help("Click a product in Flow to choose its building and modules. Apply to all clears custom choices.")}
       ${layer!=="Flow"?button("flow","","Open production flow",icon("layers")+"Open Flow"):""}</section>`;
  }
  function editor(r,can){
    const {key,rule,valid,building,slots,compatible,modules,missing}=choice(r,can);
    const custom=Object.hasOwn(rule,"modules"),hasRule=!!rules()[key];
    const buttons=valid.map(k=>button("building",k,cap(k)+(can(k)?"":" · Locked by research"),
      image(k),k===building,!can(k)||valid.length===1)).join("");
    const type=`<div class="eq-line"><span>Building</span><div class="eq-choices">${buttons}</div></div>`;
    const mode=`<div class="eq-line"><span>${slots} slot${slots===1?"":"s"}</span><div class="eq-switch">
       ${button("mode","automatic","Inherit module defaults","Default",!custom)}
       ${button("mode","fixed","Set exact modules in every factory","Set slots",custom)}</div></div>`;
    const loadout=slots||modules?.length?mode+(custom?palette(slots,modules,compatible):
      modules?.length?`<div class="eq-inherited">${modules.map(picture).join("")}</div>`:""):help("This building has no module slots.");
    const mismatch=missing?"Raise the default assembler tier or choose a compatible building.":
      modules?.length>slots?"Remove modules to fit this machine.":(!can(building)||modules?.some(k=>!compatible(k)))?"Check the locked equipment or choose defaults.":"";
    return `<section class="equipment eq-factory" data-factory="${esc(key)}">
       <div class="between"><h3>${picture(r.key)}Factory</h3>
       ${hasRule?button("reset","","Use default building and modules","Use defaults"):'<small>Default</small>'}</div>
       ${type}${loadout}${mismatch?`<p class="error">${mismatch}</p>`:""}
       ${stage==="planning"&&hasRule?help("Saved with your next run. Takes effect in Synthesis."):""}</section>`;
  }
  function flow(node){
    if(!metadata().slots||node.macro||node.kind==="external"||node.kind==="source")return "";
    const recipes=rows().filter(r=>r.key===node.key||node.material&&Object.hasOwn(r.outputs||{},node.material));
    const can=available();
    return recipes.map(r=>editor(r,can)).join("");
  }
  function open(key){
    layer="Flow";renderLayers();renderSettings();redraw();
    const node=flowGraph()?.list.find(n=>n.key===key);
    if(node&&!visible(node.x,node.y)){camera.x=node.x;camera.y=node.y;camera.ready=true;}
    selectFlowItem(key||"");
  }
  function choose(b){
    if(running||loading||b.disabled)return;
    const {equip:action,value}=b.dataset,policy=options.synthesis;
    const key=b.closest("[data-factory]")?.dataset.factory;
    const row=key&&rows().find(r=>recipeKey(r)===key);
    if(key&&!row)return;
    if(action==="open"||action==="flow"){open(value);return;}
    const rule={...rules()[key]},current=row?choice(row,available()):null;
    const slots=[...(current?current.modules||[]:policy.template||[])];
    if(action==="apply"){
      policy.overrides={};
      notice("Factory defaults now apply to all recipes.");
    }else if(action==="reset"){
      delete rule.building;delete rule.modules;
    }else if(action==="building"){
      rule.building=value;
      const n=metadata().slots[value];
      if(rule.modules?.length>n){rule.modules=rule.modules.slice(0,n);notice("Kept the first "+n+" modules to fit this building.");}
    }else if(["mode","add","remove","empty"].includes(action)){
      if(action==="add")slots.push(value);
      if(action==="remove")slots.splice(+value,1);
      if(action==="empty")slots.splice(0);
      const automatic=action==="mode"&&value==="automatic";
      if(key){if(automatic)delete rule.modules;else rule.modules=slots;}
      else policy.template=automatic?null:slots;
    }else if(["assembler","speed","productivity"].includes(action))policy[action]=+value;
    else if(action==="beacons"||action==="transport")policy[action]=value;
    else return;
    if(key){
      policy.overrides??={};
      if(Object.keys(rule).length)policy.overrides[key]=rule;else delete policy.overrides[key];
    }
    const top=$("flow-macros").scrollTop;
    if(stage==="synthesis")preserveScroll();
    drawStages();controls();inspect();draw();
    $("flow-macros").scrollTop=top;
  }
  document.addEventListener("click",e=>{
    const b=e.target.closest("button[data-equip]");
    if(b)choose(b);
  });
  return {defaultsPanel,flow,button};
})();
