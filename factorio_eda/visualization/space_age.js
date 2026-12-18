"use strict";
// The recipe planner has a separate document from the physical compiler.
// Neither switching planets nor editing the rates mutates the active design.
(()=>{
  const dialog=$("space-age"),query=$("sa-query"),category=$("sa-filter"),local=$("sa-local");
  const featured={
    nauvis:"electronic-circuit",vulcanus:"metallurgic-science-pack",gleba:"agricultural-science-pack",
    fulgora:"electromagnetic-science-pack",aquilo:"cryogenic-science-pack","space-platform":"promethium-science-pack"
  };
  const iconFor=k=>image(assets["recipe/"+k]?"recipe/"+k:k).replace("<img ","<img loading='lazy' ");
  const num=q=>q>0&&q<.0001?q.toExponential(2):fmt(q,4);
  const percent=q=>num(q*100)+"%";
  const quality=(grade)=>`<span class="sa-grade" data-grade="${esc(grade)}">${image(grade)}${esc(cap(grade))}</span>`;
  const material=(k,grade)=>`<span class="sa-material" title="${esc(cap(k))}">${image(k)}${Object.hasOwn(featured,k)?esc(cap(k)):""}${grade&&grade!=="normal"?quality(grade):""}</span>`;
  const emptyPlan=()=>({steps:[],balance:{},machines:0});
  let catalog,keys,producers,storage,steps=emptyPlan(),saving=false,editing=-1,forProduct=null;
  let state={surface:"nauvis"},timer,ticket=0,lastResult;
  const recipe=()=>catalog.recipes[state.recipe];
  const gradeIndex=q=>catalog.grades.indexOf(q);
  const canUpgrade=()=>recipe().quality&&catalog.machines[state.machine]?.quality;
  const places=key=>Object.keys(featured).filter(surface=>catalog.recipes[key].machines[surface]?.length);
  const action=(kind,key,text,on=false)=>`<button data-${kind}="${esc(key)}" aria-pressed="${on}" class="${on?"selected-value":""}">${text}</button>`;
  const group=(title,content)=>`<div class="sa-group"><h3>${title}</h3><div class="sa-buttons">${content}</div></div>`;
  const grades=(field,title)=>group(title,catalog.grades.map(q=>action("grade",field+"/"+q,quality(q),state[field]===q)).join(""));
  const note=text=>`<p class="help">${esc(text)}</p>`;
  const searchText=text=>text.toLowerCase().trim().replace(/[-_\s]+/g," ");
  function loadList(){
    const q=searchText(query.value);
    const found=keys.filter(key=>{
      const r=catalog.recipes[key];
      return (!forProduct||r.products.some(p=>p.name===forProduct.name))&&
        (!category.value||(r.categories||[r.category]).includes(category.value))&&(!local.checked||r.machines[state.surface]?.length)&&
        (!q||[key,...r.products.map(p=>p.name),...r.ingredients.map(p=>p.name)].some(k=>searchText(k).includes(q)));
    });
    if(q)found.sort((a,b)=>Number(searchText(b).includes(q))-Number(searchText(a).includes(q)));
    $("sa-count").innerHTML=`<span>${found.length} of ${keys.length} recipes</span>${forProduct?'<button data-reset-list>All recipes</button>':""}`;
    const list=$("sa-list");
    list.innerHTML=(forProduct?`<div class="sa-filtered">Produces ${material(forProduct.name,forProduct.quality)}</div>`:"")+
      (found.map(k=>{
        const r=catalog.recipes[k],ok=r.machines[state.surface]?.length;
        return `<button data-recipe="${esc(k)}" aria-pressed="${k===state.recipe}" class="sa-recipe" title="${esc(cap(k))} · ${esc(ok?cap(r.category):"On "+places(k).map(cap).join(", "))}" aria-label="${esc(cap(k))}">
          ${iconFor(k)}
          </button>`;
      }).join("")||note("No matching recipes. Try another category or surface."));
    list.scrollTop=0;
  }
  function surfaces(){
    $("sa-surfaces").innerHTML=Object.keys(featured).filter(k=>catalog.surfaces.includes(k)).map(k=>
      action("surface",k,material(k),state.surface===k)).join("");
  }
  function selectRecipe(key,materialRequest){
    const r=catalog.recipes[key];
    const surface=r.machines[state.surface]?.length?state.surface:places(key)[0];
    const product=r.products.find(p=>p.name===materialRequest?.name)||r.products.find(p=>p.name===key)||r.products[0];
    const machines=r.machines[surface];
    const machine=machines.includes("assembling-machine-3")?"assembling-machine-3":
      [...machines].sort((a,b)=>catalog.machines[b].speed-catalog.machines[a].speed)[0];
    const grade=materialRequest?.quality||"normal";
    state={recipe:key,surface,product:product.name,rate:materialRequest?.rate||60,machine,
      recipeQuality:r.gradedInputs?grade:"normal",productQuality:grade,machineQuality:"normal",
      module:"none",moduleQuality:"normal",moduleCount:0};
    if(state.recipeQuality!==grade&&canUpgrade())enableModules();
    editing=-1;
    surfaces();loadList();detail(true);
  }
  function enableModules(){
    state.module=catalog.modules.at(-1);
    state.moduleCount=catalog.machines[state.machine].slots;
  }
  function findProduct(request){
    const choices=producers.get(request.name)||[];
    forProduct=request;
    query.value=category.value="";local.checked=false;
    const key=choices.find(k=>k===request.name&&places(k).includes(state.surface))||
      choices.find(k=>places(k).includes(state.surface))||choices[0];
    if(key)selectRecipe(key,request);
    else loadList();
  }
  function buildButton(surface,source,products){
    const available=surface==="vulcanus"?Object.keys(config.vulcanus?.products||{}):surface==="nauvis"?[...config.items,...config.fluids]:[];
    if(!products?.length||!products.every(p=>available.includes(p.name)&&p.quality==="normal"))return "";
    return `<button class="secondary" data-build="${esc(surface)}" data-source="${source}">New ${esc(cap(surface))} factory ${icon("right")}</button>`;
  }
  function detail(scroll=false){
    const r=recipe(),m=catalog.machines[state.machine],product=r.products.find(p=>p.name===state.product);
    const location=catalog.locations[state.surface],props=location.properties;
    const conditions=r.conditions.map(c=>cap(c.property)+" "+(c.min===c.max?c.min:[c.min!=null?"≥ "+c.min:"",c.max!=null?"≤ "+c.max:""].join(" ").trim()));
    const unlocked=catalog.unlocks[state.recipe]||[];
    const slots=Array.from({length:m.slots},(_,i)=>action("slots",i+1,i+1,state.moduleCount===i+1)).join("");
    const formula=parts=>parts.map(p=>`<span class="sa-formula" title="${esc(cap(p.name))}">${image(p.name)}${num(p.amount)}${p.probability!=null&&p.probability<1?" avg":""}</span>`).join("");
    $("sa-controls").innerHTML=`<div class="sa-name">${iconFor(state.recipe)}<div><h2>${esc(cap(state.recipe))}</h2>
      <small>${esc(cap(r.category))} · ${num(r.seconds)} s per craft${r.hidden?" · Hidden":""}</small></div></div>
      ${buildButton(state.surface,"recipe",[{name:state.product,quality:state.productQuality}])}
      <div class="sa-equation">${formula(r.ingredients)}${icon("right")}${formula(r.products)}</div>
      <details class="sa-info"><summary>${esc(cap(state.surface))} · ${esc(conditions.join(" · ")||"Surface and research")}</summary>
      ${note("Pressure "+props.pressure+" · Gravity "+props.gravity+" · Magnetic field "+props["magnetic-field"]+" · Solar "+props["solar-power"]+"%"+(location.heating?" · Heating required":""))}
      ${note("Machines available on "+places(state.recipe).map(cap).join(", "))}
      ${unlocked.length?note("Unlocked by "+unlocked.map(cap).join(", ")):""}
      ${location.resources.length?note("Deposits from map generation include "+location.resources.map(cap).join(", ")):""}
      ${catalog.routes.filter(p=>[p.from,p.to].includes(state.surface)||state.surface==="space-platform").map(p=>row(esc(cap(p.from)+" ↔ "+cap(p.to)),fmt(p.length)+" km")).join("")}
      </details>
      <div class="sa-target"><div><h3>Target product</h3><div class="sa-buttons">${r.products.map(p=>action("product",p.name,material(p.name),state.product===p.name)).join("")}</div></div>
      <label>${product.type==="fluid"?"Fluid":"Items"} / min<input id="sa-rate" type="number" min="0.000001" step="any" required value="${esc(state.rate)}"></label></div>
      ${product.type==="item"?grades("productQuality","Output quality"):""}
      ${group("Machine",r.machines[state.surface].map(k=>action("machine",k,material(k),state.machine===k)).join(""))}
      ${grades("machineQuality","Machine quality")}
      ${r.gradedInputs?grades("recipeQuality","Ingredient quality"):""}
      ${canUpgrade()?group("Quality modules",action("module","none","None",state.module==="none")+catalog.modules.map((k,i)=>action("module",k,image(k)+"Tier "+(i+1),state.module===k)).join("")):""}
      ${state.module!=="none"?group("Occupied slots",slots)+grades("moduleQuality","Module quality"):""}`;
    if(scroll)$("sa-detail").scrollTop=0;
    calculate();
  }
  function rateRows(rows,inputs=false){
    return itemGrid(rows.map(p=>{
      const source=inputs&&producers.has(p.name);
      const cell=material(p.name,p.quality);
      return `<div class="sa-rate ${p.target?"sa-goal":""}">${source?
        `<button title="See recipes that produce this input" data-produce="${esc(p.name)}" data-quality="${esc(p.quality)}" data-rate="${p.rate}" data-surface="${esc(p.surface||state.surface)}">${cell}${icon("chev")}</button>`:cell}
        <b>${compactRate(p.rate)}</b></div>`;
    }).join(""));
  }
  function calculate(delay=0){
    clearTimeout(timer);lastResult=null;
    const id=++ticket,out=$("sa-output");
    if(!Number.isFinite(state.rate)||state.rate<=0){
      out.innerHTML=note("Enter a positive target rate.");return;
    }
    out.innerHTML=note("Calculating expected rates…");
    timer=setTimeout(async()=>{
      try{
        const data=await get("/api/space-age/rates",state);
        if(id!==ticket)return;
        lastResult=data;
        out.innerHTML=`<div class="sa-result">
          <div class="between"><div><b>${fmt(data.count)} × ${esc(cap(data.machine))}</b><small>${percent(data.utilization)} utilization · ${num(data.cyclesPerMinute)} crafts/min</small></div>
          <button class="primary" data-add-step ${saving?"disabled":""}>${icon(editing<0?"plus":"check")}${editing<0?"Add to plan":"Update step"}</button></div>
          ${row("Productivity",percent(data.productivity))}${row("Quality upgrade chance",percent(data.upgradeChance))}
          <h3>Required inputs / min</h3>${rateRows(data.inputs,true)}
          <h3>Expected outputs / min</h3>${rateRows(data.outputs)}</div>
          <details class="sa-info"><summary>Calculation assumptions</summary>${data.limitations.map(note).join("")}</details>`;
      }catch(err){if(id===ticket)out.innerHTML=`<p class="error">${esc(err.message)}</p>`;}
    },delay);
  }
  let persistence="Saved locally in this browser.";
  function showPlan(){
    const count=steps.steps.length;
    $("sa-plan").innerHTML=`<div class="between"><h2>Production plan</h2><button class="secondary" data-download-plan ${count?"":"disabled"}>${icon("download")}JSON</button></div>
      <small>${count} ${count===1?"step":"steps"} · ${fmt(steps.machines)} machines</small>
      ${count?steps.steps.map(({settings:s,result:r},i)=>`<div class="sa-step ${i===editing?"sa-editing":""}">
        <button data-edit-step="${i}">${image(s.product)}<span>${compactRate(s.rate)}/min
        <small>${esc(cap(s.surface))} · ${esc(cap(s.productQuality))} · ${fmt(r.count)} machines</small></span></button>
        <button data-remove-step="${i}" class="square" aria-label="Remove step ${i+1}">${icon("close")}</button>
      </div>`).join("")+note(persistence):
        note("Set a target and add a step. Click a required input to find recipes that supply it.")}
      ${Object.entries(steps.balance).map(([s,flows])=>`<div class="sa-ledger"><h3>${material(s)}<small>Net / min</small></h3>
        ${flows.inputs.length?`<small>Still needed</small>${rateRows(flows.inputs.map(p=>({...p,surface:s})),true)}`:""}
        ${flows.outputs.length?`<small>Available</small>${rateRows(flows.outputs)}`:""}</div>`).join("")}
      <div class="sa-info">${note("Matching ingredients and outputs cancel on the same surface at the same quality. Transfers between planets require separate logistics.")}
      ${Object.entries(steps.balance).map(([surface,flow])=>buildButton(surface,"plan",flow.outputs)).join("")}
      ${note("Build normal-quality factories on Nauvis and Vulcanus. Other surfaces and grades are available for planning.")}</div>`;
  }
  async function updatePlan(rows){
    if(saving)return;
    saving=true;
    const button=dialog.querySelector("[data-add-step]");
    if(button)button.disabled=true;
    try{
      steps=await get("/api/space-age/plan",{steps:rows});
      editing=-1;
      try{localStorage.setItem(storage,JSON.stringify(rows));}
      catch{persistence="Browser storage unavailable. Download JSON to keep the plan.";}
      showPlan();
      if(lastResult)calculate();
    }catch(err){
      $("sa-plan").insertAdjacentHTML("afterbegin",`<p class="error">${esc(err.message)}</p>`);
    }finally{
      saving=false;
      const button=dialog.querySelector("[data-add-step]");
      if(button)button.disabled=false;
    }
  }
  function clearFilters(){
    forProduct=null;category.value=query.value="";local.checked=false;
  }
  function setGrade(field,value){
    state[field]=value;
    const item=recipe().products.find(p=>p.name===state.product).type==="item";
    if(field==="recipeQuality"&&item&&(state.module==="none"||gradeIndex(value)>gradeIndex(state.productQuality)))state.productQuality=value;
    if(field==="productQuality"){
      if(gradeIndex(value)<gradeIndex(state.recipeQuality))state.recipeQuality=value;
      if(value!==state.recipeQuality&&state.module==="none"){
        if(canUpgrade())enableModules();
        else if(recipe().gradedInputs)state.recipeQuality=value;
      }
    }
  }
  function adjustModules(){
    if(state.module==="none"||!canUpgrade()){
      state.module="none";state.moduleCount=0;
      if(recipe().products.find(p=>p.name===state.product).type==="item")state.productQuality=state.recipeQuality;
    }else state.moduleCount=clamp(state.moduleCount,1,catalog.machines[state.machine].slots);
  }
  dialog.addEventListener("click",ev=>{
    const b=ev.target.closest("button");if(!b||b.disabled)return;
    const d=b.dataset;
    if(d.build){
      ev.stopPropagation();
      const rows=d.source==="recipe"?[{name:state.product,rate:state.rate}]:steps.balance[d.build].outputs;
      if(!rows.every(p=>p.rate>0&&p.rate<=capRate(p.name)&&(d.build==="vulcanus"||Number.isInteger(p.rate)))){
        const msg=d.build==="vulcanus"?"Use positive rates within the factory limits.":"Use positive whole rates within the factory limits.";
        $("sa-output").innerHTML=`<p class="error">${msg} Up to 1,500 items or 72,000 fluid per minute.</p>`;
        return;
      }
      dialog.close();
      newDialog(config.export?undefined:blankTerrain(),d.build,Object.fromEntries(rows.map(p=>[p.name,p.rate])));
      return;
    }
    if(d.surface&&!d.produce){
      state.surface=d.surface;
      if(!places(state.recipe).includes(d.surface)||Object.values(featured).includes(state.recipe)){
        clearFilters();selectRecipe(featured[d.surface]);
      }else{
        if(!recipe().machines[d.surface].includes(state.machine))state.machine=recipe().machines[d.surface][0];
        adjustModules();surfaces();loadList();detail();
      }
      showPlan();return;
    }
    if(d.recipe){selectRecipe(d.recipe,forProduct);showPlan();return;}
    if(d.produce){
      state.surface=d.surface;
      findProduct({name:d.produce,quality:d.quality,rate:+d.rate});
      showPlan();return;
    }
    if(d.resetList!=null){clearFilters();loadList();return;}
    if(d.product){
      state.product=d.product;
      state.productQuality=recipe().products.find(p=>p.name===d.product).type==="fluid"?"normal":state.recipeQuality;
    }else if(d.machine){state.machine=d.machine;adjustModules();}
    else if(d.module){state.module=d.module;adjustModules();}
    else if(d.slots)state.moduleCount=+d.slots;
    else if(d.grade)setGrade(...d.grade.split("/"));
    else if(d.editStep!=null){
      editing=+d.editStep;state={...steps.steps[editing].settings};
      clearFilters();surfaces();loadList();detail(true);showPlan();return;
    }else if(d.removeStep!=null||d.addStep!=null){
      if(saving)return;
      const rows=steps.steps.map(r=>r.settings);
      if(d.removeStep!=null)rows.splice(+d.removeStep,1);
      else if(lastResult)rows[editing>=0?editing:rows.length]={...state};
      else return;
      updatePlan(rows);return;
    }else if(d.downloadPlan!=null){
      const a=document.createElement("a");
      a.href=URL.createObjectURL(new Blob([JSON.stringify(steps,null,2)],{type:"application/json"}));
      a.download="space-age-plan.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);return;
    }else return;
    detail();
  });
  $("sa-controls").oninput=ev=>{
    if(ev.target.id==="sa-rate"){state.rate=ev.target.valueAsNumber;calculate(150);}
  };
  query.oninput=()=>{forProduct=null;loadList();};
  category.onchange=local.onchange=loadList;
  $("sa-close").onclick=()=>dialog.close();
  dialog.onclose=()=>{
    if(location.hash==="#space-age")window.history.replaceState(null,"",location.pathname);
  };
  async function open(product){
    if(!dialog.open)dialog.showModal();
    if(!catalog){
      $("sa-controls").innerHTML=note("Loading the Space Age recipe library…");
      try{
        catalog=await get("/api/space-age");
        storage="factorio-eda/space-age/"+catalog.version;
        keys=Object.keys(catalog.recipes).sort((a,b)=>Number(catalog.recipes[a].hidden)-Number(catalog.recipes[b].hidden)||a.localeCompare(b));
        producers=new Map();
        for(const k of keys)for(const p of catalog.recipes[k].products){
          if(!producers.has(p.name))producers.set(p.name,[]);
          producers.get(p.name).push(k);
        }
        $("sa-version").textContent="Factorio "+catalog.version+" · "+keys.length+" recipes";
        category.innerHTML='<option value="">All categories</option>'+[...new Set(keys.flatMap(k=>catalog.recipes[k].categories||[catalog.recipes[k].category]))].sort().map(k=>`<option value="${esc(k)}">${esc(cap(k))}</option>`).join("");
        clearFilters();selectRecipe(featured.nauvis);
        let saved;
        try{saved=JSON.parse(localStorage.getItem(storage));}catch{}
        showPlan();
        if(Array.isArray(saved)&&saved.length)await updatePlan(saved);
      }catch(err){
        catalog=null;$("sa-controls").innerHTML=`<p class="error">Could not open the recipe library. ${esc(err.message)}</p>`;
        return;
      }
    }
    if(product){
      state.surface=planet();
      const rate=planning()?.targets?.[product]||planning()?.inputs?.[product]||planning()?.demand?.[product]||60;
      findProduct({name:product,quality:"normal",rate});
      showPlan();
    }
  }
  document.addEventListener("click",ev=>{
    const b=ev.target.closest("[data-planner]");
    if(b)open(b.dataset.planner);
  });
  if(location.hash==="#space-age")open();
})();
