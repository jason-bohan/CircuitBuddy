// Bench-only alternative reader. Each row is a genuine guest inventory reply.
const header=[240,0,32,41,0,96,16];
let tag=142;
export async function inventoryCatalogue({input,output},permit){
  await input.open();
  const nonce=++tag%16384;
  const pair=[nonce>>7,nonce&127];
  const query=async (op,index)=>{
    if(!permit())throw Error("Stop interval ended");
    return new Promise((resolve,reject)=>{
      const finish=(fail, result)=>{clearTimeout(t);input.removeEventListener("midimessage",receive);fail?reject(fail):resolve(result);};
      function receive({data:d}) {
        if(!permit())return finish(Error("Stop interval ended"));
        if(!header.every((b,i)=>d[i]===b)||d[7]!==op||d[9]!==pair[0]||d[10]!==pair[1])return;
        if (d.length!==(op===17?15:208)||d.at(-1)!==247||d.slice(1,-1).some(v=>v>127)||d[8]>4||d[11]>3||d[12]||d[13]>64||
            (op===18&&(d[14]!==index||d.slice(15,-1).some(v=>v>15))))
          return finish(Error("Invalid or incomplete inventory"));
        return finish(null,d);
      }
      const t=setTimeout(()=>finish(Error("No inventory reply")),2000);
      input.addEventListener("midimessage",receive);
      try{output.send([...header,op,...pair,...(index===undefined?[]:[index]),247]);}
      catch(e){finish(e);}
    });
  };
  const start=await query(17);
  if(start[8]!==0||start[11]!==1)throw Error("Rhythm could not start inventory");
  const rows=[];
  for(let idx=0;idx<=64;idx++){
    let d;
    for(let polls=0;polls<8;polls++){
      d=await query(18,idx);
      if(d[8]!==1||d[11]!==1)break;
    }
    if(d[8]===3&&d[11]===2&&d[13]===idx)return rows;
    if(d[8]!==0||d[11]!==1||d[13]!==idx+1)throw Error("Inventory did not finish");
    const row=Array.from({length:96},(_,i)=>(d[15+i*2]<<4)|d[16+i*2]);
    if(row[0]===2||row[0]===3)continue;
    if(row[0]!==1||row[1]<1||row[1]>31||row[2]!==row[1]+1||(row[3]!==1&&row[3]!==9))throw Error("Pack mapping not verified");
    const chars=row.slice(8,32);
    const z=chars.indexOf(0);
    const name=chars.slice(0,z===-1?24:z);
    if(!name.length||name.some(v=>v<32||v>126)||(z>=0&&chars.slice(z).some(v=>v)))throw Error("Invalid pack name");
    rows.push({id:row[1],name:String.fromCharCode(...name)});
  }
  throw Error("Inventory limit");
}
