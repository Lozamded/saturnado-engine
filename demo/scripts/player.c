#include "project.h"

SIGNAL(died);

SCRIPT(Player)
{
	EXPORT(fx, speed, 2);
	EXPORT(fx, jump, 5.5);
	EXPORT(fx, gravity, 0.25);
	int coyote;		/* frames left to jump after leaving the floor */
	fx start_x, start_y;
	Node *sprite;
};

void
_ready(Node *self)
{
	me->sprite = $("Sprite");
	me->start_x = self->x;
	me->start_y = self->y;
}

void
player_die(Node *self)
{
	self->x = me->start_x;
	self->y = me->start_y;
	self->body.velocity_y = 0;
	play("HurtSound");
	emit(SIGNAL_DIED);
}

void
_process(Node *self)
{
	const int way = get_axis(ACTION_LEFT, ACTION_RIGHT);

	self->body.velocity_x = way * me->speed;
	self->body.velocity_y = move_toward(self->body.velocity_y, FX(6), me->gravity);
	me->coyote = self->body.on_floor ? 6 : move_toward(me->coyote, 0, 1);
	if (is_action_just_pressed(ACTION_JUMP) && me->coyote > 0) {
		self->body.velocity_y = -me->jump;
		me->coyote = 0;
		play("JumpSound");
	}
	/* A short press is a short jump. */
	if (is_action_just_released(ACTION_JUMP) && self->body.velocity_y < -FX(2)) {
		self->body.velocity_y = -FX(2);
	}
	move_and_slide(self);

	if (way != 0) {
		me->sprite->sprite.flip_h = way < 0;
	}
	sprite_play(me->sprite, !self->body.on_floor ? "jump" : (way != 0) ? "run" : "idle");

	if (self->y > FX(260)) {
		player_die(self);
	}
}
