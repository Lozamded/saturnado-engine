#include "project.h"

typedef struct Title { int unused; } Title;

static void
title_process(Node *self)
{
	(void)self;
	if (is_action_just_pressed(ACTION_START)) {
		change_scene(&scene_level);
	}
}

void
title_on_blink(Node *self, Node *timer)
{
	Node *press = get_node(self, "Press");

	(void)timer;
	press->visible = !press->visible;
}

SCRIPT(Title, .process = title_process);
