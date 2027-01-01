/*
 * Saturnadot: a node-tree 2D engine for the Sega Saturn, inspired by Godot, on Janus's libgame2d.
 *
 * A game is scenes (trees of nodes, compiled from .scene files to const tables) and scripts (C files whose
 * functions the engine calls: _ready, _process, _exit_tree). Numbers with a fraction are 16.16 fixed point: the SH-2 has no FPU.
 */
#ifndef SATURNADOT_H
#define SATURNADOT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include <game2d.h>

/* Limits. All memory but the scripts' state is static. */
#ifndef SATURNADOT_MAX_NODES
#define SATURNADOT_MAX_NODES	256
#endif
#ifndef SATURNADOT_MAX_CONNECTIONS
#define SATURNADOT_MAX_CONNECTIONS	128
#endif
#define SATURNADOT_MAX_DELAYS	32	/* after()s waiting */
#define SATURNADOT_MAX_OVERLAPS	8	/* what one Area2D tracks at once */
#define SATURNADOT_LABEL_SIZE	40	/* a Label's text, its end included */

/* Fixed point, 16.16. FX() is for constants (the compiler folds the double). */
typedef int32_t fx;
#define FX(n)			((fx)((n) * 65536.0))
static inline fx fx_from_int(int n) { return (fx)((uint32_t)n << 16); }
static inline fx fx_from_float(float n) { return (fx)(n * 65536.0f); }	/* slow, as all of float: once, in _ready */
static inline int fx_to_int(fx v) { return v >> 16; }		/* rounds down */
static inline fx fx_mul(fx a, fx b) { return (fx)(((int64_t)a * b) >> 16); }

/* For int and fx alike. */
static inline int32_t clamp(int32_t v, int32_t low, int32_t high) { return (v < low) ? low : (v > high) ? high : v; }
static inline int sign(int32_t v) { return (v > 0) - (v < 0); }
/* Goes to a value by a step at most, and stops there. */
static inline int32_t
move_toward(int32_t from, int32_t to, int32_t step)
{
	return (from < to) ? ((to - from <= step) ? to : from + step) : ((from - to <= step) ? to : from - step);
}
static inline fx lerp(fx from, fx to, fx weight) { return from + fx_mul(to - from, weight); }	/* weight: 0 to FX(1) */

typedef struct Node Node;

/* Signals. A script declares its own with SIGNAL(name); the build numbers it as SIGNAL_NAME in project.h. */
enum {
	SIGNAL_BODY_ENTERED,		/* Area2D: other is the CharacterBody2D */
	SIGNAL_BODY_EXITED,
	SIGNAL_AREA_ENTERED,		/* Area2D: other is the Area2D */
	SIGNAL_AREA_EXITED,
	SIGNAL_TIMEOUT,			/* Timer: other is the timer */
	SIGNAL_ANIMATION_FINISHED,	/* AnimatedSprite2D: other is the sprite */
	SIGNAL_USER = 16
};
#define SIGNAL(name)		struct saturnadot_signal_##name

/* self is the node the signal is connected to, other what the signal is about. */
typedef void (*SignalFn)(Node *self, Node *other);

/*
 * Scripts. A script is a C file with one SCRIPT, the data each node of it has:
 *
 *	SCRIPT(Player)
 *	{
 *		EXPORT(fx, speed, 2);		// in the inspector; int, fx, bool, or float, which is slow: see fx_from_float
 *		EXPORT(String, title, "HELLO");	// a text, to read and not to write on
 *		EXPORT(int, waves[3], {5, 8, 12});	// an array, of any of these types
 *		EXPORT(Node *, target, NULL);	// a node of the scene, chosen there; NULL again once it is freed
 *		EXPORT(ScenePath, next, "scenes/main.scene");	// a scene's path, chosen there, for change_scene_to_file
 *		int lives;			// starts at 0
 *	};
 *
 *	void _process(Node *self) { self->x += me->speed; }
 *
 * In its functions that take a Node *self, me is that node's data. The build finds _ready (once, after the
 * children's), _process (every frame, before the children's) and _exit_tree (as the node is freed) by their names,
 * and declares each script's functions that aren't static to the other scripts.
 */
