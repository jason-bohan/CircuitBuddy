/* Primary-lane WTS two-voice detune. One packed UI-to-DSP control word. */
#define WU_ENABLED (1u<<14)
#define WU_DEFAULT (64u|(127u<<7)|(12u<<15)|(127u<<20))
#define WU_LIMIT 8u
static volatile uint32_t wu_control=WU_DEFAULT;
static float wu_mix,wu_width,wu_trim=1.f;
static int wu_delta(int n,int hi){return n<0?0:n>hi?hi:n;}
static unsigned wu_set(uint32_t p,int mix,int width,int cents,int trim){
    return (p&WU_ENABLED)|wu_delta((int)(p&127u)+mix,127)|
        (wu_delta((int)((p>>7)&127u)+width,127)<<7)|
        (wu_delta((int)((p>>15)&31u)+cents,24)<<15)|
        (wu_delta((int)((p>>20)&127u)+trim,127)<<20);
}
static unsigned wu_count;
static volatile unsigned wu_meter;

struct wu_voice { float left,right; unsigned owner; };
static struct wu_voice wu_voices[WU_LIMIT];
static uint8_t wu_map[75];

static void wu_block(const uint8_t *active,unsigned count,const float *dry_phase,unsigned wanted,unsigned limit){
    if(limit>WU_LIMIT)limit=WU_LIMIT;
    if(!wanted && wu_mix==0.f && wu_count==0)return;
    memset(wu_map,0,sizeof wu_map);
    /* Keep an owned voice through its WTS release; never reassign its phase to
       another sustained note. If the budget shrinks, yield optional pairs in stable
       slot order. Pitches without a pair keep their original dry path. */
    uint8_t present[75]={0};
    for(unsigned i=0;i<count;i++)present[active[i]]=1;
    wu_count=0;
    for(unsigned v=0;v<WU_LIMIT;v++){
        struct wu_voice *s=&wu_voices[v];
        if(s->owner && (!present[s->owner-1] || wu_count>=limit || (!wanted && wu_mix==0.f)))s->owner=0;
        if(s->owner){wu_map[s->owner-1]=v+1;wu_count++;}
    }
    if(!wanted)return;
    for(unsigned i=0;i<count && wu_count<limit;i++){
        unsigned p=active[i];
        if(wu_map[p])continue;
        unsigned v=0;while(wu_voices[v].owner)v++;
        wu_voices[v]=(struct wu_voice){dry_phase[p],dry_phase[p],p+1};
        wu_map[p]=v+1;wu_count++;
    }
}
static float wu_phase(float phase,float inc){
    const float next=phase+inc;
    return next>=128.f?next-128.f:next;
}
