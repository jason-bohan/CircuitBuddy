/* SPDX-License-Identifier: MPL-2.0 */
/* Read-only legacy discovery. A directory entry proves a name at a location,
 * never an applied project, stable song ID or verified manifest. One leased
 * audio-pool page holds four names; an optional second holds the observed
 * pack label, no permanent PCM or directory allocation. */
#include "song-browser-panel.h"
enum { SB_WAIT=1, SB_READING, SB_READY, SB_FAILED, SB_CLOSING, SB_QUERY_MAX=24 };
struct sb_state {
    uint8_t phase,kind,pack,page,cursor,detail,total,rows,expected,last,error;
    uint8_t packs[4],seen[8],id[4];
    uint16_t wait_at,filter_page,label_page;
    char name[4][49],query[SB_QUERY_MAX+1];
};
_Static_assert(sizeof(struct sb_state)<=TRACK_BLOCK*2,"song directory fits one pool page");
struct sb_pack_label { uint8_t id; char name[103]; };
_Static_assert(sizeof(struct sb_pack_label)<=TRACK_BLOCK*2,"pack label fits one pool page");
static uint16_t sb_page=HP_NONE;

static struct sb_state *sb(void){return sb_page==HP_NONE?0:(struct sb_state *)track_pcm[sb_page];}
static int sb_job(void){return direct.job==DR_SONG_PACKS || direct.job==DR_SONG_PROJECTS;}
static unsigned sb_pack(void){struct sb_state *s=sb();return s?s->pack:0;}
static int sb_has(const uint8_t *m,unsigned id){return !!(m[id/8]&(1u<<(id%8)));}
static void sb_end_read(void){
    if(sb_job()){direct_end();direct.quiet=plat_ms()+250;}
}
static void sb_filter_release(struct sb_state *s){
    if(s && s->filter_page!=HP_NONE){hp_give(s->filter_page);s->filter_page=HP_NONE;}
}
static void sb_label_release(struct sb_state *s){
    if(s && s->label_page!=HP_NONE){hp_give(s->label_page);s->label_page=HP_NONE;}
}
static struct sb_pack_label *sb_label(const struct sb_state *s){
    return s->label_page==HP_NONE?0:(struct sb_pack_label *)track_pcm[s->label_page];
}
static void sb_release(void){sb_filter_release(sb());sb_label_release(sb());hp_give(sb_page);sb_page=HP_NONE;}
static void sb_failed(unsigned error){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return;
    sb_filter_release(s);sb_label_release(s);sb_end_read();s->phase=SB_FAILED;s->error=(uint8_t)error;
    s->rows=s->total=s->detail=0;
    app_redraw();
}
static void sb_direct_fail(void){sb_failed(0);}
static void sb_context_changed(void){
    struct sb_state *s=sb();
    if(!s)return;
    sb_filter_release(s);sb_label_release(s);sb_end_read();
    s->rows=s->total=s->detail=0;s->phase=SB_CLOSING;
    app_redraw();
}
static int sb_stopped(void){return direct.connected && direct.explicit_stop && !lib_playing();}
/* Unknown clocks and a pending local Stop are not proof of playback or
 * of a stopped transport. Keep the strict gate, distinguish the guidance. */
