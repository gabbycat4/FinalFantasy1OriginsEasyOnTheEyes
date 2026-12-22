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
#include <stdlib.h>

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

/* W-A2 (Dec 21): the AIRSHIP ground (notes 'W-A1'..'W-A1d'). The world renderer 0x800C8ED0 draws 27 of the
 * 38 columns its cell table holds (builder 0x800C9B34, start camera tile - 5); the corners are computed every
 * frame by 0x800C9D88 (the game's perspective formula) into a table of 29 columns x 84 B at 0x80139684 that has
 * no room for more. Wide: 38 columns (6 more left, 5 right: the top row needs 5.2 / 3.9 at worst), the corner
 * table moved to 0x800BEC00 (in block 0x800BEA40..0x800BFF40, proven free: no writes in 45 s of flying/landing/menus, no code or pointer reaches
 * it), the parked-vehicle drawing (0x800C9524..) follows the table. Only while the airship view is on
 * (*0x8016ECC4 != 0); the game's words are put back otherwise, so walking stays exactly the game's. */
#define FF1W_AIR_TABLE 0x800BEC00u            /* new corner table: 39 columns x 84 B, plus the writer's
                                               * 5 scratch columns before it: 0x800BEA5C..0x800BF8CC */
static const Ff1wSite s_air_sites[] = {
    /* cell table builder: first column camera tile - 5 -> - 11 */
    { 0x800C9BCCu, 0x2442FFFBu, 0x2442FFF5u },   /* addiu v0, v0, -5    -> -11                 */
    /* corner writer 0x800C9D88: base (table - 420), first column, 29 -> 39 columns, off-screen fill */
    { 0x800C9E08u, 0x3C0D8014u, 0x3C0D800Cu },   /* lui t5, 0x8014      -> 0x800C              */
    { 0x800C9E8Cu, 0x25A394E0u, 0x25A3EA5Cu },   /* addiu v1, t5, 0x801394E0 -> 0x800BEA5C     */
    { 0x800C9F10u, 0x25A894E0u, 0x25A8EA5Cu },   /* addiu t0, t5, (same)                       */
    { 0x800C9E98u, 0x25C2FF40u, 0x25C2FEE0u },   /* addiu v0, t6, -192  -> -288 (6 cells left) */
    { 0x800C9EA8u, 0x2409001Cu, 0x24090026u },   /* addiu t1, zero, 28  -> 38                  */
    { 0x800C9F4Cu, 0x29220022u, 0x2922002Cu },   /* slti v0, t1, 34     -> 44                  */
    /* W-A2b (Dec 22): one corner row more, 17 -> 18. The drawing loop also reads row 17 (the lower edge of the last
     * ground row), which the game never computes in the air: its own table holds a leftover of the last picture on
     * foot, the moved one held zeros (76 torn quads: 'the map goes crazy'). Computed, the bottom row is also right
     * where the game's 8 px bar used to hide its bent edge. */
    { 0x800C9DB0u, 0x24110011u, 0x24110012u },   /* addiu s1, zero, 17  -> 18                  */
    /* drawing loop: corner table, 27 -> 38 columns, row step of the cell table (+22 -> +0) */
    { 0x800C9058u, 0x3C038014u, 0x3C03800Cu },   /* lui v1, 0x8014      -> 0x800C              */
    { 0x800C905Cu, 0x24639684u, 0x2463EC00u },   /* addiu v1, 0x80139684 -> 0x800BEC00         */
    { 0x800C9074u, 0x3C078014u, 0x3C07800Cu },   /* lui a3, 0x8014      -> 0x800C              */
    { 0x800C9078u, 0x24E796DCu, 0x24E7EC58u },   /* addiu a3, 0x801396DC -> 0x800BEC58         */
    { 0x800C90ACu, 0x2403001Au, 0x24030025u },   /* addiu v1, zero, 26  -> 37                  */
    { 0x800C9514u, 0x24840016u, 0x24840000u },   /* addiu a0, a0, 22    -> 0                   */
    /* parked vehicle on the ground: column (tile - camera tile) + 10 / + 11, visible if + 5 < 27 */
    { 0x800C9584u, 0x2462000Au, 0x24620010u },   /* addiu v0, v1, 10    -> 16                  */
    { 0x800C958Cu, 0x24620005u, 0x2462000Bu },   /* addiu v0, v1, 5     -> 11                  */
    { 0x800C9590u, 0x2C42001Bu, 0x2C420026u },   /* sltiu v0, v0, 27    -> 38                  */
    { 0x800C95C8u, 0x3C058014u, 0x3C05800Cu },   /* lui a1, 0x8014      -> 0x800C              */
    { 0x800C95CCu, 0x24A594E0u, 0x24A5EA5Cu },   /* addiu a1, 0x801394E0 -> 0x800BEA5C         */
    { 0x800C95D4u, 0x2463000Bu, 0x24630011u },   /* addiu v1, v1, 11    -> 17                  */
};
/* the sky strip (built at 0x800C8ED0): x 8..248 -> -44..300, and its top y 8 -> 0, because the wide picture has
 * no black bar there (stage 2; PSX_FF1_AIR_WIDE_SKY=0 = the game's) */
