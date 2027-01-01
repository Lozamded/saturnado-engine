#include "project.h"

SIGNAL(hit);	/* sent to what the mace touches; other is Turtlo */
SIGNAL(health_changed);	/* his HP or his lives, and once as he begins; other is Turtlo */

/* The frames of turtlo.png with the mace out. */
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
	EXPORT(fx, down_speed, 5);	/* how fast he falls on the mace */
	EXPORT(fx, bounce, 4.5);	/* how fast he goes up again from an enemy under it */
	EXPORT(int, stuck_frames, 14);	/* how long it takes him to pull it out of the floor */
	EXPORT(fx, push, 2);		/* how fast a hit throws him back */
	EXPORT(int, hurt_frames, 28);	/* how long he can't move, once hit */
	EXPORT(int, safe_frames, 90);	/* how long nothing hurts him again: he blinks */
	EXPORT(int, max_hp, 3);		/* the hits a life takes */
	EXPORT(int, last_frames, 18);	/* how long he shakes where the last hit found him, before he jumps out of the view */
	EXPORT(fx, last_jump, 6.5);
	EXPORT(fx, last_throw, 6);	/* how fast the last hit sends his mace away */
	EXPORT(fx, pit_throw, 8);	/* and how fast it comes up from where he fell */
	EXPORT(int, pit_frames, 90);	/* how long it is seen, before he loses the life */
	EXPORT(int, lives, 4);		/* with the last one gone, GAME OVER */
	int hp;
	bool won;		/* he reached the goal: the buttons do nothing, and nothing hurts him */
	bool cheering;		/* he has his feet on the floor, and the mace up */
	int coyote;		/* frames left to jump after leaving the floor */
	int attack;		/* frames left of the attack */
	bool spin;		/* it is the air's, to both sides */
	bool up;		/* it is upwards */
	bool down;		/* it is downwards: it lasts until he touches the floor, whatever he bounces off */
	int hurt;		/* frames left of being thrown back */
	bool last;		/* it was his last hit: without his mace, he leaves the view */
	int fallen;		/* frames left of being off the level, only his mace in the view */
	int shaking;		/* frames left until he jumps */
	int safe;		/* frames left of blinking */
	bool crouch;		/* going into his shell, or in it */
	bool low;		/* his shape is the shell's */
	bool rising;		/* coming out of it */
	bool bounced;		/* he is going up from an enemy: it isn't a jump to cut short */
	fx start_x, start_y;
	fx sprite_y;
	Node *sprite;
	Node *mace;
};

void
_ready(Node *self)
{
	me->sprite = $("Sprite");
	me->mace = $("Mace");
	me->sprite_y = me->sprite->y;
	me->start_x = self->x;
	me->start_y = self->y;
	me->hp = me->max_hp;
	preload(&scene_mace);
	emit(SIGNAL_HEALTH_CHANGED);
}

/* For the HUD. */
int
turtlo_hp(Node *self)
{
	return me->hp;
}

int
turtlo_lives(Node *self)
{
	return me->lives;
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

	if (me->safe > 0 || me->hp == 0 || me->won || me->fallen > 0) {
		return;
	}
	me->hp--;
	emit(SIGNAL_HEALTH_CHANGED);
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
	if (me->hp == 0) {
		me->last = true;
		me->shaking = me->last_frames;
		me->hurt = 0;
		self->body.velocity_x = 0;
		self->body.velocity_y = -me->last_jump;
		sprite_play(me->sprite, "last_hit");
		mace_throw(spawn(get_root(), &scene_mace, global_x(self), global_y(self) - FX(8)), random_range(0, 180),
		    me->last_throw);
	} else {
		sprite_play(me->sprite, "hurt");
	}
}

