# Saturnado Engine

[English](README.md) | **Español**

Un motor de juegos 2D para la Sega Saturn, inspirado en Godot: las escenas son árboles de nodos, los scripts se asignan a
los nodos y los nodos se comunican con señales. Tiene su propio editor de escritorio y los scripts se escriben en C.
Funciona sobre libgame2d, de [Janus](https://github.com/cheviman/saturn-fullset). La demo, *Moon Run*, se ha jugado en un
emulador y en una Saturn real con un SAROO.

## Iniciar el motor

Estos pasos son para Linux en un PC de 64 bits, el único sistema en el que se ha probado Saturnado. Ejecuta todos los
comandos desde esta carpeta, la que contiene `saturnado.py`. Para los demás, consulta
[macOS y Windows](#macos-y-windows).

**1. Instala los programas necesarios** (Debian, Ubuntu y similares):

```
sudo apt install git curl xz-utils gcc python3 python3-venv
```

**2. Crea un entorno virtual**, que mantiene los paquetes de Python de este proyecto separados de los del sistema:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> **Nota:** algunos sistemas no lo necesitan. Debian, Ubuntu y similares tienen sus propios paquetes, así que en ellos
> puedes saltarte este paso y ejecutar `sudo apt install cmake ninja-build python3-pil python3-pyside6.qtwidgets`.

**3. Inícialo:**

```
python3 saturnado.py
```

Esto abre el gestor de proyectos. La primera vez, la demo ya está en la lista: elígela y pulsa **Open** para verla en el
editor, o crea tu propio proyecto con **New project...**. Para compilar y jugar, descarga también el compilador para Saturn,
en la sección siguiente.

En cada terminal nueva, ejecuta otra vez `source .venv/bin/activate` antes de los comandos de esta página.

## Compilar el juego de demostración

**1. Descarga el compilador para Saturn**, el paquete Janus 0.1.0 (una descarga de 102 MB). Solo se hace una vez:

```
mkdir -p .tools
curl -L -o .tools/janus.tar.xz https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-linux-x64.tar.xz
echo "f161b44c1440e24b0797d9e95aff38a70b372f071e0e31b175106d3fc7bf1ad9  .tools/janus.tar.xz" | sha256sum -c
tar -xf .tools/janus.tar.xz -C .tools
mv .tools/janus-0.1.0-linux-x64 .tools/janus
```

**2. Compila el disco:** pulsa **F7** en el editor con la demo abierta, o ejecuta:

```
python3 saturnado.py build demos/moonrun
```

El disco terminado queda en `demos/moonrun/build/moonrun/`: `moonrun.cue` y `moonrun.iso`. Mantén los dos archivos juntos.
Puedes borrar `demos/moonrun/build/` cuando quieras: la siguiente compilación lo vuelve a crear.

## macOS y Windows

Estos pasos crean el entorno virtual, descargan el compilador para Saturn e inician el motor. En los demás comandos de esta
página, usa el Python del entorno como aquí, en lugar de `python3`.

**macOS** (sin probar todavía)

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p .tools
curl -L -o .tools/janus.tar.xz https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-macos-universal.tar.xz
echo "b7b660d6653fb291ed34ff8658450a8df6fbadb5a0c16b853660a5573e3dbfe6  .tools/janus.tar.xz" | shasum -a 256 -c
tar -xf .tools/janus.tar.xz -C .tools
mv .tools/janus-0.1.0-macos-universal .tools/janus
.venv/bin/python saturnado.py
```

**Windows** (sin probar todavía; en PowerShell)

```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
mkdir .tools
curl.exe -L -o .tools\janus.zip https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-windows-x64.zip
Get-FileHash .tools\janus.zip
Expand-Archive .tools\janus.zip .tools
Rename-Item .tools\janus-0.1.0-windows-x64 janus
.venv\Scripts\python saturnado.py
```

`Get-FileHash` debe mostrar `2b1982cbd16d84ea8f746860a23c4865da630488489f33d060d821b3dc391e81`. `sim` y las pruebas del motor son solo para Linux.

## Jugar

**En una Saturn real con un SAROO.** Copia la carpeta `demos/moonrun/build/moonrun` completa dentro de la carpeta `ISO` de la
tarjeta SD, de modo que la tarjeta tenga `ISO/moonrun/moonrun.cue` e `ISO/moonrun/moonrun.iso`.

**En tu propio emulador.** Abre `demos/moonrun/build/moonrun/moonrun.cue`.

**En el emulador incluido con Janus.** Pon una BIOS extraída de tu propia Saturn en `bios/saturn_bios.bin`, o indica la
ruta del archivo en `SATURNADO_BIOS`, y luego ejecuta:

```
python3 saturnado.py run demos/moonrun
```

**Controles de Moon Run:** izquierda y derecha para caminar, A, B o C para saltar, Start para empezar.

## Crear tu propio juego

En el gestor de proyectos, **New project...** crea un proyecto vacío y lo abre en el editor. Allí, **F7** compila el
disco y **F5** lo compila y lo ejecuta. El menú **Project** del editor crea proyectos nuevos y cambia de uno a otro.
"Remove from list" (quitar de la lista) nunca borra los archivos de un proyecto.

Lo mismo desde la línea de comandos:

```
python3 saturnado.py new mijuego      # un proyecto vacío
python3 saturnado.py edit mijuego     # lo abre en el editor
python3 saturnado.py build mijuego    # el disco, en mijuego/build/mijuego/
```

## Probar la lógica en el PC (opcional)

`sim` ejecuta la lógica del juego sin emulador ni BIOS, y puede dibujar el último fotograma. Necesita el código fuente de
Janus junto a esta carpeta, o su ruta en `SATURNADO_JANUS_SOURCE`:

```
git clone https://github.com/cheviman/saturn-fullset ../saturn-fullset
python3 saturnado.py sim demos/moonrun --frames 90 --png frame.png
python3 -m unittest discover -s tests       # las pruebas del propio motor
```

## Poner nombre a los nodos

Un nodo nuevo se llama como su tipo. Para darle un nombre propio, elígelo y escríbelo en **name**, arriba en el inspector,
o pulsa **F2**. Las señales siguen al nombre nuevo; los scripts que buscan el anterior, como `$("Sprite")`, aparecen en el
panel Output para que los cambies.

## Renombrar archivos

Las pestañas **Scenes**, **Scripts** y **Assets** muestran los archivos del proyecto. Para renombrar uno, haz clic derecho y
elige **Rename...**, o selecciónalo y pulsa **F2**. Las escenas que lo usan siguen al nombre nuevo, igual que la escena
principal y cada `scene_nombre` de los scripts. Hazlo aquí y no en el gestor de archivos, que deja las escenas con el nombre
anterior. No se puede deshacer: vuelve a ponerle el nombre de antes.

## Dibujar niveles en el editor

Elige un TileMap en el árbol de la escena, después un tile en el inspector y una herramienta:

| Herramienta | Tecla | |
|---|---|---|
| Paint (pintar) | T | el botón izquierdo pinta, el derecho borra |
| Rectangle (rectángulo) | R | arrastra para rellenar un rectángulo; con el botón derecho, para vaciarlo |
| Fill (rellenar) | G | cambia el tile en el que haces clic y todos los iguales que se tocan |
| Pick (recoger) | I | toma el tile en el que haces clic, para pintar con él; Ctrl+clic hace lo mismo con cualquier otra herramienta |

Escape deja la herramienta. El mapa crece solo hacia la derecha y hacia abajo mientras dibujas; el botón **Resize...** del
inspector cambia cualquier lado. Un clic derecho en un tile del inspector lo hace sólido, o deja de serlo.

Para colocar monedas, enemigos y demás, arrastra su escena desde la lista **Scenes** hasta la vista; mantén Ctrl para
ajustar a 8 píxeles. Se añade junto a las otras de su tipo, o dentro del nodo simple elegido.

## Un proyecto

| | |
|---|---|
| `project.saturnado` | nombre, escena principal, color de fondo y acciones de entrada |
| `scenes/*.scene` | JSON: un árbol de nodos y sus conexiones de señales. Un nodo puede ser una instancia (`instance`) de otra escena |
| `scripts/*.c` | cada uno con un solo `SCRIPT(Nombre)`; se compilan todos |
| `assets/` | PNG y WAV |

Nodos: Node, Node2D, Sprite2D, AnimatedSprite2D, TileMap, Camera2D, CanvasLayer, Label, ColorRect, CharacterBody2D,
StaticBody2D, Area2D, Timer, AudioPlayer. Sus propiedades están en `saturnado_tools/nodes.py`.

## Un script

```c
#include "project.h"            /* el motor, tus ACTION_*, SIGNAL_* y scene_*, y las funciones de los otros scripts */

SIGNAL(died);                   /* una señal propia: SIGNAL_DIED */

SCRIPT(Player)                  /* los datos de cada nodo que usa este script: me */
{
	EXPORT(fx, speed, 2);   /* en el inspector; un int o un fx */
	int lives;              /* empieza en 0 */
	Node *sprite;
};

void _ready(Node *self)
{
	me->sprite = $("Sprite");
}

void _process(Node *self)       /* en cada fotograma */
{
	self->body.velocity_x = get_axis(ACTION_LEFT, ACTION_RIGHT) * me->speed;
	move_and_slide(self);
	if (is_action_just_pressed(ACTION_JUMP)) {
		play("JumpSound");
	}
}
```

| Godot | Aquí |
|---|---|
| `_ready`, `_process`, `_exit_tree` | los mismos nombres, con `(Node *self)` |
| `@export var speed = 2.0` | `EXPORT(fx, speed, 2);` |
| `speed` | `me->speed` |
| `$Sprite`, `get_node_or_null("../X")` | `$("Sprite")`, `get_node(self, "../X")` |
| `$JumpSound.play()` | `play("JumpSound")` |
| `scene.instantiate()` + `add_child` | `spawn(parent, &scene_coin, x, y)` |
| `queue_free()`, `change_scene_to_packed` | `queue_free(self)`, `change_scene(&scene_level)` |
| `died.emit()`, `connect` | `emit(SIGNAL_DIED)`, `signal_connect(...)` |
| `await get_tree().create_timer(2).timeout` | `after(self, 120, function)` |
| `move_and_slide()`, `is_on_floor()` | `move_and_slide(self)`, `self->body.on_floor` |
| `clamp`, `lerp`, `move_toward`, `sign` | los mismos nombres |

`me` funciona en cualquier función que tenga un `Node *self`. Las funciones de un script se pueden llamar desde los demás,
como `player_die(node)`, salvo que sean `static`. Una señal llama a una función `void name(Node *self, Node *other)` del
script del nodo al que está conectada; si no existe, el editor la añade al conectarla.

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
