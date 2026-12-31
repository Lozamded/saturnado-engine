#include "project.h"

SIGNAL(hit);	/* sent to what the pitchfork touches; other is Turtlo */

/* The frames of turtlo.png with the pitchfork out. */
#define THRUST_FRAME	8
#define SPIN_FRONT	12
#define SPIN_BACK	14
#define UP_FIRST	23	/* the thrust upwards: low before him, upright, and over his head */
#define UP_LAST		26
#define DOWN_FRAME	27	/* the thrust downwards, falling */
#define SHELL_FRAME	20	/* the crouch's: from here on he is as low as his shell */

SCRIPT(Turtlo)
{
	EXPORT(fx, speed, 1.5);
	EXPORT(fx, jump, 5);
	EXPORT(fx, gravity, 0.25);
	EXPORT(int, attack_frames, 20);	/* how long an attack lasts */
	EXPORT(fx, down_speed, 5);	/* how fast he falls on the pitchfork */
	EXPORT(fx, bounce, 4.5);	/* how fast he goes up again from an enemy under it */
	EXPORT(int, stuck_frames, 14);	/* how long it takes him to pull it out of the floor */
	EXPORT(fx, push, 2);		/* how fast a hit throws him back */
	EXPORT(int, hurt_frames, 28);	/* how long he can't move, once hit */
	EXPORT(int, safe_frames, 90);	/* how long nothing hurts him again: he blinks */
	int coyote;		/* frames left to jump after leaving the floor */
	int attack;		/* frames left of the attack */
	bool spin;		/* it is the air's, to both sides */
	bool up;		/* it is upwards */
	bool down;		/* it is downwards: it lasts until he touches something */
	int hurt;		/* frames left of being thrown back */
	int safe;		/* frames left of blinking */
	bool crouch;		/* going into his shell, or in it */
	bool low;		/* his shape is the shell's */
	bool rising;		/* coming out of it */
	bool bounced;		/* he is going up from an enemy: it isn't a jump to cut short */
	fx start_x, start_y;
	fx sprite_y;
	Node *sprite;
	Node *fork;
};

void
_ready(Node *self)
{
	me->sprite = $("Sprite");
	me->fork = $("Fork");
	me->sprite_y = me->sprite->y;
	me->start_x = self->x;
	me->start_y = self->y;
}

/* From -15 to 15 standing, as in the scene; the shell keeps the same feet. */
static void
_set_low(Node *self, bool low)
{
	me->low = low;
	self->body.shape.y = low ? -3 : -15;
	self->body.shape.height = low ? 18 : 30;
}

/* Back to his whole height; false, and still low, if there is something over him. */
static bool
_stand(Node *self)
{
	if (me->low) {
		_set_low(self, false);
		if (test_move(self, 0, 0)) {
			_set_low(self, true);
			return false;
		}
	}
	return true;
}

/* An enemy touches him: he is thrown back, away from it. */
void
turtlo_hurt(Node *self, Node *enemy)
{
	const bool from_right = global_x(enemy) > global_x(self);

	if (me->safe > 0) {
		return;
	}
	me->hurt = me->hurt_frames;
	me->safe = me->safe_frames;
	me->attack = 0;
	me->down = false;
	me->coyote = 0;
	me->crouch = false;
	me->rising = false;
	_stand(self);
	self->body.velocity_x = from_right ? -me->push : me->push;
	self->body.velocity_y = -FX(3);
	me->sprite->sprite.flip_h = !from_right;	/* he looks at what hit him */
	sprite_play(me->sprite, "hurt");
}

/* What an enemy calls while it touches him. In his shell nothing happens to him: it returns the way the enemy has to go,
 * -1 or 1, away from him. Out of it he is hurt, and it returns 0. */
int
turtlo_touched(Node *self, Node *enemy)
{
	if (me->low && me->hurt == 0) {
		return (global_x(enemy) < global_x(self)) ? -1 : 1;
	}
	turtlo_hurt(self, enemy);
	return 0;
}

/* Thrown back: the buttons do nothing until it ends. */
static void
_thrown(Node *self)
{
	me->hurt--;
	self->body.velocity_y = move_toward(self->body.velocity_y, FX(6), me->gravity);
	if (self->body.on_floor) {
		self->body.velocity_x = move_toward(self->body.velocity_x, 0, FX(0.25));
	}
	move_and_slide(self);
}

static void
_walk(Node *self);

void
_process(Node *self)
{
	if (me->hurt > 0) {
		_thrown(self);
	} else {
		_walk(self);
	}

	me->safe = move_toward(me->safe, 0, 1);
	/* Falling on it, the pitchfork is under his feet: as much of it as goes into the floor. */
	me->sprite->y = me->sprite_y + (me->down ? FX(7) : 0);
	me->sprite->visible = me->hurt > 0 || !(me->safe & 4);

	/* Fell off the level: back to where he began. */
	if (self->y > FX(260)) {
		self->x = me->start_x;
		self->y = me->start_y;
		self->body.velocity_y = 0;
		me->hurt = 0;
		me->attack = 0;
		me->down = false;
		me->safe = me->safe_frames;
		_set_low(self, false);
	}
}

