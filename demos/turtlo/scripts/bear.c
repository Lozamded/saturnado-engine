#include "project.h"

/* Walks to and fro on its floor. The mace scares it away; touching it hurts. */
SCRIPT(Bear)
{
	EXPORT(fx, speed, 0.5);
	EXPORT(fx, gravity, 0.25);
	EXPORT(bool, turn_at_edge, true);	/* where the floor ends; off, it falls */
	EXPORT(int, range, 0);		/* frames it walks before it turns; 0: until something turns it */
	EXPORT(int, scared_frames, 50);	/* how long it is seen once hit */
	EXPORT(Node *, defeated_sound, NULL);	/* chosen in the inspector */
	int way;
	int walked;
	int scared;			/* frames left, once hit */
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
}

void
_process(Node *self)
{
	const bool was_on_floor = self->body.on_floor;
	const fx x = self->x, y = self->y;

	self->body.velocity_y = move_toward(self->body.velocity_y, FX(6), me->gravity);

	if (me->scared > 0) {
		if (self->body.on_floor) {
			self->body.velocity_x = 0;	/* it was thrown back, and sits */
		}
		move_and_slide(self);
		if (me->scared < 20) {
			me->sprite->visible = me->scared & 2;	/* blinks before it goes */
		}
		if (--me->scared == 0) {
			queue_free(self);
		}
		return;
	}

	self->body.velocity_x = me->way * me->speed;
	move_and_slide(self);
	/* The floor ends: a step back. */
	const bool edge = me->turn_at_edge && was_on_floor && !self->body.on_floor;
	if (edge) {
		self->x = x;
		self->y = y;
		self->body.velocity_y = 0;
	}
	if (edge || self->body.on_wall || (++me->walked >= me->range && me->range > 0)) {
		me->way = -me->way;
		me->walked = 0;
	}
	me->sprite->sprite.flip_h = me->way > 0;	/* it is drawn looking left */

	/* An Area2D of the group enemycollider: it turns, once each time it comes into one. */
	Node * const wall = area_touching(me->hitbox, GROUP_ENEMYCOLLIDER);

	if (wall != NULL && wall != me->wall) {
		me->way = -me->way;
		me->walked = 0;
	}
	me->wall = wall;

	/* Every frame, not only as he comes in: he may still be there once he stops blinking. */
	Node * const turtlo = area_touching(me->hitbox, GROUP_PLAYER);

	if (turtlo != NULL) {
		const int away = turtlo_touched(turtlo, self);

		if (away == -me->way) {		/* his shell: it turns, and still keeps to the same stretch */
			me->way = away;
			me->walked = me->range - me->walked;
		}
	}

	if (self->y > FX(300)) {
		queue_free(self);
	}
}

/* Turtlo's mace: other is Turtlo. */
void
bear_on_hit(Node *self, Node *other)
{
	if (me->scared > 0) {
		return;
	}
	turtlo_landed_hit(other);
	me->scared = me->scared_frames;
	self->body.velocity_x = (self->x < other->x) ? -FX(1) : FX(1);
	self->body.velocity_y = -FX(3);
	if (me->defeated_sound != NULL) {
		audio_play(me->defeated_sound);
	}
	sprite_play(me->sprite, "scared");
}
