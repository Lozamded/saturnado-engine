#include "project.h"

SIGNAL(reached);	/* Turtlo touched the flag; other is the goal */

/* The flag at the end of a level. */
SCRIPT(Goal)
{
	EXPORT(int, frames, 300);	/* how long LEVEL CLEAR is seen: 60 a second */
	EXPORT(Node *, winsound, NULL);	/* an AudioPlayer, chosen in the inspector; with none, it is silent */
	bool done;
};

static void
_leave(Node *self)
{
	(void)self;
	change_scene(&scene_main);	/* the next level, once there is one */
}

/* From its own body_entered. The enemies are on another layer, which its mask leaves out; this is for any that isn't. */
void
goal_on_body_entered(Node *self, Node *other)
{
	if (me->done || !is_in_group(other, GROUP_PLAYER) || !turtlo_win(other)) {
		return;
	}
	me->done = true;
	emit(SIGNAL_REACHED);
	if (me->winsound != NULL) {
		audio_play(me->winsound);
	}
	after(self, me->frames, _leave);
}
