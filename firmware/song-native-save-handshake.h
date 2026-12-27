/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_SONG_NATIVE_SAVE_HANDSHAKE_H
#define CB_SONG_NATIVE_SAVE_HANDSHAKE_H

#include "cb-protocol.h"

/* #1231: optional Arrhythmia native SAVE extension. Stock 7474 has no
 * completion message. Never fall back to a button, CC, or file upload.
 *
 * F0 00 20 29 00 60 13 01 op tx[5] pack slot [status crc[5]] F7
 * op 0 probe, 1 ready, 2 save in place, 3 terminal result (only op 3
 * has the bracketed fields). Both integers are canonical MSB-first 5x7.
 * The receiver must bind READY to this tx and active destination, consume
 * it once, honor Save Lock and report success only after the final stock
 * F_SYNC succeeds.
 *
 * This gate owns no transport or writer. Send each returned frame once,
 * atomically, on the dedicated Rhythm USB link. Poll on context changes
 * and during silence. Drop the frozen lease on any terminal failure.
 */
enum { SNS_PROBE, SNS_READY_REPLY, SNS_SAVE, SNS_RESULT, SNS_SHORT=17, SNS_LONG=23 };
enum { SNS_OK, SNS_REJECTED, SNS_LOCKED, SNS_BUSY, SNS_CANCELLED, SNS_IO_ERROR, SNS_CHANGED };
enum { SNS_IDLE, SNS_PROBING, SNS_READY, SNS_SENT, SNS_READBACK,
       SNS_REFUSED, SNS_UNKNOWN, SNS_UNVERIFIED, SNS_VERIFIED };

/* The owner advances epoch on disconnect, pack/project/transport edges
 * (even away and back), or loss of certainty about the applied project.
 * stopped means confirmed stopped, with no queued load or recording. */
struct sns_context {
    uint32_t epoch;
    uint8_t pack,slot,stopped;
};
struct sns_gate {
    struct sns_context target;
    uint32_t tx,start_ms,budget_ms,snapshot,crc;
    uint8_t phase,status;
};

static inline uint32_t sns_u32(const uint8_t *src){
    uint32_t v=0;
    for(unsigned i=0;i<5;i++)v=(v<<7)|src[i];
    return v;
}
static inline unsigned sns_frame(const struct sns_gate *g,unsigned op,uint8_t *out){
    out[0]=CB_SYSEX_START;out[1]=0;out[2]=0x20;out[3]=0x29;out[4]=0;
    out[5]=0x60;out[6]=0x13;out[7]=1;out[8]=(uint8_t)op;
    for(unsigned i=0;i<5;i++)out[9+i]=(uint8_t)((g->tx>>(28u-7u*i))&127u);
    out[14]=g->target.pack;out[15]=g->target.slot;out[16]=CB_SYSEX_END;
    return SNS_SHORT;
}
static inline int sns_pending(const struct sns_gate *g){
    return g->phase>=SNS_PROBING && g->phase<=SNS_READBACK;
}
static inline void sns_cancel(struct sns_gate *g){
    if(!sns_pending(g))return;
    /* Silence after issue is ambiguous. A reported commit with no matching
       readback is different again. Neither allows the Buddy write. */
    g->phase=g->phase==SNS_READBACK?SNS_UNVERIFIED:g->phase==SNS_SENT?SNS_UNKNOWN:SNS_REFUSED;
}
static inline int sns_poll(struct sns_gate *g,const struct sns_context *live,uint32_t now){
    if(!sns_pending(g))return 0;
    if(!live || live->stopped!=1 || live->epoch!=g->target.epoch ||
       live->pack!=g->target.pack || live->slot!=g->target.slot ||
       now-g->start_ms>=g->budget_ms ||
       (g->phase<=SNS_READY && now-g->start_ms>=2000u)){
        sns_cancel(g);return 0;
    }
    return 1;
}

/* Zero-initialize once per controller. Use strictly increasing nonzero
 * transaction IDs across reconnects. Never wrap or reissue a silent SAVE.
 * The peer's 2-second READY lease is conservatively timed from probe.
 * The outer budget also covers terminal response and exact readback. */
