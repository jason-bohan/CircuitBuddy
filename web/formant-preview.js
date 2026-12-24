// Formant preview page (web/formant-preview.html): simulator frames, preset picker, K1/K2 and Ghost motion.
const get=id=>document.getElementById(id);
const context=get("lcd").getContext("2d");
const base="formant-preview-assets/";
async function image([name,width,height]){
  const bitmap=new Image();
  bitmap.src=base+name+".png";
  await bitmap.decode();
  if(bitmap.naturalWidth!==width || bitmap.naturalHeight!==height)throw Error("Unexpected frame dimensions");
  return bitmap;
}
try {
  const response=await fetch(base+"presets.json");
  if(!response.ok)throw Error();
  const names=await response.json();
  const styleResponse=await fetch(base+"styles.json");
  if(!styleResponse.ok)throw Error("Missing preset artwork");
  const {styles,sprites,cast}=await styleResponse.json();
  if(!Array.isArray(styles) || styles.length!==16 || styles.some(row=>!Array.isArray(row) ||
    row.length!==3 || row.some((v,i)=>!Number.isInteger(v) || v<0 || v>[127,3,255][i]))){
    throw Error("Invalid preset artwork");
  }
  if(!Array.isArray(sprites) || sprites.length!==16 || sprites.some(icon=>!Array.isArray(icon) ||
    icon.length!==10 || icon.some(row=>typeof row!=="string" || !/^[.#o+M]{11}$/.test(row)))){
    throw Error("Invalid preset characters");
  }
  if(!Array.isArray(names) || names.length!==16 || names.some(name=>typeof name!=="string" || !name.trim())){
    throw Error("Invalid preset list");
  }
  if(!Array.isArray(cast) || cast.length!==16 || new Set(cast.map(row=>row?.[0])).size!==16 ||
    cast.some(row=>!Array.isArray(row) || row.length!==3 ||
    row.some((v,i)=>!Number.isInteger(v) || v<0 || v>[15,8,2][i]))){
    throw Error("Invalid preset scenes");
  }
  const [screen,title,stage,vowel,attack]=await Promise.all([
    ["screen",240,240], ["title",16*240,31], ["stage",16*224,8*102],
    ["vowel",16*112,8*45], ["attack",16*120,8*45],
  ].map(image));
  for(const [index,name] of names.entries())get("preset").add(new Option(name,index));
  function tile(atlas,value,x,y,w,h){
    context.drawImage(atlas,(value%16)*w,Math.floor(value/16)*h,w,h,x,y,w,h);
  }
  const accent=["#d4b7fa","#87d5fb","#f0c878","#86e3c1"];
  function character(icon,x,y,size,morph,color){
    sprites[icon].forEach((row,j)=>[...row].forEach((p,i)=>{
      const px=8+x+i*size,py=50+y+j*size;
      if(p===".")return;
      context.fillStyle=p==="+"?"#f0f4f6":p==="o"||p==="M"?"#0a1117":color;
      if(p==="M")context.fillRect(px-size,py,3*size,1+Math.floor((127-morph)*size/127));
      else context.fillRect(px,py,size,size);
    }));
  }
  const stageInk="#0a1117",rule="#27363d";
  const motionPreference=matchMedia("(prefers-reduced-motion: reduce)");
  const highlight=(color,p)=>{
    const rgb=[10,17,23].map((bg,i)=>Math.round(bg+(parseInt(color.slice(1+i*2,3+i*2),16)-bg)*p/100));
    return "#"+rgb.map(v=>v.toString(16).padStart(2,"0")).join("");
  };
  const stageRect=(color,x,y,w,h)=>{context.fillStyle=color;context.fillRect(8+x,50+y,w,h);};

  function theater(preset,morph,ms){
    stageRect(stageInk,0,0,224,73);
    stageRect("#18242b",16,71,185,1);
    for(let x=20;x<=204;x+=23)stageRect(rule,x,70,1,3);
    const [icon,layout,detail]=cast[preset];
    if(layout===6){
      const focus=Math.floor((4*morph+63)/127);
      const colors=[accent[3],accent[1],accent[0],accent[2],"#f996a6"], heights=[30,25,19,24,27];
      for(let i=0;i<5;i++){
        const x=18+47*i,selected=i===focus,y=heights[i]-(selected?7:0);
        const hue=highlight(colors[i],selected?100:Math.abs(focus-i)===1?72:58);
        stageRect(highlight(hue,12),x-17,y-3,34,33);
        character(0,x-16,y,3,selected?morph:127,hue);
        stageRect(selected?hue:rule,x-10,65,20,selected?3:1);
      }
      return;
    }
    const hue=accent[styles[preset][1]],shade=highlight(hue,39);
    const move=Math.trunc((morph-64)/5);
    let x=79,y=4,size=6;
    if(layout===0){
      for(let i=0;i<3;i++){
        const selected=i===Math.floor(morph*3/128),scale=selected?5:4;
        character(icon,30+62*i+(5-scale)*5,selected?9:21,scale,morph,highlight(hue,selected?100:65));
        stageRect(selected?hue:shade,42+62*i,62,30,detail?3:1);
      }
      return;
    }
    if(layout===1 || layout===2){
      for(let i=0;i<5;i++){
        const w=layout===1?164-26*i:40+26*i;
        stageRect(shade,(224-w)/2,12+i*11,w,1);
      }
      if(detail){stageRect("#f0f4f6",55,15,3,3);stageRect("#f0f4f6",169,21,3,3);}
    }else if(layout===3){
      for(let i=0;i<6;i++){
        const cx=43+23*i;
        stageRect(shade,detail?202-cx:cx,7+i*10,18+i,2);
      }
      x+=detail?-move:move;
    }else if(layout===4){
      for(let i=0;i<8;i++){
        const h=4+(morph+11*i+7*detail)%35;
        stageRect(shade,13+5*i,61-h,3,h);
        stageRect(hue,209-5*i,61-Math.floor(h/2),3,Math.floor(h/2));
      }
    }else if(layout===5){
      for(let i=0;i<4;i++){
        const off=Math.round(morph*45/127);
        stageRect(shade,17,11+13*i,49,1);stageRect(shade,158,11+13*i,49,1);
        stageRect(hue,17+off,10+13*i,4,3);stageRect(hue,203-off,10+13*i,4,3);
      }
      if(detail===2){x=73;y=2;size=7;}
    }else if(layout===7){
      const phase=ms*2*Math.PI/3300;
      x+=move+Math.round(23*Math.sin(phase));y=9+Math.round(4*Math.sin(phase*2));
      stageRect(highlight(hue,49),x-23,y+25,13,2);
      stageRect(highlight(hue,35),x-14,y+37,8,1);
      stageRect("#f0f4f6",x+73,y+9,3,3);
      stageRect(shade,41,16,2,2);stageRect(shade,179,55,2,2);
    }else if(layout===8){
      for(let i=0;i<6;i++){
        const yy=15+8*i;
        stageRect(shade,19,yy,186,1);
        stageRect(hue,22+Math.round(173*morph/127),yy-1,3,3);
      }
      x+=move;
    }
    character(icon,x,y,size,morph,hue);
  }
  function drawStage(preset,morph,ms=0){
    theater(preset,morph,ms);
    context.drawImage(stage,(morph%16)*224,Math.floor(morph/16)*102+73,224,29,8,123,224,29);
  }
  let timer=0,started=0;
  function syncMotion(){
    const move=+get("preset").value===13 && get("motion").checked && !motionPreference.matches;
    if(!move && timer){clearInterval(timer);timer=0;}
    if(move && !timer){
      started=performance.now();
      timer=setInterval(()=>{
        if(!document.hidden)theater(13,+get("morph").value,performance.now()-started);
      },67);
    }
  }
  function draw(){
    const preset=+get("preset").value,morph=+get("morph").value,a=+get("attack").value;
    context.drawImage(screen,0,0);tile(title,preset,0,19,240,31);syncMotion();
    drawStage(preset,morph,timer?performance.now()-started:0);
    tile(vowel,morph,8,156,112,45);tile(attack,a,120,156,120,45);
    get("lcd").setAttribute("aria-label",get("preset").selectedOptions[0].text+", vowel "+morph+", attack "+a);
  }
  draw();
  get("controls").addEventListener("input",draw);
  motionPreference.addEventListener("change",draw);
  get("controls").disabled=false;
  get("message").textContent="";
}catch{get("message").textContent="The simulator frames could not be loaded. Reload the preview to retry.";}
