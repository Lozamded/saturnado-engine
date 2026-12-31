#include "project.h"

/* Follows a node, chosen in the inspector. Put it last in the scene, so that it goes after its target has moved. */
SCRIPT(Playercamera)
{
	EXPORT(Node *, target, NULL);
	EXPORT(bool, follow_x, true);
	EXPORT(bool, follow_y, true);	/* off: it stays at the height where it is in the scene */
};

static void
_follow(Node *self)
{
	if (me->target == NULL) {
		return;
	}
	if (me->follow_x) {
		self->x += global_x(me->target) - global_x(self);
	}
	if (me->follow_y) {
		self->y += global_y(me->target) - global_y(self);
	}
}

void
_ready(Node *self)
{
	_follow(self);
}

void
_process(Node *self)
{
	_follow(self);
}
