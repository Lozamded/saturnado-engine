#include "project.h"

SIGNAL(died);

typedef struct Player {
	fx speed, jump, gravity;
	int coyote;		/* frames left to jump after leaving the floor */
	fx start_x, start_y;
	Node *sprite;
} Player;

void player_die(Node *self);

static void
player_ready(Node *self)
{
	Player *p = STATE(self, Player);

	p->sprite = get_node(self, "Sprite");
	p->start_x = self->x;
	p->start_y = self->y;
}

static void
player_process(Node *self)
{
	Player *p = STATE(self, Player);
	const int way = get_axis(ACTION_LEFT, ACTION_RIGHT);

	self->body.velocity_x = way * p->speed;
	self->body.velocity_y += p->gravity;
	if (self->body.velocity_y > FX(6)) {
		self->body.velocity_y = FX(6);
	}
	p->coyote = self->body.on_floor ? 6 : p->coyote - (p->coyote > 0);
	if (is_action_just_pressed(ACTION_JUMP) && p->coyote > 0) {
		self->body.velocity_y = -p->jump;
		p->coyote = 0;
		audio_play(get_node(self, "JumpSound"));
	}
	/* A short press is a short jump. */
	if (is_action_just_released(ACTION_JUMP) && self->body.velocity_y < -FX(2)) {
		self->body.velocity_y = -FX(2);
	}
	move_and_slide(self);

	if (way != 0) {
		p->sprite->sprite.flip_h = way < 0;
	}
	sprite_play(p->sprite, !self->body.on_floor ? "jump" : (way != 0) ? "run" : "idle");

	if (self->y > FX(260)) {
		player_die(self);
	}
}

void
player_die(Node *self)
{
	Player *p = STATE(self, Player);

	self->x = p->start_x;
	self->y = p->start_y;
	self->body.velocity_y = 0;
	audio_play(get_node(self, "HurtSound"));
	signal_emit(self, SIGNAL_DIED, self);
}

SCRIPT(Player,
	.ready = player_ready,
	.process = player_process,
	.exports = EXPORTS(
		EXPORT_FIXED(Player, speed, 2),
		EXPORT_FIXED(Player, jump, 5.5),
		EXPORT_FIXED(Player, gravity, 0.25)));
