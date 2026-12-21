/* SPDX-License-Identifier: MPL-2.0 */
/* Buddy Play remembers settings by catalog name. Version 1 holds "BPK1"
 * followed by edited rows: 18 bytes of zero-padded name and 18 knob bytes.
 * plat_store_save owns the two-sector commit, validation and readback. */
enum { BP_STORE_NAME=18, BP_STORE_ROW=BP_STORE_NAME+BPK_COUNT, BP_STORE_PREFIX=4 };
static const char bp_store_magic[BP_STORE_PREFIX]={'B','P','K','1'};
static uint8_t bp_store_wire[BP_STORE_PREFIX+BP_STORE_ROW*BP_NAMES] PLAT_POOL;
_Static_assert(sizeof bp_store_wire <= PLAT_STORE_MAX,"Buddy Play preset store exceeds one object");
static unsigned bp_store_dirty,bp_store_attempted;
static uint32_t bp_store_edit,bp_store_last;

static int bp_store_decode(unsigned len){
    if(len<BP_STORE_PREFIX || len>sizeof bp_store_wire ||
       (len-BP_STORE_PREFIX)%BP_STORE_ROW || memcmp(bp_store_wire,bp_store_magic,BP_STORE_PREFIX))return 0;
    for(unsigned off=BP_STORE_PREFIX;off<len;off+=BP_STORE_ROW){
        const uint8_t *name=bp_store_wire+off,*knobs=name+BP_STORE_NAME;
        unsigned n=0;
        while(n<BP_STORE_NAME && name[n]>=32 && name[n]<=126)n++;
        if(!n || n==BP_STORE_NAME)return 0;
        for(unsigned i=n;i<BP_STORE_NAME;i++)if(name[i])return 0;
        for(unsigned i=0;i<BPK_COUNT;i++)if(knobs[i]>127)return 0;
        for(unsigned i=0;i<BP_NAMES;i++)if(strlen(bp_names[i])==n && !memcmp(name,bp_names[i],n)){
            if(bp_settings[i].valid)return 0;
            memcpy(bp_settings[i].knobs,knobs,BPK_COUNT);bp_settings[i].valid=1;
            break;
        }
    }
    return 1;
}
static void bp_store_init(void){
    bp_store_dirty=bp_store_attempted=0;bp_store_edit=bp_store_last=0;
    memset(bp_settings,0,sizeof bp_settings);
    bp_load_knobs(BP_NAMES); /* default until a preset is resolved */
    int len=plat_store_load(OBJ_BUDDY_KNOBS,bp_store_wire,sizeof bp_store_wire);
    if(len>=0 && !bp_store_decode((unsigned)len))memset(bp_settings,0,sizeof bp_settings);
}
static void bp_store_mark(void){bp_store_dirty=1;bp_store_edit=plat_ms();}
static int bp_store_poll(void){
    uint32_t now=plat_ms();
    if(!bp_store_dirty || now-bp_store_edit<2000u ||
       (bp_store_attempted && now-bp_store_last<10000u))return 0;
    unsigned at=BP_STORE_PREFIX;
    memcpy(bp_store_wire,bp_store_magic,at);
    for(unsigned i=0;i<BP_NAMES;i++)if(bp_settings[i].valid){
        unsigned n=(unsigned)strlen(bp_names[i]);
        if(n>=BP_STORE_NAME)return 0; /* a future longer alias needs a new format */
        memset(bp_store_wire+at,0,BP_STORE_NAME);
        memcpy(bp_store_wire+at,bp_names[i],n);
        memcpy(bp_store_wire+at+BP_STORE_NAME,bp_settings[i].knobs,BPK_COUNT);
        at+=BP_STORE_ROW;
    }
    bp_store_attempted=1;bp_store_last=now;
    if(plat_store_save(OBJ_BUDDY_KNOBS,bp_store_wire,at))return -1;
    bp_store_dirty=0;return 1;
}
