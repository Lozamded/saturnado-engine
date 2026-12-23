#include "project.h"

typedef struct Spark { fx vx, vy; int life; } Spark;

static void
spark_ready(Node *self)
{
	Spark *s = STATE(self, Spark);

	s->vx = random_range(-FX(1.5), FX(1.5));
	s->vy = random_range(-FX(3), -FX(1));
	s->life = random_range(15, 25);
}

static void
spark_process(Node *self)
{
	Spark *s = STATE(self, Spark);

	s->vy += FX(0.2);
	self->x += s->vx;
	self->y += s->vy;
	if (--s->life == 0) {
		queue_free(self);
	}
}

SCRIPT(Spark, .ready = spark_ready, .process = spark_process);
