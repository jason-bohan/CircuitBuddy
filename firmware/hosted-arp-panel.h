/* SPDX-License-Identifier: MPL-2.0 */
/* Isolated LCD/controller for the Rhythm's native arpeggiator, bridge 112 v1.
 * Read on open; write exactly one field; draw only what the Rhythm confirms.
 * The caller owns focus, closing on pack or lane change, and consumes revision
 * for redraw. This controller does not generate notes or alter local arp. */
enum { HAP_PLAY, HAP_ORDER, HAP_RATE, HAP_OCTAVES, HAP_GATE, HAP_LATCH, HAP_FIELDS };
enum { HAP_UNKNOWN, HAP_READY, HAP_READONLY };
struct hosted_arp_panel {
    uint32_t session, serial, started, revision;
    uint8_t open, slot, field, state, pending, op, tag[4], config[5];
};
static const uint8_t hap_limit[5]={3,4,5,2,3};

static int hosted_arp_panel_close(struct hosted_arp_panel *p){
    if(!p->open)return 0;
    p->open=p->pending=0;p->state=HAP_UNKNOWN;p->revision++;
    return 1;
}
static int hap_request(struct hosted_arp_panel *p,unsigned op,unsigned field,unsigned value,uint32_t now){
    if(p->pending)return 0;
    p->serial=(p->serial+1u)&0x0fffffffu;
    if(!p->serial)p->serial=1;
    for(unsigned i=0;i<4;i++)p->tag[i]=(p->serial>>(7*i))&127u;
    uint8_t m[]={240,125,67,66,112,op,1,p->slot,8,p->tag[0],p->tag[1],p->tag[2],p->tag[3],field,value,247};
    if(!op)m[13]=247;
    p->started=now;p->op=op;
    const unsigned n=op?sizeof m:14u;
    p->pending=plat_sysex_room()>=n && plat_sysex_send(m,n)>=0;
    if(!p->pending)p->state=HAP_UNKNOWN;
    p->revision++;
    return p->pending;
}
static int hosted_arp_panel_open(struct hosted_arp_panel *p,unsigned slot,uint32_t session,uint32_t now){
    if(slot<2 || slot>7 || !session)return 0;
    if(p->open && p->slot==slot && p->session==session)return 1;
    p->open=1;p->slot=slot;p->session=session;p->pending=0;p->field=HAP_PLAY;p->state=HAP_UNKNOWN;
    hap_request(p,0,0,0,now);
    return 1;
}
static int hosted_arp_panel_tick(struct hosted_arp_panel *p,uint32_t session,uint32_t now){
    if(!p->open)return 0;
    if(session!=p->session)return hosted_arp_panel_close(p);
    if(!p->pending || (uint32_t)(now-p->started)<1900u)return 0;
    p->pending=0;p->state=HAP_UNKNOWN;p->revision++;
    return 1;
}
static int hosted_arp_panel_reply(struct hosted_arp_panel *p,const uint8_t *m,unsigned n,uint32_t session){
    if(!p->open || session!=p->session || !p->pending || (n!=13 && n!=18) ||
       m[0]!=125 || m[1]!=67 || m[2]!=66 || m[3]!=112 || m[4]!=p->op ||
       m[5]!=1 || m[6]!=p->slot || m[7]!=8 || memcmp(m+8,p->tag,4))return 0;
    unsigned state=m[12];
    if(n==13){if(state!=HAP_UNKNOWN)return 0;}
    else{
        if(state!=HAP_READY && state!=HAP_READONLY)return 0;
        for(unsigned i=0;i<5;i++)if(m[13+i]>hap_limit[i])return 0;
        memcpy(p->config,m+13,5);
    }
    p->pending=0;p->state=state;p->revision++;
    return 1;
}
static int hosted_arp_panel_select(struct hosted_arp_panel *p,int delta){
    if(!p->open || !delta)return 0;
    int next=((int)p->field+delta%HAP_FIELDS+HAP_FIELDS)%HAP_FIELDS;
    if(next==p->field)return 0;
    p->field=next;p->revision++;
    return 1;
}
static int hosted_arp_panel_turn(struct hosted_arp_panel *p,int delta,uint32_t now){
    if(!p->open || p->pending || p->state!=HAP_READY || !delta)return 0;
    unsigned field=p->field,value;
    if(field==HAP_PLAY || field==HAP_LATCH){
        unsigned bit=field==HAP_PLAY?1u:2u;
        field=0;value=delta>0?p->config[0]|bit:p->config[0]&~bit;
    }else{
        delta=delta< -5?-5:delta>5?5:delta;
        value=cb_bound((int)p->config[field]+delta,hap_limit[field]);
    }
    if(value==p->config[field])return 0;
    return hap_request(p,1,field,value,now);
}
static const char *hosted_arp_panel_value(const struct hosted_arp_panel *p,unsigned field){
    static const char *const mode[]={"Up","Down","Up / down","Random","As played"};
    static const char *const rate[]={"1/4","1/8","1/8T","1/16","1/16T","1/32"};
    static const char *const oct[]={"1","2","3"},*const gate[]={"25%","50%","75%","100%"};
    if(p->state==HAP_UNKNOWN)return "--";
    switch(field){
    case HAP_PLAY:return p->config[0]&1u?"On":"Off";
    case HAP_ORDER:return mode[p->config[1]];
    case HAP_RATE:return rate[p->config[2]];
    case HAP_OCTAVES:return oct[p->config[3]];
    case HAP_GATE:return gate[p->config[4]];
    case HAP_LATCH:return p->config[0]&2u?"On":"Off";
    default:return "--";
    }
}

static void hosted_arp_panel_draw(const struct hosted_arp_panel *p,const char *engine){
    if(!p->open)return;
    static const char *const label[]={"ARP","ORDER","RATE","OCTAVES","GATE","LATCH"};
    lcd_fill(0,0,240,240,C_BLACK);
    panel_header("RHYTHM","NATIVE ARP",P_SKY,"TRACK 8");
    panel_title("Arpeggiator",engine);
    panel_stage(131);
    for(unsigned i=0;i<HAP_FIELDS;i++){
        int x=4+(i%2)*110,y=3+(i/2)*42;
        unsigned selected=i==p->field;
        panel_frame(x,y,106,38,selected?P_SKY:P_RULE);
        if(selected)cv_rect(x+1,y+1,104,36,panel_mix(P_STAGE,P_SKY,26));
        cv_text(x+7,y+4,&FONT_T,label[i],selected?P_SKY:P_GRAY);
        cv_text(x+7,y+15,&FONT_B,hosted_arp_panel_value(p,i),p->state==HAP_UNKNOWN?P_GRAY:P_TEXT);
    }
    cv_blit(8,52);
    const char *status=p->pending?(p->op?"Checking edit…":"Reading Rhythm…"):
        p->state==HAP_READONLY?"Read only":p->state==HAP_READY?"Rhythm controls note timing":"Rhythm status unavailable";
    draw_text_box(8,187,224,&FONT_XS,status,p->state==HAP_READY?P_MINT:P_GRAY,0);
    panel_keys(PK("SELECT","Field",P_SKY),p->state==HAP_READY?PK("K1","Change",P_SKY):PN,PK("ARP","Back",0));
}
