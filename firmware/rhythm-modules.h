/* SPDX-License-Identifier: MPL-2.0 */
/* Passive view of an already-open Arrhythmia 7474 picker. Version, 06 7F
   status and 06 03 name are the only allowed requests. The card directory
   session is not observational: it can stop the running module. */
enum module_phase { RM_IDLE, RM_VERSION, RM_STATUS, RM_NAME, RM_CONFIRM };
enum module_note { RM_DISCONNECTED, RM_READING, RM_UNSUPPORTED, RM_OPEN_PICKER,
                   RM_NO_CARD, RM_NO_FOLDER, RM_READ_ERROR, RM_EMPTY, RM_READY };
static struct {
    uint32_t deadline, next_poll, names_at, revision;
    uint8_t phase, note, verified, linked, listed, index, verify_pass, count, cursor;
    uint8_t pad[32];
    char names[32][13];
} modules;

static void modules_note(enum module_note note){
    if(modules.note!=note){modules.note=note;modules.revision++;}
}
static void modules_clear(enum module_note note){
    if(modules.count){modules.count=0;memset(modules.pad,0,sizeof modules.pad);modules.revision++;}
    modules.phase=RM_IDLE;modules.index=modules.listed=modules.verify_pass=0;
    modules_note(note);
}
static void modules_link_lost(void){
    modules.linked=modules.verified=0;
    modules_clear(RM_DISCONNECTED);
}
static int modules_request(enum module_phase next){
    static const uint8_t version[]={240,0,32,41,0,112,247};
    uint8_t picker[]={240,0,32,41,0,96,6,127,247,247};
    unsigned size=9;
    if(next==RM_NAME){picker[7]=3;picker[8]=modules.index;size=10;}
    if(!direct_usb_frame(next==RM_VERSION?version:picker,next==RM_VERSION?sizeof version:size))return 0;
    modules.phase=next;modules.deadline=plat_ms()+900;
    return 1;
}
/* FAT short-name stem, matching tools/package_arrhythmia_modules.py. */
static int module_stem_char(uint8_t c){
    if((c>='0' && c<='9') || (c>='A' && c<='Z') || (c>='a' && c<='z'))return 1;
    static const char extra[]="!#$%&'()@^_`{}~-";
    for(unsigned i=0;i<sizeof extra-1;i++)if(c==extra[i])return 1;
    return 0;
}
static unsigned module_number(const char *name){
    if(name[0]<'0' || name[0]>'9' || name[1]<'0' || name[1]>'9')return 0;
    unsigned pad=10u*(name[0]-'0')+(name[1]-'0');
    return pad>=1 && pad<=32?pad:0;
}
static void modules_layout(void){
    uint32_t placed=0;unsigned free=0;
    memset(modules.pad,0,sizeof modules.pad);
    /* The name replies are in the picker's listing order, not pad order.
       In 7474 the first file with each numeric prefix gets its preferred
       pad; duplicates and unnumbered files fill the lowest free pads. */
    for(unsigned i=0;i<modules.listed;i++){
        unsigned n=module_number(modules.names[i]);
        if(n && !modules.pad[n-1]){
            modules.pad[n-1]=i+1;placed|=1u<<i;
        }
    }
    for(unsigned i=0;i<modules.listed;i++)if(!(placed&(1u<<i))){
        while(modules.pad[free])free++;
        modules.pad[free]=i+1;
    }
    modules.count=modules.listed;modules.revision++;
}
static void modules_wait(enum module_note note){
    modules_clear(note);modules.next_poll=plat_ms()+500;
}
static void modules_reply(const uint8_t *p,unsigned n){
    static const uint8_t version[]={240,0,32,41,0,112};
    static const uint8_t picker[]={240,0,32,41,0,96,6};
    if(!cb_module_view || !modules.linked || !modules.phase)return;
    if(modules.phase==RM_VERSION){
        if(n!=18 || memcmp(p,version,sizeof version) || p[16]!=64 || p[17]!=2)return;
        if(p[13] || p[14]!=58 || p[15]!=50){
            modules_clear(RM_UNSUPPORTED);return;
        }
        modules.verified=1;
        if(!modules_request(RM_STATUS))modules_wait(RM_READING);
        return;
    }
    if(n<9 || memcmp(p,picker,sizeof picker))return;
    if(modules.phase==RM_NAME){
        if(n!=21 || p[7]!=3 || p[8]!=modules.index)return;
        unsigned end=0;
        while(end<12 && p[9+end]){
            if(p[9+end]<33 || p[9+end]>126){modules_wait(RM_READ_ERROR);return;}
            end++;
        }
        for(unsigned i=end;i<12;i++)if(p[9+i]){modules_wait(RM_READ_ERROR);return;}
        if(end<5 || memcmp(p+9+end-4,".MOD",4)){modules_wait(RM_READ_ERROR);return;}
        for(unsigned i=0;i<end-4;i++)if(!module_stem_char(p[9+i])){
            modules_wait(RM_READ_ERROR);return;
        }
        char *dest=modules.names[modules.index];
        if(modules.verify_pass){
            if(memcmp(dest,p+9,12)){modules_wait(RM_READING);return;}
        }else{
            memcpy(dest,p+9,12);dest[12]=0;
            if(modules.index){
                const char *prev=modules.names[modules.index-1];
                unsigned prev_num=module_number(prev)!=0, num=module_number(dest)!=0;
                if(prev_num<num || (prev_num==num && memcmp(prev,dest,12)>=0)){
                    modules_wait(RM_READ_ERROR);return;
                }
            }
        }
        modules.index++;
        if(!modules_request(modules.index==modules.listed?RM_CONFIRM:RM_NAME))
            modules_wait(RM_READING);
        return;
    }
    if(n!=14)return;
    if(p[8]!=4){modules_wait(RM_OPEN_PICKER);return;}
    if(p[7]==1 || p[7]==3){modules_wait(RM_READING);return;}
    if(p[7]!=2){modules_wait(RM_OPEN_PICKER);return;}
    if(p[12]==2){modules_wait(RM_NO_CARD);return;}
    if(p[12]==3){modules_wait(RM_NO_FOLDER);return;}
    if((p[12]!=1 && p[12]!=0) || p[10]>32){modules_wait(RM_READ_ERROR);return;}
    if(!p[10]){modules_wait(RM_EMPTY);return;}
    if(modules.phase==RM_CONFIRM){
        if(p[10]!=modules.listed){modules_wait(RM_READING);return;}
        if(modules.verify_pass){
            if(!modules.count)modules_layout();
            modules_note(RM_READY);modules.phase=RM_IDLE;
            modules.names_at=plat_ms();modules.next_poll=modules.names_at+500;
        }else{
            modules.verify_pass=1;modules.index=0;
            if(!modules_request(RM_NAME))modules_wait(RM_READING);
        }
    }else if(modules.count==p[10]){
        /* Status has no picker generation. Compare names periodically so a
           close/reopen between polls with the same count cannot stay stale. */
        if((uint32_t)(plat_ms()-modules.names_at)>=2500u){
            modules.index=0;modules.verify_pass=1;
            if(!modules_request(RM_NAME))modules_wait(RM_READING);
        }else{modules.phase=RM_IDLE;modules.next_poll=plat_ms()+500;}
    }else{
        modules_clear(RM_READING);modules.listed=p[10];
        if(!modules_request(RM_NAME))modules_wait(RM_READING);
    }
}
static void modules_tick(void){
    if(!direct.connected){if(modules.linked)modules_link_lost();return;}
    unsigned now=plat_ms();
    if(!modules.linked){
        modules.linked=1;modules.next_poll=now;modules_note(RM_READING);
    }
    if(modules.phase){
        if((int32_t)(now-modules.deadline)>=0){
            /* Only a version reply can confirm an unsupported build. */
            modules_wait(RM_READ_ERROR);
        }
        return;
    }
    if((int32_t)(now-modules.next_poll)<0 || modules.note==RM_UNSUPPORTED ||
       direct.job!=DR_IDLE || direct.quiet || direct.close_pending)return;
    /* An unsent poll has no reply deadline. Retire the map and retry
       with the same delay as a timed-out read. */
    if(!modules_request(modules.verified?RM_STATUS:RM_VERSION))
        modules_wait(RM_READ_ERROR);
}
