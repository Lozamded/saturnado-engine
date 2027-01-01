/* Saturnadot's runtime: the node tree, its frame, and what each type of node does. See saturnadot.h. */
#include "saturnadot.h"

#include <gamemath/fix16/fix16_trig.h>

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { FLAG_USED = 1, FLAG_FREE_QUEUED = 2 };

typedef struct Connection {
	Node *source, *target;
	SignalFn fn;
	uint8_t signal;
} Connection;

typedef struct DrawItem {
	Node *node;
	int x, y;
	int layer;
} DrawItem;

typedef struct Delay { Node *node; void (*fn)(Node *self); uint32_t frame; } Delay;	/* node: NULL if unused */

typedef struct Box { int x, y, width, height; } Box;

static const Project *_project;
static Node _nodes[SATURNADOT_MAX_NODES];
static Connection _connections[SATURNADOT_MAX_CONNECTIONS];
static int _connection_count;		/* past the last one used; a freed one has no fn */
static DrawItem _items[SATURNADOT_MAX_NODES];
static int _item_count;
static Node *_root;
static Node *_camera;
static const PackedScene *_next_scene;
static bool _free_queued;
static Delay _delays[SATURNADOT_MAX_DELAYS];
static uint32_t _frame;
static uint32_t _seed = 0x2F6E2B1;

/* Assets, loaded at their first use and freed at change_scene. One spare entry: C has no arrays of 0. */
#define TEXTURES_MAX	128
#define SOUNDS_MAX	32
static Sprite _sprites[TEXTURES_MAX];
static bool _sprite_loaded[TEXTURES_MAX];
#define LINE_MAPS		2	/* the maps with line scroll: NBG0 and NBG1 */

static TileMap _maps[GAME_TILE_MAPS_MAX];
static int _map_resource[GAME_TILE_MAPS_MAX];
static int _map_count;

void
saturnadot_panic(const char *what, const char *which)
{
#ifdef __sh__
	for (;;) {
		clearBackground(COLOR_RGB(12, 0, 0));
		drawText("SATURNADOT STOPPED", 8, 8, COLOR_YELLOW);
		drawText(what, 8, 32, COLOR_WHITE);
		drawText((which != NULL) ? which : "", 8, 48, COLOR_WHITE);
		endFrame();
	}
#else
	fprintf(stderr, "saturnadot: %s: %s\n", what, (which != NULL) ? which : "");
	exit(3);
#endif
}

/* Assets. */

/* On the PC the trace says which asset each load is, for the preview (saturnadot_tools/preview.py). */
#ifdef __sh__
#define NOTE(what, index)	((void)0)
#else
extern void host_trace(const char *format, ...);
#define NOTE(what, index)	host_trace("saturnadot " what " %d", (index))
#endif

static const Sprite *
_texture(int index)
{
	if (!_sprite_loaded[index]) {
		NOTE("texture", index);
		_sprites[index] = loadSprite(_project->textures[index]);
		_sprite_loaded[index] = true;
	}
	return &_sprites[index];
}

static const TileMap *
_tile_map(int resource)
{
	for (int i = 0; i < _map_count; i++) {
		if (_map_resource[i] == resource) {
			return &_maps[i];
		}
	}
	if (_map_count == GAME_TILE_MAPS_MAX) {
		saturnadot_panic("More than 4 tile maps in a scene", NULL);
	}
	NOTE("map", resource);
	_maps[_map_count] = loadTileMap(_project->tile_maps[resource].asset);
	_map_resource[_map_count] = resource;
	return &_maps[_map_count++];
}

#ifdef SATURNADOT_MUSIC
/* Music: an audio track of the disc, which the CD block sends to the sound chip by itself. One plays at a time. */
#define MUSIC_TRIES	120	/* frames: the drive can refuse a command while it is at another */
#define MUSIC_LEVEL_MAX	7	/* 0 dB; each one less is half as loud */

static const AudioDef *_music;		/* the one that plays, or did until its end */
static int _music_tries;		/* above 0: it is still to be started */

#ifdef __sh__
#include <cd-block.h>
#include <scsp.h>

static void
_music_level(void)
{
	int level = (_music->volume == 0) ? 0 : MUSIC_LEVEL_MAX;

	for (int volume = _music->volume; (level > 0) && (volume < 128); volume *= 2) {
		level--;
	}
	while (scsp_sound_cdda_level_set(SCSP_SOUND_CDDA_LEFT, level, SCSP_SOUND_CDDA_PAN_LEFT) == SCSP_SOUND_ERROR_QUEUE_FULL) {
		scsp_sound_sync();
	}
	while (scsp_sound_cdda_level_set(SCSP_SOUND_CDDA_RIGHT, level, SCSP_SOUND_CDDA_PAN_RIGHT) == SCSP_SOUND_ERROR_QUEUE_FULL) {
		scsp_sound_sync();
	}
}

static bool
_music_start(void)
{
	static bool ready;

	if (!ready) {
		ready = cd_block_init() == 0;
	}
	return ready && (cd_block_cdda_play(_music->track, _music->track, _music->loop ? CD_BLOCK_CDDA_REPEAT_FOREVER : 0) == 0);
}

static void
_music_pause(void)
{
	(void)cd_block_cdda_pause();
}
#else
/* The PC has no disc: its trace says what the drive would do. */
extern void host_trace(const char *format, ...);

static void
_music_level(void)
{
}

static bool
_music_start(void)
{
	host_trace("playTrack %d volume %d%s", _music->track, _music->volume, _music->loop ? " loop" : "");
	return true;
}

static void
_music_pause(void)
{
	host_trace("stopTrack");
}
#endif

static void
_music_process(void)
{
	if (_music_tries > 0) {
		_music_tries = _music_start() ? 0 : _music_tries - 1;
	}
}

static void
_music_stop(void)
{
	if (_music != NULL) {
		_music_pause();
		_music = NULL;
		_music_tries = 0;
	}
}

static void
_music_play(const AudioDef *def)
{
	_music = def;
	_music_level();
	_music_tries = MUSIC_TRIES;
	_music_process();
}
#endif

#ifdef SATURNADOT_SOUND
static Sound _sounds[SOUNDS_MAX];
static bool _sound_loaded[SOUNDS_MAX];

static Sound
_sound(int index)
{
	if (!_sound_loaded[index]) {
		_sounds[index] = loadSound(_project->sounds[index]);
		_sound_loaded[index] = true;
	}
	return _sounds[index];
}
#endif

static void
_assets_unload(void)
{
	for (int i = 0; i < _project->texture_count; i++) {
		if (_sprite_loaded[i]) {
			unloadSprite(_sprites[i]);
			_sprite_loaded[i] = false;
		}
	}
	if (_map_count > 0) {
		unloadTileMaps();
		_map_count = 0;
	}
#ifdef SATURNADOT_SOUND
	bool any = false;

	for (int i = 0; i < SOUNDS_MAX; i++) {
		any |= _sound_loaded[i];
		_sound_loaded[i] = false;
	}
	if (any) {
		unloadSounds();
	}
#endif
#ifdef SATURNADOT_MUSIC
	_music_stop();
#endif
}

