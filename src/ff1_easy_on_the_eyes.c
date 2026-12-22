/*
 * FF1 Origins: "Easy on the Eyes" switches (mods/preloaded/packages/
 * ff1.easy-on-the-eyes). Each feature in that package is an On/Off switch on
 * the launcher's Mods page; this file is the code behind them.
 *
 * Smooth Motion (240 Hz): turns on the pieces measured in notes.txt Step 5:
 * render thread, present thread with 16 slots, the display clock (2-period
 * delay), the FF1 layer snapshots and the 240 Hz in-between pictures.
 *
 * Smooth People: townspeople and the party move on their own between game
 * steps (patch 0004, PSX_FF1_PEOPLE=1). Needs Smooth Motion; without it,
 * nothing changes.
 *
 * Calm Poison Flash: the full-screen green flash while walking poisoned is
 * replaced by a quarter-strength tint that fades in and out (patch 0005,
 * PSX_FF1_CALM_POISON=1). Without Smooth Motion the flash is simply left out.
 *
 * Hide Critical Hit Flash: the one-step white flash over the battle area on
 * a critical hit is not drawn (patch 0006, PSX_FF1_HIDE_CRIT=1).
 *
 * Activation runs once per launch, after the launcher commits the mod plan and
 * before the renderer, the render thread and the present thread start, so
 * setting the runtime's own switches here is enough. setenv(..., 0) never
 * overwrites: a value typed before the command (PSX_FF1_INBETWEEN=0 ...) still
 * wins, which keeps one-off A/B tests possible. When the switch is Off nothing
 * here runs and the game presents exactly as stock PSXRecomp does.
 */
#define _POSIX_C_SOURCE 200809L /* setenv */
#include "mod_plugins.h"

#include <stdio.h>
#include <stdlib.h>

static void ff1_default(const char *name, const char *value) {
    const char *was = getenv(name);
    if (was && was[0]) {
        fprintf(stdout, "psxrecomp: Smooth Motion: %s=%s (set by you, kept)\n", name, was);
        return;
    }
    setenv(name, value, 0);
}

static void ff1_smooth_motion_activate(void) {
    ff1_default("PSX_RENDER_THREAD", "1");
    ff1_default("PSX_PRESENT_THREAD", "1");
    ff1_default("PSX_PRESENT_THREAD_SLOTS", "16");
    ff1_default("PSX_DISPLAY_CLOCK", "1");
    ff1_default("PSX_DISPLAY_CLOCK_DELAY_PERIODS", "2");
    ff1_default("PSX_FF1_LAYERS", "1");
    ff1_default("PSX_FF1_INBETWEEN", "1");
    fprintf(stdout, "psxrecomp: Smooth Motion (240 Hz) is on\n");
}

static void ff1_smooth_people_activate(void) {
    ff1_default("PSX_FF1_PEOPLE", "1");
    fprintf(stdout, "psxrecomp: Smooth People is on\n");
}

static void ff1_calm_poison_activate(void) {
    ff1_default("PSX_FF1_CALM_POISON", "1");
    fprintf(stdout, "psxrecomp: Calm Poison Flash is on\n");
}

static void ff1_hide_poison_activate(void) {
    ff1_default("PSX_FF1_CALM_POISON", "1");
    ff1_default("PSX_FF1_CALM_POISON_STRENGTH", "0");
    fprintf(stdout, "psxrecomp: Hide Poison Flash is on\n");
}

static void ff1_hide_crit_activate(void) {
    ff1_default("PSX_FF1_HIDE_CRIT", "1");
    fprintf(stdout, "psxrecomp: Hide Critical Hit Flash is on\n");
}

static void ff1_calm_battle_activate(void) {   /* patch 0036 */
    ff1_default("PSX_FF1_CALM_BATTLE", "1");
    fprintf(stdout, "psxrecomp: Calm Battle Start is on\n");
}

static void ff1_still_soft_activate(void) {
    char v[16] = "";
    if (!psx_mod_option_value("ff1.easy-on-the-eyes", "still-softening", "strength", v, sizeof v)) snprintf(v, sizeof v, "40");
    ff1_default("PSX_FF1_STILL_SOFT", v);
    fprintf(stdout, "psxrecomp: Still Softening is on\n");
}

static void ff1_gentle_camera_activate(void) {
    ff1_default("PSX_FF1_CAMERA", "3");
    fprintf(stdout, "psxrecomp: Gentle Camera is on\n");
}

/* Widescreen 16:9 (test, v1.1 W2a): PSXRecomp's own native-wide renderer.
 * psx_mod_set_fixed_display_aspect is the mod-owned way to select it (main.cpp
 * clamps settings/game.toml to 4:3 otherwise). PSX_FF1_WIDE_SCENES=1 =
 * patch 0017: only pictures with map tiles are wide (and, patch 0031, the airship); battles, menus, films
 * stay 4:3 (patch 0044: shown without their black rim). (Test: PSX_WS_FORCE_2D=1 makes everything wide.) */
static void ff1_widescreen_activate(void) {
    setenv("PSX_FF1_WIDE_SCENES", "1", 0);  /* patch 0017: wide on map pictures only */
    {                                       /* patch 0044: battles and full-screen menus fill the picture */
        char v[16] = "";
        const char *m = "2";
        if (psx_mod_option_value("ff1.widescreen", "widescreen", "battles-menus", v, sizeof v))
            m = v[0] == 'o' ? "0" : v[0] == 'b' ? "1" : "2";
        setenv("PSX_FF1_FULL", m, 0);
        fprintf(stdout, "psxrecomp: Widescreen: battles and menus %s\n", m[0] == '0' ? "original" : m[0] == '1' ? "bigger" : "stretched");
    }
    if (psx_mod_set_fixed_display_aspect(16u, 9u))
        fprintf(stdout, "psxrecomp: Widescreen 16:9 (test) is on\n");
    else
        fprintf(stdout, "psxrecomp: Widescreen 16:9 (test): the aspect was refused\n");
}

PSX_MOD_CONSTRUCTOR(ff1_register_easy_on_the_eyes) {
    (void)psx_mod_register_activation_plugin("ff1.widescreen",
                                             ff1_widescreen_activate);
    (void)psx_mod_register_activation_plugin("ff1.gentle-camera",
                                             ff1_gentle_camera_activate);
    (void)psx_mod_register_activation_plugin("ff1.still-softening",
                                             ff1_still_soft_activate);
    (void)psx_mod_register_activation_plugin("ff1.smooth-motion",
                                             ff1_smooth_motion_activate);
    (void)psx_mod_register_activation_plugin("ff1.smooth-people",
                                             ff1_smooth_people_activate);
    (void)psx_mod_register_activation_plugin("ff1.calm-poison",
                                             ff1_calm_poison_activate);
    (void)psx_mod_register_activation_plugin("ff1.hide-poison",
                                             ff1_hide_poison_activate);
    (void)psx_mod_register_activation_plugin("ff1.hide-crit",
                                             ff1_hide_crit_activate);
    (void)psx_mod_register_activation_plugin("ff1.calm-battle-start",
                                             ff1_calm_battle_activate);
}
