/*
 * FF1 Origins: Widescreen 16:9 (mods/preloaded/packages/ff1.widescreen).
 *
 * W3 (notes.txt, v1.1 W3 reading): towns, castles and caves are drawn by three
 * routines of the map overlay that always cover 18 tile columns, which ends
 * the map inside the wider picture (a crawling edge). The world map already
 * draws 27 columns and needs nothing.
 *
 *   window builder 0x800C8BF0  fills the tile table 0x8013A040 (18 x 17,
 *                              u16, row-major) starting one column left of
 *                              the camera's tile; the map wraps.
 *   tile renderer  0x800C8514  draws two layers of 16x16 tiles from that
 *                              table: x = column*16 - ((camX & 15) + 8).
 *   roof renderer  0x800C486C  draws the roof tiles (GP0 7Dh) over people,
 *                              from the same table; its packets sit right
 *                              after the 306 tile packets of each layer.
 *
 * While this switch is on, eleven instructions are changed so all three cover
 * 24 columns (3 more on each side): start column camX/16 - 4, x - 48, loop
 * bounds 18 -> 24, the two fixed table reads at the party's position
 * (row 9 / row 7, column 8 -> 11 with 24 per row), and the roof packets move
 * behind the 408 tile packets (the table already holds the world map's
 * 27 x 17, so 24 x 17 fits). The overlay is loaded again at every map change,
 * so each guest VBlank checks the words and writes any that are back to the
 * game's own value. Nothing is written unless every site holds either the
 * game's own or our value and the anchor words match.
 */
#include "mod_plugins.h"

#include <stdint.h>
#include <stdio.h>

typedef struct { uint32_t addr, orig, wide; } Ff1wSite;

static const Ff1wSite s_map_sites[] = {
    /* tile renderer 0x800C8514 */
    { 0x800C85C0u, 0x24630008u, 0x24630038u },   /* addiu v1, v1, 8   -> 56   (x - 48)        */
    { 0x800C890Cu, 0x2BC20012u, 0x2BC20018u },   /* slti v0, fp, 18   -> 24   (columns)       */
    { 0x800C8990u, 0x94430154u, 0x944301C6u },   /* lhu v1, 340(v0)   -> 454  (row 9, col 11) */
    { 0x800C8998u, 0x241E0008u, 0x241E000Bu },   /* addiu fp, zero, 8 -> 11                   */
    { 0x800C89B8u, 0x241E0008u, 0x241E000Bu },   /* addiu fp, zero, 8 -> 11                   */
    { 0x800C89C4u, 0x9443010Cu, 0x94430166u },   /* lhu v1, 268(v0)   -> 358  (row 7, col 11) */
    /* window builder 0x800C8BF0 */
    { 0x800C8CC8u, 0x2442FFFFu, 0x2442FFFCu },   /* addiu v0, v0, -1  -> -4   (first column)  */
    { 0x800C8E6Cu, 0x2A620012u, 0x2A620018u },   /* slti v0, s3, 18   -> 24                   */
    /* roof renderer 0x800C486C */
    { 0x800C48B0u, 0x24630008u, 0x24630038u },   /* addiu v1, v1, 8   -> 56                   */
    { 0x800C4C00u, 0x2A420012u, 0x2A420018u },   /* slti v0, s2, 18   -> 24                   */
    { 0x800C4930u, 0x2463CBD8u, 0x2463D700u },   /* layer 1 roofs: +306*28 -> +408*28         */
    { 0x800C4944u, 0x244D2178u, 0x244D2CA0u },   /* layer 2 roofs: +8568   -> +11424          */
};

/* W4: townspeople (one routine for every person, 0x800DA638). Two checks
 * decide whether a person is drawn: its tile column relative to the camera's
 * (byte 0x800BDF98) + 9 must be < 19, i.e. 9 tiles either side of the party;
 * and its screen x + 16 must be < 280 (unsigned, so x in -16..263). After the
 * check the routine takes 8 off x (and 8 off y). Widened: 12 tiles either
 * side (+12 < 25), and x + 64 < 376 (x in -64..311), then 56 off x so the
 * person is drawn exactly where it was. Rows and y are unchanged. */
