// Trackpads send pixel deltas. Chromium and Firefox mark pinches as Ctrl-wheel.
function isPan(e){
  return e.deltaMode===0&&!e.ctrlKey&&!e.metaKey&&/Mac/i.test(navigator.userAgentData?.platform||navigator.platform);
}
function pinch(canvas,zoom,signal){
  // Safari exposes scale relative to the start of a gesture.
  let scale=1;
  canvas.addEventListener("gesturestart",e=>{e.preventDefault();scale=1;},{signal});
  canvas.addEventListener("gesturechange",e=>{
    e.preventDefault();
    const b=canvas.getBoundingClientRect();
    zoom(e.scale/scale,e.clientX-b.left-b.width/2,e.clientY-b.top-b.height/2);
    scale=e.scale;
  },{signal});
}
