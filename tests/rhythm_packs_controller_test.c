#include <assert.h>
#include <string.h>
#include "plat.h"
#include "app.h"
void lcd_sync(void);
void lcd_blit(int,int,int,int,const uint16_t *);
void lcd_fill(int,int,int,int,uint16_t);
#include "gfx.c"
#include "touch.h"
#include "app.c"
#include "rhythm-packs-panel.h"
#include "rhythm-packs-controller.h"

static uint16_t screen[240][240];
static uint8_t tx[24];
static unsigned packets,room=384;
uint32_t plat_sysex_room(void){return room;}
int plat_sysex_send(const uint8_t *p,uint32_t n){
    assert(n==13 && n<=sizeof tx);memcpy(tx,p,n);packets++;return 0;
}
void lcd_sync(void){}
void lcd_fill(int x,int y,int w,int h,uint16_t color){
    assert(x>=0 && y>=0 && w>0 && h>0 && x+w<=240 && y+h<=240);
    for(int r=y;r<y+h;r++)for(int c=x;c<x+w;c++)screen[r][c]=color;
}
void lcd_blit(int x,int y,int w,int h,const uint16_t *pixels){
    assert(x>=0 && y>=0 && w>0 && h>0 && x+w<=240 && y+h<=240);
    for(int r=0;r<h;r++)for(int c=0;c<w;c++)screen[y+r][x+c]=swap16(pixels[r*w+c]);
}
static unsigned reply(uint8_t *d,unsigned page,unsigned flags,unsigned active){
    const uint8_t h[]={125,67,66,113,2,1};
    memcpy(d,h,sizeof h);memcpy(d+6,tx+7,4);
    d[10]=page;d[11]=flags;d[12]=active;d[13]=0;memset(d+14,0,5);
    if(!(flags&1))return 19;
    d[13]=5;d[14]=30;d[18]=8; // physical pads 2-5 and 32
    unsigned off=19;
    if(page){d[off++]=31;d[off++]=4;memcpy(d+off,"Last",4);return off+4;}
    const char *names[]={"Buddy Formant","Buddy303","Buddy Rings","Buddy FM"};
    for(unsigned i=0;i<4;i++){
        unsigned n=strlen(names[i]);d[off++]=i+1;d[off++]=n;
        memcpy(d+off,names[i],n);off+=n;
    }
    return off;
}
int main(void){
    struct rhythm_packs_controller p={0};uint8_t d[200];
    assert(!rhythm_packs_open(&p,0,10));
    assert(rhythm_packs_open(&p,7,10));
    assert(packets==1 && tx[4]==113 && tx[5]==0 && tx[11]==0); // cached read on entry
    unsigned n=reply(d,0,0,3);
    assert(!rhythm_packs_reply(&p,d,n,8));
    assert(rhythm_packs_reply(&p,d,n,7) && p.active==3 && !p.ready);
    assert(!rhythm_packs_reply(&p,d,n,7));
    uint32_t steady=p.revision;
    assert(rhythm_packs_status(&p,13));
    n=reply(d,0,0,3);
    assert(rhythm_packs_reply(&p,d,n,7) && p.revision==steady && !p.pending);
    assert(rhythm_packs_refresh(&p,20) && tx[5]==1);
    n=reply(d,0,1,3);
    assert(!rhythm_packs_reply(&p,d,n-1,7));
    d[19]=2;assert(!rhythm_packs_reply(&p,d,n,7));d[19]=1;
    assert(rhythm_packs_reply(&p,d,n,7) && p.ready && p.total==5);
    assert(!strcmp(p.names[0],"Buddy Formant") && !strcmp(p.names[2],"Buddy Rings"));
    rhythm_packs_draw(&p);
    assert(screen[55][93]==P_MINT && screen[118][201]!=P_RULE);
    assert(rhythm_packs_turn(&p,1,30));
    assert(rhythm_packs_status(&p,31)&&tx[5]==0);
    n=reply(d,0,1,2);assert(rhythm_packs_reply(&p,d,n,7)&&p.cursor==1&&p.active==2);
    assert(rhythm_packs_turn(&p,1,31));
    assert(rhythm_packs_turn(&p,1,32));
    assert(rhythm_packs_turn(&p,1,33) && tx[5]==0 && tx[11]==1);
    n=reply(d,1,1,3);assert(rhythm_packs_reply(&p,d,n,7));
    assert(!strcmp(p.names[0],"Last") && p.ids[0]==31);
    rhythm_packs_draw(&p);
    assert(screen[118][201]==P_TEXT && screen[55][93]==P_MINT);
    assert(rhythm_packs_refresh(&p,UINT32_MAX-10u));
    assert(!rhythm_packs_tick(&p,7,5));
    assert(rhythm_packs_tick(&p,7,9000) && !p.pending && p.ready && p.active<0);
    assert(rhythm_packs_tick(&p,8,9010) && !p.open);
    assert(!rhythm_packs_reply(&p,d,n,8));
    room=0;unsigned old=packets;
    assert(rhythm_packs_open(&p,8,9020) && !p.pending && packets==old);
    room=384;
    assert(rhythm_packs_status(&p,9030));
    old=packets;
    assert(rhythm_packs_refresh(&p,9031));
    assert(!rhythm_packs_refresh(&p,9032) && p.refresh_queued && packets==old);
    n=reply(d,0,0,3);
    assert(rhythm_packs_reply(&p,d,n,8));
    rhythm_packs_tick(&p,8,9033);
    assert(!p.refresh_queued && packets==old+1 && tx[5]==1);
    assert(!rhythm_packs_refresh(&p,9034)); // explicit request already running
    n=reply(d,0,2,3); // refusal is still visible; no implicit card read
    assert(rhythm_packs_reply(&p,d,n,8) && p.flags==2 && p.refresh_flags==2);
    steady=p.revision;
    assert(rhythm_packs_status(&p,9035));
    n=reply(d,0,0,3);
    assert(rhythm_packs_reply(&p,d,n,8) && !p.flags && p.refresh_flags==2 && p.revision==steady);
    assert(rhythm_packs_refresh(&p,9036));
    n=reply(d,0,1,3);
    assert(rhythm_packs_reply(&p,d,n,8) && p.ready && !p.refresh_flags);
    assert(rhythm_packs_status(&p,9040));
    assert(rhythm_packs_refresh(&p,9041));
    old=packets;
    assert(rhythm_packs_tick(&p,8,14640) && packets==old+1 && tx[5]==1); // recover after timeout
    assert(rhythm_packs_close(&p));
    assert(rhythm_packs_open(&p,8,15000));
    assert(rhythm_packs_refresh(&p,15001) && p.refresh_queued);
    old=packets;
    assert(rhythm_packs_tick(&p,9,15002) && !p.open && !p.refresh_queued && !p.refresh_flags);
    assert(rhythm_packs_open(&p,9,15003) && packets==old+1 && tx[5]==0);
    // A queued turn is not a refresh, and a new session cannot inherit it.
    n=reply(d,0,1,3);assert(rhythm_packs_reply(&p,d,n,9));
    p.cursor=3;
    assert(rhythm_packs_status(&p,15004));
    old=packets;
    for(int i=0;i<100;i++)assert(rhythm_packs_turn(&p,1,15005));
    assert(p.turn_queued==31 && packets==old);
    assert(rhythm_packs_tick(&p,9,20604) && !p.pending && !p.turn_queued && packets==old);

    assert(rhythm_packs_status(&p,20605));
    assert(rhythm_packs_turn(&p,1,20606) && p.turn_queued==1);
    assert(rhythm_packs_refresh(&p,20607) && !p.turn_queued);
    n=reply(d,0,1,3);assert(rhythm_packs_reply(&p,d,n,9));
    rhythm_packs_tick(&p,9,20608);
    assert(p.pending==2 && tx[5]==1);
    assert(!rhythm_packs_turn(&p,1,20609));
    n=reply(d,0,1,3);assert(rhythm_packs_reply(&p,d,n,9));
    assert(rhythm_packs_status(&p,20610));
    assert(rhythm_packs_turn(&p,1,20611) && p.turn_queued==1);
    assert(rhythm_packs_tick(&p,10,20612) && !p.open && !p.turn_queued);
    assert(rhythm_packs_open(&p,10,20613) && tx[5]==0 && tx[11]==0);
    assert(!cv_cuts);
    return 0;
}
