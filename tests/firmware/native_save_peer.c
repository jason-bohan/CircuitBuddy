/* SPDX-License-Identifier: MPL-2.0
 * Test peer for the disposable Arrhythmia guest. One process per isolated boot.
 * stdin lines: hex READY, hex terminal, path to the project just read via
 * the file service. stdout: hex PROBE, hex SAVE, READ pack slot, verdict.
 * The driver verifies the active stopped target and controls guest time.
 * No real MIDI, no writes and no production Buddy SAVE in this program.
 */
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include "song-native-save-handshake.h"

#define TRACK_BLOCK 128u
static unsigned plat_midi_out_room(unsigned port){(void)port;return 0;}
static void plat_midi_send(uint32_t msg,unsigned port){(void)msg;(void)port;}
#include "cb-wire.h"
static uint32_t direct_le32(const uint8_t *b){
    return b[0]|(uint32_t)b[1]<<8|(uint32_t)b[2]<<16|(uint32_t)b[3]<<24;
}
#include "song-native-deps.h"

static const struct sns_context live={1,2,0,1};
static struct sns_gate gate;

static int digit(char c){
    if(c>='0' && c<='9')return c-'0';
    if(c>='a' && c<='f')return c-'a'+10;
    if(c>='A' && c<='F')return c-'A'+10;
    return -1;
}
static void exchange(const uint8_t *frame,unsigned n,uint32_t when){
    if(!n)return;
    for(unsigned i=0;i<n;i++)printf("%02x",frame[i]);
    puts("");fflush(stdout);
    char line[2*SNS_LONG+3];
    uint8_t reply[SNS_LONG];
    if(!fgets(line,sizeof line,stdin))return;
    size_t len=strcspn(line,"\r\n");
    if(len>2*SNS_LONG || len%2)return;
    for(unsigned i=0;i<len;i+=2){
        int a=digit(line[i]),b=digit(line[i+1]);
        if(a<0 || b<0)return;
        reply[i/2]=(uint8_t)(16*a+b);
    }
    sns_receive(&gate,&live,when,reply,(unsigned)len/2);
}
static int readback(void){
    char path[4096];
    printf("READ %u %u\n",live.pack,live.slot);fflush(stdout);
    if(!fgets(path,sizeof path,stdin))return 0;
    path[strcspn(path,"\r\n")]=0;
    FILE *f=fopen(path,"rb");
    if(!f)return 0;
    struct song_native_deps deps={0};
    struct sns_readback r={gate.tx,0,0,live.pack,live.slot,0};
    uint32_t sum=~0u;
    int b;
    while(r.size<=CB_RUSE_PROJECT_SIZE && (b=fgetc(f))!=EOF){
        snd_byte(&deps,r.size++,(uint8_t)b);
        sum=cb_crc32_byte(sum,(uint8_t)b);
    }
    r.valid=!ferror(f) && snd_valid(&deps);r.crc=~sum;
    fclose(f);
    return sns_finish(&gate,&live,3,7,&r);
}
int main(void){
    uint8_t frame[SNS_SHORT];
    exchange(frame,sns_probe(&gate,&live,0x89abcdefu,0,60000,frame),1);
    if(gate.phase==SNS_READY)
        exchange(frame,sns_confirm(&gate,&live,1,7,frame),2);
    if(gate.phase==SNS_READBACK && readback()){
        printf("VERIFIED %08x\n",(unsigned)gate.crc);return 0;
    }
    sns_cancel(&gate);
    puts(gate.phase==SNS_UNVERIFIED?"UNVERIFIED":gate.phase==SNS_UNKNOWN?"UNKNOWN":"REFUSED");
    return 1;
}