static void
_def_load(const NodeDef *def)
{
	switch (def->type) {
	case SPRITE_2D:
	case ANIMATED_SPRITE_2D:
		_texture(((const SpriteDef *)def->data)->texture);
		break;
	case TILE_MAP: {
		const TileMapDef * const map = def->data;

		setTileMapFront(*_tile_map(map->resource), map->front);
		if (map->band_count > 0) {
			/* The first time places the maps again with the display off, so it goes with the load. */
			static const int still[GAME_LINE_SCROLL_LINES];

			if (_tile_map(map->resource)->index >= LINE_MAPS) {
				saturnadot_panic("A Parallax2D with bands has to be one of the first two maps loaded", NULL);
			}
			setTileMapLineScroll(*_tile_map(map->resource), still);
		}
		break;
	}
#ifdef SATURNADOT_SOUND
	case AUDIO_PLAYER:
		if (((const AudioDef *)def->data)->track == 0) {
			_sound(((const AudioDef *)def->data)->sound);
		}
		break;
#endif
	default:
		break;
	}
}

void
preload(const PackedScene *scene)
{
	for (int i = 0; i < scene->node_count; i++) {
		_def_load(&scene->nodes[i]);
	}
}

/* The tree. */

Node *
get_root(void)
{
	return _root;
}

Node *
get_node(Node *from, const char *path)
{
	Node *node = from;

	if (*path == '/') {
		node = _root;
		path++;
	}
	while ((node != NULL) && (*path != '\0')) {
		const char * const end = strchr(path, '/');
		const size_t length = (end != NULL) ? (size_t)(end - path) : strlen(path);

		if ((length == 2) && (path[0] == '.') && (path[1] == '.')) {
			node = node->parent;
		} else if (!((length == 1) && (path[0] == '.'))) {
			for (node = node->first_child; node != NULL; node = node->next) {
				if ((strncmp(node->name, path, length) == 0) && (node->name[length] == '\0')) {
					break;
				}
			}
		}
		path += length;
		if (*path == '/') {
			path++;
		}
	}
	return node;
}

Node *
node_at(Node *from, const char *path)
{
	Node * const node = get_node(from, path);

	if (node == NULL) {
		saturnadot_panic("No node of this name:", path);
	}
	return node;
}

fx
global_x(const Node *node)
{
	fx x = 0;

	for (; node != NULL; node = node->parent) {
		x += node->x;
	}
	return x;
}

fx
global_y(const Node *node)
{
	fx y = 0;

	for (; node != NULL; node = node->parent) {
		y += node->y;
	}
	return y;
}

static bool
_dying(const Node *node)
{
	for (; node != NULL; node = node->parent) {
		if (node->flags & FLAG_FREE_QUEUED) {
			return true;
		}
	}
	return false;
}

static uint16_t
_animation_frame(const AnimationDef *animation, int step)
{
	return (animation->frames != NULL) ? animation->frames[step] : (uint16_t)(animation->first + step);
}

static Node **
_export_node(const Node *node, const Export *export)
{
	return (Node **)((char *)node->state + export->offset);
}

static void
_export_set(Node *node, const Export *export, ExportData value)
{
	char * const field = (char *)node->state + export->offset;

	if (export->kind == EXPORT_NUMBER) {
		memcpy(field, &value.number, sizeof(value.number));
	} else if (export->kind == EXPORT_BOOL) {
		*(bool *)field = (value.number != 0);
	} else if (export->kind == EXPORT_SCENE) {
		*(ScenePath *)field = _project->scenes[value.number].path;
	} else if (export->kind == EXPORT_FLOAT) {
		*(float *)field = value.real;
	} else if (export->kind == EXPORT_STRING) {
		*(String *)field = value.text;
	}
	/* A node: NULL, as calloc left it, until _instantiate has them all. */
}

/* Particles: all of a node's are its own, in one table, and none is a node. */
#define PARTICLE_FAR	FX(2000)	/* one this far from its node goes no further: fx has an end */

/* From a to b. Not random_range's numbers: a scene with rain plays the same as without. */
static fx
_particle_random(fx a, fx b)
{
	static uint32_t seed = 0x5EED1E5;

	seed ^= seed << 13;
	seed ^= seed >> 17;
	seed ^= seed << 5;
	return a + (fx)(((int64_t)(b - a) * (seed >> 16)) >> 16);
}

/* Where it is after that many frames. */
static fx
_particle_gone(fx from, fx velocity, fx gravity, int age)
{
	const int64_t place = from + (int64_t)velocity * age + (int64_t)gravity * age * (age + 1) / 2;

	return (place > PARTICLE_FAR) ? PARTICLE_FAR : (place < -PARTICLE_FAR) ? -PARTICLE_FAR : (fx)place;
}

static void
_particle_start(const ParticlesDef *def, Particle *particle, int age)
{
	const fx way = def->direction + _particle_random(-def->spread, def->spread);
	const fx speed = _particle_random(def->speed_min, def->speed_max);
	fix16_t sine, cosine;

	fix16_sincos((angle_t)(way / 360), &sine, &cosine);

	const fx velocity_x = fx_mul(cosine, speed), velocity_y = fx_mul(sine, speed);

	particle->x = _particle_gone(_particle_random(-FX(1) * def->width / 2, FX(1) * def->width / 2), velocity_x, def->gravity_x, age);
	particle->y = _particle_gone(_particle_random(-FX(1) * def->height / 2, FX(1) * def->height / 2), velocity_y, def->gravity_y, age);
	particle->velocity_x = velocity_x + def->gravity_x * age;
	particle->velocity_y = velocity_y + def->gravity_y * age;
	particle->left = (int16_t)(def->lifetime - age);
}

/* Those that aren't alive begin: one after another along a lifetime, or all at once. under_way: as if they had long. */
static void
_particles_begin(Node *node, bool under_way)
{
	const ParticlesDef * const def = node->def->data;

	for (int i = 0; i < def->amount; i++) {
		Particle * const particle = &node->particles.all[i];
		const int turn = def->explosive ? 0 : i * def->lifetime / def->amount;

		if (particle->left > 0) {
			continue;
		}
		if (under_way || (turn == 0)) {
			_particle_start(def, particle, under_way ? turn : 0);
		} else {
			particle->left = (int16_t)-turn;
		}
	}
	node->particles.begun = true;
}

