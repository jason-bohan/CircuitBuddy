/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include "plat.h"
#define APP_NAME "CIRCUITBUDDY"
#define APP_SPLASH_RGB RGB(104,195,216)
#define APP_BLOCK 256u
#define APP_SYSEX
#define APP_USB_HOST_NAME
#define APP_TOUCH
#define APP_REDRAW
#define APP_HOST_EXPECT
#define APP_BLE_AT_BOOT 0
/* Keep the calibration and BLE object numbers and sector pairs unchanged. */
enum { OBJ_PANEL, OBJ_BLE, OBJ_BUDDY_KNOBS, OBJ_NOBJ };
#define APP_STORE_MAP {0xDC000u, 0xDE000u, 0xDA000u}
void app_init(void);
void app_render(int32_t *lr, uint32_t n, uint32_t master_q12);
void app_ui_init(void);
void app_frame(void);
void app_redraw(void);
void app_input_only(void);
void app_panic(void);
void app_say(const char *a, const char *b);
int app_sysex(const uint8_t *p, uint32_t n);
int app_expect(const char *what,int *got);
