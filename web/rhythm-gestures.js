// Momentary panel input. Keep clicks from replaying a pointer/key action on release.
export function bindHeldButton(button,{press,release=()=>{}}){
  let held=null;
  function down(source,event){
    if(held!==null)return false;
    held=source;press(event);return true;
  }
  function up(source,cancelled=false){
    if(held!==source)return;
    held=null;release(cancelled);
  }
  const pointer=e=>"pointer:"+e.pointerId;
  const key=e=>e.key==="Enter"?"enter":e.key===" "?"space":null;
  button.style.touchAction="none";
  button.addEventListener("pointerdown",e=>{
    if(e.button===0&&held===null){
      button.setPointerCapture(e.pointerId);
      down(pointer(e),e);
    }
  });
  button.addEventListener("pointerup",e=>up(pointer(e)));
  for(const event of ["pointercancel","lostpointercapture"]){
    button.addEventListener(event,e=>up(pointer(e),true));
  }
  button.addEventListener("keydown",e=>{
    const source=key(e);if(!source)return;
    e.preventDefault();if(!e.repeat)down(source,e);
  });
  button.addEventListener("keyup",e=>{
    const source=key(e);if(!source)return;
    e.preventDefault();up(source);
  });
  button.addEventListener("blur",()=>{
    if(held==="enter"||held==="space")up(held,true);
  });
  button.addEventListener("click",e=>{
    // Assistive activation can emit a click with no pointer or keyboard events.
    if(e.detail===0&&down("activation",e))up("activation");
  });
  return ()=>{if(held!==null)up(held,true);};
}