/* What an enemy calls as the mace hurts it: once a hit, though they touch for several frames. */
void
turtlo_landed_hit(Node *self)
{
	play("HitSound");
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

/* The last hit: he shakes, and then jumps and falls out of the view, through the floor and everything. */
static void
_leave(Node *self)
{
	if (me->shaking > 0) {
		me->shaking--;
		return;
	}
	self->y += self->body.velocity_y;
	self->body.velocity_y = move_toward(self->body.velocity_y, FX(8), me->gravity);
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

/* What the goal calls as he touches it. False if his last hit has just thrown him there: he loses that life. */
bool
turtlo_win(Node *self)
{
	if (me->hp == 0 || me->fallen > 0) {
		return false;
	}
	me->won = true;
	me->hurt = 0;
	me->safe = 0;
	me->attack = 0;
	me->down = false;
	me->crouch = false;
	me->rising = false;
	_stand(self);
	me->sprite->y = me->sprite_y;
	me->sprite->visible = true;
	sprite_play(me->sprite, "fall");	/* until he is on the floor */
	return true;
}

static void
_celebrate(Node *self)
{
	self->body.velocity_x = 0;
	self->body.velocity_y = move_toward(self->body.velocity_y, FX(6), me->gravity);
	move_and_slide(self);
	if (self->body.on_floor && !me->cheering) {
		me->cheering = true;
		sprite_play(me->sprite, "up_attack");	/* only once: it ends with the mace up, and stays there */
	}
}

/* A life less: back to where he began, or GAME OVER if it was the last. */
static void
_die(Node *self)
{
	me->lives = move_toward(me->lives, 0, 1);
	if (me->lives == 0) {
		me->hp = 0;
		emit(SIGNAL_HEALTH_CHANGED);
		change_scene(&scene_game_over);
		return;
	}
	me->hp = me->max_hp;
	emit(SIGNAL_HEALTH_CHANGED);
	self->x = me->start_x;
	self->y = me->start_y;
	self->body.velocity_x = 0;
	self->body.velocity_y = 0;
	me->last = false;
	me->hurt = 0;
	me->attack = 0;
	me->down = false;
	me->crouch = false;
	me->rising = false;
	me->safe = me->safe_frames;
	_set_low(self, false);
	me->sprite->visible = true;
	sprite_play(me->sprite, "idle");
}

static void
_walk(Node *self);

void
_process(Node *self)
{
	if (me->won) {
		_celebrate(self);
		return;
	}
	if (me->fallen > 0) {
		if (--me->fallen == 0) {
			_die(self);
		}
		return;
	}
	random_range(0, 1);		/* so that where the mace flies depends on how long he has played */
	if (me->last) {
		_leave(self);
	} else if (me->hurt > 0) {
		_thrown(self);
	} else {
		_walk(self);
	}

	me->safe = move_toward(me->safe, 0, 1);
	/* Falling on it, the mace is under his feet: as much of it as goes into the floor. */
	me->sprite->y = me->sprite_y + (me->down ? FX(7) : 0);
	me->sprite->visible = me->last || me->hurt > 0 || !(me->safe & 4);

	if (self->y > FX(260)) {
		if (me->last) {
			_die(self);
		} else {			/* he fell off the level: his mace comes up alone */
			me->fallen = me->pit_frames;
			me->sprite->visible = false;
			me->sprite->y = me->sprite_y;
			mace_throw(spawn(get_root(), &scene_mace, global_x(self), global_y(self)), 90, me->pit_throw);
		}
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
	/* Bouncing off an enemy he can change to another attack; with down still held it is the same one, and goes on. */
	const bool change = me->down && me->bounced && !is_action_pressed(ACTION_DOWN);

	if (is_action_just_pressed(ACTION_ATTACK) && (me->attack == 0 || change) && !me->crouch) {
		me->attack = me->attack_frames;
		me->up = is_action_pressed(ACTION_UP);	/* on the floor or in the air */
		me->down = !me->up && !self->body.on_floor && is_action_pressed(ACTION_DOWN);
		me->spin = !me->up && !me->down && !self->body.on_floor;
		if (me->down) {
			me->bounced = false;
			self->body.velocity_y = -FX(1);		/* he stops for a moment, and then falls */
		}
		play("AttackSound");
		sprite_play(me->sprite, me->up ? "up_attack" : me->down ? "down_attack" : me->spin ? "air_attack" : "attack");	/* only here: asked again once it ends, it would start over */
	}
	/* The mace is heavy: on the floor he stands still to use it. */
	if (me->attack > 0 && self->body.on_floor) {
		way = 0;
	}

	self->body.velocity_x = way * me->speed;
	/* Down he falls faster; going up from an enemy he weighs the same as ever. */
	self->body.velocity_y = me->down && !(me->bounced && self->body.velocity_y < 0) ? move_toward(self->body.velocity_y, me->down_speed, 2 * me->gravity)
	    : move_toward(self->body.velocity_y, FX(6), me->gravity);
	if (self->body.on_floor) {
		me->bounced = false;
	}
	me->coyote = self->body.on_floor ? 6 : move_toward(me->coyote, 0, 1);
	if (is_action_just_pressed(ACTION_JUMP) && me->coyote > 0 && me->attack == 0 && !me->crouch) {
		self->body.velocity_y = -me->jump;
		play("JumpSound");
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
		play("HitSound");		/* the mace goes into the floor */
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

	/* Where the mace is in each frame of the thrust upwards. */
	static const fx up_x[] = { FX(22), FX(13), FX(6), FX(0) };
	static const fx up_y[] = { FX(5), -FX(12), -FX(22), -FX(24) };
	const bool upwards = me->attack > 0 && frame >= UP_FIRST && frame <= UP_LAST;
	const fx ahead = upwards ? up_x[frame - UP_FIRST] : FX(24);

	me->mace->x = (me->sprite->sprite.flip_h != behind) ? -ahead : ahead;
	me->mace->y = upwards ? up_y[frame - UP_FIRST] : 0;
	if (me->down) {
		me->mace->x = 0;
		me->mace->y = FX(25);		/* under his feet: it touches before he does */
		if (me->mace->area.count > 0 && self->body.velocity_y > 0) {
			for (int i = 0; i < me->mace->area.count; i++) {
				signal_emit(me->mace->area.overlaps[i], SIGNAL_HIT, self);
			}
			me->bounced = true;
			self->body.velocity_y = -me->bounce;
		}
	}
	if (me->attack > 0 && (upwards || frame == THRUST_FRAME || frame == SPIN_FRONT || frame == SPIN_BACK)) {
		for (int i = 0; i < me->mace->area.count; i++) {
			signal_emit(me->mace->area.overlaps[i], SIGNAL_HIT, self);
		}
	}
}
