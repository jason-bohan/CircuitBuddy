/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_RHYTHM_PACKS_PANEL_H
#define CB_RHYTHM_PACKS_PANEL_H
/* Read-only LCD, called with a single checked catalogue snapshot. Neither
 * catalogue refresh nor a load is performed here. Use -1 for unknown active
 * or unhighlighted; slot IDs match the directory, labels are one-based. */
struct rhythm_packs_panel {
    const char *names[32];
    int active, highlighted;
    unsigned ready;
    uint32_t occupancy; // slots present outside the local name window
    const char *notice;
};

static unsigned rhythm_packs_panel_rows(const struct rhythm_packs_panel *p,unsigned visible[4]){
    if(!p->ready)return 0;
    unsigned ids[32],n=0,focus=0;
    for(unsigned i=0;i<32;i++)if(p->names[i] && *p->names[i]){
        if((int)i==p->highlighted)focus=n;
        ids[n++]=i;
    }
    unsigned start=(focus/4)*4,count=n-start;
    if(count>4)count=4;
    for(unsigned i=0;i<count;i++)visible[i]=ids[start+i];
    return count;
}

static void rhythm_packs_panel_name(const char *src,char out[96]){
    cb_copy(out,96,(const uint8_t *)src,95);
    if(text_w(&FONT_XS,out)<=145)return;
    unsigned n=panel_len(out);
    if(n>93)n=93;
    while(n){
        n--;
        memcpy(out+n,"...",4);
        if(text_w(&FONT_XS,out)<=145)return;
    }
}

static void rhythm_packs_panel_draw(const struct rhythm_packs_panel *p){
    unsigned rows[4],count=rhythm_packs_panel_rows(p,rows);
    char active[24]="ACTIVE UNKNOWN";
    if(p->active>=0 && p->active<32)panel_value(active,"ACTIVE ",p->active+1,"");
    lcd_fill(0,0,240,240,C_BLACK);
    panel_header("RHYTHM","PACKS",P_SKY,"VIEW ONLY");
    panel_title("Pack map",active);
    panel_stage(85);
    for(unsigned i=0;i<32;i++){
        const int x=4+(i%8)*27,y=3+(i/8)*21;
        const unsigned filled=p->ready && ((p->occupancy&((uint32_t)1<<i)) || (p->names[i] && *p->names[i]));
        const unsigned loaded=p->ready && (int)i==p->active;
        const unsigned cursor=filled && (int)i==p->highlighted;
        const uint16_t border=cursor?P_TEXT:loaded?P_MINT:filled?P_DIM:P_RULE;
        if(loaded || filled)cv_rect(x+1,y+1,23,16,loaded?P_MINT:P_GRID);
        panel_frame(x,y,25,18,border);
        char pad[4];cb_number(i+1,pad);
        cv_text(x+(25-text_w(&FONT_T,pad))/2,y+1,&FONT_T,pad,loaded?C_BLACK:filled?P_TEXT:P_GRAY);
    }
    cv_blit(8,52);

    cv_begin(224,59,C_BLACK);
    if(!count){
        cv_text(4,16,&FONT_XS,p->notice?p->notice:p->ready?"NO NAMED PACKS":"PACK LIST NOT READ",P_GRAY);
    }else for(unsigned row=0;row<count;row++){
        const unsigned id=rows[row];
        const int y=14*row;
        const unsigned loaded=(int)id==p->active,cursor=(int)id==p->highlighted;
        char pad[12],name[96];
        panel_value(pad,"",id+1,".");
        rhythm_packs_panel_name(p->names[id],name);
        if(cursor)cv_rect(0,y,224,14,P_GRID);
        cv_text(5,y-1,&FONT_XS,pad,cursor?P_TEXT:P_GRAY);
        cv_text(33,y-1,&FONT_XS,name,P_TEXT);
        if(loaded)cv_text(182,y-1,&FONT_XS,"ACTIVE",P_MINT);
    }
    cv_blit(8,139);
    panel_keys(PK("SEL","Browse",P_SKY),PK("RHYTHM","Pad + Play",P_MINT),PN);
}

#endif
