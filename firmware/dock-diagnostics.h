/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_DOCK_DIAGNOSTICS_H
#define CB_DOCK_DIAGNOSTICS_H
/* Opt-in, main-loop-only diagnostic tap. No project/sample payloads, no
 * storage, MIDI injection or waits. TX means submitted to the BSP, not an
 * acknowledgement from the Rhythm. The newest events win when full. */
enum { DD_RX=1, DD_TX, DD_LINK, DD_PROJECT, DD_BUDDY, DD_FILE, DD_BEGIN,
       DD_END, DD_FAIL, DD_FILE_TX, DD_FILE_RX };
/* Three Blunt lane changes 30 ms apart can queue over 40 events during
 * preset lookup. Absorb that burst without increasing BLE send frequency. */
enum { DD_CAP=64, DD_BATCH=4, DD_TTL=4500 };
struct dock_diag_event { uint32_t ms; uint8_t kind,a,b,c; };
static struct {
    struct dock_diag_event ring[DD_CAP];
    uint32_t heard,last_send,seen[4];
    uint16_t session,frame,lost;
    uint8_t enabled,host,first,count;
} dock_diag;
static void dock_diag_stop(void){
    dock_diag.enabled=0;dock_diag.first=dock_diag.count=0;
}
static void dock_diag_start(void){
    uint32_t now=plat_ms();
    if(!dock_diag.enabled || now-dock_diag.heard>DD_TTL){
        dock_diag_stop();
        dock_diag.session=(dock_diag.session+1)&0x3fff;
        dock_diag.frame=dock_diag.lost=0;
        dock_diag.last_send=now-100;
        for(unsigned i=0;i<4;i++)dock_diag.seen[i]=~0u;
        dock_diag.enabled=1;
    }
    dock_diag.heard=now;
}
static void dock_diag_event(unsigned kind,unsigned a,unsigned b,unsigned c){
    if(!dock_diag.enabled)return;
    uint32_t now=plat_ms();
    if(now-dock_diag.heard>DD_TTL){dock_diag_stop();return;}
    if(dock_diag.count==DD_CAP){
        dock_diag.first=(dock_diag.first+1)%DD_CAP;
        if(dock_diag.lost<0x3fff)dock_diag.lost++;
        dock_diag.count--;
    }
    unsigned i=(dock_diag.first+dock_diag.count)%DD_CAP;
    dock_diag.ring[i]=(struct dock_diag_event){now,kind,a,b,c};
    dock_diag.count++;
}
static void dock_diag_state(unsigned i,unsigned kind,unsigned a,unsigned b,unsigned c){
    if(!dock_diag.enabled)return;
    uint32_t key=(a&255)|((b&255)<<8)|((c&255)<<16);
    if(dock_diag.seen[i]!=key){dock_diag.seen[i]=key;dock_diag_event(kind,a,b,c);}
}
static void dock_diag_midi(uint32_t pkt,unsigned kind){
    if(!dock_diag.enabled || !dock_diag.host || (pkt&0xf0))return;
    unsigned cin=pkt&15,s=(pkt>>8)&255,a=(pkt>>16)&127,b=(pkt>>24)&127;
    /* Never record song SysEx bodies or busy clock ticks. Keep voice lane
       beacons, CCs, note edges, program changes and realtime transitions. */
    if(cin>=8 && cin<=14 && (s>>4)==cin){
        /* The host's normal voice envelopes and macro fanout may submit
           hundreds of CCs/s. Keep route/sample/mode/panic CCs, but omit
           outgoing continuous parameter/envelope automation (including Level).
           The existing BUDDY view carries the live knob values. */
        if(kind==DD_TX && cin==11 && a!=8 && a!=12 && a!=15 && a!=16 && a!=120 && a!=123)return;
        if(cin==12 || cin==13)b=0;
        dock_diag_event(kind,s,a,b);
    }else if(cin==15 && (s==250 || s==251 || s==252))dock_diag_event(kind,s,0,0);
}
static void dock_diag_send(uint32_t pkt,uint32_t to){
    if(to&TO_USB)dock_diag_midi(pkt,DD_TX);
    plat_midi_send(pkt,to);
}
/* Wire: session u14, frame u14, dropped u14, count, then count x
 * (millisecond u32 in 5 x 7-bit, kind, high-bit mask, low 7 bits a/b/c).
 * Consume only after the existing display queue accepted the whole message. */
static unsigned dock_diag_payload(uint8_t *p,unsigned n){
    if(n>dock_diag.count)n=dock_diag.count;
    if(n>DD_BATCH)n=DD_BATCH;
    p[0]=dock_diag.session&127;p[1]=dock_diag.session>>7;
    p[2]=dock_diag.frame&127;p[3]=dock_diag.frame>>7;
    p[4]=dock_diag.lost&127;p[5]=dock_diag.lost>>7;p[6]=n;
    for(unsigned i=0;i<n;i++){
        struct dock_diag_event e=dock_diag.ring[(dock_diag.first+i)%DD_CAP];
        uint8_t *q=p+7+10*i;
        for(unsigned j=0;j<5;j++)q[j]=(e.ms>>(7*j))&127;
        q[5]=e.kind;q[6]=(e.a>>7)|((e.b>>7)<<1)|((e.c>>7)<<2);
        q[7]=e.a&127;q[8]=e.b&127;q[9]=e.c&127;
    }
    return 7+10*n;
}
static void dock_diag_sent(unsigned n,uint32_t now){
    dock_diag.first=(dock_diag.first+n)%DD_CAP;dock_diag.count-=n;
    dock_diag.frame=(dock_diag.frame+1)&0x3fff;dock_diag.last_send=now;
}
#endif