static void
_particles_process(Node *node)
{
	const ParticlesDef * const def = node->def->data;
	bool waiting = false;

	if (node->particles.emitting && !node->particles.begun) {
		_particles_begin(node, false);
	} else {
		for (int i = 0; i < def->amount; i++) {
			Particle * const particle = &node->particles.all[i];

			if (particle->left < 0) {
				if (!node->particles.emitting) {
					particle->left = 0;
				} else if (++particle->left == 0) {
					_particle_start(def, particle, 0);
				}
			} else if (particle->left > 0) {
				particle->velocity_x += def->gravity_x;
				particle->velocity_y += def->gravity_y;
				if ((abs(particle->x) < PARTICLE_FAR) && (abs(particle->y) < PARTICLE_FAR)) {
					particle->x += particle->velocity_x;
					particle->y += particle->velocity_y;
				}
				if ((--particle->left == 0) && node->particles.emitting && !def->one_shot) {
					_particle_start(def, particle, 0);
				}
			}
			waiting |= particle->left < 0;
		}
	}
	if (def->one_shot && !waiting) {
		for (int i = 0; i < def->amount; i++) {
			waiting |= node->particles.all[i].left < 0;
		}
		node->particles.emitting &= waiting;	/* its last one is out */
	}
	node->particles.begun = node->particles.emitting;
}

static void
_particles_draw(const Node *node, int x, int y)
{
	const ParticlesDef * const def = node->def->data;
	const int size = def->size;

	for (int i = 0; i < def->amount; i++) {
		const Particle * const particle = &node->particles.all[i];
		const int at_x = x + fx_to_int(particle->x), at_y = y + fx_to_int(particle->y);

		if ((particle->left <= 0) || (at_x < -size) || (at_x >= GAME_WIDTH + size) || (at_y < -size) ||
		    (at_y >= GAME_HEIGHT + size)) {
			continue;
		}
		if (!def->lines) {
			drawRectangle(at_x - size / 2, at_y - size / 2, size, size, node->particles.color);
			continue;
		}

		/* Back from where it is, the way it came: size dots along its longer side. */
		const fx across = abs(particle->velocity_x), down = abs(particle->velocity_y);
		const fx most = (across > down) ? across : down;
		const int tail_x = (most > 0) ? (int)((int64_t)particle->velocity_x * (size - 1) / most) : 0;
		const int tail_y = (most > 0) ? (int)((int64_t)particle->velocity_y * (size - 1) / most) : 0;

		drawLine(at_x - tail_x, at_y - tail_y, at_x, at_y, node->particles.color);
	}
}

void
particles_restart(Node *node)
{
	const ParticlesDef * const def = node->def->data;

	for (int i = 0; i < def->amount; i++) {
		node->particles.all[i].left = 0;
	}
	node->particles.emitting = true;
	_particles_begin(node, false);
}

static Node *
_node_new(const NodeDef *def, Node *parent)
{
	static int next;
	Node *node = NULL;

	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		Node * const candidate = &_nodes[next];

		if (++next == SATURNADOT_MAX_NODES) {
			next = 0;
		}
		if (candidate->flags == 0) {
			node = candidate;
			break;
		}
	}
	if (node == NULL) {
		saturnadot_panic("Too many nodes (SATURNADOT_MAX_NODES)", def->name);
	}

	memset(node, 0, sizeof(*node));
	node->flags = FLAG_USED;
	node->def = def;
	node->name = def->name;
	node->type = def->type;
	node->visible = def->visible;
	node->z_index = def->z_index;
	node->groups = def->groups;
	node->x = def->x;
	node->y = def->y;
	node->parent = parent;
	if (parent != NULL) {
		if (parent->last_child != NULL) {
			parent->last_child->next = node;
		} else {
			parent->first_child = node;
		}
		parent->last_child = node;
	}

	_def_load(def);
	switch (def->type) {
	case SPRITE_2D:
	case ANIMATED_SPRITE_2D: {
		const SpriteDef * const sprite = def->data;

		node->sprite.frame = sprite->frame;
		node->sprite.flip_h = sprite->flip_h;
		node->sprite.rotation = sprite->rotation;
		node->sprite.scale = sprite->scale;
		node->sprite.animation = sprite->autoplay;
		if (sprite->autoplay >= 0) {
			node->sprite.frame = _animation_frame(&sprite->animations[sprite->autoplay], 0);
		}
		break;
	}
	case CAMERA_2D:
		if (_camera == NULL) {
			_camera = node;
		}
		break;
	case LABEL: {
		const LabelDef * const label = def->data;

		label_set_text(node, "%s", label->text);
		node->label.color = label->color;
		break;
	}
	case COLOR_RECT: {
		const RectDef * const rect = def->data;

		node->rect.width = rect->width;
		node->rect.height = rect->height;
		node->rect.color = rect->color;
		break;
	}
	case CANVAS_LAYER:
		node->canvas.layer = ((const CanvasDef *)def->data)->layer;
		break;
	case PROGRESS_BAR: {
		const BarDef * const bar = def->data;

		node->bar.min = bar->min;
		node->bar.max = bar->max;
		node->bar.color = bar->color;
		progress_set_value(node, bar->value);
		break;
	}
	case CPU_PARTICLES_2D: {
		const ParticlesDef * const particles = def->data;

		node->particles.all = calloc(particles->amount, sizeof(Particle));
		if (node->particles.all == NULL) {
			saturnadot_panic("No memory for the particles", def->name);
		}
		node->particles.color = particles->color;
		node->particles.emitting = particles->emitting;
		if (particles->emitting) {
			_particles_begin(node, particles->preprocess);
		}
		break;
	}
	case CHARACTER_BODY_2D: {
		const ShapeDef * const shape = def->data;

		node->body.shape.x = shape->x;
		node->body.shape.y = shape->y;
		node->body.shape.width = shape->width;
		node->body.shape.height = shape->height;
		break;
	}
	case AREA_2D:
		node->area.monitoring = true;
		break;
	case TILE_MAP:
		node->autoscroll.speed_x = (((const TileMapDef *)def->data)->band_count > 0) ? 1 :
		    ((const TileMapDef *)def->data)->autoscroll_x;
		node->autoscroll.speed_y = ((const TileMapDef *)def->data)->autoscroll_y;
		break;
	case PARALLAX_2D:
		node->autoscroll.speed_x = ((const ParallaxDef *)def->data)->autoscroll_x;
		node->autoscroll.speed_y = ((const ParallaxDef *)def->data)->autoscroll_y;
		break;
	case TIMER:
		if (((const TimerDef *)def->data)->autostart) {
			timer_start(node, 0);
		}
		break;
	default:
		break;
	}

	node->script = def->script;
	if (node->script != NULL) {
		const Export *exports = node->script->exports;

		node->state = calloc(1, (node->script->state_size > 0) ? node->script->state_size : 1);
		if (node->state == NULL) {
			saturnadot_panic("No memory for a script's state", node->script->name);
		}
		for (int i = 0; (exports != NULL) && (exports[i].name != NULL); i++) {
			_export_set(node, &exports[i], exports[i].value);
		}
		for (int i = 0; i < def->export_count; i++) {
			_export_set(node, &exports[def->exports[i].index], def->exports[i].value);
		}
	}
	return node;
}

