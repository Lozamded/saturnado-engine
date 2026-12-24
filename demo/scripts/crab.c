#include "project.h"

SCRIPT(Crab)
{
	EXPORT(fx, speed, 0.5);
	EXPORT(int, range, 90);
	int way;
	int walked;
};

void
_ready(Node *self)
{
	me->way = -1;
}

void
_process(Node *self)
{
	self->body.velocity_x = me->way * me->speed;
	self->body.velocity_y += FX(0.25);
	move_and_slide(self);
	if (self->body.on_wall || ++me->walked == me->range) {
		me->way = -me->way;
		me->walked = 0;
	}
}

/* From above it is squashed; from a side it bites. */
void
crab_on_body_entered(Node *self, Node *other)
{
	if (other->body.velocity_y > FX(1)) {
		other->body.velocity_y = -FX(4);
		play("Stomp");
		queue_free(self);
	} else {
		player_die(other);
	}
}
