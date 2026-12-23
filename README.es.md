# Saturnado Engine

[English](README.md) | **Español**

Un motor de juegos 2D para la Sega Saturn, inspirado en Godot: las escenas son árboles de nodos, los scripts se asignan a
los nodos y los nodos se comunican con señales. Tiene su propio editor de escritorio y los scripts se escriben en C.
Funciona sobre libgame2d, de [Janus](https://github.com/cheviman/saturn-fullset). La demo, *Moon Run*, se ha jugado en un
emulador y en una Saturn real con un SAROO.

## Compilar el juego de demostración

Estos pasos son para Linux en un PC de 64 bits, el único sistema en el que se ha probado Saturnado. Ejecuta todos los
comandos desde esta carpeta, la que contiene `saturnado.py`.

**1. Instala los programas necesarios** (Debian, Ubuntu y similares):

```
sudo apt install git curl xz-utils gcc cmake ninja-build python3 python3-pil python3-pyside6.qtwidgets
```

Si tu sistema no tiene un paquete de PySide6, instálalo con `pip install PySide6` en un entorno virtual. Solo lo necesita
el editor.

**2. Descarga el compilador para Saturn**, el paquete Janus 0.1.0 (una descarga de 102 MB):

```
mkdir -p .tools
curl -L -o .tools/janus.tar.xz https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-linux-x64.tar.xz
echo "f161b44c1440e24b0797d9e95aff38a70b372f071e0e31b175106d3fc7bf1ad9  .tools/janus.tar.xz" | sha256sum -c
tar -xf .tools/janus.tar.xz -C .tools
mv .tools/janus-0.1.0-linux-x64 .tools/janus
```

**3. Compila el disco:**

```
python3 saturnado.py build demo
```

El disco terminado queda en `demo/build/moonrun/`: `moonrun.cue` y `moonrun.iso`. Mantén los dos archivos juntos.
Puedes borrar `demo/build/` cuando quieras: la siguiente compilación lo vuelve a crear.

## Jugar

**En una Saturn real con un SAROO.** Copia la carpeta `demo/build/moonrun` completa dentro de la carpeta `ISO` de la
tarjeta SD, de modo que la tarjeta tenga `ISO/moonrun/moonrun.cue` e `ISO/moonrun/moonrun.iso`.

**En tu propio emulador.** Abre `demo/build/moonrun/moonrun.cue`.

**En el emulador incluido con Janus.** Pon una BIOS extraída de tu propia Saturn en `bios/saturn_bios.bin`, o indica la
ruta del archivo en `SATURNADO_BIOS`, y luego ejecuta:

```
python3 saturnado.py run demo
```

**Controles de Moon Run:** izquierda y derecha para caminar, A, B o C para saltar, Start para empezar.

## Crear tu propio juego

```
python3 saturnado.py new mijuego      # un proyecto vacío
python3 saturnado.py edit mijuego     # el editor: F7 compila el disco, F5 lo compila y lo ejecuta
python3 saturnado.py build mijuego    # el disco, en mijuego/build/mijuego/
```

## Probar la lógica en el PC (opcional)

`sim` ejecuta la lógica del juego sin emulador ni BIOS, y puede dibujar el último fotograma. Necesita el código fuente de
Janus junto a esta carpeta, o su ruta en `SATURNADO_JANUS_SOURCE`:

```
git clone https://github.com/cheviman/saturn-fullset ../saturn-fullset
python3 saturnado.py sim demo --frames 90 --png frame.png
python3 -m unittest discover -s tests       # las pruebas del propio motor
```

## Un proyecto

| | |
|---|---|
| `project.saturnado` | nombre, escena principal, color de fondo y acciones de entrada |
| `scenes/*.scene` | JSON: un árbol de nodos y sus conexiones de señales. Un nodo puede ser una instancia (`instance`) de otra escena |
| `scripts/*.c` | cada uno con un solo `SCRIPT(...)`; se compilan todos |
| `assets/` | PNG y WAV |

Nodos: Node, Node2D, Sprite2D, AnimatedSprite2D, TileMap, Camera2D, CanvasLayer, Label, ColorRect, CharacterBody2D,
StaticBody2D, Area2D, Timer, AudioPlayer. Sus propiedades están en `saturnado_tools/nodes.py`.

## Un script

```c
#include "project.h"            /* el motor, y los ACTION_*, SIGNAL_* y scene_* de este proyecto */

SIGNAL(died);                   /* una señal propia: SIGNAL_DIED */

typedef struct Player { fx speed; Node *sprite; } Player;       /* uno por cada nodo */

static void player_ready(Node *self) { STATE(self, Player)->sprite = get_node(self, "Sprite"); }

static void player_process(Node *self)          /* en cada fotograma */
{
	self->body.velocity_x = get_axis(ACTION_LEFT, ACTION_RIGHT) * STATE(self, Player)->speed;
	move_and_slide(self);
}

SCRIPT(Player, .ready = player_ready, .process = player_process,
	.exports = EXPORTS(EXPORT_FIXED(Player, speed, 2)));    /* en el inspector */
```

| Godot | Aquí |
|---|---|
| `_ready`, `_process`, `@export` | `.ready`, `.process`, `EXPORT_INT` / `EXPORT_FIXED` |
| `$Sprite`, `get_node("../X")` | `get_node(self, "Sprite")`, `get_node(self, "../X")` |
| `scene.instantiate()` + `add_child` | `spawn(parent, &scene_coin, x, y)` |
| `queue_free()`, `change_scene_to_packed` | `queue_free(node)`, `change_scene(&scene_level)` |
| `died.emit()`, `connect` | `signal_emit(self, SIGNAL_DIED, self)`, `signal_connect(...)` |
| `move_and_slide()`, `is_on_floor()` | `move_and_slide(self)`, `self->body.on_floor` |

Los números con decimales son `fx`, de punto fijo 16.16: `FX(1.5)`, `fx_mul(a, b)`. No uses `float`: el SH-2 no tiene FPU.
Las velocidades se miden en píxeles por fotograma, no por segundo.

## Los límites de la Saturn, que la compilación comprueba cuando puede

- 256 nodos activos y 4 TileMaps por escena (cada uno ocupa un plano del VDP2).
- Los TileMaps van siempre debajo de los sprites, o encima de todos ellos con `front`; `z_index` ordena lo demás.
- El ancho del fotograma de un sprite es múltiplo de 8. Lo más barato es usar 15 colores o menos; como máximo, 4 texturas
  de 16 a 255 colores a la vez.
- 428 KB de sprites cargados a la vez. Se cargan la primera vez que se usan y se liberan con `change_scene`.
- Un Area2D detecta 8 objetos a la vez.

## Licencia

[MIT](LICENSE). Janus se descarga aparte y tiene sus propias licencias, indicadas en su `LICENSES.md`.
