// 240 x 240, one update per step. This is timing, not an audio level meter.
const polar=(r,i)=>[120+r*Math.sin(i*Math.PI/8),119-r*Math.cos(i*Math.PI/8)].map(n=>n.toFixed(1)).join(",");
const ink=["#ffc48c","#8de3cc","#8de3cc","#8de3cc"];
const two=n=>String(n).padStart(2,"0");
export function beatScreen({step,playing}){
  const beat=Math.floor(step/4)%4,bar=1+Math.floor(step/16),division=step%16;
  const accent=playing?ink[beat]:"#adb6c5";
  let art='<rect width="240" height="240" fill="#111a24"/>'+
    '<path d="M19,30H221 M19,211H221" stroke="#354653"/>'+
    '<text x="20" y="22" fill="#a7bac3" font-size="9" letter-spacing="2">VISUALIZER</text>'+
    '<text x="220" y="22" text-anchor="end" fill="'+accent+'" font-size="9" letter-spacing="1">'+(playing?"CLOCK":"PAUSED")+'</text>';
  for(let i=0;i<4;i++){
    const a=4*i-1.75,b=a+3.5;
    art+='<path d="M'+polar(72,a)+' A72 72 0 0 1 '+polar(72,b)+'" fill="none" stroke="'+
      (i===beat?accent:"#2d414e")+'" stroke-width="'+(i===beat?9:4)+'" stroke-linecap="round"/>';
  }
  for(let i=0;i<16;i++){
    art+='<path d="M'+polar(i%4===0?80:84,i)+' L'+polar(90,i)+'" stroke="'+
      (i===division?accent:"#506372")+'" stroke-width="'+(i===division?3:1.5)+'"/>';
  }
  return '<g data-beat="'+(beat+1)+'" font-family="monospace">'+art+
    '<text x="120" y="130" text-anchor="middle" fill="'+accent+'" font-size="60" font-weight="700">'+(beat+1)+'</text>'+
    '<text x="120" y="153" text-anchor="middle" fill="#a7bac3" font-size="12" letter-spacing="3">BEAT</text>'+
    '<text x="20" y="226" fill="#d9e4eb" font-size="11">BAR '+two(bar)+'</text>'+
    '<text x="220" y="226" text-anchor="end" fill="#a7bac3" font-size="9">STEP '+two(1+division)+'/16</text></g>';
}
