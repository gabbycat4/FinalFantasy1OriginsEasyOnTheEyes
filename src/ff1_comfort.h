/* The switches the in-game menu (ff1_comfort_menu.c) changes while the game runs. */
#ifndef FF1_COMFORT_H
#define FF1_COMFORT_H
int  ff1_random_battles_get(void);            /* 0 normal, 1 half, 2 a third, 3 none */
void ff1_random_battles_set(int choice);
int  ff1_battle_speed_get(void);              /* 1 or 2 */
void ff1_battle_speed_set(int speed);
void ff1_battle_speed_tick(void);             /* once a step, when the launcher's switch was off at the start */
#endif
