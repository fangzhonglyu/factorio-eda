"use strict";
const $ = id => document.getElementById(id);
const {runs, studies, trace, icons} = JSON.parse($("data").textContent);
const primary = runs[0];
const number = (x, digits=0) => x == null ? "—" : x.toLocaleString("en-US",{maximumFractionDigits:digits});
const esc = s => String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const title = key => key.split("/")[0].replaceAll("-"," ").replace(/^./, c=>c.toUpperCase());
const bank = key => key==="sink" ? "Science output" : title(key)+(key.includes("/") ? " "+(+key.split("/")[1]+1) : "");
const svg = id => `<svg aria-hidden="true"><use href="#${id}"/></svg>`;
const icon = name => icons[name] ? `<img src="${icons[name]}" alt="" title="${esc(title(name))}">` : "";
const link = (url,text,download=false) => `<a href="${encodeURI(url)}" ${download?"download":""}>${download?svg("download"):""}${esc(text)}${download?"":svg("external")}</a>`;
const percent = x => number(x*100,1)+"%";
const row = (label,value) => `<div class="row"><span>${label}</span><strong>${value}</strong></div>`;
const clamp = (n,lo,hi) => Math.max(lo,Math.min(hi,n));

function library(){
  const query = $("search-library").value.trim().toLowerCase();
  const categories = new Map();
  const add = (group,label,url,download=false) => {
    if(!url || !(group+" "+label).toLowerCase().includes(query))return;
    if(!categories.has(group))categories.set(group,[]);
    categories.get(group).push(link(url,label,download));
  };
  if(trace)add("Factory runs","Six-science reference replay","#replay/reference");
  for(const {name,files} of runs){
    add("Factory runs",name,files["index.html"]);
    add("Factory renders",name+" · Production core",files["core.png"]);
    add("Factory renders",name+" · Whole site",files["site.png"]);
    add("Downloads",name+" · Factory kit",files["Nauvis-kit.zip"],true);
    add("Downloads",name+" · Blueprint",files["blueprint.txt"],true);
  }
  for(const [group,label,path] of studies)add(group,label,path);
  $("catalog").innerHTML = Array.from(categories, ([group,links]) =>
    `<h2>${esc(group)}</h2><div class="cards">${links.join("")}</div>`).join("") ||
    (query?"<p>No matching pages.</p>":"<p>Generate a factory with <code>make nauvis</code> or create design studies and run <code>make dashboard</code>.</p>");
}
function table(labels,rows){
  return `<div class="panel"><table><thead><tr>${labels.map(s=>`<th>${s}</th>`).join("")}</tr></thead><tbody>${rows.map(r=>"<tr>"+r.map(c=>`<td>${c}</td>`).join("")+"</tr>").join("")}</tbody></table></div>`;
}
function compare(){
  const out=$("compare");
  out.innerHTML='<div class="heading"><div><h1>Factory comparison</h1><p>Published layouts and measured science production</p></div></div>';
  if(!runs.length){out.innerHTML+="<p>Run <code>make nauvis</code> to add a factory.</p>";return;}
  out.innerHTML+=table(["Run","Placement seed","Core area","Core fill","Belt entities","Tunnel pairs","Beacons","Receivers / beacon","Build cost"],
    runs.map(r=>[link(r.files["index.html"],r.name)+(r.same?"<small>Same plan as "+esc(r.same)+"</small>":""),r.seed,number(r.report.regions.core.area),percent(r.report.regions.core.fill),
      number(r.belts),number(r.pairs),number(r.report.bill.beacon),number(r.coverage,2),number(r.cost)]));
  out.innerHTML+="<p>Core area encloses production equipment. Fill includes every occupied tile inside that boundary. Build cost counts mined solids and crude oil at nominal recipe yields.</p>";
  if(primary.trials.length){
    out.innerHTML+="<h2>"+esc(primary.name)+" search</h2>"+table(["Placement seed","Area","Belt travel","Tunnel pairs","Build cost","Balanced score","Engine replay"],
      primary.trials.map(c=>{
        const seed=c.settings.seed, run=primary.measurements.find(m=>m.seed===seed);
        return [seed===primary.seed?`<b>${seed} · selected</b>`:seed,number(c.area),number(c.travel),number(c.tunnels),number(c.raw_cost),number(c.score,1),
          c.rejected?"Unrouted":!run?"—":run.passed?"Met target":"Below target"];
      }));
  }
  const {minutes,outputs,target}=primary.report;
  if(minutes.length){
    const max=Math.max(target,...minutes.flat());
    out.innerHTML+="<h2>"+esc(primary.name)+" production</h2>"+table(["Output","Target / min","Packs per minute from startup","Average, min 9–12"],
      outputs.map((s,i)=>[`<span style="display:flex;align-items:center;gap:9px">${icon(s.name)}${esc(title(s.name))}</span>`, target,
        '<div class="spark">'+minutes.map((m,j)=>`<i title="Minute ${j+1} · ${m[i]} packs" style="height:${percent(m[i]/max)};background:${m[i]<target?'#d58d4c':'#65d3ba'}"></i>`).join("")+"</div>",number(s.average,2)]));
    out.innerHTML+="<p>Orange bars mark minutes below the target. Hover over a bar for the measured count.</p>";
  }
}
if(primary){
  const {files,report,seed}=primary;
  $("exports").innerHTML=(files["blueprint.txt"]?link(files["blueprint.txt"],"Blueprint",true):"")+link(files["index.html"],primary.stage?"Back to design":"Inspect factory");
  $("science").innerHTML=report.outputs.map(s=>icon(s.name)).join("");
  $("context").innerHTML=[esc(primary.name),"Map "+report.seed,report.peaceful?"Peaceful":"Enemies","Placement "+seed,primary.stage?title(primary.stage):report.target+" packs/min each"].join("<i>·</i>");
}
$("search-library").oninput=library;
library();
compare();

