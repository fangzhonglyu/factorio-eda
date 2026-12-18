// Shared by the headless PNG renderer and the studio's interactive Render layer.
function factoryPainter(d,images,fallback){
const dirs=['north','east','south','west'], deltas=[[0,-1],[1,0],[0,1],[-1,0]];
const tiles=new Map(), keys=(x,y)=>x+','+y;
const chunks=new Map((d.groundChunks||[]).map(([x,y,rows])=>[keys(x,y),rows]));
for(const e of d.entities)tiles.set(keys(e.x,e.y),e);
// Belt atlas indices in base/prototypes/entity/transport-belts.lua are
// 1-based. "east_to_north" means a belt arriving FROM the east and heading
// north. The manifest records direction of travel, not the entrance side.
const atlas=[[3,9,0,11],[7,1,12,0],[0,6,4,8],[5,0,10,2]];
const belts=new Map(d.belts.map(t=>[keys(t[0],t[1]),t]));
return function paint(g,[x0,y0,w,h],s){
 g.imageSmoothingQuality='high';
 function visible(x,y){return x>x0-6&&x<x0+w+6&&y>y0-6&&y<y0+h+6}
 const commands=[];
 function sprite(e,p,layer=3,col=0,row=0){
  if(!p)return;
  if(p.north||p[dirs[e.direction/4]])return sprite(e,p[dirs[e.direction/4]]||p.north,layer,col,row);
  if(p.sheet)return sprite(e,p.sheet,layer,col,row);
  if(p.layers||p.sheets){for(const a of (p.layers||p.sheets))sprite(e,a,layer,col,row);return}
  if(!images[p.filename]||p.draw_as_light)return;
  const w=p.width||p.size,h=p.height||p.size,[u,v]=p.shift||[0,0],z=(p.scale||1)/32;
  const args=[images[p.filename],(p.x||0)+col*w,(p.y||0)+row*h,w,h,e.x+u-w*z/2,e.y+v-h*z/2,w*z,h*z];
  commands.push([p.draw_as_shadow?1:layer,e.y,()=>{
    g.globalAlpha=p.draw_as_shadow?.55:1;
    if(p.blend_mode==='additive')g.globalCompositeOperation='lighter';
    g.drawImage(...args);
    g.globalAlpha=1;g.globalCompositeOperation='source-over';
  }])
 }
 // Anchor variations to the tile, so panning never changes the texture.
 function variant(x,y,count){
  const n=Math.imul(x,1597334677)^Math.imul(y,3812015801);
  return ((n^(n>>>16))>>>0)%count;
 }
 // Nauvis surveys use one sample per 2×2 area. Full tile surveys carry
 // their own origin and spacing.
 const step=d.tileStep||2;
 if(s>=2&&d.ground)for(let y=y0;y<y0+h;y++)for(let x=x0;x<x0+w;x++){
  const cx=Math.floor(x/32),cy=Math.floor(y/32);
  const ground=chunks.get(keys(cx,cy))?.[Math.floor(y)-32*cy]?.[Math.floor(x)-32*cx];
  const k=ground||d.ground[Math.floor((y-d.north)/step)]?.[Math.floor((x-(d.west??-260))/step)]||d.land||'grass-1',p=d.tiles[k];
  if(!p||!images[p.picture])continue;
  g.drawImage(images[p.picture],variant(x,y,p.count)*64,0,64,64,x,y,1.02,1.02);
  if(k.includes("water")){
   g.fillStyle=k==="water"?"#144b68aa":"#082a4baa";
   g.fillRect(x,y,1.02,1.02);
  }
 }
 if(d.water){
  g.fillStyle=d.liquid||"#195273";
  const texture=images[d.liquidTexture];
  for(const [x,y] of d.water)if(visible(x,y)){
   g.fillRect(x,y,1.02,1.02);
   if(texture&&s>=2){
    const sw=texture.naturalWidth,sh=texture.naturalHeight;
    g.globalCompositeOperation='lighter';g.globalAlpha=.52;
    g.drawImage(texture,((x*64)%sw+sw)%sw,((y*64)%sh+sh)%sh,64,64,x,y,1.02,1.02);
    g.globalAlpha=1;g.globalCompositeOperation='source-over';
   }
  }
 }
 g.fillStyle='#17141c38';g.fillRect(x0,y0,w,h);
 for(const [name,pts] of Object.entries(d.ores)){
  const p=d.sheets[name];
  for(const [x,y] of pts)if(visible(x,y)){
   if(p)sprite({x:x+.5,y:y+.5},p,0,variant(x,y,p.frame_count));
   else{g.fillStyle=d.colors?.[name]||"#808a95";g.fillRect(x,y,1,1);}
  }
 }
 const pipeShapes=['straight_vertical_single','ending_up','ending_right','corner_up_right','ending_down','straight_vertical','corner_down_right','t_right','ending_left','corner_up_left','straight_horizontal','t_up','corner_down_left','t_left','t_down','cross'];
 for(const e of d.entities){
  const {name,x,y,direction}=e,r=direction/4,p=d.art[name];
  if(!visible(x,y))continue;
  if(!p&&fallback){commands.push([3,y,()=>fallback(e)]);continue}
  const neighbor=i=>tiles.get(keys(x+deltas[i][0],y+deltas[i][1]));
  if(name==='big-mining-drill'&&images.drill){
   // The Space Age machine is absent from the base demo. Use the static
   // wiki illustration clipped to the machine silhouette.
   commands.push([3,y,()=>{
    g.save();g.translate(x,y);g.rotate(Math.PI*(r-2)/2);
    g.beginPath();g.moveTo(-2.28,-1.78);
    for(const [a,b] of [[-.8,-1.9],[-.5,-2.4],[.5,-2.4],[.9,-1.9],[2.3,-1.8],[2.3,1.9],[.65,1.9],[.5,2.5],[-.5,2.5],[-.65,1.9],[-2.28,1.9]])g.lineTo(a,b);
    g.closePath();g.clip();g.drawImage(images.drill,-3,-3,6,6);g.restore()
   }]);continue
  }
  if(name.endsWith('splitter')){
   for(const a of [-.5,.5])sprite({...e,x:r%2?x:x+a,y:r%2?y+a:y},p.belt,2,0,atlas[r][r]-1);
   sprite(e,p.structure);
   sprite(e,p.patch,4);
   continue
  }
  if(name.endsWith('underground-belt')){
   // The structures are indexed by the direction INTO the tunnel.
   // Output mouths and input mouths therefore use opposite columns.
   const input=e.underground==='input',col=input?r:(r+2)%4;
   sprite(e,p.belt,2,0,atlas[r][r]-1);
   sprite(e,p.structure[input?'direction_in':'direction_out'],3,col);
   continue
  }
  if(name.endsWith('transport-belt')){
   const entering=belts.get(keys(x,y))[2];
   sprite(e,p.belt,2,0,atlas[entering][r]-1);
   // The two rounded ends are small strips in the adjacent tile. Do
   // not cap a bend, splitter interface, tunnel seam or side-loaded run.
   const [dx,dy]=deltas[r];
   if(entering===r && !belts.has(keys(x-dx,y-dy)))
    sprite({...e,x:x-dx,y:y-dy},p.belt,2,0,[12,14,16,18][r]);
   if(!belts.has(keys(x+dx,y+dy)))
    sprite({...e,x:x+dx,y:y+dy},p.belt,2,0,[17,19,13,15][r]);
   continue
  }
  if(name==='pipe'){
   let mask=0;
   for(let i=0;i<4;i++){
    const a=neighbor(i);
    if(a?.name==='pipe'||(a?.name==='pipe-to-ground'&&a.direction===((i+2)%4)*4)||a?.name==='offshore-pump')mask|=1<<i
   }
   sprite(e,p.pictures[pipeShapes[mask]],2);continue
  }
  if(name.endsWith('inserter')){
   sprite(e,p.platform_picture,4,r);
   commands.push([6,y,()=>{
    g.save();g.translate(x,y);g.rotate(r*Math.PI/2);
    g.drawImage(images[p.hand_base_picture.filename],-.24,-.76,.23,.91);
    g.drawImage(images[p.hand_open_picture.filename],-.31,-1.08,.62,.79);
    g.restore()
   }]);continue
  }
  if(name==='beacon'){
   sprite(e,p.parts[0]);for(const part of p.slots)sprite(e,part,3,2);
   sprite(e,p.parts[1],5);continue
  }
  if(name==='roboport'){
   for(const k of ['base','base_patch','door_animation_up','door_animation_down','base_animation'])sprite(e,p[k]);continue
  }
  const [input,output]=p.connections?.[e.recipe]||[];
  if(output)sprite(e,p["output-pipe"]);
  sprite(e,p.picture);sprite(e,p.base_picture);sprite(e,p.legs);sprite(e,p.animation);
  if(input)sprite(e,p["input-pipe"]);
  for(const a of p.working||[])sprite(e,a);
  sprite(e,p.pictures,(name==='substation'||name==='medium-electric-pole')?5:3);sprite(e,p.glass);
 }
 for(const entry of commands.sort((a,b)=>a[0]-b[0]||a[1]-b[1]))entry[2]();
 for(const [i,j] of d.wires){
  const a=d.entities[i-1],b=d.entities[j-1];
  const top=p=>p.name==='medium-electric-pole'?[p.x+.234375,p.y-3.109375]:[p.x,p.y-2.69];
  const [x1,y1]=top(a),[x2,y2]=top(b);
  g.beginPath();g.moveTo(x1,y1);
  g.quadraticCurveTo((x1+x2)/2,(y1+y2)/2+.75,x2,y2);
  g.lineWidth=1.15/s;g.strokeStyle='#dc8c4788';g.stroke()
 }
}
}