static const Ff1wSite s_people_sites[] = {
    { 0x800DA8D8u, 0x24420009u, 0x2442000Cu },   /* addiu v0, v0, 9    -> 12                  */
    { 0x800DA8F0u, 0x2C420013u, 0x2C420019u },   /* sltiu v0, v0, 19   -> 25                  */
    { 0x800DAEC0u, 0x24420010u, 0x24420040u },   /* addiu v0, v0, 16   -> 64   (x + 64)       */
    { 0x800DAF28u, 0x2C820118u, 0x2C820178u },   /* sltiu v0, a0, 280  -> 376                 */
    { 0x800DAF4Cu, 0x2482FFF8u, 0x2482FFC8u },   /* addiu v0, a0, -8   -> -56                 */
};

#define FF1W_N(a) ((int)(sizeof a / sizeof a[0]))

/* The VBlank plugin only runs when the Widescreen switch is on (the package
 * gate); its activation (aspect, full-2D) is in ff1_easy_on_the_eyes.c. */
static unsigned long long s_applied = 0;

static int ff1w_map_code_present(void) {
    return psx_mod_read_word(0x800C862Cu) == 0x2402007Cu &&   /* li v0, 0x7C (tile code)   */
           psx_mod_read_word(0x800C87C4u) == 0x2403007Cu &&   /* li v1, 0x7C               */
           psx_mod_read_word(0x800C8BF0u) == 0x27BDFFC0u &&   /* builder: addiu sp, -64    */
           psx_mod_read_word(0x800C486Cu) == 0x27BDFFC0u &&   /* roofs:   addiu sp, -64    */
           psx_mod_read_word(0x800C48E0u) == 0x2413007Du;     /* li s3, 0x7D (roof code)   */
}

static int ff1w_people_code_present(void) {
    return psx_mod_read_word(0x800DA638u) == 0x27BDFFA0u &&   /* addiu sp, sp, -96          */
           psx_mod_read_word(0x800DA9B0u) == 0x2C420011u &&   /* sltiu v0, v0, 17 (rows)    */
           psx_mod_read_word(0x800DAF44u) == 0x2C420108u;     /* sltiu v0, v0, 264 (y)      */
}

/* Writes our words if every site holds the game's or our value; returns 1 if
 * anything was written. */
static int ff1w_apply(const Ff1wSite *sites, int n) {
    int need = 0;
    for (int i = 0; i < n; i++) {
        const uint32_t w = psx_mod_read_word(sites[i].addr);
        if (w == sites[i].orig) need = 1;
        else if (w != sites[i].wide) return 0;                /* not the code we know */
    }
    if (!need) return 0;
    for (int i = 0; i < n; i++)
        if (psx_mod_read_word(sites[i].addr) != sites[i].wide)
            psx_mod_write_code_word(sites[i].addr, sites[i].wide);
    return 1;
}

static unsigned long long s_people_applied = 0;

static void ff1w_vblank(void) {
    if (ff1w_map_code_present() && ff1w_apply(s_map_sites, FF1W_N(s_map_sites)) &&
        s_applied++ % 50 == 0)
        fprintf(stdout, "psxrecomp: FF1 widescreen: towns drawn 24 columns wide (%llu map loads)\n",
                s_applied);
    if (ff1w_people_code_present() && ff1w_apply(s_people_sites, FF1W_N(s_people_sites)) &&
        s_people_applied++ % 50 == 0)
        fprintf(stdout, "psxrecomp: FF1 widescreen: people shown 12 tiles either side (%llu loads)\n",
                s_people_applied);
}

PSX_MOD_CONSTRUCTOR(ff1_register_widescreen) {
    (void)psx_mod_register_vblank_plugin("ff1.widescreen", ff1w_vblank);
}
