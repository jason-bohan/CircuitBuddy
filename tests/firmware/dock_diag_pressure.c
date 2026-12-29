/* Use the real bounded logical display sender with the usual fake MIDI queue. */
#define main old_pressure_main
#include "logical_pressure.c"
#undef main

int main(void){
    cb_logical_reset(&sinks[1]);
    /* USB subscribers and ordinary display requests never arm tracing. */
    assert(phone_request(0x467df004,TO_USB));
    assert(!phone_request(0xf7035307,TO_USB));
    assert(!dock_diag.enabled);
    assert(phone_request(0x467df004,TO_BLE_HOST));
    assert(phone_request(0xf7025307,TO_BLE_HOST));
    assert(!dock_diag.enabled);
    assert(phone_request(0x467df004,TO_BLE_HOST));
    assert(phone_request(0xf7035307,TO_BLE_HOST));
    assert(dock_diag.enabled);
    dock_diag.host=1;
    /* Overflow discards oldest, not latest; time and high bits survive. */
    for(unsigned i=0;i<DD_CAP+6;i++)dock_diag_event(DD_RX,0xab,125,i);
    assert(dock_diag.count==DD_CAP && dock_diag.lost==6);
    uint8_t p[47];
    assert(dock_diag_payload(p,4)==47);
    assert(p[4]==6 && p[6]==4 && p[12]==DD_RX && p[13]==1 && p[14]==43 && p[16]==6);
    /* On-wire trace never competes with a near-full display queue. */
    free_slots[1]=31;phone_diagnostic_step();
    assert(free_slots[1]==31 && dock_diag.frame==0);
    free_slots[1]=64;phone_diagnostic_step();
    assert(free_slots[1]>=32 && dock_diag.frame==1 && dock_diag.count==DD_CAP-4);
    assert(!sinks[1].in_sysex);
    unsigned before=dock_diag.count;
    phone_diagnostic_step();
    assert(dock_diag.count==before && dock_diag.frame==1);
    unsigned session=dock_diag.session;
    assert(phone_request(0x467df004,TO_BLE_HOST));
    assert(phone_request(0xf7035307,TO_BLE_HOST));
    assert(dock_diag.session==session && dock_diag.count==before);
    assert(phone_request(0x467df004,TO_BLE_HOST));
    assert(phone_request(0xf7045307,TO_BLE_HOST));
    assert(!dock_diag.enabled && !dock_diag.count);
    assert(phone_request(0x467df004,TO_BLE_HOST));
    assert(phone_request(0xf7035307,TO_BLE_HOST));
    assert(dock_diag.enabled && dock_diag.session!=session && !dock_diag.count && !dock_diag.lost);
    /* Exclude clocks, SysEx bodies and high-rate outgoing envelope CC. */
    dock_diag_midi(0x0000f80f,DD_RX);
    dock_diag_midi(0x00002004,DD_RX);
    dock_diag_midi(0x001db00b,DD_TX);
    assert(!dock_diag.count);
    dock_diag_midi(0x5008b00b,DD_TX);
    assert(dock_diag.count==1);
    /* A normal display subscription cannot extend the diagnostic lease. */
    dock_diag.heard=plat_ms()-DD_TTL-1;
    phone_diagnostic_step();
    assert(!dock_diag.enabled && !dock_diag.count);
    return 0;
}
