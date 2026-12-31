#include "project.h"

/* The title's "Press Start": it blinks, and START begins the game. */
SCRIPT(PressStart)
{
};

void
_process(Node *self)
{
	if (is_action_just_pressed(ACTION_START)) {
		change_scene(&scene_level1);
	}
}

/* From its Timer, Blink. */
void
press_start_on_blink(Node *self, Node *timer)
{
	self->visible = !self->visible;
}
