/* SPDX-License-Identifier: MPL-2.0 */
/* Keep the existing 64 four-byte notes per page. A Scan block is keyed by
   the leased note page, so Verse/Fill table swaps carry locks with their
   notes, and a part with no locks consumes no additional pool pages. */
struct hp_scan_block { uint16_t page; uint8_t value[HP_NOTES_PAGE]; };
enum { HP_SCAN_BLOCKS = 3 };
struct hp_scan_page { uint16_t next; struct hp_scan_block blocks[HP_SCAN_BLOCKS]; };
_Static_assert(sizeof(struct hp_scan_page)<=TRACK_BLOCK*2,"Scan blocks fit one pool page");
static struct hp_scan_block *hp_scan_block(unsigned page,int make){
    struct hp_dir *d=hp_table(0);
    if(!d)return 0;
    struct hp_scan_block *empty=0;
    for(unsigned id=d->scan_root;id!=HP_NONE;){
        struct hp_scan_page *s=(struct hp_scan_page *)track_pcm[id];
        for(unsigned k=0;k<HP_SCAN_BLOCKS;k++){
            if(s->blocks[k].page==page)return &s->blocks[k];
            if(!empty && s->blocks[k].page==HP_NONE)empty=&s->blocks[k];
        }
        id=s->next;
    }
    if(!make)return 0;
    if(!empty){
        uint16_t id=hp_lease();
        if(id==HP_NONE)return 0;
        struct hp_scan_page *s=(struct hp_scan_page *)track_pcm[id];
        memset(s,0,sizeof *s);
        s->next=d->scan_root;d->scan_root=id;
        for(unsigned k=0;k<HP_SCAN_BLOCKS;k++)s->blocks[k].page=HP_NONE;
        empty=&s->blocks[0];
    }
    empty->page=(uint16_t)page;
    return empty;
}
static unsigned hp_scan_get(struct hp_part *p,unsigned i){
    struct hp_scan_block *b=hp_scan_block(p->pages[i/HP_NOTES_PAGE],0);
    return b?b->value[i%HP_NOTES_PAGE]:0;
}
static void hp_scan_gc(void){
    struct hp_dir *d=hp_table(0);
    if(!d)return;
    uint16_t *link=&d->scan_root;
    while(*link!=HP_NONE){
        unsigned id=*link,live=0;
        struct hp_scan_page *s=(struct hp_scan_page *)track_pcm[id];
        for(unsigned k=0;k<HP_SCAN_BLOCKS;k++){
            struct hp_scan_block *b=&s->blocks[k];unsigned used=0;
            if(b->page==HP_NONE)continue;
            for(unsigned i=0;i<HP_NOTES_PAGE;i++)used|=b->value[i];
            if(!used)b->page=HP_NONE;else live=1;
        }
        if(live)link=&s->next;
        else{*link=s->next;hp_give(id);}
    }
}
static int hp_scan_put(struct hp_part *p,unsigned i,unsigned value){
    struct hp_scan_block *b=hp_scan_block(p->pages[i/HP_NOTES_PAGE],value!=0);
    if(!b)return !value;
    if(b->value[i%HP_NOTES_PAGE]==value)return 1;
    b->value[i%HP_NOTES_PAGE]=(uint8_t)value;
    if(!value)hp_scan_gc();
    return 1;
}
static void hp_scan_clear(void){
    struct hp_dir *d=hp_table(0);
    if(!d)return;
    while(d->scan_root!=HP_NONE){
        unsigned id=d->scan_root;
        d->scan_root=((struct hp_scan_page *)track_pcm[id])->next;
        hp_give(id);
    }
}
static unsigned hp_scan_index(struct hp_part *p,struct hp_note *n){
    for(unsigned i=0;i<p->count;i++)if(hp_at(p,i)==n)return i;
    return p->count;
}