function replay(t,design=null){
  const lifetime=new AbortController();
  const live=!!design;
  const report=design||primary.report;
  const files=live?{}:primary.files;
  $("phases").replaceChildren();
  $("render").hidden=true;
  $("render").onclick=null;
  $("search-log").value="";
  $("tip").hidden=true;
  const {events,keys,nets}=t;
  let regions=report.regions;
  const phases=[
    ["Placement",["place","settled","legalize"],"#90aeea"],
    ["Blocks",["block","merge","fluids"],"#77ccbc"],
    ["Routing",["route"],"#ffad55"],
    ["Rerouting",["reroute","conflicts"],"#e78083"],
    ["Polish",["sweep","trim","cleanup","align"],"#b79ae5"],
    ["Utilities",["controls","pipes","beacons","downgrade","power"],"#c3cb82"]
  ].filter(([,kinds])=>live||events.some(e=>kinds.includes(e.kind)));
  const actions={settled:"Placement complete",place:"Improve placement",legalize:"Separate fluid headers",block:"Place",merge:"Collect parallel outputs",fluids:"Connect fluids",route:"Route",conflicts:"Contested tiles",reroute:"Reroute",sweep:"Recover belts",trim:"Trim",controls:"Add flow controls",pipes:"Bury pipe runs",beacons:"Share beacons",power:"Wire power grid"};
  Object.assign(actions,{cleanup:"Remove unused cell belts",align:"Align",downgrade:"Downgrade equipment"});
  const blockEvents=new Map(), images={};
  let last=events.length-1;
  let index=0, camera="core", playing=false, timer, current, hits=[], miniView;
  const world={x:0,y:0,z:1,w:1,h:1};
  const map=$("map"), mini=$("mini"), ctx=map.getContext("2d"), log=$("events");
  const art=new Image();
  let returnStep=null;
  const amber="#ffb350", teal="#64dac8", red="#ff7887", blue="#84b5f3";
  const label = e => {
    if(e.kind==="route"&&e.item)return "Route "+title(e.item).toLowerCase();
    if(e.net!=null)return actions[e.kind]+" "+title(nets[e.net].item).toLowerCase();
    if(e.kind==="place")return e.step?"Placement · iteration "+number(e.step):"Initial placement";
    if(e.kind==="block")return "Place "+bank(e.key).toLowerCase();
    if(e.kind==="conflicts")return e.conflicts.length+(e.conflicts.length===1?" conflict":" conflicts")+" · round "+e.round;
    return actions[e.kind];
  };
  const phase = e => phases.findIndex(([,kinds])=>kinds.includes(e.kind));
  const metrics = path => ({
    length:path.reduce((sum,[x,y],i)=>sum+(i?Math.abs(x-path[i-1][0])+Math.abs(y-path[i-1][1]):1),0),
    pairs:path.filter(a=>a[3]==="input").length, pieces:path.length
  });
  const revisions=[];
  function register(e,i){
    e.index=i;
    e.phase=phase(e);
    if(e.kind==="block")blockEvents.set(e.key,e);
    if(e.net!=null){
      revisions[e.net]??=[];
      e.old=revisions[e.net].at(-1);
      revisions[e.net].push(e);
    }
    e.label=label(e);
    const n=nets[e.net];
    e.search=[e.label,phases[e.phase][0],e.kind,e.key,e.coupled,n?.item,n?.source,n?.consumer,e.round?"round "+e.round:"",i+1].join(" ").toLowerCase().replaceAll("-"," ");
  }
  events.forEach(register);
  // Rebuild from sparse events on seek. A revision replaces a net, never appends a belt.
  function stateAt(i){
    const routes=new Map(), blocks=new Map();
    let parts=[...t.collectors], pose, previous, score;
    for(let j=0;j<=i;j++){
      const e=events[j];
      if(e.coords){previous=pose;pose=e.coords;score=e.score??score;}
      if(e.key)blocks.set(e.key,e);
      if(e.net!=null)routes.set(e.net,e);
      if(e.kind==="pipes")parts=parts.filter(p=>p[0]!=="pipe"&&p[0]!=="pipe-to-ground");
      if(e.remove){
        const removed=new Set(e.remove.map(p=>p.join(",")));
        parts=parts.filter(p=>!removed.has(p[1]+","+p[2]));
      }
      if(e.add)parts.push(...e.add);
    }
    return {e:events[i],pose,previous,score,routes,blocks,parts};
  }
  // Placement events are improvements. The chart also includes regular samples
  // of the current state, so time spent between improvements stays visible.
  let panel="step", collection=null,showOil=false;
  const tabs=["step","sites","cost"];
  const sites=()=>t.resources||[];
  const groupedRoutes=events.filter(e=>e.kind==="route"&&e.add&&e.net==null);
  $("cost-tab").hidden=!live&&!t.annealing?.length;
  $("sites-tab").hidden=!sites().length;
  function inspect(){
    mini.hidden=panel==="sites";
    for(const tab of tabs)$(tab+"-tab").classList.toggle("on",tab===panel);
    describe(collection?.event||current.e);
    if(panel==="sites")resourceTable();
    if(panel==="cost")convergence();
  }
  for(const tab of tabs)$(tab+"-tab").onclick=()=>{
    collection=null;
    showOil=false;
    panel=tab;
    if(tab==="sites")view("site");
    if(tab==="cost"&&camera==="site")view("core");
    inspect();draw();locate();
  };
  function resourceTable(){
    const grouped=new Map();
    for(const [i,s] of sites().entries()){
      if(!grouped.has(s.key))grouped.set(s.key,[]);
      grouped.get(s.key).push(i);
    }
    $("inspector").innerHTML='<div class="bar"><h2>Supply sites</h2><small>Capacity / min</small></div>'+
      Array.from(grouped,([key,indices])=>{
        const sum=indices.reduce((n,i)=>n+sites()[i].capacity,0);
        const count=indices.reduce((n,i)=>n+(sites()[i].drills||1),0);
        const tool=key==="water"?"intake":key==="crude-oil"?"well":"drill";
        return `<button class="supply" data-site="${indices[0]}" title="Zoom to ${esc(title(key))}"><span>${icon(key)}${esc(title(key))}<small>${count} ${tool}${count===1?"":"s"}</small></span><b>${number(sum)}</b></button>`;
      }).join("")+'<p class="detail">Select a resource to zoom to its sources. Capacity is estimated at the deposit, before belt limits or depletion.</p>';
    $("legend").innerHTML='<span><i style="--color:#ffb350"></i>Selected sites</span>';
    const line=current.parts.filter(p=>p[6]==="crude-oil");
    if(line.length&&grouped.has("crude-oil")){
      const pumps=line.filter(p=>p[0]==="pump").length;
      const count=grouped.get("crude-oil").length;
      $("inspector").insertAdjacentHTML("beforeend",`<button class="supply" data-oil> ${showOil?"Show all sites":"Trace oil supply"} <b>${pumps} inline pump${pumps===1?"":"s"}</b></button>`);
      if(showOil){
        if(t.demand?.["crude-oil"])$("inspector").insertAdjacentHTML("beforeend",row("Crude demand",number(t.demand["crude-oil"])+" / min"));
        $("legend").innerHTML=`<span><i style="--color:#ffb350"></i>${count} wells</span><span><i style="--color:#7ae4d3"></i>Oil line</span>`;
      }
    }
  }
  function oilSupply(){
    const {w,h,x,y,z}=world;
    fill(x-w/z/2,y-h/z/2,w/z,h/z,"#080e16aa");
    const pipes=new Map(),pumps=[];
    for(const p of current.parts){
      const [name,u,v,,,d,fluid]=p;
      if(name==="pumpjack"||name==="oil-refinery")entity(p,true);
      if(fluid!=="crude-oil")continue;
      if(name==="pump"){pumps.push(p);continue;}
      pipes.set(u+","+v,p);
      dot(u,v,Math.max(.5,1.35/z),teal);
    }
    for(const [name,u,v,,,d] of pipes.values()){
      for(const [dx,dy] of [[1,0],[0,1]]){
        if(pipes.has((u+dx)+","+(v+dy)))line(u,v,u+dx,v+dy,teal,Math.max(.66,2/z));
      }
      if(name!=="pipe-to-ground")continue;
      const [dx,dy]=directions[d];
      for(let i=1;i<=11;i++){
        const a=u-i*dx,b=v-i*dy,other=pipes.get(a+","+b);
        if(other?.[0]==="pipe-to-ground"&&other[5]===(d+2)%4){
          ctx.setLineDash([3/z,2/z]);line(u,v,a,b,teal,Math.max(.4,2/z));ctx.setLineDash([]);break;
        }
      }
    }
    for(const [name,u,v,,,d] of pumps){
      dot(u,v,Math.max(1,8/z),"#161d24");dot(u,v,Math.max(.82,6/z),amber);
      arrow(u,v,d,Math.max(.55,4/z),"#161d24");
    }
    for(const s of sites())if(s.key==="crude-oil")dot(s.x+.5,s.y+.5,Math.max(1,3/z),amber);
  }
  function convergence(){
    const samples=t.annealing||[],walk=events.filter(e=>e.kind==="place");
    const end=events.find(e=>e.kind==="settled");
    if(!keys.length){
      $("inspector").innerHTML="<h2>Fluid layout</h2><p>Fluid equipment and headers were placed without item rows.</p>";
      return;
    }
    const limit=t.iterations;
    const elapsed=end?.step??(events.at(-1).kind==="place"?Math.max(walk.at(-1).step,samples.at(-1)?.step||0):limit);
    const final=walk.at(-1),first=walk[0].score;
    const hi=Math.max(first,...samples.map(p=>p.current)),lo=final.score;
    const x=step=>4+292*step/Math.max(limit,1);
    const y=score=>85-78*(score-lo)/Math.max(hi-lo,.0001);
    const best=walk.map((p,i)=>(i?"H"+x(p.step)+" V":"M4 ")+y(p.score)).join(" ")+" H"+x(elapsed);
    const pts=samples.map(p=>x(p.step)+","+y(p.current)).join(" ");
    const now=current.e.step??elapsed;
    const graph=`<svg id="cost-graph" role="img" viewBox="0 0 300 92" aria-label="Placement cost over proposals, lower is better">
      <path d="M4 7H296 M4 46H296 M4 85H296" stroke="#36424b" stroke-width="1"/>
      <polyline points="${pts}" stroke="#7da4ce" stroke-width="1.4"/>
      <path d="${best}" stroke="#ffb350" stroke-width="2"/>
      <path d="M${x(now)} 3V88" stroke="#cedbea" stroke-width="1" stroke-dasharray="3 3"/>
      <circle cx="${x(now)}" cy="${y(current.score)}" r="3.3" stroke="#ffb350" fill="#161d24"/></svg>`;
    const recent=walk.findLast(p=>p.step<=elapsed-12000);
    const status=end?.reason==="plateau"?"Plateau":end?"Budget used":elapsed===limit?"Complete":"Searching";
    $("inspector").innerHTML=`<div class="bar"><h2>Placement cost</h2><small>${status}</small></div>
      <div class="curve-key"><span>Best layout</span>${samples.length?"<span>Current layout</span>":""}</div>
      ${graph}<div class="bar"><small>0</small><small>${number(limit)} proposals</small></div>
      <div class="stats">${row("Initial → best",number(first,1)+" → "+number(lo,1))}${row("Proposals",number(elapsed))}${row("Last improvement",number(final.step))}${recent?row("Gain over last 12k",number((1-lo/recent.score)*100,3)+"%"):""}</div>
      <p class="detail">Click the curve to inspect a placement. This score estimates routing and packing costs.</p>`;
    $("cost-graph").onclick=ev=>{
      const r=ev.currentTarget.getBoundingClientRect();
      const step=((ev.clientX-r.left)*300/r.width-4)/292*limit;
      seek((walk.findLast(p=>p.step<=step)||walk[0]).index);
    };
  }
  function markSites(){
    const z=world.z;
    ctx.textAlign="center";ctx.textBaseline="middle";
    ctx.font="600 "+12/z+"px system-ui";
    const groups=new Map();
    for(const s of sites()){
      if(!groups.has(s.key))groups.set(s.key,[]);
      groups.get(s.key).push(s);
      dot(s.x+.5,s.y+.5,5/z,"#101317");
      dot(s.x+.5,s.y+.5,3.6/z,amber);
    }
    const positions=[];
    for(const [key,rows] of groups){
      const x=rows.reduce((sum,s)=>sum+s.x+.5,0)/rows.length;
      const y=rows.reduce((sum,s)=>sum+s.y+.5,0)/rows.length;
      positions.push({key,x,y});
    }
    const right=positions.filter(p=>p.x>=world.x).sort((a,b)=>a.y-b.y);
    const left=positions.filter(p=>p.x<world.x).sort((a,b)=>a.y-b.y);
    for(const side of [left,right])for(const [index,{key,x,y}] of side.entries()){
      const sx=(x-world.x)*z+world.w/2,sy=(y-world.y)*z+world.h/2;
      if(sx<0||sy<0||sx>world.w||sy>world.h)continue;
      const west=sx<world.w/2, w=ctx.measureText(title(key)).width+20/z;
      const u=world.x+(west?-1:1)*(world.w/2-22-w*z/2)/z;
      const py=clamp(sy-35,side[index-1]?.next??66,world.h-65-29*(side.length-index-1));
      side[index].next=py+29;
      const v=world.y+(py-world.h/2)/z;
      line(x,y,u,v,"#ffbe70cc",1.5/z);
      fill(u-w/2,v-11/z,w,22/z,"#392d20");
      ctx.strokeStyle=amber;ctx.lineWidth=1/z;
      ctx.strokeRect(u-w/2,v-11/z,w,22/z);
      ctx.fillStyle="#ffd59f";ctx.fillText(title(key),u,v);
    }
  }

  function describe(e){
    const {parts,routes,blocks}=current;
    let belts=0,pairs=0,beacons=0;
    for(const p of parts){
      if(p[0].startsWith("turbo-"))belts++;
      if(p[7]==="input")pairs++;
      if(p[0]==="beacon")beacons++;
    }
    for(const r of routes.values()){
      belts+=r.path.length;
      pairs+=metrics(r.path).pairs;
    }
    const routesDone=routes.size+groupedRoutes.filter(route=>route.index<=index).length;
    const routeCount=(nets.length||t.edges.length)+groupedRoutes.length;
    $("totals").innerHTML=[[blocks.size+" / "+(keys.length||blockEvents.size),"Blocks placed"],[routesDone+" / "+routeCount,"Nets routed"],[number(belts),"Belt entities"],[number(pairs),"Tunnel pairs"],[number(beacons),"Beacons"]]
      .map(([v,s])=>`<div><strong>${v}</strong>${s}</div>`).join("");
    let name=actions[e.kind], prefix=phases[e.phase][0], info="", stats="", image="";
    if(e.net!=null){
      const n=nets[e.net],m=metrics(e.path),old=e.old&&metrics(e.old.path);
      name=title(n.item);image=icon(n.item);
      prefix=({route:"Route",reroute:"Reroute",sweep:"Tunnel recovery",trim:"Path trimming",align:"Belt alignment"})[e.kind];
      if(e.round && e.kind!=="sweep")prefix+=" · Round "+e.round;
      const delta=k=>old&&old[k]!==m[k]?`<span style="color:#a4afba">${old[k]} → </span>${m[k]}`:m[k];
      info=`<div class="stops"><i></i><span>${esc(bank(n.source))}</span><i></i><span>${esc(bank(n.consumer))}</span></div>`;
      stats=row("Branch demand",number(n.rate,1)+" / min")+row("Belt travel",delta("length")+" tiles")+row("Surface belts",m.pieces-2*m.pairs)+row("Underground pairs",delta("pairs"));
      if(revisions[e.net].length>1){
        const buttons=revisions[e.net].map(r=>
          `<button data-index="${r.index}" class="${r===e?"on":""}" title="${actions[r.kind]} · step ${r.index+1}">${r.index+1}</button>`);
        stats+='<div class="history"><span>Net history</span>'+buttons.join("")+"</div>";
      }
    }else if(e.coords){
      name=e.kind==="settled"?(e.reason==="plateau"?"Placement plateau":"Iteration budget reached"):e.step===0?"Initial placement":e.kind==="legalize"?"Fluid clearance":"Better placement";
      const moved=keys.filter((k,j)=>!current.previous||[0,1,2].some(d=>current.previous[3*j+d]!==e.coords[3*j+d]));
      info=e.kind==="legalize"?"Separate adjacent fluid headers before building the blocks.":"Each step here is a new best layout found by simulated annealing. Lines show material connections.";
      if(e.kind==="settled")info="Last best placement at "+number(e.lastImprovement)+". "+(e.reason==="plateau"?"Under 0.1% gain over 12,000 proposals after cooling.":"The full placement budget was used.");
      stats=(e.kind!=="legalize"?row("Iteration",number(e.step)+" / "+number(t.iterations))+row("Placement cost",number(current.score,1))+row("Cost reduction",events[0].score?percent(1-current.score/events[0].score):"—"):"")+row(current.previous?"Blocks changed":"Production blocks",moved.length);
    }else if(e.kind==="route"&&e.add){
      name=title(e.item||"belt");image=icon(e.item||"turbo-transport-belt");
      const pairs=e.add.filter(p=>p[7]==="input").length;
      info="Connect the production rows and their terminals.";
      stats=row("Surface belts",e.add.length-2*pairs)+row("Underground pairs",pairs);
    }else if(e.kind==="merge"){
      const names=[...new Set(e.add.map(p=>p[6]))];
      prefix="Output collection";
      name=names.map(title).join(", ");
      image=icon(names[0]);
      info="Each row gets its own input belts. The outputs join at the collection belt.";
      for(const key of names){
        const rows=nets.filter(n=>n.item===key&&n.consumer==="sink");
        const quantity=rows.reduce((sum,n)=>sum+n.rate,0);
        stats+=row(title(key),number(quantity,2)+" / min");
        if(rows.length)stats+=row("Rows × rate",rows.length+" × "+number(quantity/rows.length,2));
        const measured=report.measurements?.find(s=>s.name===key);
        if(measured?.average!=null)stats+=row("Measured · min 9–12",number(measured.average,2)+" / min");
        const inputs=new Map();
        for(const n of nets){
          if(!rows.some(r=>r.source===n.consumer))continue;
          inputs.set(n.item,(inputs.get(n.item)||0)+n.rate);
        }
        for(const [item,total] of inputs)stats+=row(title(item),number(total,2)+" / min");
      }
    }else if(e.kind==="block"){
      const item=e.key.split("/")[0];
      name=title(item);image=icon(item);prefix="Place block";
      info=e.coupled?"Direct insertion from "+title(e.coupled).toLowerCase()+".":"Install machines, inserters and local belts at the selected site.";
      if(e.pair.length)info+=" Shared belt lanes carry "+e.pair.map(k=>title(k).toLowerCase()).join(" and ")+".";
      const siblings=keys.filter(k=>k.split("/")[0]===item);
      stats=(siblings.length>1?row("Production row",(siblings.indexOf(e.key)+1)+" of "+siblings.length):"")+(e.demand!=null?row("Row demand",number(e.demand,2)+" / min"):"")+row("Machines",e.machines??e.add.filter(a=>a[0].match(/assembling|furnace|chemical|foundry|oil-refinery/)).length)+row("Inserters",e.add.filter(a=>a[0].endsWith("inserter")).length)+row("Entities added",e.add.length);
    }else if(e.kind==="conflicts"){
      name="Contested tiles";prefix="Routing · Round "+e.round;
      info="Multiple paths claim the marked locations. The router raises the cost there and retries the affected connections.";
      stats=["Surface","Vertical tunnel","Horizontal tunnel"].map((s,i)=>row(s,e.conflicts.filter(p=>p[2]===i).length)).join("");
    }else{
      info={
        fluids:"Connect the oil field and water intake to refineries and shared chemical headers.",
        controls:"Meter outgoing branches with combinators after the belt paths are fixed.",
        pipes:"Replace straight pipe runs with underground spans. Taps stay connected.",
        beacons:"Fit shared transmitters and adjust machine modules around the completed routes.",
        cleanup:"Remove unused belt ends from production cells.",
        downgrade:"Replace equipment with lower tiers that still cover demand.",
        power:"Install the power infrastructure and connect the poles."
      }[e.kind];
      const counts=new Map();
      for(const [kind] of e.add||[])counts.set(kind,(counts.get(kind)||0)+1);
      stats=Array.from(counts,([k,v])=>row(title(k),number(v))).join("");
      if(e.remove)stats+=row(e.add?"Replaced":"Removed",number(e.remove.length));
      if(e.kind==="power")stats+=row("Copper wires",number(t.wires.length))+row("Total entities",number(report.entities??parts.length+Array.from(routes.values()).reduce((sum,r)=>sum+r.path.length,0)));
    }
    const tag=e.net!=null?"Net "+(e.net+1):"Step "+(index+1);
    $("inspector").innerHTML=`<div class="bar"><span class="eyebrow">${prefix}</span><small>${tag}</small></div><h2>${image}${esc(name)}</h2><div class="detail">${info}</div><div class="stats">${stats}</div>`;
    const legend=e.coords?[["Changed",amber],["Connections",blue]]:e.kind==="block"?[["Placed",teal],["Current",amber],["Planned","#677688",true]]:e.conflicts?[["Contested",red],["Belt",teal]]:e.net!=null?[["Belt",teal],["Active",amber],["Tunnel",amber,true],...(e.old?[["Previous",red,true]]:[])]:[["Belt",teal],[e.kind==="power"?"Power":"Changed",amber]];
    $("legend").innerHTML=legend.map(([s,c,d])=>`<span><i style="--color:${c};${d?"border-bottom-style:dashed":""}"></i>${s}</span>`).join("");
    if(collection)$("legend").innerHTML='<span><i style="--color:#ffb350"></i>Parallel outputs</span>';
  }
  function parallelOutputs(merge){
    panel="step";
    seek(last);
    const event=events[merge];
    const items=new Set(event.add.map(p=>p[6]));
    const paths=Array.from(current.routes.values()).filter(r=>{
      const n=nets[r.net];
      return n.consumer==="sink"&&items.has(n.item);
    });
    const sources=new Set(paths.map(r=>nets[r.net].source));
    const points=paths.flatMap(r=>r.path).concat(event.add.map(p=>p.slice(1,3)));
    for(const k of sources){
      const [x,y,w,h]=rect(keys.indexOf(k));
      points.push([x,y],[x+w,y+h]);
    }
    collection={event,paths,sources,box:bounds(points,5)};
    inspect();view("focus");
  }
  // World coordinates are in tiles. Entities have centre coordinates, route tiles have integer origins.
  const directions=[[0,-1],[1,0],[0,1],[-1,0]];
  function bounds(points,pad=0){
    if(!points.length)return regions.core;
    const xs=points.map(p=>p[0]), ys=points.map(p=>p[1]);
    const x=Math.min(...xs)-pad,y=Math.min(...ys)-pad;
    return {x,y,width:Math.max(...xs)+pad-x,height:Math.max(...ys)+pad-y};
  }
  // A fixed camera keeps row movement visible when packing changes height.
  const placementBox=bounds(events.filter(e=>e.coords).flatMap(e=>
    keys.flatMap((_,i)=>{
      const [x,y,w,h]=rect(i,e.coords);
      return [[x,y],[x+w,y+h]];
    })
  ),2);
  function frame(){
    const e=current.e;
    if(camera==="free")return;
    let box=regions[camera]||regions.core;
    if(placementBox && e.coords && camera!=="site")box=placementBox;
    if(live&&camera!=="site"&&!report.entities){
      box=bounds(keys.flatMap((_,i)=>{
        const [x,y,w,h]=rect(i);
        return [[x,y],[x+w,y+h]];
      }),3);
      regions.core=box;
    }
    if(camera==="focus"&&!e.coords){
      if(collection)box=collection.box;
      else if(e.path)box=bounds([...e.path,...(e.old?.path||[])],5);
      else if(e.conflicts)box=bounds(e.conflicts,5);
      else if(e.add?.length)box=bounds(e.add.map(p=>p.slice(1,3)),5);
      else if(e.remove?.length)box=bounds(e.remove,5);
    }
    world.x=box.x+box.width/2;
    world.y=box.y+box.height/2;
    world.z=Math.min(46,(world.w-26)/(box.width+5),(world.h-66)/(box.height+5));
    world.z=Math.max(world.z,.4);
  }
  function rect(i,c=current.pose){
    const [w,lo,hi]=t.rows[i], j=3*i;
    return [c[j],c[j+1]+(c[j+2]===1?lo:-hi),w,hi-lo+1];
  }
  function line(x,y,u,v,color,width){
    ctx.strokeStyle=color;ctx.lineWidth=width;
    ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();
  }
  function fill(x,y,w,h,color){
    ctx.fillStyle=color;ctx.fillRect(x,y,w,h);
  }
  function dot(x,y,r,color){
    ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
  }
  function arrow(x,y,d,r,color){
    const [a,b]=directions[d];
    ctx.fillStyle=color;ctx.beginPath();ctx.moveTo(x+r*a,y+r*b);
    ctx.lineTo(x-r*(a*.72-b*.95),y-r*(b*.72+a*.95));
    ctx.lineTo(x-r*(a*.72+b*.95),y-r*(b*.72-a*.95));ctx.fill();
  }
  function grid(){
    const {x,y,z,w,h}=world, left=x-w/2/z, top=y-h/2/z;
    for(const step of (z>=9?[1,8]:[4,16])){
      const c=step>=8?"#202931":"#151d24";
      for(let u=Math.ceil(left/step)*step;u<x+w/2/z;u+=step)
        line(u,top,u,y+h/2/z,c,1/z);
      for(let v=Math.ceil(top/step)*step;v<y+h/2/z;v+=step)
        line(left,v,x+w/2/z,v,c,1/z);
    }
  }
  // Rasterize the complete surveyed resource layer once, including distant sites.
  const ground=document.createElement("canvas"), g=ground.getContext("2d");
  const radius=t.radius||384;
  ground.width=ground.height=2*radius;
  const groundColors={lava:"#a24e27",calcite:"#a7a398","tungsten-ore":"#995bad","sulfuric-acid-geyser":"#bcaa3b","iron-ore":"#374b5e","copper-ore":"#563b31",coal:"#34363d",stone:"#575344","crude-oil":"#865bbb",water:"#183b58"};
  for(const [name,points] of Object.entries(t.terrain)){
    const size=name==="crude-oil"?3:1;
    g.fillStyle=groundColors[name]||"#353f4c";
    for(const [x,y] of points)g.fillRect(x+radius,y+radius,size,size);
  }
  function terrain(){
    ctx.imageSmoothingEnabled=false;
    ctx.drawImage(ground,-radius,-radius);
    ctx.imageSmoothingEnabled=true;
  }
  function badge(key,x,y,maxSize){
    const name=key.split("/")[0],img=images[name], z=world.z;
    const size=Math.min(maxSize,Math.max(2.65,18/z));
    if(size*z<7)return;
    if(img?.naturalWidth){
      ctx.save();ctx.shadowColor="#08090c";ctx.shadowBlur=4;
      // Factorio packs smaller mip levels to the right of the first square.
      const side=Math.min(img.naturalWidth,img.naturalHeight);
      ctx.drawImage(img,0,0,side,side,x-size/2,y-size/2,size,size);
      ctx.restore();
    }else{
      const abbr=title(name).split(" ").map(w=>w[0]).join("").toUpperCase().slice(0,3);
      ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillStyle="#eef6ff";
      ctx.font="bold "+Math.min(size*.54,12/z)+"px monospace";ctx.fillText(abbr,x,y);
    }
  }
  const colors={
    foundry:["#874933","#ff9558"],"cargo-landing-pad":["#355744","#98cf8e"],roboport:["#525f7a","#abbbda"],
    "assembling-machine-1":["#535e6e","#91a7b7"],"assembling-machine-2":["#365e84","#87b8f5"],
    "solar-panel":["#295e97","#88b9f8"],"accumulator":["#66847e","#bce4dc"],
    "electric-furnace":["#8a644b","#c49363"],"assembling-machine-3":["#326872","#69b6b1"],
    "chemical-plant":["#514977","#9b88d2"],"oil-refinery":["#564c72","#a498cb"],
    "big-mining-drill":["#425873","#859fbe"],"electric-mining-drill":["#466483","#9bbfda"],"pumpjack":["#635678","#b6a4d5"],
    "offshore-pump":["#3c687c","#84b9df"]
  };
  function entity(p,hot){
    const [name,x,y,w,h,d,recipe,role]=p, z=world.z;
    if(Math.abs(x-world.x)>world.w/(2*z)+w || Math.abs(y-world.y)>world.h/(2*z)+h)return;
    const l=x-w/2,t=y-h/2;
    if(hot)fill(l-.17,t-.17,w+.34,h+.34,amber);
    if(colors[name]){
      const [base,edge]=colors[name];
      fill(l+.07,t+.07,w-.14,h-.14,hot?"#ba7940":base);
      fill(l+.16,t+.16,w-.32,h-.32,hot?amber:edge);
      fill(l+.33,t+.33,w-.66,h-.66,base);
      fill(l+.55,t+.55,w-1.1,h-1.1,"#16243380");
      if(z>=9){
        for(const i of [l+.28,l+w-.28])for(const j of [t+.28,t+h-.28])dot(i,j,.085,"#18232d");
        if(recipe)badge(recipe,x,y,2.1);
      }
    }else if(name==="beacon"){
      fill(l+.16,t+.16,2.68,2.68,"#4b4558");dot(x,y,1.21,"#ac94cc");
      dot(x,y,.96,"#453e60");dot(x,y,.47,"#c1a8ed");
      if(z>=9)for(const a of [-1,1])for(const b of [-1,1])dot(x+.86*a,y+.86*b,.14,"#dbc2eb");
    }else if(name.startsWith("turbo-")){
      const c=hot?"#ffa650":role?"#66acac":"#376366";
      fill(l+.03,t+.03,w-.06,h-.06,c);
      if(w+h===3)fill(l+.17,t+.17,w-.34,h-.34,"#b5c495");
      else if(z>=4)arrow(x,y,d,.31,role?"#102f3b":"#92c3bb");
    }else if(name.endsWith("inserter")){
      const [a,b]=directions[d],c=name.startsWith("long")?"#ce7362":"#b5b88a";
      line(x-.47*a,y-.47*b,x+.48*a,y+.48*b,c,.24);dot(x,y,.32,c);
      if(z>9)dot(x,y,.12,"#343437");
    }else if(name==="pump"){
      fill(l+.05,t+.05,w-.1,h-.1,"#92c3cf");arrow(x,y,d,.42,"#203344");
    }else if(name.startsWith("pipe")){
      fill(l+.05,t+.05,.9,.9,"#516580");
      if(name==="pipe-to-ground")arrow(x,y,d,.37,"#a6bbd8");
      else if(z>=7)dot(x,y,.22,"#7f93b2");
    }else if(name.endsWith("pole"))dot(x,y,.43,"#ffcb81");
    else fill(l+.06,t+.06,w-.12,h-.12,"#a1aba8");
  }
  function floorplan(){
    const {pose,previous,e}=current,z=world.z;
    const anchors=Object.values(t.anchors);
    if(e.coords){
      const point=i=>{
        if(i>=keys.length)return anchors[i-keys.length];
        const [x,y,w,h]=rect(i);return [x+w/2,y+h/2];
      };
      for(const [a,b] of t.edges)line(...point(a),...point(b),"#8dadde66",1.3/z);
    }
    for(const [i,key] of keys.entries()){
      const [x,y,w,h]=rect(i), done=current.blocks.has(key);
      const hot=e.coords&&(!previous||[0,1,2].some(k=>previous[i*3+k]!==pose[i*3+k]));
      if(done)continue;
      fill(x,y,w,h,hot?"#533924":e.coords?"#203a46":"#19232c");
      ctx.setLineDash(e.coords?[]:[3/z,3/z]);ctx.lineWidth=(hot?2:1)/z;
      ctx.strokeStyle=hot?amber:e.coords?"#619aaf":"#485661";ctx.strokeRect(x,y,w,h);ctx.setLineDash([]);
      ctx.globalAlpha=e.coords?1:.38;badge(key,x+w/2,y+h/2,Math.min(w,h)-.35);ctx.globalAlpha=1;
      if(e.coords)arrow(x+w-.75,y+h/2,pose[i*3+2]===1?2:0,.46,hot?amber:blue);
    }
  }
  function pathLine(path,color,width,buried,ghost=false){
    ctx.beginPath();
    let penDown=false;
    for(let i=1;i<path.length;i++){
      const [x,y,,role]=path[i-1],[u,v]=path[i];
      if(!ghost&&(role==="input")!==buried){penDown=false;continue;}
      if(!penDown)ctx.moveTo(x+.5,y+.5);
      ctx.lineTo(u+.5,v+.5);penDown=true;
    }
    ctx.lineCap=buried||ghost?"butt":"round";ctx.lineJoin="round";
    ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();
    ctx.lineCap="round";
  }
  function route(e,hot){
    const z=world.z,p=e.path, c=hot?amber:"#55baaa";
    const thickness=hot?Math.max(4/z,.85):Math.max(1.6/z,.64);
    if(hot&&e.old){
      ctx.setLineDash([Math.max(6/z,.5),Math.max(4/z,.3)]);pathLine(e.old.path,red,Math.max(3/z,.62),false,true);
      ctx.setLineDash([]);
    }
    if(hot)pathLine(p,"#291d14",thickness+3/z,false);
    pathLine(p,c,thickness,false);
    ctx.setLineDash([Math.max(.45,3/z),Math.max(.4,3/z)]);
    pathLine(p,hot?"#ffce8e":"#579e9a",thickness*.63,true);
    ctx.setLineDash([]);
    for(const [i,[x,y,d,role]] of p.entries()){
      if(role){
        fill(x+.02,y+.02,.96,.96,c);
        arrow(x+.5,y+.5,d,.4,"#1b3034");
      }else if(z>=8 || (hot&&i%5===2)){
        arrow(x+.5,y+.5,d,hot?Math.max(.32,1.75/z):.27,hot?"#563417":"#1c494a");
      }
    }
    if(hot){
      for(const [i,[u,v]] of [p[0],p.at(-1)].entries()){
        const x=u+.5,y=v+.5,r=Math.max(.56,5.2/z);
        dot(x,y,r+2/z,"#0d131a");dot(x,y,r,amber);
        if(!i)dot(x,y,r*.52,"#302316");
      }
    }
  }
  function overview(){
    const box=regions.site, w=mini.clientWidth,h=mini.clientHeight;
    if(!w||!h)return;
    const c=mini.getContext("2d"),s=Math.min((w-8)/box.width,(h-8)/box.height);
    miniView={s,x:box.x+box.width/2-w/2/s,y:box.y+box.height/2-h/2/s};
    const dpr=window.devicePixelRatio;
    mini.width=w*dpr;mini.height=h*dpr;
    c.scale(dpr*s,dpr*s);c.translate(-miniView.x,-miniView.y);
    c.fillStyle="#688997";
    for(const [,x,y,w,h] of current.parts)c.fillRect(x-w/2,y-h/2,w,h);
    if(current.e.coords)for(const [i] of keys.entries())c.fillRect(...rect(i));
    for(const e of current.routes.values()){
      c.fillStyle=e===current.e?amber:teal;
      for(const [x,y] of e.path)c.fillRect(x,y,2,2);
    }
    const a=world.w/world.z,b=world.h/world.z;
    c.fillStyle="#ffb85d1a";c.strokeStyle=amber;c.lineWidth=1.2/s;
    c.fillRect(world.x-a/2,world.y-b/2,a,b);c.strokeRect(world.x-a/2,world.y-b/2,a,b);
  }
  function draw(){
    if(!current||!map.clientWidth)return;
    const {e,routes,parts,blocks}=current,{w,h,x,y,z}=world;
    const dpr=window.devicePixelRatio;
    ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
    ctx.translate(w/2-z*x,h/2-z*y);ctx.scale(z,z);
    hits=[];
    $("scale").textContent=number(z*100/Math.min((w-26)/(regions.core.width+5),(h-66)/(regions.core.height+5)))+"%";
    for(const b of $("views").querySelectorAll("[data-view]"))b.classList.toggle("on",b.dataset.view===camera);
    $("render").classList.toggle("on",returnStep!==null);
    $("render").textContent=returnStep!==null?"Back to replay":"Final render";
    overview();
    if(returnStep!==null){
      const box=regions.site;
      ctx.drawImage(art,box.x-4,box.y-4,box.width+8,box.height+8);
      $("legend").textContent="Final factory · Express artwork for turbo belts";
      return;
    }
    terrain();grid();
    if(e.coords||e.kind==="block")floorplan();
    const changed=new Set(e.add);
    for(const p of parts)entity(p,changed.has(p));
    if(z<9){
      for(const b of blocks.values()){
        const machines=b.add.filter(p=>p[6]===b.key.split("/")[0]&&colors[p[0]]);
        if(machines.length){
          const [,x,y]=machines[Math.floor(machines.length/2)];
          badge(b.key,x,y,4.2);
        }
      }
    }
    ctx.lineCap="round";
    for(const r of routes.values())if(r!==e)route(r,false);
    for(const sink of t.sinks){
      dot(sink.x+.5,sink.y+.5,.62,"#6f8092");
      badge(sink.name,sink.x+3.4,sink.y+.5,5.4);
    }
    if(e.path)route(e,true);
    if(e.conflicts)for(const [u,v] of e.conflicts){
      dot(u+.5,v+.5,Math.max(.67,3.5/z),red);dot(u+.5,v+.5,.21,"#481c23");
    }
    if(e.kind==="power"&&!collection)for(const coords of t.wires)line(...coords,"#ffd07eaa",Math.max(.15,1.2/z));
    if(collection){
      fill(x-w/z/2,y-h/z/2,w/z,h/z,"#080e16b5");
      for(const k of collection.sources)for(const part of blocks.get(k).add)entity(part,false);
      for(const part of collection.event.add)entity(part,true);
      for(const r of collection.paths)route({...r,old:null},true);
    }
    for(const [i,key] of keys.entries()){
      const [l,top,width,height]=rect(i);
      const b=blockEvents.get(key);
      if(b===e||collection?.sources.has(key)){
        ctx.lineWidth=2/z;ctx.strokeStyle=amber;
        ctx.strokeRect(l-.4,top-.4,width+.8,height+.8);
      }
      if(b)hits.push([l,top,width,height,b,bank(key)]);
    }
    if(panel==="sites"){
      if(showOil)oilSupply();
      else markSites();
    }
    for(const r of routes.values())for(const [u,v] of r.path)hits.push([u,v,1,1,r,r.label]);
  }
  function resize(){
    if(!map.clientWidth||!current)return;
    world.w=map.clientWidth;world.h=map.clientHeight;
    map.width=world.w*window.devicePixelRatio;map.height=world.h*window.devicePixelRatio;
    frame();draw();
  }
  function view(mode){
    camera=mode;frame();draw();
  }
  function zoom(factor,dx=0,dy=0){
    const z=clamp(world.z*factor,.45,75);
    world.x+=dx*(1/world.z-1/z);world.y+=dy*(1/world.z-1/z);
    world.z=z;view("free");
  }
  function hit(ev){
    const r=map.getBoundingClientRect();
    const x=world.x+(ev.clientX-r.left-world.w/2)/world.z;
    const y=world.y+(ev.clientY-r.top-world.h/2)/world.z;
    return hits.findLast(([a,b,w,h])=>x>=a&&x<a+w&&y>=b&&y<b+h);
  }
  let drag;
  map.onwheel=ev=>{
    ev.preventDefault();$("tip").hidden=true;
    if(typeof isPan==="function"&&isPan(ev)){
      world.x+=ev.deltaX/world.z;world.y+=ev.deltaY/world.z;view("free");return;
    }
    zoom(Math.exp(-clamp(ev.deltaY,-160,160)*.0026),ev.offsetX-world.w/2,ev.offsetY-world.h/2);
  };
  if(typeof pinch==="function")pinch(map,zoom,lifetime.signal);
  map.onpointerdown=ev=>{
    map.setPointerCapture(ev.pointerId);
    drag={x:ev.clientX,y:ev.clientY,u:world.x,v:world.y};$("tip").hidden=true;
  };
  map.onpointermove=ev=>{
    if(drag){
      world.x=drag.u+(drag.x-ev.clientX)/world.z;
      world.y=drag.v+(drag.y-ev.clientY)/world.z;
      view("free");return;
    }
    const target=hit(ev),tip=$("tip");
    tip.hidden=!target;
    if(target){
      tip.textContent=target[5]+"\nJump to step "+(target[4].index+1);
      tip.style.left=Math.min(world.w-tip.offsetWidth-8,ev.offsetX+12)+"px";
      tip.style.top=Math.min(world.h-tip.offsetHeight-8,ev.offsetY+14)+"px";
    }
  };
  map.onpointerleave=()=>$("tip").hidden=true;
  map.onpointercancel=()=>{drag=null;};
  map.onpointerup=ev=>{
    if(drag&&Math.hypot(drag.x-ev.clientX,drag.y-ev.clientY)<4){
      const target=hit(ev);
      if(target)seek(target[4].index);
    }
    drag=null;
  };
  mini.onclick=ev=>{
    world.x=miniView.x+ev.offsetX/miniView.s;world.y=miniView.y+ev.offsetY/miniView.s;
    view("free");
  };
  for(const b of $("views").querySelectorAll("[data-view]"))b.onclick=()=>view(b.dataset.view);
  if(files["site.png"]){
    art.onload=()=>{$("render").hidden=false;};
    art.src=files["site.png"];
    $("render").onclick=()=>{
      if(returnStep!==null){seek(returnStep);return;}
      const save=index;
      const mode=camera;
      camera="free";seek(last);returnStep=save;
      if(mode!=="focus")camera=mode;
      draw();
    };
  }
  $("in").onclick=()=>zoom(1.32);
  $("out").onclick=()=>zoom(1/1.32);
  $("scale").onclick=()=>view("core");
  function locate(){
    const item=log.children[index];
    if(item.hidden)return;
    const dy=item.getBoundingClientRect().top-log.getBoundingClientRect().top;
    if(dy<5||dy>log.clientHeight-item.offsetHeight-5)
      log.scrollTop+=dy-(log.clientHeight-item.offsetHeight)/2;
  }
  function filter(){
    const q=$("search-log").value.toLowerCase().trim().replaceAll("-"," ");
    let n=0;
    for(const e of events){
      const match=e.search.includes(q);
      log.children[e.index].hidden=!match;
      if(match)n++;
    }
    log.lastElementChild.hidden=n!==0;
    log.scrollTop=0;
    if(!q)locate();
  }
  const logButton=e=>`<button data-index="${e.index}" title="${esc(e.label)}"><b>${String(e.index+1).padStart(3,"0")}</b><i style="--color:${phases[e.phase][2]}"></i><span>${esc(e.label)}</span></button>`;
  log.innerHTML=events.map(logButton).join("")+'<p class="empty" hidden>No matching events</p>';
  $("inspector").onclick=log.onclick=ev=>{
    if(ev.target.closest("[data-oil]")){
      showOil=!showOil;
      if(showOil){
        const points=current.parts.filter(p=>p[6]==="crude-oil"||p[0]==="pumpjack").map(p=>[p[1],p[2]]);
        const box=bounds(points,14);
        world.x=box.x+box.width/2;world.y=box.y+box.height/2;
        world.z=Math.min((world.w-40)/box.width,(world.h-80)/box.height);
        view("free");
      }else view("site");
      inspect();return;
    }
    const site=ev.target.closest("button[data-site]");
    if(site){
      showOil=false;inspect();
      const selectedSite=sites()[Number(site.dataset.site)].key;
      const coords=sites().filter(s=>s.key===selectedSite).map(s=>[s.x,s.y]);
      const box=bounds(coords,18);
      world.x=box.x+box.width/2;world.y=box.y+box.height/2;
      world.z=Math.min(25,(world.w-40)/box.width,(world.h-80)/box.height);
      view("free");return;
    }
    const b=ev.target.closest("button[data-index]");
    if(b)seek(Number(b.dataset.index));
  };
  $("search-log").oninput=filter;
  $("locate").onclick=()=>{$("search-log").value="";filter();};
  // Map equal-width chapter labels onto their actual, unequal event counts.
  const timeline=$("timeline"),chapters=[];
  function refreshChapters(){
    last=events.length-1;
    let next=events.length;
    chapters[phases.length]=next;
    for(let i=phases.length-1;i>=0;i--){
      const start=events.findIndex(e=>e.phase===i);
      $("phases").children[i].disabled=start===-1;
      if(start!==-1)next=start;
      chapters[i]=next;
    }
    timeline.max=phases.length;
    $("number").max=events.length;
    $("count").textContent=events.length;
  }
  phases.forEach(([name],i)=>{
    const b=document.createElement("button");
    b.innerHTML=`<b>0${i+1}</b>${name}`;
    b.onclick=()=>seek(chapters[i]);
    $("phases").append(b);
  });
  refreshChapters();
  function update(follow){
    regions=report.regions;
    const rows=[];
    for(let i=last+1;i<events.length;i++){
      register(events[i],i);
      rows.push(logButton(events[i]));
    }
    if(rows.length){
      log.lastElementChild.insertAdjacentHTML("beforebegin",rows.join(""));
      refreshChapters();
      if($("search-log").value)filter();
    }
    if(follow)seek(last,false);
    else if(!playing)seek(index,false);
  }
  function controls(){
    const name=playing?"Pause":index===last?"Replay":"Play";
    $("go").innerHTML=svg(playing?"pause":"play")+name;
    $("go").title=name+" (Space)";
    $("prev").disabled=$("start").disabled=index===0;
    $("next").disabled=$("end").disabled=index===last;
  }
  function seek(i,manual=true){
    collection=null;
    if(manual)showOil=false;
    if(manual){stop();if(live)studio.pause();}
    returnStep=null;
    $("tip").hidden=true;
    log.children[index].classList.remove("on");
    index=clamp(Math.round(i),0,last);
    current=stateAt(index);
    const phase=current.e.phase;
    const progress=index===last?phase+1:phase+(index-chapters[phase])/(chapters[phase+1]-chapters[phase]);
    timeline.value=progress;$("number").value=index+1;
    timeline.setAttribute("aria-valuetext","Step "+(index+1)+" of "+events.length+" · "+current.e.label);
    timeline.style.setProperty("--pct",progress/phases.length*100+"%");
    for(const [i,b] of Array.from($("phases").children).entries()){
      b.classList.toggle("on",i===current.e.phase);b.classList.toggle("done",i<current.e.phase);
    }
    log.children[index].classList.add("on");locate();
    inspect();frame();draw();controls();
  }
  function stop(){
    clearTimeout(timer);playing=false;controls();
  }
  function tick(){
    if(!playing)return;
    if(index===last){stop();return;}
    const gap=(events[index+1].step??current.e.step)-current.e.step;
    const delay={place:clamp(24+gap*.13,24,1200),settled:950,legalize:500,block:400,merge:650,fluids:650,route:280,reroute:270,conflicts:1100,sweep:240,trim:250};
    timer=setTimeout(()=>{seek(index+1,false);tick();},(delay[current.e.kind]||750)/Number($("speed").value));
  }
  function toggle(){
    if(playing){stop();return;}
    if(live)studio.pause();
    if(index===last)seek(0);
    playing=true;controls();tick();
  }
  $("go").onclick=toggle;
  $("start").onclick=()=>seek(0);$("end").onclick=()=>seek(last);
  $("prev").onclick=()=>seek(index-1);$("next").onclick=()=>seek(index+1);
  timeline.oninput=()=>{
    const value=Number(timeline.value), p=Math.min(Math.floor(value),phases.length-1);
    seek(chapters[p]+(value-p)*(chapters[p+1]-chapters[p]));
  };
  timeline.onkeydown=ev=>{
    if(ev.key==="ArrowLeft"||ev.key==="ArrowRight"){
      ev.preventDefault();
      seek(index+(ev.key==="ArrowRight"?1:-1));
    }
  };
  $("number").onchange=ev=>seek(Number(ev.target.value)-1);
  $("number").onkeydown=ev=>{if(ev.key==="Enter")ev.target.blur();};
  $("speed").onchange=()=>{if(playing){clearTimeout(timer);tick();}};
  document.addEventListener("keydown",ev=>{
    if($("replay").hidden||ev.altKey||ev.metaKey||ev.ctrlKey||ev.target.matches("input,select"))return;
    const key=ev.key.toLowerCase();
    const fn={" ":toggle,arrowleft:()=>seek(index-1),arrowright:()=>seek(index+1),home:()=>seek(0),end:()=>seek(last),f:()=>view("focus"),s:()=>view("site"),c:()=>view("core")}[key];
    if(key==="r"&&!$("render").hidden){$("render").click();return;}
    if(fn){ev.preventDefault();fn();}
  }, {signal:lifetime.signal});
  const resizer=new ResizeObserver(resize);
  resizer.observe(map);
  // Open on a long internal connection. The Home control starts at the initial packing.
  const demo=events.filter(e=>e.kind==="route"&&e.net>=nets.length/2&&nets[e.net].consumer!=="sink")
    .sort((a,b)=>metrics(b.path).length-metrics(a.path).length)[0];
  seek(live?last:primary.stage?0:(demo?.index??0),false);
  resize();
  Promise.all(Object.entries(icons).map(([k,src])=>{
    const img=images[k]=new Image();img.src=src;
    return img.decode().catch(()=>{});
  })).then(()=>{if(!lifetime.signal.aborted)draw();});
  function destroy(){
    stop();lifetime.abort();resizer.disconnect();art.onload=null;
  }
  return {stop,resize,seek,view,update,destroy,parallelOutputs};
}
let player,shown,activeTab;
const archiveLinks=$("exports").innerHTML;
const archiveContext=$("context").innerHTML;
const archiveIcons=$("science").innerHTML;
const studio=designStudio();
function present(t,report=null){
  if(shown===t&&player)return;
  player?.destroy();player=null;
  shown=t;
  $("blank").hidden=!!t;
  $("details").hidden=!t;
  document.querySelector(".viewport").hidden=!t;
  document.querySelector(".player").hidden=!t;
  if(t)player=replay(t,report);
  else $("totals").replaceChildren();
}
function navigate(){
  const [tab,step,view]=location.hash.slice(1).split("/");
  const custom=tab==="replay"&&!step&&studio.hasReplay();
  const name=["design","compare","library"].includes(tab)?tab:
    tab==="replay"&&(trace||custom)?"replay":service?"design":trace?"replay":"library";
  const design=name==="design";
  activeTab=name;
  for(const main of document.querySelectorAll("main"))main.hidden=main.id!==(design?"replay":name);
  for(const a of document.querySelectorAll("nav a")){
    a.hidden=primary?.stage?a.hash!=="#replay":a.hash==="#replay"&&!trace&&!studio.hasReplay();
    a.classList.toggle("on",a.hash==="#"+name);
  }
  $("replay").classList.toggle("design",design);
  if(!custom&&!design&&$("trial-stats"))$("trial-stats").hidden=true;
  for(const id of ["requirements","job-links","runbar"])$(id).hidden=!design;
  $("exports").hidden=design;
  document.title="Factorio EDA · "+title(name);
  if(design)studio.open(step);
  else if(custom)studio.showReplay();
  else if(name==="replay"){
    $("exports").innerHTML=archiveLinks;
    $("headline").textContent=primary.stage?"Stage replay":"Six sciences";
    $("science").innerHTML=archiveIcons;
    $("context").innerHTML=archiveContext;
    present(trace);
    if(Number.isInteger(+step)&&+step>0)player.seek(+step-1);
    if(["core","site","focus"].includes(view))player.view(view);
    player.resize();
  }else{
    player?.stop();
    $("exports").innerHTML=archiveLinks;
    if(name==="compare")studio.compareRuns();
  }
}
window.onhashchange=navigate;
navigate();