static void
_ready(Node *node)
{
	for (Node *child = node->first_child; child != NULL; child = child->next) {
		_ready(child);
	}
#ifdef SATURNADOT_SOUND
	if ((node->type == AUDIO_PLAYER) && ((const AudioDef *)node->def->data)->autoplay) {
		audio_play(node);
	}
#endif
	if ((node->script != NULL) && (node->script->ready != NULL)) {
		node->script->ready(node);
	}
}

/* The nodes and connections of a scene, not ready yet. */
static Node *
_instantiate(const PackedScene *scene, Node *parent)
{
	/* Only used before any script runs, so a spawn from a ready() can't walk over it. */
	static Node *made[SATURNADOT_MAX_NODES];

	if (scene->node_count > SATURNADOT_MAX_NODES) {
		saturnadot_panic("A scene larger than SATURNADOT_MAX_NODES", scene->nodes[0].name);
	}
	for (int i = 0; i < scene->node_count; i++) {
		const NodeDef * const def = &scene->nodes[i];

		made[i] = _node_new(def, (def->parent < 0) ? parent : made[def->parent]);
	}
	/* Now that they are all there, the ones that scripts were given. */
	for (int i = 0; i < scene->node_count; i++) {
		const NodeDef * const def = &scene->nodes[i];

		for (int j = 0; j < def->export_count; j++) {
			const Export * const export = &def->script->exports[def->exports[j].index];

			if (export->kind == EXPORT_NODE) {
				*_export_node(made[i], export) = made[def->exports[j].value.number];
			}
		}
	}
	for (int i = 0; i < scene->connection_count; i++) {
		const ConnectionDef * const c = &scene->connections[i];

		signal_connect(made[c->from], c->signal, made[c->to], c->fn);
	}
	return made[0];
}

Node *
spawn(Node *parent, const PackedScene *scene, fx x, fx y)
{
	Node * const node = _instantiate(scene, parent);

	node->x = x;
	node->y = y;
	_ready(node);
	return node;
}

void
after(Node *node, int frames, void (*fn)(Node *self))
{
	for (int i = 0; i < SATURNADOT_MAX_DELAYS; i++) {
		if (_delays[i].node == NULL) {
			_delays[i] = (Delay){ .node = node, .fn = fn, .frame = _frame + (uint32_t)((frames > 0) ? frames : 1) };
			return;
		}
	}
	saturnadot_panic("Too many after() waiting", node->name);
}

/* One that a call adds is for a later frame, so where it lands in the table doesn't matter. */
static void
_delays_process(void)
{
	for (int i = 0; i < SATURNADOT_MAX_DELAYS; i++) {
		const Delay delay = _delays[i];

		if ((delay.node != NULL) && (delay.frame == _frame)) {
			_delays[i].node = NULL;
			if (!_dying(delay.node)) {
				delay.fn(delay.node);
			}
		}
	}
}

void
queue_free(Node *node)
{
	node->flags |= FLAG_FREE_QUEUED;
	_free_queued = true;
}

void
change_scene(const PackedScene *scene)
{
	_next_scene = scene;
}

void
change_scene_to_file(ScenePath path)
{
	for (int i = 0; (path != NULL) && (i < _project->scene_count); i++) {
		if (strcmp(_project->scenes[i].path, path) == 0) {
			change_scene(_project->scenes[i].scene);
			return;
		}
	}
	saturnadot_panic("change_scene_to_file: no such scene", path);
}

static void
_mark_dying(Node *node, bool dying)
{
	dying |= (node->flags & FLAG_FREE_QUEUED) != 0;
	if (dying) {
		node->flags |= FLAG_FREE_QUEUED;
	}
	for (Node *child = node->first_child; child != NULL; child = child->next) {
		_mark_dying(child, dying);
	}
}

static void
_unlink(Node *node)
{
	Node * const parent = node->parent;
	Node *before = NULL;

	if (parent == NULL) {
		return;
	}
	for (Node *child = parent->first_child; child != node; child = child->next) {
		before = child;
	}
	if (before != NULL) {
		before->next = node->next;
	} else {
		parent->first_child = node->next;
	}
	if (parent->last_child == node) {
		parent->last_child = before;
	}
}

static void
_free_flush(void)
{
	/* An exit() can queue more, which this same loop then frees. */
	while (_free_queued) {
		_free_queued = false;
		if (_root != NULL) {
			_mark_dying(_root, false);
		}
		for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
			Node * const node = &_nodes[i];

			if ((node->flags & FLAG_FREE_QUEUED) && (node->script != NULL) && (node->script->exit != NULL)) {
				const Script * const script = node->script;

				node->script = NULL;	/* once */
				script->exit(node);
			}
		}
	}
	if (_root != NULL) {
		_mark_dying(_root, false);
	}

	/* Nothing may point to them. */
	for (int i = 0; i < SATURNADOT_MAX_DELAYS; i++) {
		if ((_delays[i].node != NULL) && (_delays[i].node->flags & FLAG_FREE_QUEUED)) {
			_delays[i].node = NULL;
		}
	}
	for (int i = 0; i < _connection_count; i++) {
		Connection * const c = &_connections[i];

		if ((c->fn != NULL) && ((c->source->flags | c->target->flags) & FLAG_FREE_QUEUED)) {
			c->fn = NULL;
		}
	}
	while ((_connection_count > 0) && (_connections[_connection_count - 1].fn == NULL)) {
		_connection_count--;
	}
	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		Node * const node = &_nodes[i];

		if ((node->flags != FLAG_USED) || (node->type != AREA_2D)) {
			continue;
		}
		for (int j = 0; j < node->area.count;) {
			if (node->area.overlaps[j]->flags & FLAG_FREE_QUEUED) {
				node->area.overlaps[j] = node->area.overlaps[--node->area.count];
			} else {
				j++;
			}
		}
	}
	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		Node * const node = &_nodes[i];

		if (!(node->flags & FLAG_FREE_QUEUED)) {
			continue;
		}
		if ((node->parent == NULL) || !(node->parent->flags & FLAG_FREE_QUEUED)) {
			_unlink(node);
		}
	}
	/* No script keeps a node that it was given and is no more. */
	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		Node * const node = &_nodes[i];

		if ((node->flags == 0) || (node->script == NULL) || (node->script->exports == NULL)) {
			continue;
		}
		for (const Export *export = node->script->exports; export->name != NULL; export++) {
			if (export->kind == EXPORT_NODE) {
				Node ** const given = _export_node(node, export);

				if ((*given != NULL) && ((*given)->flags & FLAG_FREE_QUEUED)) {
					*given = NULL;
				}
			}
		}
	}
	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		Node * const node = &_nodes[i];

		if (node->flags & FLAG_FREE_QUEUED) {
			if (node == _camera) {
				_camera = NULL;
			}
			if (node == _root) {
				_root = NULL;
			}
			if (node->type == CPU_PARTICLES_2D) {
				free(node->particles.all);
			}
			free(node->state);
			node->state = NULL;
			node->flags = 0;
		}
	}
}

/* Signals. */

