/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_RHYTHM_PACKS_CONTROLLER_H
#define CB_RHYTHM_PACKS_CONTROLLER_H
/* Native controller for the read-only bridge 113 v1. The application owns
 * the USB-session identity, view entry/exit, redraw revision, and controls.
 * At most four labels are resident; the entire physical map is a bitset. */
struct rhythm_packs_controller {
    uint32_t session,serial,started,revision,occupancy;
    uint8_t open,pending,wanted,page,total,count,cursor,ready,flags,tag[4],ids[4],backward;
    uint8_t refresh_queued,observed,refresh_flags;
    int8_t active,turn_queued;
    char names[4][41];
};
static int rhythm_packs_request(struct rhythm_packs_controller *p,unsigned op,unsigned page,uint32_t now){
    if(!p->open||p->pending||page>=8||plat_sysex_room()<13u)return 0;
    p->serial=(p->serial+1u)&0x0fffffffu;
    if(!p->serial)p->serial=1;
    for(unsigned i=0;i<4;i++)p->tag[i]=(p->serial>>(i*7))&127u;
    const uint8_t m[]={240,125,67,66,113,op,1,p->tag[0],p->tag[1],p->tag[2],p->tag[3],page,247};
    p->started=now;p->wanted=page;
    p->pending=plat_sysex_send(m,sizeof m)>=0 ? op+1u : 0; // 1: status/page, 2: explicit refresh
    return p->pending;
}
static void rhythm_packs_reset_view(struct rhythm_packs_controller *p){
    p->pending=p->page=p->total=p->count=p->cursor=p->ready=p->flags=0;
    p->turn_queued=0;p->refresh_queued=p->observed=p->refresh_flags=0;p->occupancy=0;p->active=-1;p->revision++;
}
static int rhythm_packs_close(struct rhythm_packs_controller *p){
    if(!p->open)return 0;
    p->open=0;rhythm_packs_reset_view(p);return 1;
}
static int rhythm_packs_open(struct rhythm_packs_controller *p,uint32_t session,uint32_t now){
    if(!session)return 0;
    if(p->open&&p->session==session)return 1;
    rhythm_packs_reset_view(p);p->open=1;p->session=session;p->backward=0;
    rhythm_packs_request(p,0,0,now); // never scan the card just by entering.
    return 1;
}
/* Move immediately inside a cached page even during a status poll. Only
 * crossing a page boundary needs the wire. -1 means wait, 0 means an end. */
