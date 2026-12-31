#include "project.h"

/* Turtlo's HP, a shell each, his lives, and LEVEL CLEAR. */
SCRIPT(Hud)
{
	EXPORT(int, clear_y, 92);	/* where LEVEL CLEAR stops, coming from above */
};

enum { SHELL_FULL, SHELL_LOST };	/* the frames of hud.png */

/* From Turtlo's health_changed: other is Turtlo. */
void
hud_on_health_changed(Node *self, Node *other)
{
	const int hp = turtlo_hp(other);
	int number = 0;

	for (Node *shell = $("Shells")->first_child; shell != NULL; shell = shell->next) {
		shell->sprite.frame = (number < hp) ? SHELL_FULL : SHELL_LOST;
		number++;
	}
	$("Lives/Count")->sprite.frame = clamp(turtlo_lives(other), 0, 9);	/* numbers.png has one digit a frame */
}

/* From the goal's reached. */
void
hud_on_goal_reached(Node *self, Node *other)
{
	(void)other;
	$("Clear")->visible = true;
}

void
_process(Node *self)
{
	Node * const clear = $("Clear");

	if (clear->visible) {
		clear->y = move_toward(clear->y, fx_from_int(me->clear_y), FX(5));
	}
}
