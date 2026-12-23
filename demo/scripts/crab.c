#include "project.h"

typedef struct Crab { fx speed; int way; int range; int walked; } Crab;

void player_die(Node *self);

static void
crab_ready(Node *self)
{
	STATE(self, Crab)->way = -1;
}

static void
crab_process(Node *self)
{
	Crab *c = STATE(self, Crab);

	self->body.velocity_x = c->way * c->speed;
	self->body.velocity_y += FX(0.25);
	move_and_slide(self);
	if (self->body.on_wall || ++c->walked == c->range) {
		c->way = -c->way;
		c->walked = 0;
	}
}

/* From above it is squashed; from a side it bites. */
void
crab_on_body_entered(Node *self, Node *other)
{
	if (other->body.velocity_y > FX(1)) {
		other->body.velocity_y = -FX(4);
		audio_play(get_node(self, "Stomp"));
		queue_free(self);
	} else {
		player_die(other);
	}
}

SCRIPT(Crab, .ready = crab_ready, .process = crab_process,
	.exports = EXPORTS(EXPORT_FIXED(Crab, speed, 0.5), EXPORT_INT(Crab, range, 90)));