static const Ff1wSite s_air_sky_sites[] = {
    { 0x800C8F64u, 0x24050008u, 0x2405FFD4u },   /* addiu a1, zero, 8   -> -44  (x0, x2)       */
    { 0x800C8F4Cu, 0x240200F8u, 0x2402012Cu },   /* addiu v0, zero, 248 -> 300  (x1)           */
    { 0x800C8F70u, 0x240500F8u, 0x2405012Cu },   /* addiu a1, zero, 248 -> 300  (x3)           */
    { 0x800C8F8Cu, 0x24430008u, 0x24430000u },   /* addiu v1, v0, 8     -> 0    (y0, y1)       */
    /* patch 0034: its lower edge is a stair (an arc of see-through texels from v 45 down); up to v 44 the strip is
     * whole: a straight horizon. Its place on screen follows the ground (gpu.c). */
    { 0x800C8F40u, 0x24020030u, 0x2402002Cu },   /* addiu v0, zero, 48  -> 44   (v2, v3)       */
    { 0x800C8F90u, 0x24420029u, 0x24420028u },   /* addiu v0, v0, 41    -> 40   (y2, y3)       */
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

/* W-A2: the world-map overlay is loaded (POLY_FT4 code 2Ch of the airship ground, both layers; the corner
 * writer and cell builder entries; the sky's li 0x4C30 CLUT) */
static int ff1w_air_code_present(void) {
    return psx_mod_read_word(0x800C9308u) == 0x2402002Cu &&   /* li v0, 0x2C (layer 1)      */
           psx_mod_read_word(0x800C93D8u) == 0x2402002Cu &&   /* li v0, 0x2C (layer 2)      */
           psx_mod_read_word(0x800C9D90u) == 0x27BDFFE0u &&   /* corner writer: sp -32      */
           psx_mod_read_word(0x800C9C64u) == 0x24060025u &&   /* builder: li a2, 37 (38 col)*/
           psx_mod_read_word(0x800C8F20u) == 0x24034C30u;     /* sky CLUT 0x4C30            */
}
/* Puts the game's words back if every site holds the game's or our value; returns 1 if it wrote. */
static int ff1w_restore(const Ff1wSite *sites, int n) {
    int need = 0;
    for (int i = 0; i < n; i++) {
        const uint32_t w = psx_mod_read_word(sites[i].addr);
        if (w == sites[i].wide) need = 1;
        else if (w != sites[i].orig) return 0;
    }
    if (!need) return 0;
    for (int i = 0; i < n; i++)
        if (psx_mod_read_word(sites[i].addr) != sites[i].orig)
            psx_mod_write_code_word(sites[i].addr, sites[i].orig);
    return 1;
}
static int s_air_mode = -1;        /* PSX_FF1_AIR_WIDE=0 -> the airship stays as the game draws it */
static int s_air_sky = -1;         /* PSX_FF1_AIR_WIDE_SKY=0 -> the sky as the game draws it       */
static unsigned long long s_air_on = 0, s_air_off = 0;
static void ff1w_airship(void) {
    if (s_air_mode < 0) {
        const char *e = getenv("PSX_FF1_AIR_WIDE"), *k = getenv("PSX_FF1_AIR_WIDE_SKY");
        s_air_mode = !(e && e[0] == '0');
        s_air_sky = !(k && k[0] == '0');
        fprintf(stdout, "psxrecomp: FF1 widescreen: airship ground %s, sky %s\n",
                s_air_mode ? "38 columns (PSX_FF1_AIR_WIDE=0 = off)" : "as the game",
                s_air_sky ? "wide (PSX_FF1_AIR_WIDE_SKY=0 = off)" : "as the game");
    }
    if (!ff1w_air_code_present()) return;
    const int air = s_air_mode && psx_mod_read_word(0x8016ECC4u) != 0;   /* the airship view */
    if (air) {
        int w = ff1w_apply(s_air_sites, FF1W_N(s_air_sites));
        if (s_air_sky) w |= ff1w_apply(s_air_sky_sites, FF1W_N(s_air_sky_sites));
        if (w && s_air_on++ % 50 == 0)
            fprintf(stdout, "psxrecomp: FF1 widescreen: airship ground 38 columns (%llu take-offs)\n", s_air_on);
    } else {
        int w = ff1w_restore(s_air_sites, FF1W_N(s_air_sites));
        w |= ff1w_restore(s_air_sky_sites, FF1W_N(s_air_sky_sites));
        if (w && s_air_off++ % 50 == 0)
            fprintf(stdout, "psxrecomp: FF1 widescreen: airship words back to the game's (%llu landings)\n", s_air_off);
    }
}

static void ff1w_vblank(void) {
    if (ff1w_map_code_present() && ff1w_apply(s_map_sites, FF1W_N(s_map_sites)) &&
        s_applied++ % 50 == 0)
        fprintf(stdout, "psxrecomp: FF1 widescreen: towns drawn 24 columns wide (%llu map loads)\n",
                s_applied);
    if (ff1w_people_code_present() && ff1w_apply(s_people_sites, FF1W_N(s_people_sites)) &&
        s_people_applied++ % 50 == 0)
        fprintf(stdout, "psxrecomp: FF1 widescreen: people shown 12 tiles either side (%llu loads)\n",
                s_people_applied);
    ff1w_airship();   /* W-A2 */
}

PSX_MOD_CONSTRUCTOR(ff1_register_widescreen) {
    (void)psx_mod_register_vblank_plugin("ff1.widescreen", ff1w_vblank);
}