static inline unsigned sns_probe(struct sns_gate *g,const struct sns_context *live,
                                 uint32_t tx,uint32_t now,uint32_t budget,uint8_t out[SNS_SHORT]){
    if(sns_pending(g) || !out || !live || !live->epoch || live->stopped!=1 ||
       !live->pack || live->pack>=32 || live->slot>=64 || tx<=g->tx ||
       !budget || budget>0x7fffffffu)return 0;
    g->target=*live;g->tx=tx;g->start_ms=now;g->budget_ms=budget;
    g->snapshot=g->crc=0;g->status=255;g->phase=SNS_PROBING;
    return sns_frame(g,SNS_PROBE,out);
}

/* Only the explicit confirmation path calls this after capacity/ownership
 * preflight and freezing the named Buddy revision. Pass a nonzero unique
 * snapshot lease ID. The pending gate cannot generate a second request. */
static inline unsigned sns_confirm(struct sns_gate *g,const struct sns_context *live,
                                   uint32_t now,uint32_t snapshot,uint8_t out[SNS_SHORT]){
    if(!sns_poll(g,live,now) || g->phase!=SNS_READY)return 0;
    if(!out || !snapshot){sns_cancel(g);return 0;}
    g->snapshot=snapshot;g->phase=SNS_SENT;
    return sns_frame(g,SNS_SAVE,out);
}

/* Only accept complete SysEx messages from the Rhythm link (including
 * F0/F7). Unrelated or stale traffic never extends
 * the deadline. A result cannot substitute for READY, nor authorize a write. */
static inline void sns_receive(struct sns_gate *g,const struct sns_context *live,uint32_t now,
                               const uint8_t *m,unsigned n){
    if(!sns_poll(g,live,now) || !m || (n!=SNS_SHORT && n!=SNS_LONG))return;
    if(m[0]!=CB_SYSEX_START || m[1] || m[2]!=0x20 || m[3]!=0x29 || m[4] ||
       m[5]!=0x60 || m[6]!=0x13 || m[7]!=1 || m[n-1]!=CB_SYSEX_END)return;
    for(unsigned i=8;i<n-1;i++)if(m[i]>127)return;
    if(m[9]>15 || sns_u32(m+9)!=g->tx)return;
    if(g->phase==SNS_PROBING && m[8]==SNS_READY_REPLY && n==SNS_SHORT){
        if(m[14]!=g->target.pack || m[15]!=g->target.slot){sns_cancel(g);return;}
        g->phase=SNS_READY;
    }else if((g->phase==SNS_SENT || g->phase==SNS_PROBING) && m[8]==SNS_RESULT && n==SNS_LONG){
        /* A failed probe can carry a terminal refusal, never success. */
        if(g->phase==SNS_PROBING && m[16]==SNS_OK)return;
        if(m[14]!=g->target.pack || m[15]!=g->target.slot || m[17]>15 ||
           m[16]>SNS_CHANGED || (m[16] && sns_u32(m+17))){sns_cancel(g);return;}
        g->status=m[16];
        if(g->status!=SNS_OK){
            /* Either error may have been observed after native writes. */
            int uncertain=g->status==SNS_IO_ERROR || g->status==SNS_CHANGED;
            g->phase=g->phase==SNS_SENT && uncertain?SNS_UNKNOWN:SNS_REFUSED;
            return;
        }
        g->crc=sns_u32(m+17);g->phase=SNS_READBACK;
    }
}

/* Start an independent DR_SONG_PROJECT read only on entering SNS_READBACK.
 * Pass its bound transaction, address, exact length, snd_valid result and
 * CRC (~direct.crc) only after packet order and footer checks. On failure
 * cancel immediately. Recheck current identity and the still-held lease.
 * A true return transfers that lease ONCE to Buddy, never to a new snapshot.
 * No CRC change is required when the native project was already current. */
struct sns_readback {
    uint32_t tx,size,crc;
    uint8_t pack,slot,valid;
};
static inline int sns_finish(struct sns_gate *g,const struct sns_context *live,uint32_t now,
                             uint32_t snapshot,const struct sns_readback *r){
    if(!sns_poll(g,live,now) || g->phase!=SNS_READBACK)return 0;
    if(!r || r->valid!=1 || r->tx!=g->tx || r->pack!=g->target.pack || r->slot!=g->target.slot ||
       r->size!=CB_RUSE_PROJECT_SIZE || r->crc!=g->crc || snapshot!=g->snapshot){
        sns_cancel(g);return 0;
    }
    g->phase=SNS_VERIFIED;return 1;
}
#endif
