/*
 * FF1 Origins: "Fewer Random Battles" (mods/preloaded/packages/ff1.random-battles).
 *
 * Measured Dec 22 2026 (notes.txt, REDUCE RANDOM BATTLES): every step of the
 * party in towns, dungeons and on the world map ends in one routine, the
 * overlay function 0x800D8784 (called from 0x800D2AF8). It adds 1 to the steps
 * since the last battle (byte 0x80083E64), takes the chance for that count
 * (16 steps long, 6 danger levels, tables at 0x8013778C) and throws a number
 * from 0 to 1023. Lower than the chance = a battle.
 *
 * Half / A third: only every 2nd / 3rd of these checks is made at all; the
 * others are skipped as if the step had not happened. So the game keeps its own
 * rhythm (never a battle right after a battle, more likely the further you
 * walk), stretched over two or three times the distance. None: no check.
 *
 * Story battles and bosses are started by the event scripts (0x800EBCD4,
 * 0x800EBE8C) and never come here. Nothing is written into the game's memory.
 * For one run: PSX_FF1_RANDOM_BATTLES=normal|half|third|none.
 */
#include "ff1_comfort.h"
#include "func_override.h"
#include "mod_plugins.h"
#include "cpu_state.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define FF1R_CHECK 0x800D8784u
#define FF1R_AL    0x80083EECu        /* pointer to the byte with the ground's kind */

static int s_every = 1;               /* 1 = normal, 2 = half, 3 = a third, 0 = none */
static unsigned s_count = 0;
static unsigned long s_steps = 0, s_checks = 0;

static int ff1r_check(struct CPUState *cpu) {
    (void)cpu;
    if (s_every == 1) return 0;
    const uint32_t p = psx_mod_read_word(FF1R_AL);
    if (p < 0x80000000u || p >= 0x80200000u) return 0;
    const unsigned kind = psx_mod_read_byte(p);
    if (kind < 1u || kind > 12u) return 0;        /* no battles on this ground: the routine leaves at once */
    if (++s_steps % 100 == 0)
        fprintf(stdout, "psxrecomp: Fewer Random Battles: %lu steps on battle ground, %lu checked\n", s_steps, s_checks);
    if (s_every > 1 && ++s_count >= (unsigned)s_every) {
        s_count = 0;
        s_checks++;
        return 0;                                 /* the game's own check runs */
    }
    return 1;                                     /* left out */
}

static int ff1r_set(const char *v) {
    static const char *const name[4] = { "none", "normal", "half", "third" };
    for (int i = 0; i < 4; i++)
        if (!strcmp(v, name[i])) {
            s_every = i;
            s_count = 0;
            fprintf(stdout, "psxrecomp: Fewer Random Battles: %s\n", v);
            return 1;
        }
    return 0;
}

static void ff1r_activate(void) {
    char v[16] = "";
    const char *e = getenv("PSX_FF1_RANDOM_BATTLES");
    s_steps = s_checks = 0;
    if (e && ff1r_set(e)) return;
    if (!psx_mod_option_value("ff1.random-battles", "random-battles", "rate", v, sizeof v) || !ff1r_set(v))
        (void)ff1r_set("half");
}

/* The in-game menu's choices: 0 normal, 1 half, 2 a third, 3 none */
int ff1_random_battles_get(void) { return s_every == 0 ? 3 : s_every - 1; }
void ff1_random_battles_set(int choice) {
    static const char *const name[4] = { "normal", "half", "third", "none" };
    if (choice >= 0 && choice < 4) (void)ff1r_set(name[choice]);
}

static int ff1r_changed(const char *option, const char *value) {
    return option && value && !strcmp(option, "rate") ? ff1r_set(value) : 0;
}

PSX_MOD_CONSTRUCTOR(ff1_register_random_battles) {
    static const uint32_t words[4] = { 0x3C048008u, 0x8C833EECu, 0x27BDFFC8u, 0xAFBF0034u };
    (void)psx_mod_register_activation_plugin("ff1.random-battles", ff1r_activate);
    (void)psx_mod_register_option_changed_plugin("ff1.random-battles", ff1r_changed);
    /* Always there (not only with the launcher's switch): the in-game menu can turn it on. Normal = it always declines. */
    (void)func_override_add_guarded("ff1.random-battles:check", FF1R_CHECK, ff1r_check, words, 4, 40);
}
