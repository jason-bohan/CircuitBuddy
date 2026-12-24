// Tape deck page (web/tape.html): cassette-load animation, Play/Edit view buttons and dial readouts.
const deck = document.getElementById("deck");
const parameters = document.getElementById("parameters");
const cassette = deck.querySelector(".cassette-load");
const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");
const machine=deck.querySelector(".machine");
const holder=deck.querySelector(".hinged-strip");
const bounds="0 0 580 260";
function loadPlane(kind, original) {
  const ns="http://www.w3.org/2000/svg", plane=document.createElement("div");
  plane.className="load-plane "+kind+"-plane";
  plane.setAttribute("aria-hidden","true");
  const svg=document.createElementNS(ns,"svg");
  svg.setAttribute("viewBox",bounds);
  const clone=original.cloneNode(true);
  clone.removeAttribute("id");svg.append(clone);
  plane.append(svg);machine.append(plane);
  return plane;
}
const trayPlane=loadPlane("tray",deck.querySelector("#wire-tray"));
const tapePlane=loadPlane("tape",cassette), doorPlane=loadPlane("holder",holder);
cassette.classList.add("cassette-static");holder.classList.add("holder-static");
let cassetteFrame=0,wasPlaying=false;
const optical={x:290,y:8,f:620};
const cameraScale=z=>optical.f/(optical.f-z);
const pointOnGuide=(side,z)=>{
  const s=cameraScale(z);
  // Bend only the guide plane. The cassette trajectory stays rigid.
  const bend=14*(z/225)**2;
  const x=optical.x+side*118*s, y=optical.y+(166+bend)*s;
  return x.toFixed(2)+" "+y.toFixed(2);
};
const guidePoints=Array.from({length:16},(_,i)=>15*i);
const rails=[-1,1].map(side=>guidePoints.map((z,i)=>(i?"L":"M")+pointOnGuide(side,z)).join(" "));
const rungs=[60,120,165,195].map(z=>"M"+pointOnGuide(-1,z)+" L"+pointOnGuide(1,z));
document.getElementById("approach-guides").setAttribute("d",rails.concat(rungs).join(" "));
const ease=t=>{t=Math.max(0,Math.min(1,t));return t*t*(3-2*t);};
const blend=(a,b,t)=>a+(b-a)*t;
function poseAt(ms) {
  if(ms<315)return {door:-57*ease(ms/315),tape:-78,depth:405,lift:2};
  if(ms<675){
    const t=ease((ms-315)/360);
    return {door:-57,tape:blend(-78,-24,t),depth:blend(405,493,t),lift:blend(2,-16,t)};
  }
  if(ms<1055){
    const t=ease((ms-675)/380);
    return {door:-57,tape:blend(-24,-57,t),depth:blend(493,620,t),lift:blend(-16,0,t)};
  }
  const angle=-57*(1-ease((ms-1055)/445));
  return {door:angle,tape:angle,depth:620,lift:0};
}
// Map the physical plane to pixels with the same fixed vanishing point.
// The bottom hinge is y=203 in the SVG; holder and tape share it once seated.
// A CSS homography applies the projection to the original vector marks.
function planeMatrix(angle,depth,lift,width) {
  const rad=angle*Math.PI/180,cos=Math.cos(rad),sin=Math.sin(rad);
  const unit=width/580,pivot=203;
  const g=sin/optical.f,i=(depth-pivot*sin)/optical.f;
  return "matrix3d("+[
    1,0,0,0,
    optical.x*g,cos+optical.y*g,0,g/unit,
    0,0,1,0,
    (optical.x*i-optical.x)*unit,
    (pivot-optical.y+lift-pivot*cos+optical.y*i)*unit,
    0,i
  ].join(",")+")";
}
function projectTapeAt(ms) {
  const pose=poseAt(ms),width=machine.clientWidth;
  tapePlane.style.transform=planeMatrix(pose.tape,pose.depth,pose.lift,width);
  doorPlane.style.transform=trayPlane.style.transform=planeMatrix(pose.door,620,0,width);
  trayPlane.style.opacity=String(Math.min(1,Math.abs(pose.door)/20));
  machine.dataset.loading="true";
}
function stopCassetteLoad() {
  cancelAnimationFrame(cassetteFrame);
  cassetteFrame=0;
  delete machine.dataset.loading;
  tapePlane.style.transform=doorPlane.style.transform=trayPlane.style.transform="";
}
function loadCassette() {
  const start=performance.now();
  projectTapeAt(0);
  function frame(now) {
    const elapsed=now-start;
    if(elapsed>=1500){stopCassetteLoad();return;}
    projectTapeAt(elapsed);
    cassetteFrame=requestAnimationFrame(frame);
  }
  cassetteFrame=requestAnimationFrame(frame);
}
new MutationObserver(()=>{
  const playing=deck.dataset.playing==="true";
  if(playing===wasPlaying)return;
  wasPlaying=playing;
  stopCassetteLoad();
  if(playing && !reduceMotion.matches)loadCassette();
}).observe(deck,{attributes:true,attributeFilter:["data-playing"]});
reduceMotion.addEventListener("change",stopCassetteLoad);
const views = ["play","edit"];
for(const view of views)document.getElementById("view-"+view).addEventListener("click",()=>{
  deck.dataset.view=view;
  parameters.hidden=view!=="edit";
  for(const mode of views)document.getElementById("view-"+mode).setAttribute("aria-pressed",String(mode===view));
});
// The engraved dial is a visual reading of the existing native slider.
for (const input of document.querySelectorAll(".controls input")) {
  const showDial = () => input.previousElementSibling.style.setProperty("--dial-turn", (input.valueAsNumber * 2.7 - 135) + "deg");
  const monitor = document.querySelector('[data-read="' + input.id + '"]');
  const update = () => {
    showDial();
    monitor.querySelector("dd").textContent = input.value + "%";
    monitor.querySelector("i").style.setProperty("--value", input.value + "%");
  };
  update();
  input.addEventListener("input", update);
}
