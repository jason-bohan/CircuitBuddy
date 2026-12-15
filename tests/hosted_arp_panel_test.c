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
#include "hosted-arp-panel.h"

static uint16_t screen[240][240], snapshot[240][240];
static uint8_t packet[24];
static unsigned length, count, fail, room=384;
uint32_t plat_sysex_room(void){return room;}
void lcd_sync(void){}
void lcd_fill(int x,int y,int w,int h,uint16_t color){
    assert(x>=0 && y>=0 && w>0 && h>0 && x+w<=240 && y+h<=240);
    for(int row=y;row<y+h;row++)for(int col=x;col<x+w;col++)screen[row][col]=color;
}
void lcd_blit(int x,int y,int w,int h,const uint16_t *pixels){
    assert(x>=0 && y>=0 && w>0 && h>0 && x+w<=240 && y+h<=240);
    for(int row=0;row<h;row++)memcpy(&screen[y+row][x],pixels+row*w,w*sizeof *pixels);
}
int plat_sysex_send(const uint8_t *data,uint32_t n){
    assert(n<=sizeof packet);
    if(fail)return -1;
    count++;length=n;memcpy(packet,data,n);return 0;
}

int main(void){
    struct hosted_arp_panel panel={0};
    assert(!hosted_arp_panel_open(&panel,0,1,10));
    assert(!hosted_arp_panel_open(&panel,3,0,10));
    assert(hosted_arp_panel_open(&panel,3,1,10));
    assert(count==1 && length==14 && packet[5]==0 && packet[7]==3 && packet[8]==8);
    assert(!hosted_arp_panel_turn(&panel,2,20));
    hosted_arp_panel_draw(&panel,"FORMANT");
    memcpy(snapshot,screen,sizeof screen);

    uint8_t status[]={125,67,66,112,0,1,3,8,0,0,0,0,1,3,3,4,2,1};
    memcpy(status+8,packet+9,4);
    status[6]=4;
    assert(!hosted_arp_panel_reply(&panel,status,sizeof status,1));
    status[6]=3;
    assert(!hosted_arp_panel_reply(&panel,status,sizeof status,2)); // Former session.
    status[14]=5; // Invalid order.
    assert(!hosted_arp_panel_reply(&panel,status,sizeof status,1));
    status[14]=3;
    assert(hosted_arp_panel_reply(&panel,status,sizeof status,1));
    assert(!hosted_arp_panel_reply(&panel,status,sizeof status,1)); // Duplicate.
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_ORDER),"Random"));
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_RATE),"1/16T"));
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_OCTAVES),"3"));
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_GATE),"50%"));
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_LATCH),"On"));
    hosted_arp_panel_draw(&panel,"FORMANT");
    assert(memcmp(snapshot,screen,sizeof screen)); // Native pixels changed from Waiting.
    memcpy(snapshot,screen,sizeof screen);

    assert(hosted_arp_panel_select(&panel,1) && panel.field==HAP_ORDER);
    assert(hosted_arp_panel_turn(&panel,1,100));
    assert(length==16 && packet[5]==1 && packet[13]==1 && packet[14]==4);
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_ORDER),"Random")); // No optimistic paint.
    assert(!hosted_arp_panel_turn(&panel,-1,110)); // One in-flight edit.
    status[4]=1;memcpy(status+8,packet+9,4);status[14]=4;
    assert(hosted_arp_panel_reply(&panel,status,sizeof status,1));
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_ORDER),"As played"));
    hosted_arp_panel_draw(&panel,"FORMANT");
    assert(memcmp(snapshot,screen,sizeof screen));
    assert(hosted_arp_panel_select(&panel,4) && panel.field==HAP_LATCH);
    assert(hosted_arp_panel_turn(&panel,-1,200));
    assert(packet[13]==0 && packet[14]==1); // Clear latch and preserve ARP ON.
    memcpy(status+8,packet+9,4);status[12]=2;status[13]=1;
    assert(hosted_arp_panel_reply(&panel,status,sizeof status,1));
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_LATCH),"Off"));
    assert(!hosted_arp_panel_turn(&panel,1,300)); // Read-only reply.
    assert(hosted_arp_panel_close(&panel));
    assert(!hosted_arp_panel_reply(&panel,status,sizeof status,1));
    assert(hosted_arp_panel_open(&panel,3,1,UINT32_MAX-100u));
    assert(!hosted_arp_panel_tick(&panel,1,100));
    assert(hosted_arp_panel_tick(&panel,1,2000)); // Timeout across millis wrap.
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_ORDER),"--"));
    assert(hosted_arp_panel_tick(&panel,2,2010)); // Changed USB session closes.
    assert(!panel.open);

    fail=1;
    assert(hosted_arp_panel_open(&panel,3,2,2100) && !panel.pending);
    assert(!strcmp(hosted_arp_panel_value(&panel,HAP_ORDER),"--"));
    assert(hosted_arp_panel_close(&panel));
    fail=0;room=0;const unsigned before=count;
    assert(hosted_arp_panel_open(&panel,3,2,2110) && !panel.pending);
    assert(count==before); // A constrained link never blocks the panel.
    return 0;
}