void
signal_connect(Node *source, int signal, Node *target, SignalFn fn)
{
	int i = 0;

	while ((i < _connection_count) && (_connections[i].fn != NULL)) {
		i++;
	}
	if (i == SATURNADOT_MAX_CONNECTIONS) {
		saturnadot_panic("Too many connections", source->name);
	}
	if (i == _connection_count) {
		_connection_count++;
	}
	_connections[i] = (Connection){ .source = source, .target = target, .fn = fn, .signal = (uint8_t)signal };
}

void
signal_emit(Node *source, int signal, Node *other)
{
	const int count = _connection_count;	/* not the ones the handlers add */

	for (int i = 0; i < count; i++) {
		const Connection c = _connections[i];

		if ((c.source == source) && (c.signal == signal) && (c.fn != NULL) && !_dying(c.target)) {
			c.fn(c.target, other);
		}
	}
}

/* Sprites, timers, labels, sound. */

void
sprite_play(Node *node, const char *name)
{
	const SpriteDef * const def = node->def->data;

	for (int i = 0; i < def->animation_count; i++) {
		if (strcmp(def->animations[i].name, name) != 0) {
			continue;
		}
		if ((node->sprite.animation != i) || node->sprite.finished) {
			node->sprite.animation = (int8_t)i;
			node->sprite.step = 0;
			node->sprite.frame = _animation_frame(&def->animations[i], 0);
			node->sprite.ticks = 0;
			node->sprite.finished = false;
		}
		return;
	}
	saturnadot_panic("sprite_play: no such animation", name);
}

void
sprite_stop(Node *node)
{
	node->sprite.animation = -1;
}

static void
_sprite_process(Node *node)
{
	const SpriteDef * const def = node->def->data;

	if ((node->sprite.animation < 0) || node->sprite.finished) {
		return;
	}

	const AnimationDef * const animation = &def->animations[node->sprite.animation];

	if (++node->sprite.ticks < animation->ticks) {
		return;
	}
	node->sprite.ticks = 0;
	if (node->sprite.step + 1 < animation->count) {
		node->sprite.step++;
	} else if (animation->loop) {
		node->sprite.step = 0;
	} else {
		node->sprite.finished = true;
		signal_emit(node, SIGNAL_ANIMATION_FINISHED, node);
		return;
	}
	node->sprite.frame = _animation_frame(animation, node->sprite.step);
}

void
timer_start(Node *node, int frames)
{
	node->timer.left = (uint16_t)((frames > 0) ? frames : ((const TimerDef *)node->def->data)->frames);
	node->timer.running = true;
}

void
timer_stop(Node *node)
{
	node->timer.running = false;
}

static void
_timer_process(Node *node)
{
	const TimerDef * const def = node->def->data;

	if (!node->timer.running || (--node->timer.left > 0)) {
		return;
	}
	if (def->one_shot) {
		node->timer.running = false;
	} else {
		node->timer.left = def->frames;
	}
	signal_emit(node, SIGNAL_TIMEOUT, node);
}

void
label_set_text(Node *node, const char *format, ...)
{
	va_list args;

	va_start(args, format);
	vsnprintf(node->label.text, SATURNADOT_LABEL_SIZE, format, args);
	va_end(args);
}

void
progress_set_value(Node *node, int value)
{
	node->bar.value = (int16_t)clamp(value, node->bar.min, node->bar.max);
}

void
audio_play(Node *node)
{
#ifdef SATURNADOT_SOUND
	const AudioDef * const def = node->def->data;

#ifdef SATURNADOT_MUSIC
	if (def->track != 0) {
		_music_play(def);
		return;
	}
#endif
	playSoundEx(_sound(def->sound), def->volume, 0, def->loop);
#else
	(void)node;
#endif
}

void
audio_stop(Node *node)
{
#ifdef SATURNADOT_SOUND
	const AudioDef * const def = node->def->data;

#ifdef SATURNADOT_MUSIC
	if (def->track != 0) {
		if (_music == def) {
			_music_stop();
		}
		return;
	}
#endif
	stopSound(_sound(def->sound));
#else
	(void)node;
#endif
}

int
random_range(int from, int to)
{
	_seed ^= _seed << 13;
	_seed ^= _seed >> 17;
	_seed ^= _seed << 5;
	return from + (int)(_seed % (uint32_t)(to - from + 1));
}

/* Collisions: boxes of whole dots. */

static Box
_box(const Node *node, fx x, fx y)
{
	const ShapeDef * const shape = node->def->data;

	if (node->type == CHARACTER_BODY_2D) {
		return (Box){ fx_to_int(x) + node->body.shape.x, fx_to_int(y) + node->body.shape.y,
		    node->body.shape.width, node->body.shape.height };
	}
	return (Box){ fx_to_int(x) + shape->x, fx_to_int(y) + shape->y, shape->width, shape->height };
}

static inline bool
_touch(const Box *a, const Box *b)
{
	return (a->x < b->x + b->width) && (b->x < a->x + a->width) &&
	    (a->y < b->y + b->height) && (b->y < a->y + a->height);
}

static bool
_map_blocks(const Node *node, const Box *box)
{
	const TileMapDef * const def = node->def->data;
	const TileMapResource * const map = &_project->tile_maps[def->resource];

	if (map->solid == NULL) {
		return false;
	}

	int left = box->x - fx_to_int(global_x(node));
	int top = box->y - fx_to_int(global_y(node));
	int right = left + box->width - 1;
	int bottom = top + box->height - 1;

	/* Constant shifts: the SH-2 calls a routine for the others. */
	if (map->tile_size == 16) {
		left >>= 4, top >>= 4, right >>= 4, bottom >>= 4;
	} else {
		left >>= 3, top >>= 3, right >>= 3, bottom >>= 3;
	}
	if (left < 0) {
		left = 0;
	}
	if (top < 0) {
		top = 0;
	}
	if (right >= map->width) {
		right = map->width - 1;
	}
	if (bottom >= map->height) {
		bottom = map->height - 1;
	}
	for (int row = top; row <= bottom; row++) {
		const uint8_t * const tiles = &map->solid[row * map->width];

		for (int column = left; column <= right; column++) {
			if (tiles[column]) {
				return true;
			}
		}
	}
	return false;
}

/* What can stop a body, gathered once for each move_and_slide. */
static Node *_blockers[SATURNADOT_MAX_NODES];
static int _blocker_count;

static void
_blockers_find(const Node *body)
{
	const uint8_t mask = ((const ShapeDef *)body->def->data)->mask;

	_blocker_count = 0;
	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		Node * const node = &_nodes[i];

		if (node->flags != FLAG_USED) {
			continue;
		}
		if ((node->type == TILE_MAP) ||
		    ((node->type == STATIC_BODY_2D) && (((const ShapeDef *)node->def->data)->layer & mask))) {
			_blockers[_blocker_count++] = node;
		}
	}
}