static void
_walk(Node *self)
{
	int way = get_axis(ACTION_LEFT, ACTION_RIGHT);

	if (!me->down) {
		me->attack = move_toward(me->attack, 0, 1);
	}

	/* Down: into his shell, for as long as it is held or there is no room to stand. */
	const bool down = is_action_pressed(ACTION_DOWN) && self->body.on_floor && me->attack == 0;

	if (down && !me->crouch) {
		me->crouch = true;
		me->rising = false;
		sprite_play(me->sprite, "crouch");	/* only here, as the attack */
	} else if (!down && (me->crouch || me->low) && _stand(self)) {
		me->rising = me->crouch && me->sprite->sprite.frame >= SHELL_FRAME - 1;
		me->crouch = false;
		if (me->rising) {
			sprite_play(me->sprite, "stand_up");
		}
	}
	if (me->crouch) {
		way = 0;
		if (me->sprite->sprite.frame >= SHELL_FRAME && !me->low) {
			_set_low(self, true);
		}
	}
	if (is_action_just_pressed(ACTION_ATTACK) && me->attack == 0 && !me->crouch) {
		me->attack = me->attack_frames;
		me->up = is_action_pressed(ACTION_UP);	/* on the floor or in the air */
		me->down = !me->up && !self->body.on_floor && is_action_pressed(ACTION_DOWN);
		me->spin = !me->up && !me->down && !self->body.on_floor;
		if (me->down) {
			self->body.velocity_y = -FX(1);		/* he stops for a moment, and then falls */
		}
		sprite_play(me->sprite, me->up ? "up_attack" : me->down ? "down_attack" : me->spin ? "air_attack" : "attack");	/* only here: asked again once it ends, it would start over */
	}
	/* The pitchfork is heavy: on the floor he stands still to use it. */
	if (me->attack > 0 && self->body.on_floor) {
		way = 0;
	}

	self->body.velocity_x = way * me->speed;
	self->body.velocity_y = me->down ? move_toward(self->body.velocity_y, me->down_speed, 2 * me->gravity)
	    : move_toward(self->body.velocity_y, FX(6), me->gravity);
	if (self->body.on_floor) {
		me->bounced = false;
	}
	me->coyote = self->body.on_floor ? 6 : move_toward(me->coyote, 0, 1);
	if (is_action_just_pressed(ACTION_JUMP) && me->coyote > 0 && me->attack == 0 && !me->crouch) {
		self->body.velocity_y = -me->jump;
		me->coyote = 0;
	}
	/* A short press is a short jump. */
	if (is_action_just_released(ACTION_JUMP) && !me->bounced && self->body.velocity_y < -FX(2)) {
		self->body.velocity_y = -FX(2);
	}
	move_and_slide(self);
	if (me->spin && self->body.on_floor) {
		me->attack = 0;		/* landing ends the spin */
	}
	if (me->down && self->body.on_floor) {
		me->down = false;
		me->attack = me->stuck_frames;
		sprite_play(me->sprite, "down_land");
	}

	if (me->attack > 0 || way != 0 || !self->body.on_floor || me->sprite->sprite.finished) {
		me->rising = false;		/* he doesn't wait for it to end */
	}
	if (me->attack == 0 && !me->crouch && !me->rising) {
		me->spin = false;
		if (way != 0) {
			me->sprite->sprite.flip_h = way < 0;
		}
		sprite_play(me->sprite, self->body.on_floor ? (way != 0 ? "walk" : "idle")
		    : self->body.velocity_y < 0 ? "jump" : "fall");
	}

	/* The spin's second side is behind him. It goes there a frame of the animation before, to know what it touches. */
	const int frame = me->sprite->sprite.frame;
	const bool behind = me->attack > 0 && (frame == SPIN_BACK - 1 || frame == SPIN_BACK);

	/* Where the trident is in each frame of the thrust upwards. */
	static const fx up_x[] = { FX(22), FX(13), FX(6), FX(0) };
	static const fx up_y[] = { FX(5), -FX(12), -FX(22), -FX(24) };
	const bool upwards = me->attack > 0 && frame >= UP_FIRST && frame <= UP_LAST;
	const fx ahead = upwards ? up_x[frame - UP_FIRST] : FX(24);

	me->fork->x = (me->sprite->sprite.flip_h != behind) ? -ahead : ahead;
	me->fork->y = upwards ? up_y[frame - UP_FIRST] : 0;
	if (me->down) {
		me->fork->x = 0;
		me->fork->y = FX(25);		/* under his feet: it touches before he does */
		if (me->fork->area.count > 0 && self->body.velocity_y > 0) {
			for (int i = 0; i < me->fork->area.count; i++) {
				signal_emit(me->fork->area.overlaps[i], SIGNAL_HIT, self);
			}
			me->down = false;
			me->attack = 0;
			me->bounced = true;
			self->body.velocity_y = -me->bounce;
		}
	}
	if (me->attack > 0 && (upwards || frame == THRUST_FRAME || frame == SPIN_FRONT || frame == SPIN_BACK)) {
		for (int i = 0; i < me->fork->area.count; i++) {
			signal_emit(me->fork->area.overlaps[i], SIGNAL_HIT, self);
		}
	}
}
