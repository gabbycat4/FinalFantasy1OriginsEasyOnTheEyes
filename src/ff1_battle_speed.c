/*
 * FF1 Origins: "Battle Speed 2x" (mods/preloaded/packages/ff1.battle-speed).
 *
 * Measured Dec 20 2026 (notes.txt, v1.1 Step 2): the battle program (an
 * overlay at 0x800C4000) is in memory from the battle's start to the end of
 * the victory texts, and not on the world map, in towns, shops or the camp
 * menu. A battle step costs about 5.3 ms, so two fit into one 16.7 ms.
 *
 * While its signature words are there, this asks the engine (patch 0009) for
 * two game steps per picture. The engine keeps the sound chip on the player's
 * clock, so every sound keeps its pitch and length. The music is stepped by
 * Sony's SsSeqCalled (0x80031560), which a timer calls 120 times a second of
 * GAME time: 240 times at 2x. So every second call is left out here, and the
 * music keeps its own speed.
 *
 * While the player chooses (commands, spells, items, targets) the battle runs
 * at its normal speed, so the cursor does not race: the battle's main routine
 * keeps its phase in the word at 0x80176F40, and phase 3 is the one that calls
 * the choosing routine (0x800C8FF8) once per step.
 */
#include "ff1_comfort.h"
#include "func_override.h"
#include "mod_plugins.h"

#include <stdint.h>
#include <stdio.h>

void psx_host_request_battle_speed(int speed);   /* main.cpp, patch 0009 */
int  psx_host_battle_speed_active(void);

#define FF1B_PHASE          0x80176F40u
#define FF1B_PHASE_CHOOSING 3u

static int s_in_battle = 0, s_skip = 0;
static int s_speed = 1, s_plugin = 0;            /* chosen speed; the launcher's switch was on at the start */
static unsigned long s_steps = 0, s_choosing = 0, s_calls = 0, s_left_out = 0;

static int ff1b_battle_code_present(void) {
    return psx_mod_read_word(0x800C4320u) == 0x27BDFFD8u &&
           psx_mod_read_word(0x800C432Cu) == 0x0C006607u &&
           psx_mod_read_word(0x800E1FF8u) == 0x27BDFF90u &&
           psx_mod_read_word(0x800E2004u) == 0x3C038018u &&
           psx_mod_read_word(0x800F46B4u) == 0x27BDFFE8u &&
           psx_mod_read_word(0x800F46C0u) == 0x0C03C9A3u;
}

static void ff1_battle_speed_vblank(void) {
    const int battle = ff1b_battle_code_present();
    const int choosing = battle && psx_mod_read_word(FF1B_PHASE) == FF1B_PHASE_CHOOSING;
    if (battle != s_in_battle) {
        s_in_battle = battle;
        if (battle) {
            s_steps = s_choosing = s_calls = s_left_out = 0;
            fprintf(stdout, "psxrecomp: Battle Speed: battle, %s\n", s_speed == 2 ? "2x (1x while choosing)" : "1x");
        } else {
            fprintf(stdout, "psxrecomp: Battle Speed: battle over, 1x "
                    "(%lu fast steps, %lu steps choosing, music routine: %lu calls, %lu left out)\n",
                    s_steps, s_choosing, s_calls, s_left_out);
        }
    }
    psx_host_request_battle_speed(battle && !choosing && s_speed == 2 ? 2 : 1);
    if (choosing) s_choosing++;
    if (psx_host_battle_speed_active() == 2) s_steps++;
}

static int ff1_battle_speed_music(struct CPUState *cpu) {
    (void)cpu;
    if (psx_host_battle_speed_active() != 2) { s_skip = 0; return 0; }
    s_calls++;
    s_skip ^= 1;
    if (!s_skip) return 0;                        /* the game's own routine runs */
    s_left_out++;
    return 1;                                     /* left out */
}

static void ff1_battle_speed_reset(void) {
    s_in_battle = s_skip = 0;
    psx_host_request_battle_speed(1);
}

static void ff1_battle_speed_activate(void) {
    ff1_battle_speed_reset();
    s_speed = 2; s_plugin = 1;
    fprintf(stdout, "psxrecomp: Battle Speed 2x is on\n");
}

/* The in-game menu */
int ff1_battle_speed_get(void) { return s_speed; }
void ff1_battle_speed_set(int speed) { s_speed = speed == 2 ? 2 : 1; }
void ff1_battle_speed_tick(void) { if (!s_plugin) ff1_battle_speed_vblank(); }

PSX_MOD_CONSTRUCTOR(ff1_register_battle_speed) {
    static const uint32_t music_words[4] = {
        0x27BDFFC8u, 0x3C02800Cu, 0x8C42286Cu, 0x24030001u };
    (void)psx_mod_register_vblank_plugin("ff1.battle-speed", ff1_battle_speed_vblank);
    (void)psx_mod_register_activation_plugin("ff1.battle-speed", ff1_battle_speed_activate);
    /* Always there: the in-game menu can turn 2x on. At 1x it always declines. */
    (void)func_override_add_guarded("ff1.battle-speed:music", 0x80031560u, ff1_battle_speed_music, music_words, 4, 0);
}
