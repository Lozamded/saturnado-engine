#include "project.h"

/* The title's "Press Start": it blinks, and START begins the game. */
SCRIPT(PressStart)
{
	EXPORT(ScenePath, next_scene, "scenes/level1.scene");	/* chosen in the inspector */
	EXPORT(Node *, sound, NULL);	/* an AudioPlayer, chosen in the inspector; with none, the game begins at once */
	EXPORT(int, wait_frames, 84);	/* how long the sound has, before the scene changes and stops it: 60 a second */
	bool starting;			/* START was pressed: it isn't taken twice */
};

static void
_begin(Node *self)
{
	change_scene_to_file(me->next_scene);
}

void
_process(Node *self)
{
	if (me->starting || !is_action_just_pressed(ACTION_START)) {
		return;
	}
	me->starting = true;
	if (me->sound != NULL) {
		audio_play(me->sound);
		after(self, me->wait_frames, _begin);
	} else {
		_begin(self);
	}
}

/* From its Timer, Blink. */
void
press_start_on_blink(Node *self, Node *timer)
{
	self->visible = !self->visible;
}
