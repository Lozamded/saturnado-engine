#include "project.h"

typedef struct Coin { int value; } Coin;

void level_add_coins(int count);

void
coin_on_body_entered(Node *self, Node *other)
{
	(void)other;
	audio_play(get_node(self, "Sound"));	/* it plays on when the coin is gone */
	level_add_coins(STATE(self, Coin)->value);
	for (int i = 0; i < 4; i++) {
		spawn(get_root(), &scene_spark, global_x(self), global_y(self));
	}
	queue_free(self);
}

SCRIPT(Coin, .exports = EXPORTS(EXPORT_INT(Coin, value, 1)));
