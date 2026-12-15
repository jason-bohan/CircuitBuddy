// The perforations stay fixed while the colored surfaces behind them respond to pitch.
const screens=new WeakMap();
let nextId=0;
const noteNames=["C","C♯","D","E♭","E","F","F♯","G","A♭","A","B♭","B"];
const noteName=p=>noteNames[p%12]+(Math.floor(p/12)-1);

function build(svg){
  const id="buddy-field-"+nextId++;
  svg.setAttribute("viewBox","0 0 240 240");
  svg.innerHTML=`<g data-buddy-play="" font-family="system-ui,sans-serif">
    <defs>
      <pattern id="${id}-dots" width="3.8" height="3.8" patternUnits="userSpaceOnUse">
        <circle cx="1.9" cy="1.9" r="1.18" fill="white"/>
      </pattern>
      <mask id="${id}-mask" maskUnits="userSpaceOnUse" x="12" y="70" width="216" height="104">
        <rect x="12" y="70" width="216" height="104" fill="url(#${id}-dots)"/>
      </mask>
      <linearGradient id="${id}-rear" x2="1" y2=".3" gradientUnits="objectBoundingBox">
        <stop stop-color="#bf87f8"/><stop offset=".45" stop-color="#689ce9"/><stop offset="1" stop-color="#d0a5ff"/>
      </linearGradient>
      <linearGradient id="${id}-front" x2="1" y2=".45">
        <stop stop-color="#4295ac"/><stop offset=".49" stop-color="#8affd9"/><stop offset="1" stop-color="#6993db"/>
      </linearGradient>
    </defs>
    <rect width="240" height="240" fill="#10141d"/>
    <rect width="240" height="24" fill="#233539"/>
    <g fill="#a9ebd6" font-size="10" font-weight="700" letter-spacing="1.3">
      <text x="12" y="16">BUDDY PLAY</text><text x="228" y="16" text-anchor="end" data-status=""/>
    </g>
    <text x="12" y="52" fill="#eff7f5" font-weight="650" font-size="23">Pressure Bloom</text>
    <rect x="11" y="67" width="218" height="110" rx="4" fill="#090e17" stroke="#34404e"/>
    <g mask="url(#${id}-mask)">
      <rect x="12" y="67" width="216" height="110" fill="#324050"/>
      <path data-layer="" fill="url(#${id}-rear)" d="M5 151Q23 129 37 133T65 118Q86 92 103 111T133 116Q153 114 177 93T211 103Q223 110 235 101V184H5Z"/>
      <path data-layer="" fill="#cc89b7" d="M5 162Q23 157 38 143T70 142Q92 153 113 129T151 125Q171 141 193 124T235 124V184H5Z"/>
      <path data-layer="" fill="url(#${id}-front)" d="M5 159Q27 149 46 154T83 147Q103 131 119 142T147 149Q162 141 180 143T213 147Q224 148 235 139V184H5Z"/>
    </g>
    <text x="13" y="196" fill="#a1b5c5" font-size="9" letter-spacing="1.2">NOTES</text>
    <text x="12" y="216" fill="#ecf4f3" font-weight="600" font-size="14" data-pitches=""/>
    <g data-steps=""/></g>`;
  const root=svg.firstElementChild,steps=root.querySelector("[data-steps]");
  for(let i=0;i<16;i++){
    const mark=document.createElementNS(svg.namespaceURI,"rect");
    for(const [k,v] of Object.entries({x:12+i*13.6,y:228,width:10.8,height:3,rx:1}))mark.setAttribute(k,v);
    steps.append(mark);
  }
  const layers=[...root.querySelectorAll("[data-layer]")];
  if(!matchMedia("(prefers-reduced-motion: reduce)").matches)
    layers.forEach(layer=>layer.style.transition="transform 180ms ease-out");
  const screen={root,layers,marks:[...steps.children],label:root.querySelector("[data-pitches]"),status:root.querySelector("[data-status]")};
  screens.set(svg,screen);return screen;
}

export function drawBuddyPlay(svg,{notes,step,status}){
  let screen=screens.get(svg);
  if(!screen||screen.root.parentNode!==svg)screen=build(svg);
  screen.status.textContent=status;
  screen.label.textContent=notes.length?notes.slice(0,6).map(noteName).join("   ")+(notes.length>6?"  +"+(notes.length-6):""):"—";
  screen.layers.forEach((layer,i)=>{
    const energy=notes.reduce((sum,p)=>sum+1/(1+Math.abs(p-(48+12*i))/8),0);
    layer.style.transform="translateY("+(-Math.min(24,energy*10)).toFixed(1)+"px)";
  });
  screen.marks.forEach((mark,i)=>mark.setAttribute("fill",i===step?"#a4f3d9":i%4===0?"#718493":"#3a4757"));
}