#define SCRIPT(T)			typedef struct T T; struct T
#define EXPORT(type, name, ...)	type name	/* the rest is its value: an array's has commas */

/* Of the function's own self. */
#define $(path)			node_at(self, path)	/* a node that must be there: $("Sprite"), $("../Door") */
#define play(path)		audio_play($(path))	/* an AudioPlayer: play("JumpSound") */
#define emit(signal)		signal_emit(self, signal, self)

/* What the build writes for each script. */
typedef enum ExportKind { EXPORT_NUMBER, EXPORT_BOOL, EXPORT_NODE, EXPORT_SCENE, EXPORT_FLOAT, EXPORT_STRING } ExportKind;

typedef const char *String;
typedef const char *ScenePath;	/* a scene's path, as the editor shows it: "scenes/main.scene" */

typedef union ExportData {
	int32_t number;			/* an int, an fx or a bool; a node's in its scene, or a scene's in the project */
	float real;
	String text;
} ExportData;

typedef struct Export {
	const char *name;
	uint16_t offset;
	uint8_t kind;
	ExportData value;		/* the default; a node's is NULL */
} Export;

typedef struct Script {
	const char *name;
	uint16_t state_size;
	void (*ready)(Node *self);	/* once, after the children's */
	void (*process)(Node *self);	/* every frame, before the children's */
	void (*exit)(Node *self);	/* as the node is freed */
	const Export *exports;		/* ends with a NULL name */
} Script;

/* Node types. */
typedef enum NodeType {
	NODE, NODE_2D, SPRITE_2D, ANIMATED_SPRITE_2D, TILE_MAP, CAMERA_2D, CANVAS_LAYER, LABEL, COLOR_RECT,
	CHARACTER_BODY_2D, STATIC_BODY_2D, AREA_2D, TIMER, AUDIO_PLAYER, PARALLAX_2D, PROGRESS_BAR, CPU_PARTICLES_2D
} NodeType;

/* What the scene compiler writes: const tables, read from the disc's program as they are. */
typedef struct AnimationDef {
	const char *name;
	const uint16_t *frames;		/* NULL: count frames in a row from first */
	uint16_t first, count, ticks;
	bool loop;
} AnimationDef;

typedef struct SpriteDef {
	uint16_t texture;
	uint16_t frame;
	bool flip_h, centered;
	uint8_t animation_count;
	int8_t autoplay;		/* an animation, or -1 */
	const AnimationDef *animations;
	fx rotation, scale;
} SpriteDef;

/* A strip of a Parallax2D's texture, from its start to the next one's. */
typedef struct BandDef {
	uint16_t start;				/* its first line of the picture */
	uint16_t speed;				/* 256 moves with the camera, 0 stays */
	fx autoscroll;				/* its own movement, dots a frame */
} BandDef;

typedef struct TileMapDef {
	uint16_t resource;
	uint16_t parallax_x, parallax_y;	/* 256 moves with the camera, 0 stays */
	bool front;
	fx autoscroll_x, autoscroll_y;		/* a band's own movement, dots a frame */
	bool repeat_x, repeat_y;		/* if not, the resource has a screen of nothing after its last tiles */
	bool own_x, own_y;			/* a Parallax2D's band: its speed and autoscroll take the place of the Parallax2D's */
	uint8_t band_count;			/* all the horizontal bands in this one map, by the VDP2's line scroll */
	const BandDef *bands;
} TileMapDef;

typedef struct ParallaxDef {
	uint16_t scroll_x, scroll_y;		/* 256 moves with the camera, 0 stays */
	fx autoscroll_x, autoscroll_y;		/* dots a frame */
} ParallaxDef;

typedef struct CameraDef {
	int16_t left, top, right, bottom;	/* limits, in world dots */
	uint8_t smoothing;			/* 0 none; n moves 1/2^n of the way each frame */
	bool limit_to_map;			/* the scene's TileMaps in place of the limits */
} CameraDef;

