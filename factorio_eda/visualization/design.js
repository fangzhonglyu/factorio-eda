// The archive is self-contained. Only the loopback server enables compiler requests.
function designStudio(){
  const science=["automation","logistic","military","chemical","production","utility"].map(k=>k+"-science-pack");
  const presets={
    science:Object.fromEntries(science.map(k=>[k,60])),
    early:{[science[0]]:60,[science[1]]:90,[science[2]]:60},
    circuits:{"electronic-circuit":240,"advanced-circuit":60,"processing-unit":15},
    steel:{"steel-plate":180},custom:{"iron-plate":600}
  };
  const form=$("requirements"),targets=$("targets");
  const empty=()=>({trials:[],terrain:{},running:false,follow:true,stage:"",result:null});
  let job=empty(),config,starting=false,initialized=false,connection,painting=false;
  const elements=()=>form.querySelectorAll(".fields input,.fields select,.fields button");
  const buttons=$("job-links");
  buttons.innerHTML='<div id="downloads"></div><select aria-label="Run history" id="history"><option value="">Run history</option></select>';
  const history=$("history");
  function problem(message=""){
    $("problem").textContent=message;
    $("problem").hidden=!message;
  }
  function add(key,amount){
    const item=document.createElement("div");
    item.className="product";
    item.innerHTML='<select required aria-label="Product"></select><input aria-label="Items per minute" type="number" min="1" max="1500" required><button type="button" title="Remove product" aria-label="Remove product">×</button>';
    const [select,rate,remove]=item.children;
    for(const name of config.items)select.add(new Option(title(name).replace(" science pack"," science"),name));
    select.value=key;
    select.title=title(key);
    rate.value=amount;
    remove.onclick=()=>{item.remove();$("preset").value="custom";refreshTargets();};
    select.onchange=()=>{select.title=title(select.value);refreshTargets();};
    item.oninput=()=>{$("preset").value="custom";};
    targets.append(item);
    refreshTargets();
  }
  function refreshTargets(){
    const rows=Array.from(targets.children);
    const used=new Set(rows.map(r=>r.firstChild.value));
    for(const row of rows){
      row.lastChild.disabled=rows.length===1;
      for(const option of row.firstChild.options)
        option.disabled=!option.selected&&used.has(option.value);
    }
    $("add-target").hidden=rows.length>=6;
  }
  function setTargets(items){
    targets.replaceChildren();
    for(const [key,amount] of Object.entries(items))add(key,amount);
  }
  function order(){
    return {
      targets:Object.fromEntries(Array.from(targets.children,r=>[r.children[0].value,r.children[1].valueAsNumber])),
      seed:$("seed").valueAsNumber,mapSeed:$("map-seed").valueAsNumber,trials:Number($("trials").value),
      width:$("width").value?$("width").valueAsNumber:null,
      objective:$("objective").value,export:$("export").checked
    };
  }
  function fill(request){
    $("preset").value=Object.keys(presets).find(k=>JSON.stringify(request.targets)===JSON.stringify(presets[k]))||"custom";
    setTargets(request.targets);
    $("map-seed").value=request.mapSeed??77;
    for(const key of ["trials","seed","objective","width"])$(key).value=request[key]??"";
    $("export").checked=config.export&&request.export;
    problem();
  }
  function lock(){
    const busy=job.running||starting;
    for(const el of elements())el.disabled=busy;
    $("generate").disabled=busy||!service||!config;
    $("generate").hidden=job.running;
    $("cancel").hidden=!job.running;
    history.disabled=busy||!config?.runs.length;
    if(!busy&&config){
      refreshTargets();
      $("export").disabled=!config.export;
    }
  }
  $("add-target").onclick=()=>{
    const used=order().targets;
    add([...science,...config.items].find(k=>!(k in used)),60);
    $("preset").value="custom";
  };
  $("preset").onchange=()=>setTargets(presets[$("preset").value]);
  $("reset-order").onclick=()=>fill({targets:presets.science,seed:45,trials:4,width:null,objective:"balanced",export:true});
  async function api(path,body,signal){
    const init=body?{method:"POST",headers:{"Content-Type":"application/json","X-Factorio-EDA":"1"},
                       body:JSON.stringify(body)}:{cache:"no-store"};
    const res=await fetch("/api/runs"+path,{...init,signal});
    if(!res.ok)throw new Error((await res.json()).message||"Unable to contact compiler");
    return res;
  }
  async function refresh(){
    config=await (await api("")).json();
    history.replaceChildren(new Option("Run history",""));
    for(const r of config.runs){
      const when=new Date(r.time*1000).toLocaleString([], {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"});
      const names=Object.entries(r.order.targets).map(([key,q])=>title(key)+" × "+q).join(", ");
      history.add(new Option("Map "+(r.order.mapSeed??77)+" · "+when+" · "+names+" · "+r.state,r.id));
    }
    history.value=job.id||"";
    history.title="Run history";
    if(!config.export)$("export-help").textContent="Factorio is unavailable. You can still compile and download a layout.";
    lock();
  }
  function pause(){
    if(job.running&&activeTab==="design"){
      job.follow=false;
      $("latest").textContent="Go live";
    }
  }
  $("latest").onclick=()=>{
    if(job.follow){pause();return;}
    job.follow=true;
    job.chosen=job.trials.at(-1);
    paint();
  };
  $("candidate").onchange=ev=>{
    pause();job.chosen=job.trials[+ev.target.value];paint();
  };
  function showTrial(trial){
    if(!trial?.trace?.events.length)return;
    if(shown===trial.trace)player.update(job.follow);
    else present(trial.trace,trial.report);
  }
  function hasReplay(){
    return Boolean(job.chosen?.trace?.events.length);
  }
  function showReplay(){
    const t=job.chosen;
    $("headline").textContent="Run replay";
    $("science").innerHTML=Object.keys(job.order.targets).map(icon).join("");
    $("context").textContent="Map "+(job.order.mapSeed??77)+" · Placement "+t.seed+" · "+title(job.order.objective)+" · "+Object.keys(job.order.targets).length+" outputs";
    $("exports").innerHTML=t.selected?$("downloads").innerHTML:"";
    present(t.trace,t.report);
    $("trial-stats").hidden=!t.score;
    player.update(false);
    player.resize();
  }
  async function compareRuns(){
    if(!service)return;
    const page=$("compare");
    const section=$("recent-runs")||document.createElement("section");
    section.id="recent-runs";
    page.querySelector(".heading").after(section);
    try{
      const {runs}=await (await api("")).json();
      if(!runs.length){section.replaceChildren();return;}
      const rows=runs.map(r=>{
        const names=Object.entries(r.order.targets).map(([key,q])=>esc(title(key))+" × "+q).join(", ");
        return [link("#design/"+r.id,new Date(r.time*1000).toLocaleString())+"<small>"+names+"</small>",
          title(r.order.objective),r.order.mapSeed??77,r.seed??"—",number(r.area),number(r.travel),number(r.cost),number(r.entities),title(r.state)];
      });
      section.innerHTML="<h2>Design runs</h2>"+table(["Outputs / min","Objective","Map","Placement","Core area","Belt travel","Build cost","Entities","Status"],rows)+
        "<p>Rates shown here are requested amounts. Select a run to inspect its candidates.</p><h2>Published factories</h2>";
    }catch(err){section.textContent=err.message;}
  }
  function paint(){
    painting=false;
    if(activeTab!=="design")return;
    $("context").innerHTML="Peaceful map "+(job.order?.mapSeed??77)+"<i>·</i>Space Age<i>·</i>Normal quality<i>·</i>Belt logistics";
    const trial=job.chosen;
    document.querySelector('nav a[href="#replay"]').hidden=!trace&&!hasReplay();
    $("downloads").hidden=!trial?.selected;
    const status=$("job-status");
    const stage=job.stage||"Reference layout · Six sciences";
    status.textContent=stage;
    status.title=stage;
    status.classList.toggle("running",job.running);
    status.classList.toggle("error",job.result?.state==="error");
    $("latest").hidden=!job.running;
    $("latest").textContent=job.follow?"Pause live":"Go live";
    const pick=$("candidate");
    pick.hidden=!job.trials.length;
    const options=job.trials.map((t,i)=>{
      const status=t.score?.rejected?" · rejected":t.selected?" · selected":t.score?" · routed":"";
      return new Option("Seed "+t.seed+status,i);
    });
    if(Array.from(pick.options,o=>o.text).join()!==options.map(o=>o.text).join())pick.replaceChildren(...options);
    pick.value=job.trials.indexOf(trial);
    if(!job.id){
      if(trace)present(trace);
      else{
        present(null);
        $("blank").textContent="Choose outputs and generate a factory to start placement.";
        status.textContent="Ready for your first run";
      }
    }else if(trial?.trace?.events.length){
      showTrial(trial);
    }else{
      present(null);
      $("blank").textContent=trial?.score?.rejected||stage;
    }
    const score=trial?.score;
    const stats=$("trial-stats");
    if(stats){
      stats.hidden=!score;
      stats.textContent=score?.rejected||(!score?"":number(score.area)+" core tiles  ·  "+number(score.raw_cost)+" build cost  ·  "+number(score.travel)+" tiles of belt travel");
      const merge=trial?.trace?.events.findIndex(e=>e.kind==="merge");
      if(merge>=0&&score&&!score.rejected){
        const button=document.createElement("button");
        button.textContent="View parallel outputs";
        button.onclick=()=>player.parallelOutputs(merge);
        stats.append(button);
      }
    }
  }
  function schedule(){
    if(!painting){painting=true;requestAnimationFrame(paint);}
  }
  function receive([kind,data]){
    const trial=job.trials.at(-1);
    if(kind==="stage")job.stage=data;
    if(kind==="terrain")job.terrain=data;
    if(kind==="candidate"){
      const next={seed:data.seed,report:{regions:{core:{x:data.east-data.width-5,y:-135,width:data.width+10,height:125},site:{x:-230,y:-156,width:310,height:225}}}};
      job.trials.push(next);
      if(job.follow)job.chosen=next;
      job.stage="Sizing production blocks";
    }
    if(kind==="floorplan"){
      trial.trace={...data,terrain:job.terrain};
      $("inputs").hidden=false;
      $("demand").innerHTML=Object.entries(data.demand).map(([k,v])=>row(esc(title(k)),number(v,1))).join("");
      job.stage="Placing "+data.keys.length+" blocks";
    }
    if(kind==="sample")trial.trace.annealing.push(data);
    if(kind==="resources")trial.trace.resources=data;
    if(kind==="nets")trial.trace.nets.push(...data);
    if(kind==="event"){
      const t=trial.trace;
      t.events.push(data);
      const stage={
        place:"Annealing · iteration "+number(data.step),settled:"Placement complete",legalize:"Separating fluid headers",
        block:"Placing "+(data.key?title(data.key).toLowerCase():""),merge:"Collecting parallel outputs",fluids:"Connecting fluid headers",
        route:"Routing belts",reroute:"Rerouting · round "+data.round,
        conflicts:(data.conflicts?.length||0)+" contested tiles",sweep:"Recovering tunnels",
        trim:"Shortening routes",controls:"Metering branches",pipes:"Burying pipes",
        beacons:"Fitting shared beacons",power:"Wiring the grid"
      };
      job.stage="Candidate "+job.trials.length+" / "+job.order.trials+" · "+stage[data.kind];
    }
    if(kind==="geometry"){
      trial.trace.wires=data.wires;
      Object.assign(trial.report,data);
    }
    if(kind==="trial"){
      trial.score=data;
      job.stage=data.rejected?"Candidate rejected":"Layout routed";
    }
    if(kind==="selected"){
      const winner=job.trials.find(t=>t.seed===data.seed);
      winner.selected=true;
      winner.report.measurements=config.runs.find(r=>r.id===job.id)?.measurements;
      if(job.follow)job.chosen=winner;
      $("downloads").innerHTML=link("runs/"+job.id+"/layout.json","Layout",true);
    }
    if(kind==="done"||kind==="end"){
      if(job.result)return;
      job.result=data;
      job.running=false;
      job.stage=data.state==="complete"?"Selected seed "+data.seed+" · "+number(data.entities)+" entities":
                data.state==="cancelled"?"Run cancelled":"Generation stopped";
      problem(data.message);
      if(data.blueprint){
        const base="runs/"+job.id+"/";
        $("downloads").innerHTML=link(base+"blueprint.txt","Blueprint",true)+link(base+"Nauvis-Science.zip","Save",true);
      }
      lock();
      if(activeTab==="compare")compareRuns();
    }
    schedule();
  }
  async function load(id,request){
    connection?.abort();
    const ctrl=connection=new AbortController();
    job={...empty(),id,order:request,running:true,stage:"Starting compiler"};
    fill(request);lock();
    $("inputs").hidden=true;
    $("downloads").replaceChildren();
    paint();
    try{
      const res=await api("/"+id+"/events",null,ctrl.signal);
      const reader=res.body.getReader(), decoder=new TextDecoder();
      let text="";
      while(true){
        const {value,done}=await reader.read();
        if(done)break;
        if(connection!==ctrl)return;
        text+=decoder.decode(value,{stream:true});
        const lines=text.split("\n");text=lines.pop();
        for(const line of lines)if(line)receive(JSON.parse(line));
      }
      if(!job.result)throw new Error("The event stream closed early.");
      await refresh();
    }catch(err){
      if(ctrl.signal.aborted)return;
      job.running=false;job.stage="Connection lost";
      problem(err.message+" Reload to reconnect to the run.");lock();paint();
    }
  }
  history.onchange=()=>{
    const r=config.runs.find(v=>v.id===history.value);
    if(r)load(r.id,r.order);
  };
  form.onsubmit=async ev=>{
    ev.preventDefault();
    if(!service||starting||job.running)return;
    const request=order();
    starting=true;problem();lock();
    try{
      const {id}=await (await api("",request)).json();
      starting=false;
      await load(id,request);
    }catch(err){starting=false;lock();problem(err.message);}
  };
  $("cancel").onclick=async()=>{
    try{await api("/"+job.id+"/cancel",{});}
    catch(err){problem(err.message);}
  };
  async function open(requested){
    $("headline").textContent="Design studio";
    $("science").replaceChildren();
    if(!initialized){
      initialized=true;
      const stats=document.createElement("div");
      stats.id="trial-stats";stats.hidden=true;
      $("runbar").after(stats);
      lock();
      if(!service){
        const help=document.createElement("div");
        help.id="offline";
        help.innerHTML="<h2>Enable live design</h2><p>Run <code>make serve</code> in the project directory and open the forwarded port <b>8765</b>. The static dashboard supports replay and comparison.</p>";
        form.replaceChildren(help);
        buttons.hidden=true;
      }else{
        try{
          await refresh();
          $("reset-order").click();
          const latest=config.runs.find(r=>r.id===config.active)||config.runs.find(r=>r.id===requested)||config.runs[0];
          if(latest)load(latest.id,latest.order);
        }catch(err){problem(err.message);}
      }
    }else if(requested&&requested!==job.id&&service&&!job.running){
      const selected=config?.runs.find(r=>r.id===requested);
      if(selected)load(selected.id,selected.order);
    }
    if(activeTab!=="design")return;
    buttons.hidden=!service;
    paint();
    player?.resize();
  }
  return {open,pause,hasReplay,showReplay,compareRuns};
}
