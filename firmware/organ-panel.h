/* SPDX-License-Identifier: MPL-2.0 */
/* Organ page (engine type 7), 240 x 240, panel system. Revamp by Claude Code
 * of Codex's first page; same bands, same partial-redraw contract.
 *
 * The stage is a set of five drawbars pulled down from a rail, the way an
 * organist reads them: longer bar, more of that footage. Each bar has nine
 * stops (0-8) marked on its track, the pulled length filled, and the number
 * on its handle. The 8' fundamental is mint, the rest sky, so the shape of a
 * registration reads at a glance. Footages sit under the bars.
 *
 * Redraw: header and keys on a full redraw, the stage only when the
 * registration changes, K2 only when the rotor speed changes, so turning K2
 * repaints one control band and nothing else.
 *
 * Included by app.c after the panel helpers (panel_header .. panel_keys). */
static void panel_organ(unsigned full){
    static unsigned last_slot,last_stops,last_speed;
    unsigned stops=organ_registration[organ_slot],speed=organ_speed[organ_slot];
    if(stops>3)stops=0;
    if(full || last_slot!=organ_slot){
        char slot[20]="LOCAL";
        if(organ_slot<ORGAN_LOCAL)panel_value(slot,"SLOT ",organ_slot+3,"");
        panel_header("ENGINE","ORGAN",P_SKY,slot);panel_title("Organ","POLY 8");
    }
    if(full || last_slot!=organ_slot || last_stops!=stops){
        static const char *const lengths[]={"16'","8'","4'","2 2/3'","2'"};
        panel_stage(102);
        cv_rect(6,4,212,3,P_RULE);                               /* the rail */
        for(unsigned i=0;i<ORGAN_STOPS;i++){
            unsigned v=organ_stops[stops][i];
            uint16_t c=i==1?P_MINT:P_SKY;
            int x=14+42*i,w=28,len=8+8*v;                        /* 8 px per stop, 8 px stub at 0 */
            cv_rect(x+w/2-1,7,2,72,P_GRID);                      /* the track */
            for(unsigned t=1;t<=8;t++)cv_rect(x+w/2-4,7+8*t,8,1,P_RULE);
            if(v)cv_rect(x+3,7,w-6,len-6,panel_mix(P_STAGE,c,45));
            cv_rect(x,7+len-8,w,12,v?c:P_DIM);                   /* the handle */
            char n[4]={(char)('0'+v),0};
            cv_text(x+(w-text_w(&FONT_XS,n))/2,7+len-9,&FONT_XS,n,v?C_BLACK:P_TEXT);
            const char *l=lengths[i];
            cv_text(x+(w-text_w(&FONT_T,l))/2,88,&FONT_T,l,v?c:P_GRAY);
        }
        cv_blit(8,50);
        panel_control(0,"K1 Stops",organ_names[stops],stops*127/3,P_SKY);
    }
    if(full || last_slot!=organ_slot || last_speed!=speed){
        char rate[]="0.0 Hz";unsigned tenths=7+(60*speed+63)/127;
        rate[0]='0'+tenths/10;rate[2]='0'+tenths%10;
        panel_control(1,"K2 Rotor",rate,speed,P_MINT);
    }
    if(full)panel_keys(PK("HOME","WTS",0),PK("REC","Arm",P_REC),PK("PLAY","Transport",0));
    last_slot=organ_slot;last_stops=stops;last_speed=speed;
}