typedef struct LabelDef { const char *text; Color color; } LabelDef;
typedef struct RectDef { int16_t width, height; Color color; } RectDef;
typedef struct CanvasDef { int16_t layer; } CanvasDef;

/* The way a ProgressBar fills up. */
typedef enum FillMode { FILL_RIGHT, FILL_LEFT, FILL_DOWN, FILL_UP } FillMode;

typedef struct BarDef {
	int16_t min, max, value;
	int16_t width, height;		/* the border too */
	uint8_t fill_mode, border;
	Color color, background, border_color;
} BarDef;

typedef struct ParticlesDef {
	uint16_t amount, lifetime;	/* lifetime: frames */
	bool emitting, one_shot, explosive, preprocess, lines;
	int16_t width, height;		/* where they begin, about the node */
	fx direction, spread;		/* degrees, the way the clock goes: 0 the right, 90 down */
	fx speed_min, speed_max;	/* dots a frame */
	fx gravity_x, gravity_y;	/* what the speed gains each frame */
	int16_t size;
	Color color;
} ParticlesDef;

typedef struct Particle {
	fx x, y, velocity_x, velocity_y;	/* from the node */
	int16_t left;			/* frames it has left; below 0, those until it begins; 0 none */
} Particle;

typedef struct ShapeDef { int16_t x, y, width, height; uint8_t layer, mask; } ShapeDef;
typedef struct TimerDef { uint16_t frames; bool one_shot, autostart; } TimerDef;
typedef struct AudioDef { uint16_t sound; uint8_t volume; bool loop, autoplay; uint8_t track; } AudioDef;	/* track: the disc's, for music; 0 for a sound */

typedef struct ExportValue { uint8_t index; ExportData value; } ExportValue;

typedef struct NodeDef {
	const char *name;
	int16_t parent;			/* an earlier node, -1 for the root */
	uint8_t type;
	bool visible;
	int16_t z_index;
	fx x, y;
	const void *data;		/* the type's Def */
	const Script *script;
	const ExportValue *exports;
	uint8_t export_count;
	uint32_t groups;		/* a bit each */
} NodeDef;

typedef struct ConnectionDef { uint16_t from, to; uint8_t signal; SignalFn fn; } ConnectionDef;

typedef struct PackedScene {
	const NodeDef *nodes;
	const ConnectionDef *connections;
	uint16_t node_count, connection_count;
} PackedScene;

typedef struct SceneFile { const char *path; const PackedScene *scene; } SceneFile;

typedef struct TileMapResource {
	const TileMapAsset *asset;
	const uint8_t *solid;		/* a byte a tile, row by row */
	uint16_t width, height;		/* tiles */
	uint8_t tile_size;		/* 8 or 16 */
	uint16_t used_width, used_height;	/* without the empty columns and rows at its right and bottom */
} TileMapResource;

typedef struct Project {
	const PackedScene *main_scene;
	const SpriteAsset *const *textures;
	const TileMapResource *tile_maps;
	const SoundAsset *const *sounds;
	const uint32_t *actions;	/* the buttons of each action */
	const SceneFile *scenes;
	uint16_t texture_count, tile_map_count, sound_count, action_count, scene_count;
	Color background;
} Project;

