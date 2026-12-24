#include "project.h"

SCRIPT(Spark)
{
	fx vx, vy;
};

static void
gone(Node *self)
{
	queue_free(self);
}

void
_ready(Node *self)
{
	me->vx = random_range(-FX(1.5), FX(1.5));
	me->vy = random_range(-FX(3), -FX(1));
	after(self, random_range(15, 25), gone);
}

void
_process(Node *self)
{
	me->vy += FX(0.2);
	self->x += me->vx;
	self->y += me->vy;
}
