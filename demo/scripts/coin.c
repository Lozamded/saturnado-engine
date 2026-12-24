#include "project.h"

SCRIPT(Coin)
{
	EXPORT(int, value, 1);
};

void
coin_on_body_entered(Node *self, Node *other)
{
	play("Sound");		/* it plays on when the coin is gone */
	level_add_coins(get_root(), me->value);
	for (int i = 0; i < 4; i++) {
		spawn(get_root(), &scene_spark, global_x(self), global_y(self));
	}
	queue_free(self);
}
