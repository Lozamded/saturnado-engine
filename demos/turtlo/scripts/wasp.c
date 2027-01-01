#include "project.h"

/* Flies to and fro in waves. The mace knocks it down; touching it hurts. */
SCRIPT(Wasp)
{
	EXPORT(fx, speed, 0.75);
	EXPORT(fx, gravity, 0.25);	/* it flies: only for its fall, once hit */
	EXPORT(int, range, 100);	/* frames it flies before it turns; 0: until something turns it */
	EXPORT(fx, wave, 0.75);		/* how high its waves are: 0 flies straight, 1 is 16 dots up and down */
	EXPORT(int, dizzy_frames, 60);	/* how long it is seen once hit */
	EXPORT(Node *, defeated_sound, NULL);	/* chosen in the inspector */
	int way;
	int flown;
	int dizzy;			/* frames left, once hit */
	fx middle;			/* the height it flies at */
	Node *sprite;
	Node *hitbox;
	Node *wall;			/* the enemycollider it touches: it turned as it came into it */
};

void
_ready(Node *self)
{
	me->sprite = $("Sprite");
	me->hitbox = $("Hitbox");
	me->way = -1;
	me->middle = self->y;
	self->body.velocity_y = me->wave;
}

void
_process(Node *self)
{
	if (me->dizzy > 0) {
		self->body.velocity_y = move_toward(self->body.velocity_y, FX(5), me->gravity);
		if (self->body.on_floor) {
			self->body.velocity_x = 0;
		}
		move_and_slide(self);
		if (me->dizzy < 20) {
			me->sprite->visible = me->dizzy & 2;	/* blinks before it goes */
		}
		if (--me->dizzy == 0) {
			queue_free(self);
		}
		return;
	}

	/* Always pulled to its middle height, so it goes past it, up and down. */
	if (me->wave != 0) {
		const fx pull = (self->y > me->middle) ? -FX(0.03125) : FX(0.03125);

		self->body.velocity_y = clamp(self->body.velocity_y + pull, -me->wave, me->wave);
	}
	self->body.velocity_x = me->way * me->speed;
	move_and_slide(self);
	if (self->body.on_wall || (++me->flown >= me->range && me->range > 0)) {
		me->way = -me->way;
		me->flown = 0;
	}
	me->sprite->sprite.flip_h = me->way > 0;	/* it is drawn looking left */

	/* An Area2D of the group enemycollider: it turns, once each time it comes into one. */
	Node * const wall = area_touching(me->hitbox, GROUP_ENEMYCOLLIDER);

	if (wall != NULL && wall != me->wall) {
		me->way = -me->way;
		me->flown = 0;
	}
	me->wall = wall;

	/* Every frame, not only as he comes in: he may still be there once he stops blinking. */
	Node * const turtlo = area_touching(me->hitbox, GROUP_PLAYER);

	if (turtlo != NULL) {
		const int away = turtlo_touched(turtlo, self);

		if (away == -me->way) {		/* his shell: it turns, and still keeps to the same stretch */
			me->way = away;
			me->flown = me->range - me->flown;
		}
	}
}

/* Turtlo's mace: other is Turtlo. */
void
wasp_on_hit(Node *self, Node *other)
{
	if (me->dizzy > 0) {
		return;
	}

	if (me->defeated_sound != NULL) {
		audio_play(me->defeated_sound);
	}
	
	turtlo_landed_hit(other);
	me->dizzy = me->dizzy_frames;
	self->body.velocity_x = (self->x < other->x) ? -FX(1) : FX(1);
	self->body.velocity_y = -FX(2);
	sprite_play(me->sprite, "dizzy");
}
