/*
 * FF1 Origins: "World Map Dash" (mods/preloaded/packages/ff1.world-map-dash).
 *
 * Measured Nov 27 (notes.txt Step 8): towns and the world map move the camera
 * (0x80191914 X, 0x80191918 Y, pixels) with their own code, but both read the
 * same run flag, bit 0 of the byte at 0x80083E36: set = 2 px per step instead
 * of 1. In towns the game sets it at the start of each step when Circle is
 * held (pad word 0x800889E0 & 0x2000). On the world map nothing sets it, so
 * Circle does nothing there. The world-map movement code (overlay, function
 * 0x800EE548) already handles the flag, including its step counting.
 *
 * Once per game step (guest VBlank) this sets or clears that bit from Circle,
 * like the town code does, but only where a step begins: when the party
 * stands still, or when the camera is back on the 16-px grid phase it last
 * stood on. So a run never starts or stops halfway into a tile. In towns the
 * game's own code decides again at every step start, so this changes nothing
 * there. Only while the world-map movement code is in memory (signature words).
 */
#include "mod_plugins.h"

#include <stdint.h>
#include <stdio.h>

#define FF1D_FLAG   0x80083E36u
#define FF1D_PAD    0x800889E0u
#define FF1D_CIRCLE 0x2000u
#define FF1D_CAM_X  0x80191914u
#define FF1D_CAM_Y  0x80191918u

static int      s_have_last = 0, s_have_phase = 0;
static uint32_t s_last_x, s_last_y, s_phase_x, s_phase_y;
static unsigned long long s_runs = 0;

static int ff1d_world_code_present(void) {
    return psx_mod_read_word(0x800EE548u) == 0x27BDFFC8u &&   /* addiu sp, sp, -56     */
           psx_mod_read_word(0x800EE790u) == 0x3C078019u &&   /* lui a3, 0x8019        */
           psx_mod_read_word(0x800EE7ACu) == 0x9046014Fu &&   /* lbu a2, 335(v0)       */
           psx_mod_read_word(0x800EE7BCu) == 0x91043E36u;     /* lbu a0, 0x3E36(t0)    */
}

static void ff1_world_map_dash_vblank(void) {
    if (!ff1d_world_code_present()) { s_have_last = 0; return; }
    const uint32_t x = psx_mod_read_word(FF1D_CAM_X), y = psx_mod_read_word(FF1D_CAM_Y);
    const int still = s_have_last && x == s_last_x && y == s_last_y;
    s_last_x = x; s_last_y = y; s_have_last = 1;
    if (still) { s_phase_x = x & 15u; s_phase_y = y & 15u; s_have_phase = 1; }
    const int on_grid = s_have_phase && (x & 15u) == s_phase_x && (y & 15u) == s_phase_y;
    if (!still && !on_grid) return;                 /* halfway into a tile: leave it */
    const uint8_t f = psx_mod_read_byte(FF1D_FLAG);
    const int want = (psx_mod_read_word(FF1D_PAD) & FF1D_CIRCLE) != 0;
    if (want && !(f & 1u)) {
        psx_mod_write_byte(FF1D_FLAG, (uint8_t)(f | 1u));
        if (++s_runs % 50 == 1) fprintf(stdout, "psxrecomp: World Map Dash: run started (%llu)\n", s_runs);
    } else if (!want && (f & 1u)) {
        psx_mod_write_byte(FF1D_FLAG, (uint8_t)(f & ~1u));
    }
}

static void ff1_world_map_dash_activate(void) {
    fprintf(stdout, "psxrecomp: World Map Dash is on (hold Circle)\n");
}

PSX_MOD_CONSTRUCTOR(ff1_register_world_map_dash) {
    (void)psx_mod_register_vblank_plugin("ff1.world-map-dash", ff1_world_map_dash_vblank);
    (void)psx_mod_register_activation_plugin("ff1.world-map-dash", ff1_world_map_dash_activate);
}
