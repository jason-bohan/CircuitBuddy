/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_TEST_SONG_REVISION_BINDING_H
#define CB_TEST_SONG_REVISION_BINDING_H
#include <stdint.h>
#include "cb-protocol.h"

/* #1231 candidate only, NOT a production format assignment. The existing
 * v3 knob pairing bytes (16) stay intact; a proposed v4 appends the exact
 * intended title WAV size and verified record-core CRC-32 (8 bytes, LE).
 * Do not use its whole-file CRC: the embedded checksum and fixed suffix
 * make equal-length valid title WAVs have the same CRC codeword residue.
 * The title observer must separately validate its format/native/pack/slot.
 * A new name is not published until its expected title file verifies; a
 * deliberate keep-name can reference the exact old verified title instead.
 * No extra PCM file for the binding; no automatic rollback of native bytes.
 */
enum { SRB_PAIR3=16, SRB_PAIR4=24 };
enum srb_state { SRB_UNVERIFIED, SRB_LEGACY, SRB_COMPLETE };
enum srb_open { SRB_PARTIAL, SRB_MANUAL_LEGACY, SRB_CURRENT, SRB_OFFER_PREVIOUS };
/* Whole-file CRC for native/Parts, verified st_record core CRC for Title. */
struct srb_file { uint32_t size,crc; uint8_t verified; };
static inline uint32_t srb_le32(const uint8_t *p){
    return (uint32_t)p[0]|(uint32_t)p[1]<<8|(uint32_t)p[2]<<16|(uint32_t)p[3]<<24;
}
static inline int srb_exact(const struct srb_file *f,uint32_t size,uint32_t crc){
    return f && f->verified==1 && size && f->size==size && f->crc==crc;
}
/* Only call with a structurally verified Knobs record and an independently
   read/verified native project, Parts and title for this exact destination.
   Matching native CRC or separate generation counters alone is insufficient. */
static inline enum srb_state srb_check(unsigned version,const uint8_t *pair,unsigned len,
        const struct srb_file *native,const struct srb_file *parts,const struct srb_file *title){
    if(version>=1 && version<=3)return SRB_LEGACY;
    if(version!=4 || !pair || len!=SRB_PAIR4 || pair[0]!=3 || pair[1]>=128 ||
       !(pair[2]|pair[3]) || ((unsigned)pair[2]+256u*pair[3])>9999u)return SRB_UNVERIFIED;
    if(!srb_exact(native,CB_RUSE_PROJECT_SIZE,srb_le32(pair+12)) ||
       !srb_exact(parts,srb_le32(pair+4),srb_le32(pair+8)) ||
       !srb_exact(title,srb_le32(pair+16),srb_le32(pair+20)))return SRB_UNVERIFIED;
    return SRB_COMPLETE;
}
/* A separate locator/history validator must establish unique newest/previous
   generations before calling this. Never silently open the older revision. */
static inline enum srb_open srb_choose(enum srb_state newest,enum srb_state previous){
    if(newest==SRB_COMPLETE)return SRB_CURRENT;
    if(newest==SRB_LEGACY)return SRB_MANUAL_LEGACY;
    return previous==SRB_COMPLETE?SRB_OFFER_PREVIOUS:SRB_PARTIAL;
}
#endif
