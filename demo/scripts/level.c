#include "project.h"

typedef struct Level { int coins; int done; } Level;

void
level_add_coins(int count)
{
	Level *l = STATE(get_root(), Level);

	l->coins += count;
	label_set_text(get_node(get_root(), "Hud/Coins"), "COINS %d", l->coins);
}

static void
level_process(Node *self)
{
	Level *l = STATE(self, Level);

	if (l->done > 0 && --l->done == 0) {
		change_scene(&scene_title);
	}
}

void
level_on_goal(Node *self, Node *other)
{
	(void)other;
	get_node(self, "Hud/Message")->visible = true;
	audio_play(get_node(self, "ClearSound"));
	STATE(self, Level)->done = 120;
}

void
level_on_player_died(Node *self, Node *other)
{
	(void)other;
	level_add_coins(-STATE(self, Level)->coins);
}

SCRIPT(Level, .process = level_process);