/* A node. Scripts read and write x, y, visible, z_index and the type's own fields; the rest is the engine's. */
struct Node {
	fx x, y;			/* from the parent */
	int16_t z_index;		/* larger is drawn over, in its CanvasLayer; ties go in tree order */
	bool visible;			/* hides the children too */
	uint8_t type;
	uint8_t flags;
	uint32_t groups;
	const char *name;
	Node *parent, *first_child, *last_child, *next;
	const NodeDef *def;
	const Script *script;
	void *state;
	union {
		struct {
			uint16_t frame;
			bool flip_h;
			int8_t animation;	/* playing, or -1 */
			uint16_t step;		/* how far into it */
			uint16_t ticks;
			bool finished;
			fx rotation;		/* degrees, the way the clock goes; the engine keeps it under a turn */
			fx scale;		/* FX(1) its own size, 0 nothing. Neither changes its children, nor any box */
		} sprite;
		struct { fx x, y; bool current, placed; } camera;	/* x, y: the view's centre */
		struct { char text[SATURNADOT_LABEL_SIZE]; Color color; } label;
		struct { int16_t width, height; Color color; } rect;
		struct { int16_t layer; } canvas;	/* larger is drawn over; the scene is at 0 */
		struct { bool emitting, begun; Color color; Particle *all; } particles;	/* emitting: false stops new ones */
		struct { int16_t min, max, value; Color color; } bar;	/* value: by progress_set_value */
		struct {
			fx velocity_x, velocity_y;		/* dots a frame */
			bool on_floor, on_wall, on_ceiling;
			struct { int16_t x, y, width, height; } shape;	/* the scene's, until a script changes it */
		} body;
		struct { Node *overlaps[SATURNADOT_MAX_OVERLAPS]; uint8_t count; bool monitoring; } area;
		struct { uint16_t left; bool running; } timer;
		/* Parallax2D, and each of its bands: its own movement a frame, and how far it has gone (16.16 too).
		 * A map with all its bands counts frames in x: each band has gone its own way. */
		struct { fx speed_x, speed_y; int64_t x, y; } autoscroll;
	};
};

/* The tree. */
Node *get_root(void);
Node *get_node(Node *from, const char *path);		/* "Child/Grandchild", "..", "/" the root; NULL if none */
Node *node_at(Node *from, const char *path);		/* the same, but none stops the game and says which */
Node *spawn(Node *parent, const PackedScene *scene, fx x, fx y);
void preload(const PackedScene *scene);			/* loads its textures now, not at its first spawn */
/* Calls fn(node) that many frames from now, unless the node is freed before. */
void after(Node *node, int frames, void (*fn)(Node *self));
void queue_free(Node *node);				/* at the end of the frame, with its children */
void change_scene(const PackedScene *scene);		/* before the next frame */
void change_scene_to_file(ScenePath path);			/* the same, by its path; one that isn't there stops the game and says it */
fx global_x(const Node *node);
fx global_y(const Node *node);

/* Signals. */
void signal_connect(Node *source, int signal, Node *target, SignalFn fn);
void signal_emit(Node *source, int signal, Node *other);

/* Groups, a node's tags: project.h's GROUP_*. A NULL node is in none. */
static inline bool is_in_group(const Node *node, int group) { return node != NULL && (node->groups >> group & 1); }
static inline void add_to_group(Node *node, int group) { node->groups |= UINT32_C(1) << group; }
static inline void remove_from_group(Node *node, int group) { node->groups &= ~(UINT32_C(1) << group); }

/* Input: the actions are project.h's ACTION_*. */
static inline bool is_action_pressed(int action) { return isActionDown(action); }
static inline bool is_action_just_pressed(int action) { return isActionPressed(action); }
static inline bool is_action_just_released(int action) { return isActionReleased(action); }
/* -1, 0 or 1 */
static inline int get_axis(int negative, int positive) { return isActionDown(positive) - isActionDown(negative); }

/* What each type does. */
void sprite_play(Node *sprite, const char *animation);	/* goes on if it is already playing */
void sprite_stop(Node *sprite);
void move_and_slide(Node *body);			/* moves by its velocity, stopped by solid tiles and StaticBody2D */
bool test_move(Node *body, fx x, fx y);			/* would it touch something solid, moved by that? It stays where it is */
Node *area_touching(const Node *area, int group);	/* the first of that group that an Area2D touches, or NULL */
void timer_start(Node *timer, int frames);		/* 0: the scene's frames */
void timer_stop(Node *timer);
void label_set_text(Node *label, const char *format, ...) __attribute__((format(printf, 2, 3)));
void progress_set_value(Node *bar, int value);		/* kept from its min to its max */
void particles_restart(Node *particles);			/* all from the start: what a one_shot needs to go again */
void camera_make_current(Node *camera);
void audio_play(Node *player);
void audio_stop(Node *player);

int random_range(int from, int to);			/* both included */

/* Stops the game with a message on the screen. */
void saturnadot_panic(const char *what, const char *which) __attribute__((noreturn));

void saturnadot_run(const Project *project) __attribute__((noreturn));

#endif
