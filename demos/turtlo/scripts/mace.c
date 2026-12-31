#include "project.h"

/* Turtlo's mace without him: it flies away, turning, and falls. Who spawns it says where it goes, with mace_throw(). */
SCRIPT(Mace)
{
	EXPORT(fx, gravity, 0.2);
	fx velocity_x, velocity_y;
};

/* The sine of 0 to 180 degrees, near enough (Bhaskara's formula). */
static fx
_sine(int degrees)
{
	const int n = degrees * (180 - degrees);

	return fx_from_int(4 * n) / (40500 - n);
}

/* The angle: 0 to the right, 90 up, 180 to the left. */
void
mace_throw(Node *self, int angle, fx speed)
{
	const fx cosine = (angle <= 90) ? _sine(90 + angle) : -_sine(angle - 90);

	me->velocity_x = fx_mul(cosine, speed);
	me->velocity_y = -fx_mul(_sine(angle), speed);
	self->sprite.flip_h = angle > 90;		/* it turns the way it goes */
}

void
_process(Node *self)
{
	self->x += me->velocity_x;
	self->y += me->velocity_y;
	me->velocity_y += me->gravity;
	if (self->y > FX(280) && me->velocity_y > 0) {
		queue_free(self);
	}
}
