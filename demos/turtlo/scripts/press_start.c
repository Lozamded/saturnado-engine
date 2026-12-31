#include "project.h"

/* The title's "Press Start": it blinks, and START begins the game. */
SCRIPT(PressStart)
{
	EXPORT(ScenePath, next_scene, "scenes/level1.scene");	/* chosen in the inspector */
};

void
_process(Node *self)
{
	if (is_action_just_pressed(ACTION_START)) {
		change_scene_to_file(me->next_scene);
	}
}

/* From its Timer, Blink. */
void
press_start_on_blink(Node *self, Node *timer)
{
	self->visible = !self->visible;
}
