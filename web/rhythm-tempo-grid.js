// Rhythm's BPM display uses two columns for hundreds, three each for tens
// and units. The separated colours keep adjacent compact glyphs legible.
const digits=[
 ["111","101","101","111"],["010","110","010","111"],["111","001","110","111"],
 ["111","011","001","111"],["101","111","001","001"],["111","110","001","111"],
 ["111","110","101","111"],["111","001","010","010"],["111","111","101","111"],
 ["111","101","111","001"]
];
const hundreds=[["00","00","00","00"],["01","11","01","01"],["11","01","10","11"]];
export function tempoGrid(bpm){
 if(!Number.isInteger(bpm)||bpm<40||bpm>240)throw new RangeError("Tempo must be 40–240 BPM");
 const h=hundreds[Math.floor(bpm/100)],t=digits[Math.floor(bpm/10)%10],u=digits[bpm%10];
 return Array.from({length:32},(_,index)=>{
   const row=index>>3,col=index%8;
   if(col<2)return h[row][col]==="1"?"blue":"off";
   if(col<5)return t[row][col-2]==="1"?"white":"off";
   return u[row][col-5]==="1"?"blue":"off";
 });
}
