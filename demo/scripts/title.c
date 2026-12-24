#include "project.h"

SCRIPT(Title)
{
};

void
_process(Node *self)
{
	if (is_action_just_pressed(ACTION_START)) {
		change_scene(&scene_level);
	}
}

void
title_on_blink(Node *self, Node *timer)
{
	Node *press = $("Press");

	press->visible = !press->visible;
}
