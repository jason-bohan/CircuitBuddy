/* SPDX-License-Identifier: MPL-2.0 */
#ifndef CB_WIRE_H
#define CB_WIRE_H

#include <stdint.h>

/* Shared freestanding wire, CRC-32, USB-MIDI SysEx CIN framing, and string
 * helpers for FM-1 firmware (single-TU static linkage, 0 B static RAM). */

/* IEEE 802.3 CRC-32 single-byte step (polynomial 0xEDB88320). */
static uint32_t cb_crc32_byte(uint32_t crc, uint8_t byte) {
    crc ^= byte;
    for (unsigned bit = 0; bit < 8u; bit++)
        crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0xedb88320u);
    return crc;
}

/* Encode a 32-bit unsigned integer into 8 big-endian 4-bit nibbles (0..15). */
static void cb_encode_u32_nibbles(uint8_t *out, uint32_t value) {
    for (unsigned i = 0; i < 8u; i++)
        out[i] = (uint8_t)((value >> (28u - 4u * i)) & 0x0fu);
}

/* Pack 1..3 bytes of a SysEx message into one 32-bit USB-MIDI CIN packet.
 * CIN 4 = SysEx start/continue (3 bytes, more follow); CIN 5/6/7 = SysEx ends
 * with 1/2/3 bytes respectively. */
static inline uint32_t cb_usb_midi_sysex_packet(unsigned remaining, uint8_t b0, uint8_t b1, uint8_t b2) {
    unsigned cin = remaining > 3u ? 4u : 4u + remaining;
    uint32_t pkt = cin | ((uint32_t)b0 << 8);
    if (remaining > 1u) pkt |= (uint32_t)b1 << 16;
    if (remaining > 2u) pkt |= (uint32_t)b2 << 24;
    return pkt;
}

/* Send a complete SysEx byte buffer over a USB/BLE MIDI port if the queue has
 * enough room for every 3-byte packet. Returns 1 on success, 0 if busy. */
static int cb_usb_midi_send_sysex(unsigned port, const uint8_t *msg, unsigned len) {
    if (plat_midi_out_room(port) < (len + 2u) / 3u) return 0;
    for (unsigned i = 0; i < len; i += 3u) {
        unsigned left = len - i;
        uint8_t b1 = left > 1u ? msg[i + 1u] : 0u;
        uint8_t b2 = left > 2u ? msg[i + 2u] : 0u;
        plat_midi_send(cb_usb_midi_sysex_packet(left, msg[i], b1, b2), port);
    }
    return 1;
}

/* Freestanding string comparisons (FM-1 image links without libc). */
static int cb_str_eq(const char *a, const char *b) {
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}

static unsigned cb_str_eq_n(const char *a, const char *b, unsigned max_len) {
    while (max_len && *a && *a == *b) { a++; b++; max_len--; }
    return !max_len || *a == *b;
}

#endif
