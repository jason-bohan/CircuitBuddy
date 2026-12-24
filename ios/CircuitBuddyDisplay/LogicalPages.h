/* SPDX-License-Identifier: MPL-2.0 */
/* FM-1 page numbers carried by the logical PAGE message (docs/SECOND_SCREEN.md).
 * They are the values of enum cb_page in firmware/app.c, which the FM-1 sends as is;
 * tests/store/test_display_pages.py keeps the two lists equal. */
#pragma once

enum CBLogicalPage {
    CB_PAGE_SYNTH, CB_PAGE_FX, CB_PAGE_PACKS, CB_PAGE_FILES, CB_PAGE_WAVE, CB_PAGE_SLICE,
    CB_PAGE_RESAMPLE, CB_PAGE_OVERVIEW, CB_PAGE_DRUM, CB_PAGE_ENGINES, CB_PAGE_ROLL, CB_PAGE_KIT,
    CB_PAGE_SLOT, CB_PAGE_BASS, CB_PAGE_CHORD, CB_PAGE_FM, CB_PAGE_ORGAN, CB_PAGE_FORMANT,
    CB_PAGE_BUDDY_PLAY,
    CB_PAGE_MAX = CB_PAGE_BUDDY_PLAY, /* highest page a v1 FM-1 sends */
};