static bool
_blocked(const Node *body, fx x, fx y)
{
	const Box box = _box(body, x, y);

	for (int i = 0; i < _blocker_count; i++) {
		const Node * const node = _blockers[i];

		if (node->type == TILE_MAP) {
			if (_map_blocks(node, &box)) {
				return true;
			}
		} else {
			const Box other = _box(node, global_x(node), global_y(node));

			if (_touch(&box, &other)) {
				return true;
			}
		}
	}
	return false;
}

/* Moves *position by distance along one axis; true if something stopped it, a whole dot before touching. */
static bool
_slide(const Node *body, fx *x, fx *y, fx *position, fx distance)
{
	/* No step longer than the smallest tile, so nothing is jumped over. */
	const fx step_max = FX(8);

	while (distance != 0) {
		const fx step = (distance > step_max) ? step_max : (distance < -step_max) ? -step_max : distance;
		const fx start = *position;

		*position = start + step;
		if (fx_to_int(*position) != fx_to_int(start) && _blocked(body, *x, *y)) {
			const int from = fx_to_int(start);
			const int way = (step > 0) ? -1 : 1;
			int dot = fx_to_int(*position);

			do {
				dot += way;
				*position = fx_from_int(dot);
			} while ((dot != from) && _blocked(body, *x, *y));
			return true;
		}
		distance -= step;
	}
	return false;
}

bool
test_move(Node *body, fx x, fx y)
{
	_blockers_find(body);
	return _blocked(body, global_x(body) + x, global_y(body) + y);
}

void
move_and_slide(Node *body)
{
	const fx parent_x = global_x(body->parent);
	const fx parent_y = global_y(body->parent);
	fx x = parent_x + body->x;
	fx y = parent_y + body->y;

	_blockers_find(body);

	body->body.on_wall = _slide(body, &x, &y, &x, body->body.velocity_x);
	if (body->body.on_wall) {
		body->body.velocity_x = 0;
	}

	body->body.on_ceiling = false;
	body->body.on_floor = false;
	if (_slide(body, &x, &y, &y, body->body.velocity_y)) {
		body->body.on_ceiling = body->body.velocity_y < 0;
		body->body.velocity_y = 0;
	}
	/* The dot under it, so that standing still counts: gravity alone takes frames to move a whole dot. */
	if ((body->body.velocity_y >= 0) && !body->body.on_ceiling && _blocked(body, x, y + FX(1))) {
		body->body.on_floor = true;
		body->body.velocity_y = 0;
		y &= ~0xFFFF;
	}

	body->x = x - parent_x;
	body->y = y - parent_y;
}

static void
_areas_process(void)
{
	static Node *others[SATURNADOT_MAX_NODES];
	static Box boxes[SATURNADOT_MAX_NODES];
	int count = 0;

	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		Node * const node = &_nodes[i];

		if ((node->flags == FLAG_USED) && ((node->type == AREA_2D) || (node->type == CHARACTER_BODY_2D))) {
			boxes[count] = _box(node, global_x(node), global_y(node));
			others[count++] = node;
		}
	}
	for (int i = 0; i < count; i++) {
		Node * const area = others[i];

		if ((area->type != AREA_2D) || !area->area.monitoring) {
			continue;
		}

		const uint8_t mask = ((const ShapeDef *)area->def->data)->mask;

		for (int j = 0; j < count; j++) {
			Node * const other = others[j];
			const bool is_body = other->type == CHARACTER_BODY_2D;
			int known = 0;

			if ((i == j) || !(((const ShapeDef *)other->def->data)->layer & mask)) {
				continue;
			}

			const bool touch = _touch(&boxes[i], &boxes[j]);

			while ((known < area->area.count) && (area->area.overlaps[known] != other)) {
				known++;
			}
			if (touch == (known < area->area.count)) {
				continue;
			}
			if (_dying(area) || _dying(other)) {
				continue;
			}
			if (touch) {
				if (area->area.count == SATURNADOT_MAX_OVERLAPS) {
					continue;	/* seen once another one leaves */
				}
				area->area.overlaps[area->area.count++] = other;
				signal_emit(area, is_body ? SIGNAL_BODY_ENTERED : SIGNAL_AREA_ENTERED, other);
			} else {
				area->area.overlaps[known] = area->area.overlaps[--area->area.count];
				signal_emit(area, is_body ? SIGNAL_BODY_EXITED : SIGNAL_AREA_EXITED, other);
			}
		}
	}
}

Node *
area_touching(const Node *area, int group)
{
	for (int i = 0; i < area->area.count; i++) {
		if (is_in_group(area->area.overlaps[i], group)) {
			return area->area.overlaps[i];
		}
	}
	return NULL;
}

/* The camera. */

void
camera_make_current(Node *node)
{
	_camera = node;
}

static int
_clamp(int value, int low, int high)
{
	return (value > high) ? ((high < low) ? low : high) : (value < low) ? low : value;
}

static bool
_in_parallax(const Node *node)
{
	for (; node != NULL; node = node->parent) {
		if (node->type == PARALLAX_2D) {
			return true;
		}
	}
	return false;
}

/* The box around the TileMaps that move with the world; the camera's own limits if there is none. */
static void
_map_limits(const CameraDef *def, int *left, int *top, int *right, int *bottom)
{
	bool found = false;

	*left = def->left, *top = def->top, *right = def->right, *bottom = def->bottom;
	if (!def->limit_to_map) {
		return;
	}
	for (int i = 0; i < SATURNADOT_MAX_NODES; i++) {
		const Node * const node = &_nodes[i];

		if ((node->flags != FLAG_USED) || (node->type != TILE_MAP)) {
			continue;
		}

		const TileMapDef * const map = node->def->data;
		const TileMapResource * const resource = &_project->tile_maps[map->resource];

		if ((map->parallax_x != 256) || (map->parallax_y != 256) || (resource->used_width == 0) ||
		    (map->autoscroll_x != 0) || (map->autoscroll_y != 0) || _in_parallax(node)) {
			continue;
		}

		const int x = fx_to_int(global_x(node)), y = fx_to_int(global_y(node));
		const int end_x = x + resource->used_width * resource->tile_size;
		const int end_y = y + resource->used_height * resource->tile_size;

		*left = (!found || (x < *left)) ? x : *left;
		*top = (!found || (y < *top)) ? y : *top;
		*right = (!found || (end_x > *right)) ? end_x : *right;
		*bottom = (!found || (end_y > *bottom)) ? end_y : *bottom;
		found = true;
	}
}

/* The world's dot at the screen's top left. */
static void
_view(int *view_x, int *view_y)
{
	*view_x = 0;
	*view_y = 0;
	if (_camera == NULL) {
		return;
	}

	const CameraDef * const def = _camera->def->data;
	const fx target_x = global_x(_camera);
	const fx target_y = global_y(_camera);

	if ((def->smoothing == 0) || !_camera->camera.placed) {
		_camera->camera.x = target_x;
		_camera->camera.y = target_y;
		_camera->camera.placed = true;
	} else {
		_camera->camera.x += (target_x - _camera->camera.x) >> def->smoothing;
		_camera->camera.y += (target_y - _camera->camera.y) >> def->smoothing;
	}

	int left, top, right, bottom;

	_map_limits(def, &left, &top, &right, &bottom);
	/* What it follows, in whole dots, less how far behind it is: rounding the view alone, what it follows would tremble. */
	const int x = fx_to_int(target_x) - fx_to_int(target_x - _camera->camera.x);
	const int y = fx_to_int(target_y) - fx_to_int(target_y - _camera->camera.y);

	*view_x = _clamp(x - GAME_WIDTH / 2, left, right - GAME_WIDTH);
	*view_y = _clamp(y - GAME_HEIGHT / 2, top, bottom - GAME_HEIGHT);
}

