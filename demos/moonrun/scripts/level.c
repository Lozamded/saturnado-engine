#include "project.h"

SCRIPT(Level)
{
	int coins;
};

void
level_add_coins(Node *self, int count)
{
	me->coins += count;
	label_set_text($("Hud/Coins"), "COINS %d", me->coins);
}

static void
back_to_title(Node *self)
{
	change_scene(&scene_title);
}

void
level_on_goal(Node *self, Node *other)
{
	$("Hud/Message")->visible = true;
	play("ClearSound");
	after(self, 120, back_to_title);
}

void
level_on_player_died(Node *self, Node *other)
{
	level_add_coins(self, -me->coins);
}
