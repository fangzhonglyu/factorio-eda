"use strict";
// Only a save id from the local catalog is sent to the copy endpoint.
async function chooseWorld(kind,configure=false){
  if(running||loading)return;
  try{
    const game=await get("/api/installation",{});
    if(!game.available||configure)return editInstallation(kind,game);
    const locations=game.folders.map(path=>`<div class="game-path">${icon("folder")}${esc(path)}</div>`).join("");
    modal(kind==="replace"?"Replace base world":"Import a world",
      `<div class="between"><h3>Factorio ${esc(game.version)} · ${game.saves.length} saves</h3>
      <button class="secondary" id="edit-installation">Change folders</button></div>${locations}
      ${help("Studio reads a private copy of the selected world. Your saves stay unchanged.")}
      <div class="between save-toolbar"><label class="search">${icon("search")}<input id="find-save" type="search" placeholder="Find a save" aria-label="Find a save"></label>
      <button class="secondary" id="pick-zip">${icon("upload")}Choose ZIP</button></div>
      <div id="save-results" class="scroll"></div>`,true);
    $("edit-installation").onclick=()=>editInstallation(kind,game);
    $("pick-zip").onclick=()=>{$("popup").close();upload(kind);};
    const list=$("save-results"),search=$("find-save");
    const filter=()=>{
      const q=search.value.toLowerCase().trim();
      list.innerHTML=game.saves.filter(s=>s.name.toLowerCase().includes(q)).map(s=>{
        const oversized=s.size>game.maxBytes;
        return `<button class="local-save" data-save="${esc(s.id)}" ${oversized?"disabled":""}>
          ${icon("map")}<b title="${esc(s.name)}">${esc(s.name.slice(0,-4))}</b>
          <time>${stamp(s.time)}</time><span>${oversized?"Too large":fmt(s.size/1048576)+" MiB"}</span>${icon("right")}</button>`;
      }).join("")||help(q?"No matching saves.":"No ZIP saves found. Choose a saves folder or a ZIP file.");
    };
    filter();search.oninput=filter;search.focus();
    list.onclick=async e=>{
      const id=e.target.closest("[data-save]")?.dataset.save;
      const save=game.saves.find(s=>s.id===id);
      if(!save||!id)return;
      $("popup").close();
      const file={name:save.name,size:save.size,localId:save.id};
      if(kind==="world")newDialog({file});
      else await readFile(file,kind);
    };
  }catch(e){notice(e.message);}
}
function editInstallation(kind,game){
  modal("Factorio installation",`<form id="game-form">
    <div class="card">${row("Detected game",game.available?"Factorio "+esc(game.version):"No installation found")}
    ${row("Local saves",fmt(game.saves.length))}</div>
    <label class="control"><span class="caption">Factorio app or installation folder</span>
    <input name="engine" placeholder="Detect automatically" value="${esc(game.engine)}" autocomplete="off"></label>
    <label class="control"><span class="caption">Saves folder</span>
    <input name="savesPath" placeholder="Detect automatically" value="${esc(game.savesPath)}" autocomplete="off"></label>
    ${game.folders.map(p=>`<div class="game-path">${icon("folder")}${esc(p)}</div>`).join("")}
    ${help("Paste folder paths or leave them blank for automatic detection. Studio only reads these folders. Game tests use temporary copies.")}
    <p class="error" role="alert" id="game-error"></p>
    <div class="dialogActions"><button type="button" id="auto-game">Auto-detect</button><button type="submit" class="primary">Use installation</button></div></form>`);
  const form=$("game-form");
  $("auto-game").onclick=()=>{form.elements.engine.value="";form.elements.savesPath.value="";form.requestSubmit();};
  form.onsubmit=async e=>{
    e.preventDefault();
    try{
      const data=Object.fromEntries(new FormData(form));
      const updated=await get("/api/installation",{configure:true,engine:data.engine.trim(),savesPath:data.savesPath.trim()});
      for(const key of updated.gameIcons||[]){
        assets[key]="/api/game-icon/"+key+".png";
        delete images[key];
      }
      $("popup").close();await refresh();
      if(job){renderSettings();controls();renderLayers();redraw();inspect();}
      if(kind==="setup")notice("Factorio "+updated.version+" connected.");
      else await chooseWorld(kind);
    }catch(err){$("game-error").textContent=err.message;}
  };
}
