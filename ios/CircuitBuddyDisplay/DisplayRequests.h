/* SPDX-License-Identifier: MPL-2.0 */
#pragma once
#include "LogicalState.h"

/* One-second connection timer, starting at zero on each fresh endpoint. */
static inline int cb_display_request(unsigned long tick, bool logical, bool mirror_ready) {
    if (tick % 2 == 0) return CB_LOGICAL_REQUEST;
    if (logical) return -1;
    return tick % (mirror_ready ? 60 : 4) == 1 ? 1 : 0;
}
