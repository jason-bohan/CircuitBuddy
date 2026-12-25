/* SPDX-License-Identifier: MPL-2.0 */
/* Native Save As readback observer. This is a RAM-only owner acceptance
 * rehearsal, not a native write, an applied-state proof or song publication.
 * Offset and mask semantics are shared with song-native-deps.h. All CRCs
 * are stored byte-aligned because the browser leases two-byte aligned pages. */
enum { SG_SAVE_ARM=10, SG_SAVE_PACK, SG_SAVE_BASE_DIR, SG_SAVE_BASE_SOURCE,
       SG_SAVE_WAIT, SG_SAVE_POST_PACK, SG_SAVE_POST_DIR, SG_SAVE_POST_SOURCE,
       SG_SAVE_POST_DEST, SG_SAVE_MATCH, SG_SAVE_REFUSED, SG_SAVE_READY_PACK, SG_SAVE_FINISH_PACK,
       SG_SAVE_BASE_PCM, SG_SAVE_POST_PCM };
struct song_native_save_check {
    uint8_t target,old_mask,mask,reason,expected,rows,last,occupied[8];
    uint8_t duplicate;   /* Duplicate: an unedited save into the destination, so its bytes must equal the source's */
    uint8_t baseline_rows,dir_crc[4],baseline_dir[4],mask_crc[4],baseline_masks[4];
    uint16_t masks;
};
static void nsg_crc_byte(uint8_t *bytes,uint8_t b){
    uint32_t v=cb_crc32_byte(direct_le32(bytes),b);
    for(unsigned i=0;i<4;i++)bytes[i]=(uint8_t)(v>>(8*i));
}
static void nsg_dir_reset(struct song_native_save_check *v){
    v->expected=255;v->rows=v->last=0;
    memset(v->occupied,0,sizeof v->occupied);memset(v->dir_crc,255,4);
}
static int nsg_occupied(const struct song_native_save_check *v,unsigned slot){
    return slot<64 && !!(v->occupied[slot/8]&(1u<<(slot%8)));
}
static void nsg_mask_reset(struct song_native_save_check *v){
    v->masks=0;v->mask=0;memset(v->mask_crc,255,4);
}
static void nsg_mask_byte(struct song_native_save_check *v,unsigned pos,uint8_t b){
    if(pos<SND_PATTERN_AT)return;
    unsigned rel=pos-SND_PATTERN_AT,p=rel/SND_PATTERN_STRIDE,x=rel%SND_PATTERN_STRIDE;
    if(p>=SND_PATTERN_COUNT || x>=32u*8u || x%8u!=2u)return;
    v->masks++;
    /* Track 1, Pattern 1, Step 4: toggle just the low-six hit mask.
       The upper two bits are not hit positions. */
    if(!p && x==3u*8u+2u)v->mask=b&63u;
    else nsg_crc_byte(v->mask_crc,b&63u);
}