static unsigned sb_stop_error(void){
    if(!direct.connected)return 2;
    if(hub_transport_lead()==HT_LEAD || cb_led_transport || (!direct.bp_mask && (cb_kit_flags&8u)))return 1;
    return 5;
}
static void sb_queue(struct sb_state *s,unsigned kind,unsigned pack,unsigned page,unsigned cursor){
    if(kind==2)sb_label_release(s);
    s->phase=SB_WAIT;s->kind=(uint8_t)kind;s->pack=(uint8_t)pack;s->page=(uint8_t)page;s->cursor=(uint8_t)cursor;
    s->detail=s->rows=s->total=0;s->expected=255;s->last=0;s->wait_at=(uint16_t)plat_ms();
    memset(s->seen,0,sizeof s->seen);
    app_redraw();
}
static void sb_poll(void){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return;
    if(s->phase==SB_FAILED){
        /* The USB edge retires the read before the LED receives FA/FB.
         * Refresh only the refusal guidance as transport evidence settles;
         * a fresh Stop never reopens the retired file session. */
        if(s->error==1 || s->error==5 || s->error==7){
            unsigned error=sb_stopped()?7:sb_stop_error();
            if(s->error!=error){s->error=(uint8_t)error;app_redraw();}
        }
        return;
    }
    if(!sb_stopped()){sb_failed(sb_stop_error());return;}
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
/* Native names have already passed the ASCII wire validator. Count matches
 * across the entire directory independently of the wire row count. */
static unsigned sb_fold(unsigned c){return c>='A' && c<='Z'?c+32u:c;}
static int sb_match(const char *query,const uint8_t *name,unsigned len){
    if(!query[0])return 1;
    for(unsigned i=0;i<len;i++){
        unsigned j=0;
        while(query[j] && i+j<len && sb_fold((uint8_t)query[j])==sb_fold(name[i+j]))j++;
        if(!query[j])return 1;
    }
    return 0;
}
static void sb_directory(const uint8_t *h,unsigned n){
    struct sb_state *s=sb();
    if(!s || s->phase!=SB_READING || !sb_job())return;
    if(!sb_stopped()){sb_failed(sb_stop_error());return;}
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
        s->rows++;
        if(packs){
            unsigned preferred=s->pack<32?s->pack:direct.have_pack?direct.pack:255u;
            /* First observed label is the fallback; replace it only with
             * the exact requested/active slot. Retain no unbounded index. */
            if(s->rows==1 || id==preferred){
                if(s->label_page==HP_NONE)s->label_page=hp_lease();
                struct sb_pack_label *label=sb_label(s);
                if(label){label->id=(uint8_t)id;cb_copy(label->name,sizeof label->name,h+at+1,len);}
            }
        }else if(sb_match(s->query,h+at+1,len)){
            unsigned rank=s->total++,first=s->page*4u;
            if(rank>=first && rank<first+4u){
                unsigned index=rank-first;s->id[index]=(uint8_t)id;
                cb_copy(s->name[index],sizeof s->name[index],h+at+1,len);
            }
        }
    }else return;
    direct.deadline=plat_ms()+4000;
    if(s->rows!=s->expected)return;
    sb_end_read();
    if(packs){
        memcpy(s->packs,s->seen,sizeof s->packs);
        if(s->pack<32 && !sb_has(s->packs,s->pack)){
            s->pack=255;sb_failed(6);return;
        }
        if(!s->rows){s->phase=SB_READY;s->total=0;app_redraw();return;}
        unsigned pack=s->pack<32 && sb_has(s->packs,s->pack)?s->pack:direct.have_pack && sb_has(s->packs,direct.pack)?direct.pack:0;
        while(pack<32 && !sb_has(s->packs,pack))pack++;
        sb_queue(s,3,pack,0,0);
        return;
    }
    if(s->total && s->page*4u>=s->total){sb_failed(0);return;}
    if(!s->total)s->page=s->cursor=0;
    s->phase=SB_READY;
    if(s->total && s->cursor>=s->total)s->cursor=s->total-1u;
    app_redraw();
}
/* Borrow a second pool page only while typing. Pool alignment is two
 * bytes, so copy the existing shared editor through an aligned local value. */
static void sb_filter_begin(struct sb_state *s){
    if((s->filter_page=hp_lease())==HP_NONE){direct_status("Track RAM full");return;}
    struct song_name_editor e={0};unsigned len=0;
    while(s->query[len])len++;
    if(song_name_begin(&e,1,SONG_NAME_SAVE,s->query,len)!=SONG_NAME_OK){sb_filter_release(s);return;}
    memcpy(track_pcm[s->filter_page],&e,sizeof e);app_redraw();
}
static void sb_filter_input(struct sb_state *s,uint32_t push,int sel,int k1,int k2){
    struct song_name_editor e;memcpy(&e,track_pcm[s->filter_page],sizeof e);
    if(push&(1u<<B_HOME)){sb_filter_release(s);app_redraw();return;}
    if(k2)song_name_bank(&e,1,k2);
    if(k1)song_name_cursor(&e,1,k1);
    if(sel)song_name_browse(&e,1,sel);
    if(push&(1u<<B_SEQ))song_name_backspace(&e,1);
    else if((push&(1u<<B_SEL)) && e.length<SB_QUERY_MAX)song_name_insert_selected(&e,1);
    else if(push&(1u<<B_SAVE)){
        memcpy(s->query,e.text,e.length+1u);
        sb_filter_release(s);sb_queue(s,3,s->pack,0,0);sb_poll();return;
    }
    if(push || sel || k1 || k2){memcpy(track_pcm[s->filter_page],&e,sizeof e);app_redraw();}
}
/* The shared renderer owns the row/dependency layout. Paint only the
 * header with the bounded name from the completed type-2 directory.
 * Numeric slot/page identity stays in the filter line and each row. */
