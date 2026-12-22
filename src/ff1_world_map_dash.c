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

/* Dec 22: 'Airship: Half Speed' is gone (it broke landing and boarding, notes A8). It changed these words of the
 * world-map mover, and save states made while it was on still hold them, so loading one brought the bug back with
 * the switch off. Put the game's words back wherever v1's or v2's are found. */
typedef struct { uint32_t addr, orig, v2, v1; } Ff1dMover;
static const Ff1dMover s_mover[] = {
    { 0x800EDDA4u, 0x24A3FFF8u, 0x24A3FFFCu, 0x24A3FFFCu },   /* up:    camera y - 8    */
    { 0x800EDDB4u, 0x24420001u, 0x24420001u, 0x24420004u },   /*        step count + 1  */
    { 0x800EDDCCu, 0x000210C0u, 0x00021040u, 0x00021000u },   /*        count << 3      */
    { 0x800EE2E0u, 0x24A30008u, 0x24A30004u, 0x24A30004u },   /* down                   */
    { 0x800EE2F0u, 0x24420001u, 0x24420001u, 0x24420004u },
    { 0x800EE308u, 0x000210C0u, 0x00021040u, 0x00021000u },
    { 0x800EE818u, 0x24A3FFF8u, 0x24A3FFFCu, 0x24A3FFFCu },   /* left                   */
    { 0x800EE828u, 0x24420001u, 0x24420001u, 0x24420004u },
    { 0x800EE840u, 0x000210C0u, 0x00021040u, 0x00021000u },
    { 0x800EED54u, 0x24A30008u, 0x24A30004u, 0x24A30004u },   /* right                  */
    { 0x800EED64u, 0x24420001u, 0x24420001u, 0x24420004u },
    { 0x800EED7Cu, 0x000210C0u, 0x00021040u, 0x00021000u },
};
static void ff1d_airship_speed_back(void) {
    const int n = (int)(sizeof s_mover / sizeof s_mover[0]);
    int need = 0;
    if (psx_mod_read_word(0x800EDDA8u) != 0xACE31918u || psx_mod_read_word(0x800EE2E4u) != 0xACE31918u ||
        psx_mod_read_word(0x800EE81Cu) != 0xACE31914u || psx_mod_read_word(0x800EED58u) != 0xACE31914u) return;
    for (int i = 0; i < n; i++) {
        const uint32_t w = psx_mod_read_word(s_mover[i].addr);
        if (w == s_mover[i].orig) continue;
        if (w != s_mover[i].v2 && w != s_mover[i].v1) return;   /* not the code we know */
        need = 1;
    }
    if (!need) return;
    for (int i = 0; i < n; i++)
        if (psx_mod_read_word(s_mover[i].addr) != s_mover[i].orig)
            psx_mod_write_code_word(s_mover[i].addr, s_mover[i].orig);
    fprintf(stdout, "psxrecomp: FF1 airship: old half-speed code in this save state, the game's own speed put back\n");
}

static void ff1_world_map_dash_vblank(void) {
    ff1d_airship_speed_back();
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
