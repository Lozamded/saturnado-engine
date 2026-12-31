#include "project.h"

/* Turtlo hides in his shell; then, or with START, the title. */
SCRIPT(GameOver)
{
	EXPORT(int, frames, 300);	/* how long it is seen: 60 a second */
	EXPORT(int, wait_frames, 30);	/* how long START does nothing: he may still be pressing buttons */
	int seen;
};

void
_process(Node *self)
{
	me->seen++;
	if (me->seen >= me->frames || (me->seen > me->wait_frames && is_action_just_pressed(ACTION_START))) {
		change_scene(&scene_main);
	}
}