static int rhythm_packs_step(struct rhythm_packs_controller *p,int dir,uint32_t now){
    if(!p->ready||!p->count)return 0;
    if(p->pending && p->wanted!=p->page)return -1;
    if(dir>0 && p->cursor+1u<p->count){p->cursor++;p->revision++;return 1;}
    if(dir<0 && p->cursor){p->cursor--;p->revision++;return 1;}
    if(dir>0 ? (p->page+1u)*4>=p->total : !p->page)return 0;
    if(p->pending)return -1;
    p->backward=dir<0;
    return rhythm_packs_request(p,0,p->page+dir,now) ? 1 : -1;
}
static unsigned rhythm_packs_available_page(const struct rhythm_packs_controller *p){
    unsigned last=p->total ? (p->total-1u)/4u : 0;
    return p->page<last ? p->page : last;
}
static int rhythm_packs_tick(struct rhythm_packs_controller *p,uint32_t session,uint32_t now){
    if(!p->open)return 0;
    if(session!=p->session)return rhythm_packs_close(p);
    uint32_t before=p->revision;
    if(p->pending&&(uint32_t)(now-p->started)>=5600u){
        if(!p->observed || p->pending==2 || p->active>=0 || !(p->flags&4))p->revision++;
        if(p->pending==2)p->refresh_flags=4;
        p->pending=0;p->turn_queued=0;p->observed=1;p->active=-1;p->flags|=4;
    }
    if(!p->pending && p->refresh_queued){
        p->backward=0;
        if(rhythm_packs_request(p,1,rhythm_packs_available_page(p),now))p->refresh_queued=0;
    }else if(!p->pending && !p->refresh_queued){
        while(p->turn_queued && !p->pending){
            int dir=p->turn_queued>0 ? 1 : -1;
            int moved=rhythm_packs_step(p,dir,now);
            if(moved<0)break;
            if(!moved){p->turn_queued=0;break;}
            p->turn_queued-=dir;
        }
        // A smaller directory can remove the page that was just refreshed.
        // Get the last remaining page from the cache without scanning again.
        unsigned page=rhythm_packs_available_page(p);
        if(!p->pending && !(p->flags&4) && page<p->page){
            p->backward=1;
            rhythm_packs_request(p,0,page,now);
        }
    }
    return p->revision!=before;
}
static int rhythm_packs_status(struct rhythm_packs_controller *p,uint32_t now){
    if(!p->open||p->pending||p->refresh_queued||p->turn_queued)return 0;
    unsigned page=rhythm_packs_available_page(p);
    p->backward=page<p->page;
    return rhythm_packs_request(p,0,page,now);
}
static int rhythm_packs_refresh(struct rhythm_packs_controller *p,uint32_t now){
    if(!p->open||p->pending==2||p->refresh_queued)return 0;
    // Keep one intentional refresh while a background poll owns the wire.
    p->turn_queued=0;p->refresh_queued=1;p->revision++;
    rhythm_packs_tick(p,p->session,now);
    return 1;
}
static int rhythm_packs_turn(struct rhythm_packs_controller *p,int delta,uint32_t now){
    if(!p->open||p->pending==2||p->refresh_queued||!p->ready||!p->count||!delta)return 0;
    int dir=delta>0 ? 1 : -1;
    if(!p->turn_queued){
        int moved=rhythm_packs_step(p,dir,now);
        if(moved>=0)return moved;
    }
    // There are only 32 physical pads. Opposite turns cancel queued detents.
    int queued=p->turn_queued+dir;
    if(queued>=-31&&queued<=31)p->turn_queued=queued;
    return 1;
}
static int rhythm_packs_reply(struct rhythm_packs_controller *p,const uint8_t *d,unsigned n,uint32_t session){
    const uint8_t h[]={125,67,66,113,2,1}; // outer F0 and F7 stripped by app.
    if(!p->open||!p->pending||session!=p->session||n<19||memcmp(d,h,sizeof h)||
       memcmp(d+6,p->tag,4)||d[10]!=p->wanted||d[11]>7||(d[12]>=32&&d[12]!=127)||
       d[13]>32||d[18]>15)return 0;
    uint32_t occupancy=0;
    for(unsigned i=0;i<5;i++){if(d[14+i]>127)return 0;occupancy|=(uint32_t)d[14+i]<<(i*7);}
    unsigned start=(unsigned)p->wanted*4,idx=0,count=0,off=19;
    uint8_t ids[4],lengths[4],offsets[4];
    for(unsigned id=0;id<32;id++)if(occupancy&((uint32_t)1<<id)){
        if(idx>=start&&idx<start+4){
            if(off+2>n||d[off]!=id)return 0;
            unsigned len=d[off+1];
            off+=2;
            if(!len||len>40||off+len>n)return 0;
            for(unsigned j=0;j<len;j++)if(d[off+j]<32||d[off+j]>=127)return 0;
            ids[count]=id;lengths[count]=len;offsets[count]=off;count++;off+=len;
        }
        idx++;
    }
    if(idx!=d[13]||off!=n||(!(d[11]&1)&&idx))return 0;
    unsigned cursor=p->backward&&count?count-1u:0;
    if(p->wanted==p->page && p->count)for(unsigned i=0;i<count;i++)if(ids[i]==p->ids[p->cursor])cursor=i;
    int active=d[12]==127?-1:d[12];
    unsigned before=p->refresh_flags?p->refresh_flags:p->flags&6u;
    if(p->pending==2)p->refresh_flags=d[11]&6u;
    unsigned after=p->refresh_flags?p->refresh_flags:d[11]&6u;
    unsigned changed=!p->observed || p->pending==2 || before!=after ||
        p->ready!=(d[11]&1u) || p->active!=active || p->occupancy!=occupancy || p->count!=count || p->cursor!=cursor;
    for(unsigned i=0;i<count;i++){
        if(i<p->count && (p->ids[i]!=ids[i] || p->names[i][lengths[i]]!=0 ||
                          memcmp(p->names[i],d+offsets[i],lengths[i])))changed=1;
        p->ids[i]=ids[i];memcpy(p->names[i],d+offsets[i],lengths[i]);p->names[i][lengths[i]]=0;
    }
    p->ready=d[11]&1;p->flags=d[11];p->active=active;p->observed=1;
    p->occupancy=occupancy;p->total=idx;p->page=idx ? p->wanted : 0;p->count=count;
    p->cursor=cursor;p->pending=0;if(changed)p->revision++;
    return 1;
}
static void rhythm_packs_draw(const struct rhythm_packs_controller *p){
    if(!p->open)return;
    struct rhythm_packs_panel view={.active=p->active,.highlighted=-1,.ready=p->ready,.occupancy=p->occupancy};
    if(p->count)view.highlighted=p->ids[p->cursor];
    for(unsigned i=0;i<p->count;i++)view.names[p->ids[i]]=p->names[i];
    if(!p->observed || p->pending==2 || p->refresh_queued ||
       (!p->count && p->pending==1 && p->wanted<p->page))view.notice="READING RHYTHM";
    else if((p->refresh_flags?p->refresh_flags:p->flags)&2)view.notice="STOP RHYTHM FIRST";
    else if((p->refresh_flags?p->refresh_flags:p->flags)&4)view.notice="READ UNAVAILABLE";
    else if(p->ready&&p->total&&!p->count)view.notice="REFRESH PACK LIST";
    rhythm_packs_panel_draw(&view);
}

#endif