/* The frame. */

static void
_process(Node *node)
{
	switch (node->type) {
	case ANIMATED_SPRITE_2D:
		_sprite_process(node);
		break;
	case TIMER:
		_timer_process(node);
		break;
	case CPU_PARTICLES_2D:
		_particles_process(node);
		break;
	case TILE_MAP:
	case PARALLAX_2D:
		node->autoscroll.x += node->autoscroll.speed_x;
		node->autoscroll.y += node->autoscroll.speed_y;
		break;
	default:
		break;
	}
	if ((node->script != NULL) && (node->script->process != NULL) && !(node->flags & FLAG_FREE_QUEUED)) {
		node->script->process(node);
	}
	/* One that always turns would go past what fx holds in three minutes. */
	if (((node->type == SPRITE_2D) || (node->type == ANIMATED_SPRITE_2D)) &&
	    ((node->sprite.rotation >= FX(360)) || (node->sprite.rotation <= -FX(360)))) {
		node->sprite.rotation %= FX(360);
	}
	for (Node *child = node->first_child; child != NULL; child = child->next) {
		if (!(node->flags & FLAG_FREE_QUEUED)) {
			_process(child);
		}
	}
}

/*
 * What the camera takes off, 0 under a CanvasLayer, and how far a Parallax2D above has gone by itself. In dots.
 * camera: the same as x and y, whatever Parallax2D there is above. layer: the CanvasLayer's, 0 out of them.
 */
typedef struct View { int x, y, gone_x, gone_y, camera_x, camera_y, layer; } View;

/*
 * A map repeats, so one that has gone further than drawTileMap takes is drawn a whole number of maps nearer. That number
 * leaves its tiles at the same places of the VDP2's page of 512 dots, where it can: a jump then rewrites them as they were.
 */
static int
_map_place(int at, int size)
{
	if ((at > -32000) && (at < 32000)) {
		return at;
	}
	while (((size & 511) != 0) && (size <= 16000 / 2)) {
		size *= 2;
	}
	return at % size;
}

/*
 * The VDP2 repeats every map. One that shouldn't has a screen of nothing after its last tiles: once they are off the
 * screen, by either side, it stays there, where only that is seen. used: up to its last tile. screen: the screen's side.
 */
static int
_map_once(int at, int used, int screen)
{
	return _clamp(at, -used, screen);
}

/*
 * A map with its bands: the map stays at the screen's left, and each line of the screen moves as the band of the picture
 * that it shows. x, y: the map's place, before the camera and each band's autoscroll take their part of x.
 */
static void
_bands_draw(const Node *node, int x, int y, int camera_x)
{
	const TileMapDef * const def = node->def->data;
	const TileMapResource * const resource = &_project->tile_maps[def->resource];
	const int width = resource->width * resource->tile_size;
	const int height = resource->height * resource->tile_size;
	static int offsets[GAME_LINE_SCROLL_LINES];
	int row = -y % height;
	int band = 0;

	if (row < 0) {
		row += height;
	}
	while ((band + 1 < def->band_count) && (def->bands[band + 1].start <= row)) {
		band++;
	}
	for (int line = 0; line < GAME_LINE_SCROLL_LINES;) {
		const BandDef * const strip = &def->bands[band];
		const int end = (band + 1 < def->band_count) ? def->bands[band + 1].start : height;
		const int gone = (int)((strip->autoscroll * node->autoscroll.x) >> 16);
		const int offset = (x - ((camera_x * strip->speed) >> 8) + gone) % width;

		for (; (row < end) && (line < GAME_LINE_SCROLL_LINES); row++) {
			offsets[line++] = offset;
		}
		if (++band == def->band_count) {
			band = 0;
			row = 0;
		}
	}
	drawTileMap(*_tile_map(def->resource), 0, _map_place(y, height));
	setTileMapLineScroll(*_tile_map(def->resource), offsets);
}

/* x, y: the parent's place. */
static void
_collect(Node *node, fx x, fx y, View view)
{
	if (!node->visible) {
		return;
	}
	x += node->x;
	y += node->y;

	switch (node->type) {
	case CANVAS_LAYER:
		view = (View){ .layer = node->canvas.layer };
		break;
	case PARALLAX_2D: {
		const ParallaxDef * const def = node->def->data;

		view.x = (view.x * def->scroll_x) >> 8;
		view.y = (view.y * def->scroll_y) >> 8;
		view.gone_x += (int)(node->autoscroll.x >> 16);
		view.gone_y += (int)(node->autoscroll.y >> 16);
		break;
	}
	case TILE_MAP: {
		const TileMapDef * const def = node->def->data;
		const TileMapResource * const resource = &_project->tile_maps[def->resource];
		const int camera_x = def->own_x ? view.camera_x : view.x;
		const int camera_y = def->own_y ? view.camera_y : view.y;

		/* Its Parallax2D's autoscroll isn't a band's, the way the bands go: each has its own. */
		if (def->own_x || (def->band_count > 0)) {
			view.gone_x -= (int)(node->parent->autoscroll.x >> 16);
		}
		if (def->own_y) {
			view.gone_y -= (int)(node->parent->autoscroll.y >> 16);
		}

		const int map_x = fx_to_int(x) - ((camera_x * def->parallax_x) >> 8) + view.gone_x +
		    (int)(node->autoscroll.x >> 16);
		const int map_y = fx_to_int(y) - ((camera_y * def->parallax_y) >> 8) + view.gone_y +
		    (int)(node->autoscroll.y >> 16);

		if (def->band_count > 0) {
			_bands_draw(node, fx_to_int(x) + view.gone_x, map_y, view.camera_x);
			break;
		}
		drawTileMap(*_tile_map(def->resource),
		    def->repeat_x ? _map_place(map_x, resource->width * resource->tile_size)
		                  : _map_once(map_x, resource->used_width * resource->tile_size, GAME_WIDTH),
		    def->repeat_y ? _map_place(map_y, resource->height * resource->tile_size)
		                  : _map_once(map_y, resource->used_height * resource->tile_size, GAME_HEIGHT));
		break;
	}
	case SPRITE_2D:
	case ANIMATED_SPRITE_2D:
	case LABEL:
	case COLOR_RECT:
	case CPU_PARTICLES_2D:
	case PROGRESS_BAR: {
		int i = _item_count++;

		/* By layer and then z_index, in tree order within one: an insertion, as nearly all of them come in order. */
		while ((i > 0) && ((_items[i - 1].layer > view.layer) ||
		    ((_items[i - 1].layer == view.layer) && (_items[i - 1].node->z_index > node->z_index)))) {
			_items[i] = _items[i - 1];
			i--;
		}
		_items[i] = (DrawItem){ node, fx_to_int(x) - view.x + view.gone_x, fx_to_int(y) - view.y + view.gone_y,
		    view.layer };
		break;
	}
	default:
		break;
	}
	for (Node *child = node->first_child; child != NULL; child = child->next) {
		_collect(child, x, y, view);
	}
}

