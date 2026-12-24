/* SPDX-License-Identifier: MPL-2.0 */
/* Read-only legacy discovery. A directory entry proves a name at a location,
 * never an applied project, stable song ID or verified manifest. One leased
 * audio-pool page holds four names, no permanent PCM or directory allocation. */
#include "song-browser-panel.h"
enum { SB_WAIT=1, SB_READING, SB_READY, SB_FAILED, SB_CLOSING };
struct sb_state {
    uint8_t phase,kind,pack,page,cursor,detail,total,rows,expected,last,error;
    uint8_t packs[4],seen[8],id[4];
    uint16_t wait_at;
    char name[4][49];
};
_Static_assert(sizeof(struct sb_state)<=TRACK_BLOCK*2,"song directory fits one pool page");
static uint16_t sb_page=HP_NONE;

static struct sb_state *sb(void){return sb_page==HP_NONE?0:(struct sb_state *)track_pcm[sb_page];}
static int sb_job(void){return direct.job==DR_SONG_PACKS || direct.job==DR_SONG_PROJECTS;}
static unsigned sb_pack(void){struct sb_state *s=sb();return s?s->pack:0;}
static int sb_has(const uint8_t *m,unsigned id){return !!(m[id/8]&(1u<<(id%8)));}
static void sb_end_read(void){
    if(sb_job()){direct_end();direct.quiet=plat_ms()+250;}
}
static void sb_release(void){hp_give(sb_page);sb_page=HP_NONE;}
static void sb_failed(unsigned error){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return;
    sb_end_read();s->phase=SB_FAILED;s->error=(uint8_t)error;
    s->rows=s->total=s->detail=0;
    app_redraw();
}
static void sb_direct_fail(void){sb_failed(0);}
static void sb_context_changed(void){
    struct sb_state *s=sb();
    if(!s)return;
    sb_end_read();
    s->rows=s->total=s->detail=0;s->phase=SB_CLOSING;
    app_redraw();
}
static int sb_stopped(void){return direct.connected && direct.explicit_stop && !lib_playing();}
static void sb_queue(struct sb_state *s,unsigned kind,unsigned pack,unsigned page,unsigned cursor){
    s->phase=SB_WAIT;s->kind=(uint8_t)kind;s->pack=(uint8_t)pack;s->page=(uint8_t)page;s->cursor=(uint8_t)cursor;
    s->detail=s->rows=s->total=0;s->expected=255;s->last=0;s->wait_at=(uint16_t)plat_ms();
    memset(s->seen,0,sizeof s->seen);
    app_redraw();
}
static void sb_poll(void){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING || s->phase==SB_FAILED)return;
    if(!sb_stopped()){sb_failed(direct.connected?1:2);return;}
    if(cb_song_recording_busy()){sb_failed(4);return;}
    if(s->phase==SB_READING){
        if(!sb_job())sb_failed(3);
        return;
    }
    if(s->phase!=SB_WAIT)return;
    if((uint16_t)(plat_ms()-s->wait_at)>=4000u){sb_failed(3);return;}
    /* Never cut another client's read, recall or confirmed write. */
    if(direct.job!=DR_IDLE || direct.kit_pending || direct.wanted || hpf_busy() ||
       ks_saving() || rs_busy()){
        sb_failed(3);return;
    }
    if(direct.quiet || direct.close_pending)return;
    s->phase=SB_READING;
    direct_begin(s->kind==2?DR_SONG_PACKS:DR_SONG_PROJECTS);
}
static void sb_directory(const uint8_t *h,unsigned n){
    struct sb_state *s=sb();
    if(!s || s->phase!=SB_READING || !sb_job())return;
    if(!sb_stopped()){sb_failed(1);return;}
    unsigned packs=s->kind==2,at=packs?9u:10u,limit=packs?32u:64u;
    if(n<9 || h[8]!=s->kind || (!packs && (n<10 || h[9]!=s->pack)))return;
    if(h[7]==11){
        if(n!=at+(packs?1u:2u) || s->expected!=255){sb_failed(0);return;}
        unsigned total=packs?h[9]:h[10]+128u*h[11];
        if(total>limit){sb_failed(0);return;}
        s->expected=(uint8_t)total;
    }else if(h[7]==12){
        if(n<=at+1 || n>sizeof direct.header || s->expected==255 || s->rows>=s->expected){sb_failed(0);return;}
        unsigned id=h[at],end=n;
        while(end>at+1 && !h[end-1])end--;
        unsigned len=end-at-1;
        if(id>=limit || sb_has(s->seen,id) || (s->rows && id<=s->last) || !len || (!packs && len>48)){sb_failed(0);return;}
        for(unsigned i=at+1;i<end;i++)if(h[i]<32 || h[i]>=127){sb_failed(0);return;}
        s->seen[id/8]|=(uint8_t)(1u<<(id%8));s->last=(uint8_t)id;
        unsigned rank=s->rows++,first=s->page*4u;
        if(!packs && rank>=first && rank<first+4u){
            unsigned index=rank-first;s->id[index]=(uint8_t)id;
            cb_copy(s->name[index],sizeof s->name[index],h+at+1,len);
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(s->rows!=s->expected)return;
    sb_end_read();
    if(packs){
        memcpy(s->packs,s->seen,sizeof s->packs);
        if(!s->rows){s->phase=SB_READY;s->total=0;app_redraw();return;}
        unsigned pack=direct.have_pack && sb_has(s->packs,direct.pack)?direct.pack:0;
        while(pack<32 && !sb_has(s->packs,pack))pack++;
        sb_queue(s,3,pack,0,0);
        return;
    }
    if(s->rows && s->page*4u>=s->rows){sb_failed(0);return;}
    s->total=s->rows;s->phase=SB_READY;
    if(s->total && s->cursor>=s->total)s->cursor=s->total-1u;
    app_redraw();
}
static int sb_input(uint32_t buttons,uint32_t push,int sel,int k1){
    const unsigned chord=(1u<<B_HOME)|(1u<<B_SEQ);
    struct sb_state *s=sb();
    if(!s){
        if(buttons!=chord || !(push&(1u<<B_SEQ)) || cb_song_owns_input())return 0;
        if(live_packs_overlay || cb_module_view || mixer_open || vz_is_open() || t2_pick_phase ||
           cb_track_fx || cb_arp_is_open() || cb_song_recording_busy() || rs_picking() || rs_busy() ||
           cb_loading || cb_preview_frames || cb_editor_frames){
            direct_status("Finish current view first");return 1;
        }
        if((sb_page=hp_lease())==HP_NONE){direct_status("Track RAM full");return 1;}
        s=sb();memset(s,0,sizeof *s);
        sb_queue(s,2,0,0,0);sb_poll();return 1;
    }
    (void)plat_enc(EN_K3);(void)plat_enc(EN_K4);
    if(s->phase==SB_CLOSING){if(!buttons)sb_release();return 1;}
    if(push&(1u<<B_HOME)){sb_context_changed();return 1;}
    if(push&(1u<<B_SEQ)){
        if(s->detail){s->detail=0;app_redraw();}
        else sb_context_changed();
        return 1;
    }
    if(s->phase==SB_FAILED){
        if(push&(1u<<B_SEL)){sb_queue(s,2,0,0,0);sb_poll();}
        return 1;
    }
    if(s->phase!=SB_READY)return 1;
    if(s->detail)return 1;  /* No native selection or restore from a directory label. */
    if(k1 && s->kind==3){
        int current=s->pack,dir=k1>0?1:-1;
        /* Bound a batched turn to real observed pack slots, never guesses. */
        unsigned steps=(unsigned)(k1>32 || k1<-32?32:k1>0?k1:-k1);
        while(steps--){
            int next=current+dir;
            while(next>=0 && next<32 && !sb_has(s->packs,(unsigned)next))next+=dir;
            if(next<0 || next>=32)break;
            current=next;
        }
        if(current!=s->pack){sb_queue(s,3,(unsigned)current,0,0);sb_poll();}
        return 1;
    }
    if(sel && s->total){
        int cursor=cb_bound((int)s->cursor+(sel<-64?-64:sel>64?64:sel),s->total-1);
        if((unsigned)cursor/4u!=s->page){sb_queue(s,3,s->pack,(unsigned)cursor/4u,(unsigned)cursor);sb_poll();}
        else if(cursor!=s->cursor){s->cursor=(uint8_t)cursor;app_redraw();}
    }else if((push&(1u<<B_SEL)) && s->total){s->detail=1;app_redraw();}
    else if((push&(1u<<B_SEL)) && !s->total){sb_queue(s,2,0,0,0);sb_poll();}
    return 1;
}
static int sb_frame(void){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return 0;
    if(!cb_dirty)return 1;
    char filter[]="Pack 00 p00 K1";
    if(s->kind==3){
        unsigned pack=s->pack+1u,page=s->page+1u;
        filter[5]+=(char)(pack/10);filter[6]+=(char)(pack%10);
        filter[9]+=(char)(page/10);filter[10]+=(char)(page%10);
    }
    if(s->phase==SB_FAILED){
        const char *why=s->error==1?"Stop Rhythm / SEL":s->error==2?"Connect Rhythm / SEL":s->error==3?"Busy / SEL retry":s->error==4?"Finish REC / SEL":"SEL retry";
        song_list_draw(SONG_LIST_FAILED,why,0,0,-1);return 1;
    }
    if(s->phase!=SB_READY){song_list_draw(SONG_LIST_SCAN,0,0,0,-1);return 1;}
    unsigned first=s->page*4u,count=s->total>first?s->total-first:0;
    if(count>4)count=4;
    struct song_list_row rows[4];
    for(unsigned i=0;i<count;i++)rows[i]=(struct song_list_row){s->name[i],s->pack,s->id[i]+1,SONG_UNVERIFIED,0,0};
    unsigned cursor=s->cursor-first;
    if(s->detail && cursor<count)song_detail_draw(&rows[cursor],0,0,0,0);
    else song_list_draw(SONG_LIST_READY,s->kind==3?filter:0,rows,count,cursor<count?(int)cursor:-1);
    return 1;
}
