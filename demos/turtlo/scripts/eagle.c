#include "project.h"

/*
 * Flies to and fro up high. When Turtlo comes into its Sight it stops and flaps fast, as a warning; then it swoops down in
 * a curve to where he was, and up again on the other side. Touching it hurts.
 * The mace sends it back up, and the last of its hits knocks it down.
 */
enum { FLY, WARN, SWOOP, HURT };

SCRIPT(Eagle)
{
	EXPORT(fx, speed, 1);
	EXPORT(fx, gravity, 0.25);	/* it flies: only for its fall, once beaten */
	EXPORT(int, range, 70);		/* dots it goes to each side of where it was put */
	EXPORT(int, warn_frames, 30);	/* how long it warns */
	EXPORT(int, swoop_frames, 40);	/* how long it takes to come down: fewer is harder */
	EXPORT(int, rest_frames, 90);	/* how long before it can swoop again */
	EXPORT(int, health, 3);		/* the hits it takes */
	EXPORT(int, hurt_frames, 40);	/* how long a hit sends it up; nothing else hits it meanwhile */
	EXPORT(int, dizzy_frames, 60);	/* how long it is seen once hit */
	EXPORT(Node *, defeated_sound, NULL);	/* chosen in the inspector */
	int state;
	int left;			/* frames left of the warning, the swoop or the hit */
	int rest;
	int way;
	int dizzy;			/* frames left, once hit */
	fx home_x, home_y;		/* where it was put */
	fx pull;			/* what bends the swoop up again */
	Node *sprite;
	Node *hitbox;
	Node *sight;
	Node *wall;			/* the enemycollider it touches: it turned as it came into it */
};

void
_ready(Node *self)
{
	me->sprite = $("Sprite");
	me->hitbox = $("Hitbox");
	me->sight = $("Sight");
	me->way = -1;
	me->home_x = self->x;
	me->home_y = self->y;
}

static void
_fly(Node *self)
{
	/* Back to its height, if a swoop left it at another. */
	self->body.velocity_y = clamp(me->home_y - self->y, -FX(1), FX(1));
	self->body.velocity_x = me->way * me->speed;
	move_and_slide(self);
	if (self->body.on_wall) {
		me->way = -me->way;
	} else if (self->x < me->home_x - fx_from_int(me->range)) {
		me->way = 1;
	} else if (self->x > me->home_x + fx_from_int(me->range)) {
		me->way = -1;
	}

	me->rest = move_toward(me->rest, 0, 1);
	if (me->rest == 0 && area_touching(me->sight, GROUP_PLAYER) != NULL) {
		me->state = WARN;
		me->left = me->warn_frames;
		sprite_play(me->sprite, "warn");
	}
}

static void
_warn(Node *self)
{
	Node * const turtlo = area_touching(me->sight, GROUP_PLAYER);

	if (turtlo != NULL) {
		me->way = (global_x(turtlo) < global_x(self)) ? -1 : 1;
	}
	if (--me->left > 0) {
		return;
	}
	if (turtlo == NULL) {	/* he got away */
		me->state = FLY;
		sprite_play(me->sprite, "fly");
		return;
	}

	const int frames = (me->swoop_frames > 0) ? me->swoop_frames : 1;

	/* It starts fast and slows down by the same each frame, to be at his height, and at his side, after those frames. */
	self->body.velocity_x = (global_x(turtlo) - global_x(self)) / frames;
	self->body.velocity_y = (global_y(turtlo) - FX(6) - global_y(self)) / frames * 2;
	me->pull = self->body.velocity_y / frames;
	me->left = frames * 2;
	me->state = SWOOP;
	sprite_play(me->sprite, "swoop");
}

static void
_swoop(Node *self)
{
	const fx x = self->body.velocity_x, y = self->body.velocity_y - me->pull;

	self->body.velocity_y = y;
	move_and_slide(self);
	/* The ground or a wall stops it, but not the curve. */
	self->body.velocity_x = self->body.on_wall ? 0 : x;
	self->body.velocity_y = y;
	if (y < 0) {
		sprite_play(me->sprite, "fly");
	}
	if (--me->left == 0) {
		me->state = FLY;
		me->rest = me->rest_frames;
	}
}

/* Hit, but not beaten: up, away from him, slower and slower. */
static void
_hurt(Node *self)
{
	self->body.velocity_x = move_toward(self->body.velocity_x, 0, FX(0.03125));
	self->body.velocity_y = (self->y > me->home_y) ? move_toward(self->body.velocity_y, -FX(1), FX(0.0625)) : 0;
	move_and_slide(self);
	if (--me->left <= 0) {
		me->state = FLY;
		me->rest = me->rest_frames;
		sprite_play(me->sprite, "fly");
	}
}

static void
_fall(Node *self)
{
	self->body.velocity_y = move_toward(self->body.velocity_y, FX(5), me->gravity);
	if (self->body.on_floor) {
		self->body.velocity_x = 0;
	}
	move_and_slide(self);
	if (me->dizzy < 20) {
		if (me->defeated_sound != NULL) {
			audio_play(me->defeated_sound);
		}
		me->sprite->visible = me->dizzy & 2;	/* blinks before it goes */
	}
	if (--me->dizzy == 0) {
		queue_free(self);
	}
}

void
_process(Node *self)
{
	if (me->dizzy > 0) {
		_fall(self);
		return;
	}
	if (me->state == FLY) {
		_fly(self);
	} else if (me->state == WARN) {
		_warn(self);
	} else if (me->state == SWOOP) {
		_swoop(self);
	} else {
		_hurt(self);
	}
	me->sprite->sprite.flip_h = me->way > 0;	/* it is drawn looking left */

	/* An Area2D of the group enemycollider: it turns, once each time it comes into one. */
	Node * const wall = area_touching(me->hitbox, GROUP_ENEMYCOLLIDER);

	if (wall != NULL && wall != me->wall) {
		me->way = -me->way;
		self->body.velocity_x = -self->body.velocity_x;
	}
	me->wall = wall;

	/* Every frame, not only as he comes in: he may still be there once he stops blinking. */
	Node * const turtlo = area_touching(me->hitbox, GROUP_PLAYER);

	if (me->state != HURT && turtlo != NULL) {
		const int away = turtlo_touched(turtlo, self);

		if (away != 0) {		/* his shell: it leaves the swoop, and goes back up */
			me->way = away;
			if (me->state != FLY) {
				me->state = FLY;
				me->rest = me->rest_frames;
				sprite_play(me->sprite, "fly");
			}
		}
	}
}

/* Turtlo's mace: other is Turtlo. */
void
eagle_on_hit(Node *self, Node *other)
{
	/* The mace touches it for several frames: they are one hit. */
	if (me->dizzy > 0 || me->state == HURT) {
		return;
	}
	turtlo_landed_hit(other);
	if (--me->health > 0) {
		me->state = HURT;
		me->left = me->hurt_frames;
		self->body.velocity_x = (self->x < other->x) ? -FX(1) : FX(1);
		self->body.velocity_y = -FX(3);
		sprite_play(me->sprite, "dizzy");
		return;
	}
	me->dizzy = me->dizzy_frames;
	self->body.velocity_x = (self->x < other->x) ? -FX(1) : FX(1);
	self->body.velocity_y = -FX(2);
	sprite_play(me->sprite, "dizzy");
}