/* Its border, what is empty and what is full, each over the one before. */
static void
_bar_draw(const Node *node, int x, int y)
{
	const BarDef * const def = node->def->data;
	int width = def->width, height = def->height;

	if (def->border > 0) {
		drawRectangle(x, y, width, height, def->border_color);
		x += def->border;
		y += def->border;
		width -= 2 * def->border;
		height -= 2 * def->border;
	}
	if ((width <= 0) || (height <= 0)) {
		return;
	}
	drawRectangle(x, y, width, height, def->background);

	const bool across = (def->fill_mode == FILL_RIGHT) || (def->fill_mode == FILL_LEFT);
	const int length = across ? width : height;
	const int part = node->bar.value - node->bar.min;
	int full = (node->bar.max > node->bar.min) ? length * part / (node->bar.max - node->bar.min) : 0;

	if (part <= 0) {
		return;
	}
	if (full == 0) {
		full = 1;		/* a little left isn't none */
	}
	if (def->fill_mode == FILL_LEFT) {
		x += width - full;
	} else if (def->fill_mode == FILL_UP) {
		y += height - full;
	}
	drawRectangle(x, y, across ? full : width, across ? height : full, node->bar.color);
}

#define SPRITE_LONGEST	680	/* a drawn sprite's diagonal: with more, a corner could be out of the VDP1's -1024..1023 */

/* x, y: its node's place on the screen. */
static void
_sprite_draw(const Node *node, int x, int y)
{
	const SpriteDef * const def = node->def->data;
	const Sprite * const sprite = _texture(def->texture);
	const Flip flip = node->sprite.flip_h ? FLIP_HORIZONTAL : FLIP_NONE;
	const int width = sprite->width, height = sprite->height;
	const int longest = (width > height) ? width + height / 2 : height + width / 2;		/* the diagonal, or a bit more */
	int scale = node->sprite.scale / (FX(1) / GAME_SCALE_ONE);

	if (scale <= 0) {
		return;
	}
	if (scale > SPRITE_LONGEST * GAME_SCALE_ONE / longest) {
		scale = SPRITE_LONGEST * GAME_SCALE_ONE / longest;
	}
	if (node->sprite.rotation == 0) {
		const int shown_width = (width * scale + GAME_SCALE_ONE / 2) / GAME_SCALE_ONE;
		const int shown_height = (height * scale + GAME_SCALE_ONE / 2) / GAME_SCALE_ONE;

		if (def->centered) {
			x -= shown_width >> 1;
			y -= shown_height >> 1;
		}
		if (scale == GAME_SCALE_ONE) {
			drawSpriteFrame(*sprite, node->sprite.frame, x, y, flip);
		} else {
			drawSpriteScaled(*sprite, node->sprite.frame, x, y, shown_width, shown_height, flip);
		}
		return;
	}

	/* It turns about its node: its middle, or its top left if it isn't centered. drawSpriteRotated is given where one dot
	 * goes, the last before the middle if there are two: how far that dot is from the node, turned and scaled. */
	const angle_t angle = (angle_t)(node->sprite.rotation / 360);
	const fx from_x = (def->centered ? 0 : width * FX(0.5)) - ((width & 1) ? 0 : FX(0.5));
	const fx from_y = (def->centered ? 0 : height * FX(0.5)) - ((height & 1) ? 0 : FX(0.5));
	fx sine, cosine;

	fix16_sincos(angle, &sine, &cosine);
	sine = sine / GAME_SCALE_ONE * scale;
	cosine = cosine / GAME_SCALE_ONE * scale;
	x += fx_to_int(((def->centered && (width & 1)) ? FX(0.5) : 0) + fx_mul(from_x, cosine) - fx_mul(from_y, sine));
	y += fx_to_int(((def->centered && (height & 1)) ? FX(0.5) : 0) + fx_mul(from_x, sine) + fx_mul(from_y, cosine));

	const int reach = longest * scale / (2 * GAME_SCALE_ONE) + 2;

	if ((x + reach >= 0) && (x - reach < GAME_WIDTH) && (y + reach >= 0) && (y - reach < GAME_HEIGHT)) {
		drawSpriteRotated(*sprite, node->sprite.frame, x, y, angle, scale, flip);
	}
}

static void
_draw(void)
{
	int view_x, view_y;

	_view(&view_x, &view_y);
	_item_count = 0;
	if (_root != NULL) {
		_collect(_root, 0, 0, (View){ view_x, view_y, 0, 0, view_x, view_y, 0 });
	}
	for (int i = 0; i < _item_count; i++) {
		const Node * const node = _items[i].node;
		int x = _items[i].x;
		int y = _items[i].y;

		if (node->type == LABEL) {
			drawText(node->label.text, x, y, node->label.color);
		} else if (node->type == COLOR_RECT) {
			drawRectangle(x, y, node->rect.width, node->rect.height, node->rect.color);
		} else if (node->type == PROGRESS_BAR) {
			_bar_draw(node, x, y);
		} else if (node->type == CPU_PARTICLES_2D) {
			_particles_draw(node, x, y);
		} else {
			_sprite_draw(node, x, y);
		}
	}
}

void
saturnadot_run(const Project *project)
{
	_project = project;
	initGame();
	clearBackground(project->background);
#ifdef SATURNADOT_MUSIC
	unloadSounds();		/* it starts the sound driver, which lets the disc be heard */
#endif
	if ((project->texture_count > TEXTURES_MAX) || (project->sound_count > SOUNDS_MAX)) {
		saturnadot_panic("Too many textures or sounds", NULL);
	}
	for (int i = 0; i < project->action_count; i++) {
		bindAction(i, 1, project->actions[i]);
	}
	_next_scene = project->main_scene;

	for (;;) {
		if (_next_scene != NULL) {
			const PackedScene * const scene = _next_scene;

			_next_scene = NULL;
			if (_root != NULL) {
				queue_free(_root);
				_free_flush();
				_assets_unload();
			}
			_root = _instantiate(scene, NULL);
			_ready(_root);
		}
		_frame++;
#ifdef SATURNADOT_MUSIC
		_music_process();
#endif
		_delays_process();
		_process(_root);
		_areas_process();
		if (_free_queued) {
			_free_flush();
			if (_root == NULL && _next_scene == NULL) {
				saturnadot_panic("The scene's root was freed", NULL);
			}
		}
		_draw();
		endFrame();
	}
}