static void sb_named_header(const struct sb_state *s,const char *right,uint16_t ink){
    const struct sb_pack_label *label=sb_label(s);
    if(!label || label->id!=s->pack)return;
    cv_begin(240,18,panel_mix(C_BLACK,ink,22));
    cv_rect(0,17,240,1,panel_mix(C_BLACK,ink,55));
    int x=cv_text(8,0,&FONT_XS,"SONGS",ink);
    cv_rect(x+5,8,2,2,P_TEXT);
    int edge=232-text_w(&FONT_XS,right);
    song_list_text(x+12,0,edge-x-18,&FONT_XS,label->name,P_TEXT);
    cv_text(edge,0,&FONT_XS,right,P_TEXT);cv_blit(0,0);
}
static void sb_filter_frame(const struct sb_state *s){
    struct song_name_editor e;memcpy(&e,track_pcm[s->filter_page],sizeof e);
    char left[24];panel_value(left,"",SB_QUERY_MAX-e.length," bytes left");
    panel_header("SONGS","Search",P_MINT,left);
    sb_named_header(s,left,P_MINT);
    cv_begin(240,7,C_BLACK);cv_blit(0,18);song_panel_title(&e);
    cv_begin(240,32,C_BLACK);
    cv_text(8,6,&FONT_XS,"K1 Cursor",P_GRAY);
    static const char *const banks[]={"ABC","abc","123","Symbols"};
    cv_text(232-text_w(&FONT_XS,banks[e.bank]),6,&FONT_XS,banks[e.bank],P_SKY);
    cv_text(130,6,&FONT_XS,"K2 Bank",P_GRAY);cv_blit(0,63);
    cv_begin(240,42,C_BLACK);unsigned count=song_name_count(e.bank);
    for(int i=-3;i<=3;i++){
        int x=120+i*32;char glyph[]={song_name_chars(e.bank)[song_name_wrap(e.choice,i,count)],0};
        uint16_t ink=i?P_TEXT:C_BLACK;
        cv_rect(x-15,0,30,42,i?P_STAGE:P_MINT);
        if(*glyph==' ')cv_rect(x-7,26,14,2,ink);
        else cv_text(x-text_w(&FONT_M,glyph)/2,7,&FONT_M,glyph,ink);
    }
    cv_blit(0,95);cv_begin(240,34,C_BLACK);
    cv_text(8,8,&FONT_XS,"SELECT Browse",P_GRAY);cv_text(165,8,&FONT_XS,"SEL Insert",P_MINT);
    cv_blit(0,137);cv_begin(240,35,C_BLACK);cv_rect(8,2,224,1,P_RULE);
    cv_text(8,11,&FONT_XS,"SEQ Backspace",P_TEXT);cv_text(158,11,&FONT_XS,"HOME Cancel",P_TEXT);
    cv_blit(0,171);cv_begin(240,34,C_BLACK);cv_rect(8,0,224,28,P_MINT);
    const char *save=e.length?"SAVE Apply filter":"SAVE All names";
    cv_text(120-text_w(&FONT_B,save)/2,4,&FONT_B,save,C_BLACK);cv_blit(0,206);
}
static int sb_input(uint32_t buttons,uint32_t push,int sel,int k1,int k2){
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
        s=sb();memset(s,0,sizeof *s);s->filter_page=s->label_page=HP_NONE;
        sb_queue(s,2,255,0,0);sb_poll();return 1;
    }
    (void)plat_enc(EN_K3);(void)plat_enc(EN_K4);
    if(s->phase==SB_CLOSING){if(!buttons)sb_release();return 1;}
    if(s->filter_page!=HP_NONE){sb_filter_input(s,push,sel,k1,k2);return 1;}
    if(push&(1u<<B_HOME)){sb_context_changed();return 1;}
    if(push&(1u<<B_SEQ)){
        if(s->detail){s->detail=0;app_redraw();}
        else sb_context_changed();
        return 1;
    }
    if(s->phase==SB_FAILED){
        if(push&(1u<<B_SEL)){sb_queue(s,2,s->pack,0,0);sb_poll();}
        return 1;
    }
    if(s->phase!=SB_READY)return 1;
    if(s->detail)return 1;  /* No native selection or restore from a directory label. */
    if((push&(1u<<B_EDIT)) && s->kind==3){sb_filter_begin(s);return 1;}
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
        if(current!=s->pack){sb_queue(s,2,(unsigned)current,0,0);sb_poll();}
        return 1;
    }
    if(sel && s->total){
        int cursor=cb_bound((int)s->cursor+(sel<-64?-64:sel>64?64:sel),s->total-1);
        if((unsigned)cursor/4u!=s->page){sb_queue(s,3,s->pack,(unsigned)cursor/4u,(unsigned)cursor);sb_poll();}
        else if(cursor!=s->cursor){s->cursor=(uint8_t)cursor;app_redraw();}
    }else if((push&(1u<<B_SEL)) && s->total){s->detail=1;app_redraw();}
    else if((push&(1u<<B_SEL)) && !s->total){sb_queue(s,2,s->pack,0,0);sb_poll();}
    return 1;
}
static int sb_frame(void){
    struct sb_state *s=sb();
    if(!s || s->phase==SB_CLOSING)return 0;
    if(!cb_dirty)return 1;
    if(s->filter_page!=HP_NONE){sb_filter_frame(s);return 1;}
    char filter[40]="Pack 00 p00";
    if(s->kind==3){
        unsigned pack=s->pack+1u,page=s->page+1u;
        filter[5]+=(char)(pack/10);filter[6]+=(char)(pack%10);
        filter[9]+=(char)(page/10);filter[10]+=(char)(page%10);
        if(s->query[0]){
            filter[11]=' ';unsigned n=0;
            while(s->query[n]){filter[12+n]=s->query[n];n++;}
            filter[12+n]=0;
        }else memcpy(filter+11," K1 EDIT",9);
    }
    if(s->phase==SB_FAILED){
        const char *why=s->error==1?"Playing: Stop / SEL":s->error==2?"Connect Rhythm / SEL":s->error==3?"Busy / SEL retry":s->error==4?"Finish REC / SEL":s->error==5?"Stop not seen / SEL":s->error==6?"Pack gone / SEL":s->error==7?"Stopped / SEL retry":"SEL retry";
        song_list_draw(SONG_LIST_FAILED,why,0,0,-1);return 1;
    }
    if(s->phase!=SB_READY){song_list_draw(SONG_LIST_SCAN,0,0,0,-1);return 1;}
    unsigned first=s->page*4u,count=s->total>first?s->total-first:0;
    if(count>4)count=4;
    struct song_list_row rows[4];
    for(unsigned i=0;i<count;i++)rows[i]=(struct song_list_row){s->name[i],s->pack,s->id[i]+1,SONG_UNVERIFIED,0,0};
    unsigned cursor=s->cursor-first;
    if(s->detail && cursor<count){
        song_detail_draw(&rows[cursor],0,0,0,0);sb_named_header(s,"SEQ  Back",P_LILAC);
    }else{
        song_list_draw(SONG_LIST_READY,s->kind==3?filter:0,rows,count,cursor<count?(int)cursor:-1);
        char total[24];
        if(cursor<count){panel_value(total,"",cursor+1," / ");cb_number(count,total+panel_len(total));}
        else panel_value(total,"",count,count==1?" song":" songs");
        sb_named_header(s,total,P_MINT);
    }
    return 1;
}
