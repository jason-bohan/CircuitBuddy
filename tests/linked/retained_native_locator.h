/* SPDX-License-Identifier: MPL-2.0
 * Candidate persistent locator for #1231, NOT an assigned production format.
 * The name only says where to try reading old native bytes. The actual
 * old title, Parts, Knobs and native content must independently verify.
 */
#ifndef CB_TEST_RETAINED_NATIVE_LOCATOR_H
#define CB_TEST_RETAINED_NATIVE_LOCATOR_H
#include <stdint.h>
#include <string.h>

enum { RNL_NAME=27, RNL_BYTES=11 };
static inline unsigned rnl_name(char out[RNL_NAME+1],unsigned pack,unsigned source,
                                unsigned gen,unsigned target,uint32_t native_crc,uint32_t title_crc){
    if(!pack || pack>31 || source>63 || !gen || gen>127 || target>63 || target==source)return 0;
    uint32_t ctx=(pack<<13)|(source<<7)|gen;
    uint8_t raw[RNL_BYTES];
    for(unsigned i=0;i<3;i++)raw[i]=(uint8_t)(ctx>>(16u-8u*i));
    for(unsigned i=0;i<4;i++){
        raw[3+i]=(uint8_t)(native_crc>>(24u-8u*i));
        raw[7+i]=(uint8_t)(title_crc>>(24u-8u*i));
    }
    out[0]=(char)('0'+target/10);out[1]=(char)('0'+target%10);
    memcpy(out+2,"_R1",3);
    static const char base32[]="ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
    unsigned n=5,bits=0;uint32_t acc=0;
    for(unsigned i=0;i<RNL_BYTES;i++){
        acc=(acc<<8)|raw[i];bits+=8;
        while(bits>=5){bits-=5;out[n++]=base32[(acc>>bits)&31u];}
    }
    if(bits)out[n++]=base32[(acc<<(5-bits))&31u];
    memcpy(out+n,".ncs",5);return n+4;
}
static inline int rnl_match(const char *name,unsigned len,unsigned pack,unsigned source,
                            unsigned gen,unsigned target,uint32_t native_crc,uint32_t title_crc){
    char expected[RNL_NAME+1];
    return len==RNL_NAME && rnl_name(expected,pack,source,gen,target,native_crc,title_crc)==len &&
        !memcmp(name,expected,len);
}
#endif
