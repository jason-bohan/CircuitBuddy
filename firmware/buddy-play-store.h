/* SPDX-License-Identifier: MPL-2.0 */
/* BPK2 stores packed rows in stable preset-name order. Keep these slots fixed
 * even when browser or firmware catalog positions change. A new disk layout
 * needs a new version. The platform validates and commits A/B objects. */
static const char *const bp_store_names[BP_STORE_ROWS]={
    "Switchyard", "Plastic Meadow", "Night Perch", "Tin Rocket", "Red Lamp", "Mercury Coil",
    "Snapback", "Snowline", "Stiletto", "Gander", "Chiselled", "Crumb", "Downshaft",
    "Grindstone", "Knuckle", "Electric Current", "Ember Bass", "Gilt", "Night Rider",
    "Heavy Weather", "Heel Tap", "Notchline", "Cold Cut", "Low Ceiling", "Grass Court",
    "True North", "Nora", "Blunt", "Foam Glass", "Oxide Horn", "Fluted Tape", "Ribbon Strings",
    "Copper Coil", "Soft Landing", "Drift Hold", "Stance", "Tube Brass", "Beacon", "Crest",
    "Silver Thread", "Satin", "Keepsake", "Shortwave", "Crosswind", "Spore", "Bent Bell",
    "Leaf Keys", "Home Keys", "Quicksilver", "Ripple Keys", "Double Tap", "Promenade",
    "Soft Paws", "Worn Keys", "Footprints", "Clear Road", "Outline", "Pinlights", "Velvet Keys",
    "Greenhouse", "Fallow", "Apparition", "Canopy", "Bleepbox", "Windbreaker", "Bottle Pop",
    "Orbital Mouse", "Slipstream", "Wide Arc", "Fray", "Whistler", "Crushed Bits",
    "Crossbreeze", "Dry Strike", "Slate", "Canvas", "Spool", "Red Cap", "Needle Dust",
    "Odd Measure", "Frostlight"
};
static const char bp_store_magic[BP_STORE_HEADER]={'B','P','K','2'};
_Static_assert(sizeof bp_store_wire <= PLAT_STORE_MAX,"Buddy Play preset store exceeds one object");
static unsigned bp_store_dirty,bp_store_attempted;
static uint32_t bp_store_edit,bp_store_last;

static unsigned bp_store_slot(unsigned preset){
    if(preset>=BP_NAMES)return BP_STORE_ROWS;
    for(unsigned i=0;i<BP_STORE_ROWS;i++){
        const char *a=bp_names[preset],*b=bp_store_names[i];
        while(*a && *a==*b){a++;b++;}
        if(*a==*b)return i;
    }
    return BP_STORE_ROWS;
}
static void bp_store_init(void){
    bp_store_dirty=bp_store_attempted=0;bp_store_edit=bp_store_last=0;
    memset(bp_store_wire,0,sizeof bp_store_wire);
    int len=plat_store_load(OBJ_BUDDY_KNOBS,bp_store_wire,sizeof bp_store_wire);
    if(len!=(int)sizeof bp_store_wire || memcmp(bp_store_wire,bp_store_magic,BP_STORE_HEADER))
        memset(bp_store_wire,0,sizeof bp_store_wire);
    bp_load_knobs(BP_NAMES); /* default until a preset is resolved */
}
static void bp_store_mark(void){bp_store_dirty=1;bp_store_edit=plat_ms();}
static int bp_store_poll(void){
    uint32_t now=plat_ms();
    if(!bp_store_dirty || now-bp_store_edit<2000u ||
       (bp_store_attempted && now-bp_store_last<10000u))return 0;
    memcpy(bp_store_wire,bp_store_magic,BP_STORE_HEADER);
    bp_store_attempted=1;bp_store_last=now;
    if(plat_store_save(OBJ_BUDDY_KNOBS,bp_store_wire,sizeof bp_store_wire))return -1;
    bp_store_dirty=0;return 1;
}
