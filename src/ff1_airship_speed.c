/*
 * FF1 Origins: Airship at half speed (mods/preloaded/packages/ff1.airship-speed).
 *
 * The world-map mover (overlay, around 0x800EDD00..0x800EED90) moves the camera
 * (0x80191914 x / 0x80191918 y) by 1 px a step on foot, 2 running or on the
 * ship and 8 in the airship (vehicle byte 0x800BDF9F == 3); one branch per
 * direction. The airship branch then counts the step: counter = (counter + 1)
 * << 3, so after 2 steps it reaches 72 >= 15 and the 16 px tile is done.
 * (notes.txt, AIRSHIP speed; writers-20261221-*, ram of state slot 1.)
 *
 * Half speed: the camera moves 4 px a step and the counter goes up by 4
 * (counter + 4, no shift): 4, 8, 12, 16 >= 15 -> the tile is done after 4
 * steps, so the camera stays on the tile grid. Running branches jump past the
 * changed shift, so walking, running and the ship are untouched. Three words a
 * direction; written at every guest VBlank while the switch is on and the
 * anchors match (the overlay is loaded again at map changes).
 */
#include "mod_plugins.h"

#include <stdint.h>
#include <stdio.h>

typedef struct { uint32_t addr, orig, half; } Ff1aSite;

static const Ff1aSite s_sites[] = {
    /* up (y - 8) */
    { 0x800EDDA4u, 0x24A3FFF8u, 0x24A3FFFCu },   /* addiu v1, a1, -8 -> -4 */
    { 0x800EDDB4u, 0x24420001u, 0x24420004u },   /* addiu v0, v0, 1  -> 4  */
    { 0x800EDDCCu, 0x000210C0u, 0x00021000u },   /* sll v0, v0, 3    -> 0  */
    /* down (y + 8) */
    { 0x800EE2E0u, 0x24A30008u, 0x24A30004u },
    { 0x800EE2F0u, 0x24420001u, 0x24420004u },
    { 0x800EE308u, 0x000210C0u, 0x00021000u },
    /* left (x - 8) */
    { 0x800EE818u, 0x24A3FFF8u, 0x24A3FFFCu },
    { 0x800EE828u, 0x24420001u, 0x24420004u },
    { 0x800EE840u, 0x000210C0u, 0x00021000u },
    /* right (x + 8) */
    { 0x800EED54u, 0x24A30008u, 0x24A30004u },
    { 0x800EED64u, 0x24420001u, 0x24420004u },
    { 0x800EED7Cu, 0x000210C0u, 0x00021000u },
};
#define FF1A_N ((int)(sizeof s_sites / sizeof s_sites[0]))

static int ff1a_code_present(void) {   /* the camera stores right after each change */
    return psx_mod_read_word(0x800EDDA8u) == 0xACE31918u &&
           psx_mod_read_word(0x800EE2E4u) == 0xACE31918u &&
           psx_mod_read_word(0x800EE81Cu) == 0xACE31914u &&
           psx_mod_read_word(0x800EED58u) == 0xACE31914u;
}

static unsigned long long s_applied = 0;

static void ff1a_vblank(void) {
    if (!ff1a_code_present()) return;
    int need = 0;
    for (int i = 0; i < FF1A_N; i++) {
        const uint32_t w = psx_mod_read_word(s_sites[i].addr);
        if (w == s_sites[i].orig) need = 1;
        else if (w != s_sites[i].half) return;            /* not the code we know */
    }
    if (!need) return;
    for (int i = 0; i < FF1A_N; i++)
        if (psx_mod_read_word(s_sites[i].addr) != s_sites[i].half)
            psx_mod_write_code_word(s_sites[i].addr, s_sites[i].half);
    if (s_applied++ % 50 == 0)
        fprintf(stdout, "psxrecomp: FF1 airship: half speed (4 px a step; %llu loads)\n", s_applied);
}

PSX_MOD_CONSTRUCTOR(ff1_register_airship_speed) {
    (void)psx_mod_register_vblank_plugin("ff1.airship-speed", ff1a_vblank);
}
