# Saturnadot Engine

[English](README.md) | **Español**

Un motor de juegos 2D para la Sega Saturn, inspirado en Godot: las escenas son árboles de nodos, los scripts se asignan a
los nodos y los nodos se comunican con señales. Tiene su propio editor de escritorio y los scripts se escriben en C.
Funciona sobre libgame2d, de [Janus](https://github.com/cheviman/saturn-fullset). La demo es *Turtlo*, un
juego de plataformas con una tortuga y su maza de pinchos. Otra más pequeña, *Moon Run*, se ha jugado en un emulador y en una
Saturn real con un SAROO.

## Iniciar el motor

Estos pasos son para Linux en un PC de 64 bits, el único sistema en el que se ha probado Saturnadot. Ejecuta todos los
comandos desde esta carpeta, la que contiene `saturnadot.py`. Para los demás, consulta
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

Para importar MP3, OGG y otros sonidos, instala también FFmpeg: `sudo apt install ffmpeg`. Lo demás funciona sin él, salvo un
juego con la música comprimida.

**3. Inícialo:**

```
python3 saturnadot.py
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
python3 saturnadot.py build demos/turtlo
```

El disco terminado queda en `demos/turtlo/build/turtlo/`: `turtlo.cue` y `turtlo.iso`. Mantén los dos archivos juntos.
Puedes borrar `demos/turtlo/build/` cuando quieras: la siguiente compilación lo vuelve a crear.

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
.venv/bin/python saturnadot.py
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
.venv\Scripts\python saturnadot.py
```

`Get-FileHash` debe mostrar `2b1982cbd16d84ea8f746860a23c4865da630488489f33d060d821b3dc391e81`. `sim` y las pruebas del motor son solo para Linux.

## Jugar

**En una Saturn real con un SAROO.** Copia la carpeta `demos/turtlo/build/turtlo` completa dentro de la carpeta `ISO` de la
tarjeta SD, de modo que la tarjeta tenga `ISO/turtlo/turtlo.cue` e `ISO/turtlo/turtlo.iso`.

**En tu propio emulador.** Abre `demos/turtlo/build/turtlo/turtlo.cue`.

**En el emulador incluido con Janus.** Pon una BIOS extraída de tu propia Saturn en `bios/saturn_bios.bin`, o indica la
ruta del archivo en `SATURNADOT_BIOS`, y luego ejecuta:

```
python3 saturnadot.py run demos/turtlo
```

**Controles de Turtlo:**

| Botones | Qué hace |
|---|---|
| Izquierda, derecha | Camina |
| A o C | Salta; si pulsas poco tiempo, el salto es corto |
| B | Ataca con la maza; en el aire, gira con ella hacia los dos lados |
| Arriba + B | Ataca hacia arriba, en el suelo o en el aire |
| Abajo + B en el aire | Cae sobre la maza y rebota en lo que golpea |
| Abajo | Se mete en su caparazón, donde nada le hace daño |

**La otra demo**, `demos/moonrun`, se compila y se juega igual. Sus controles: izquierda y derecha para caminar, A, B o C para
saltar, Start para empezar.

## Crear tu propio juego

En el gestor de proyectos, **New project...** crea un proyecto vacío y lo abre en el editor. Allí, **Build** (F7) compila el
disco y **Run** (F5) lo compila y lo ejecuta, los dos arriba a la derecha. El menú **Project** del editor crea proyectos nuevos y cambia de uno a otro.
"Remove from list" (quitar de la lista) nunca borra los archivos de un proyecto.

Lo mismo desde la línea de comandos:

```
python3 saturnadot.py new mijuego      # un proyecto vacío
python3 saturnadot.py edit mijuego     # lo abre en el editor
python3 saturnadot.py build mijuego    # el disco, en mijuego/build/mijuego/
```

## Probar la lógica en el PC (opcional)

`sim` ejecuta la lógica del juego sin emulador ni BIOS, y puede dibujar el último fotograma. Necesita el código fuente de
Janus junto a esta carpeta, o su ruta en `SATURNADOT_JANUS_SOURCE`:

```
git clone https://github.com/cheviman/saturn-fullset ../saturn-fullset
python3 saturnadot.py sim demos/turtlo --frames 90 --png frame.png
python3 -m unittest discover -s tests       # las pruebas del propio motor
```

## Ajustes del proyecto

**Project > Project settings...** tiene el título del juego, la escena con la que empieza, el color de fondo y las
**acciones de entrada**: añade una, ponle nombre y marca sus botones. En un script, `jump` es `ACTION_JUMP`. Si renombras o quitas
una acción, los scripts que aún la usan salen en el panel Output. **Save** guarda `project.saturnadot` al momento; Ctrl+Z no lo deshace.

## Elegir el editor de texto

**Edit > Editor settings...** tiene el programa que abre los scripts: con **Open script** en el inspector, o desde la pestaña
**Scripts**. Para dar un script a un nodo, arrástralo desde esa pestaña hasta el
nodo, en **Scene tree**, o hasta **script**, en el inspector. Elige uno de la lista, búscalo con **Browse...** o escribe su comando, con opciones si las necesita: `code -r`. Uno que
funciona en una terminal necesita también la terminal: `konsole -e vim`. Vale para todos los proyectos de este ordenador.

## Poner nombre a los nodos

Un nodo nuevo se llama como su tipo. Para darle un nombre propio, elígelo y escríbelo en **name**, arriba en el inspector,
o pulsa **F2**. Las señales siguen al nombre nuevo; los scripts que buscan el anterior, como `$("Sprite")`, aparecen en el
panel Output para que los cambies.

## Mover nodos en el árbol de la escena

Arrastra un nodo sobre otro para meterlo dentro, o entre dos para cambiar su orden: una línea muestra dónde va. Se queda en el
mismo lugar de la pantalla, sus hijos y señales van con él, y Ctrl+Z lo devuelve. Los scripts que lo nombran, como
`$("../Door")`, salen en el panel Output, para que cambies su ruta.

**Ctrl+Up** y **Ctrl+Down** lo mueven un puesto entre los que tiene al lado.

## Copiar nodos a otra escena

Elige un nodo, pulsa **Ctrl+C**, abre la otra escena y pulsa **Ctrl+V**. Con el nodo va todo lo que tiene dentro, y también las
señales entre sus nodos. Se pega al lado del nodo elegido, en el mismo lugar de la pantalla; con un clic derecho en un nodo y **Paste
inside** lo pones dentro de ese. Lo que no se copia, como una señal hacia un nodo que no iba en la copia, sale en el panel Output.

Es una copia: los cambios posteriores en una no llegan a la otra. Para eso, usa **Save as scene...** y añade esa escena a las dos.

## Gestionar los assets

La pestaña **Assets** tiene las imágenes (PNG) y los sonidos (WAV, u OGG para la música; [los demás se convierten](#importar-sonidos-y-música)) del proyecto. Elige uno para ver su tamaño, sus colores y qué
nodos lo usan.

- **Añadir archivos**: pulsa **Import > Pictures and sounds...**, aquí o en la barra de arriba, o suéltalos en la lista desde el gestor de archivos. Se copian al proyecto.
- **Carpetas**: **New folder** crea una. Arrastra un archivo hasta ella, o haz clic derecho en él y elige **Move to**.
- **Clic derecho** en un archivo para abrirlo, duplicarlo, renombrarlo, moverlo o borrarlo. También valen **F2**, **Ctrl+D** y
  **Del**: para el archivo si lo último en que hiciste clic fue esta lista, y si no, para el nodo.
- **Delete** dice antes quién lo usa, y lo mueve a la papelera del sistema.

Las escenas siguen lo que renombres o muevas aquí, también las carpetas. Si los mueves con el gestor de archivos, las
escenas los pierden, y la pestaña dice cuáles: **Find them** los busca por su nombre en las otras carpetas, y las escenas usan esos.

## Importar sonidos y música

**Import > Sounds and music...**, en la barra de arriba o en la pestaña **Assets**, toma archivos MP3, OGG, WAV, FLAC y otros del
PC y los convierte en lo que la Saturn reproduce. Tus archivos quedan como están. Necesita FFmpeg.

1. Elige uno o más archivos. La ventana muestra la forma de cada uno y, en gris, lo que queda fuera.
2. Indica dónde empieza y acaba, su fundido final (**Fade out**) y su calidad (**Quality**). **Listen** lo reproduce como quedará.
3. Mira su tamaño: todos los sonidos de una escena comparten unos 500 KB. Son 11 segundos a 22 050 Hz y 16 bits, o 45 con la
   calidad más baja. Uno más largo empieza como **Music**.
4. Pulsa **Import** y elígelo en **sound**, en un AudioPlayer, o arrástralo allí desde la pestaña **Assets**.
   Si lo sueltas en un nodo de **Scene tree**, un AudioPlayer lo toma, y cualquier otro nodo recibe un AudioPlayer nuevo con él. **Play**, debajo, lo reproduce ahí mismo.

**Music** es una pista del disco, como en un CD: puede ser larga, en estéreo, y no ocupa memoria de sonido. Un AudioPlayer la
reproduce como cualquier sonido, con estas diferencias:

- Suena una a la vez, y se detiene al cambiar de escena.
- Con **loop**, hay un breve silencio antes de que vuelva a empezar.
- Tiene que durar 4 segundos o más, y ocupa unos 10 MB del disco por minuto. En un CD caben unos 70 minutos.
- El disco tiene más archivos, así que copia su carpeta entera.

**Compression** guarda la música en un archivo pequeño en el proyecto, y en git: una canción de 2:20 pasa de 24 MB a unos 3. Queda
como un OGG, que la compilación convierte en lo que el disco necesita, así que quien compile el juego necesita FFmpeg. En el
disco ocupa lo mismo y el juego funciona igual. Para comprimir una canción que ya está en el proyecto, haz clic derecho en ella y
elige **Convert...**: las escenas siguen al archivo nuevo.

Un WAV mono es un sonido. Un OGG, o un WAV estéreo de 44 100 Hz y 16 bits, es música.

La misma ventana se abre al soltar un archivo así en la pestaña **Assets**. Un WAV que la Saturn ya reproduce se copia sin
preguntar. Para cortar o reducir un sonido del proyecto, haz clic derecho en él y elige **Convert...**

## Renombrar archivos

Las pestañas **Scenes**, **Scripts** y **Assets** muestran los archivos del proyecto. Para renombrar uno, haz clic derecho y
elige **Rename...**, o selecciónalo y pulsa **F2**. Las escenas que lo usan siguen al nombre nuevo, igual que la escena
principal y cada `scene_nombre` de los scripts. Hazlo aquí y no en el gestor de archivos, que deja las escenas con el nombre
anterior. No se puede deshacer: vuelve a ponerle el nombre de antes.

## Soltar archivos en los nodos

Arrastra una imagen o un sonido desde la pestaña **Assets** hasta un nodo de **Scene tree**. Si el nodo ya tiene uno propio, como un
Sprite2D o un AudioPlayer, lo toma. Cualquier otro recibe un Sprite2D o un AudioPlayer nuevo con él. La imagen se ve entera si cabe en
un sprite: si tiene varios fotogramas, pon su tamaño en **frame_w** y **frame_h**.

Suelta una imagen en la propia escena y se crea allí un Sprite2D. **Ctrl** lo ajusta a 8 píxeles. Va dentro del nodo elegido, si es
un Node, un Node2D o un Parallax2D, o si no, en el primer nodo de la escena.

## Animar sprites

Elige un AnimatedSprite2D: sus animaciones se abren en el panel **Sprite frames**, abajo.

1. Elige su **texture** en el inspector y, en el panel, cuántos cuadros tiene la imagen a lo ancho (**across**) y a lo alto
   (**down**).
2. Pulsa **New** y escribe un nombre.
3. Haz clic en los cuadros de la imagen en el orden en que se ven; Shift+clic añade todos hasta ese. Un cuadro se puede usar
   más de una vez.

En la tira de arriba, arrastra un cuadro para moverlo; **Supr** o un clic derecho lo quita. La vista previa va a la velocidad
de la Saturn (NTSC): **Ticks a frame** es cuánto se ve cada uno, en 1/60 de segundo. **Autoplay** (▶) es la que empieza con la
escena; un script pone cualquiera con `sprite_play(me->sprite, "walk")`. Si cambias el nombre de una, el panel Output dice qué
scripts tienen el anterior.

## Dibujar niveles en el editor

Elige un TileMap en el árbol de la escena, después un tile en el inspector y una herramienta:

| Herramienta | Tecla | |
|---|---|---|
| Paint (pintar) | T | el botón izquierdo pinta, el derecho borra |
| Rectangle (rectángulo) | R | arrastra para rellenar un rectángulo; con el botón derecho, para vaciarlo |
| Fill (rellenar) | G | cambia el tile en el que haces clic y todos los iguales que se tocan |
| Pick (recoger) | I | toma el tile en el que haces clic, o el bloque del mapa sobre el que arrastras, para pintar con él; con Ctrl pulsado, cualquier otra herramienta hace lo mismo |

Escape deja la herramienta. El mapa crece solo hacia la derecha y hacia abajo mientras dibujas; el botón **Resize...** del
inspector cambia cualquier lado. Un clic derecho en un tile del inspector lo hace sólido, o deja de serlo.

Para pintar con **varios tiles a la vez**, arrastra sobre ellos en el tileset, o haz clic en una esquina y Mayús+clic en la otra.
Ctrl+clic añade o quita un solo tile; los huecos entre ellos dejan el mapa como está. Paint pone el bloque entero, y Rectangle y Fill
lo repiten. Un clic derecho en uno de ellos los hace sólidos a todos, o dejan de serlo.

Los botones **-** y **+** debajo del tileset, o Ctrl+rueda sobre él, cambian su zoom.

**Expand...**, debajo del tileset en el inspector, abre el tileset y el mapa lado a lado en una ventana grande, con las mismas
herramientas y teclas. La rueda acerca o aleja el mapa, Ctrl+rueda el tileset, y arrastrar con el botón central mueve el mapa. Lo que
dibujas queda en la escena al momento; con Escape o **Close** vuelves.

Para colocar monedas, enemigos y demás, arrastra su escena desde la lista **Scenes** hasta la vista; mantén Ctrl para
ajustar a 8 píxeles. Se añade junto a las otras de su tipo, o dentro del nodo simple elegido.

## Añadir un fondo

1. Añade un TileMap y súbelo con **Ctrl+Up**, antes del mapa del nivel: lo que va primero se dibuja detrás.
2. Elige la imagen como su **tileset**, con lados múltiplos de 16, y pulsa **Fill with the whole picture**.
3. Pon **parallax_x** en 25: se mueve a un cuarto de la velocidad de la cámara, y parece lejano. **parallax_y** 0 lo deja quieto
   en vertical.

Un mapa termina en sus últimos tiles. Para un fondo, activa **repeat_x** (y **repeat_y**, arriba y abajo): una imagen cuyos extremos
izquierdo y derecho encajan cubre así un nivel de cualquier largo. **Fill with the whole picture** activa los dos. El editor la muestra una sola vez.

### Cosas lejanas

Un **Parallax2D** es un fondo con su propia velocidad. Elige su imagen en **texture**: se repite a izquierda y derecha, y también
arriba y abajo con **repeat_y**. **scroll_x** y **scroll_y** son el % del movimiento de la cámara, y **autoscroll_x** y
**autoscroll_y** su movimiento propio, en puntos por fotograma. Súbelo con **Ctrl+Up** antes del TileMap del nivel, para que quede
detrás, y no lo metas en un CanvasLayer, que se queda quieto en la pantalla.

Da su velocidad a todos los nodos que tiene debajo, también a los sprites: un barco o un pájaro a lo lejos. Arrastra nodos dentro de
él en el árbol; o, con él elegido, añádelos con **+ Node** o suelta una escena en la vista. La textura puede quedar vacía.

Es para el decorado: las áreas y los cuerpos que tenga debajo siguen tocando donde están en el nivel, no donde se ven. Un
sprite pasa una sola vez. La textura ocupa uno de los 4 TileMaps de la escena, igual que cada TileMap que tenga debajo.

### Bandas

Las partes de una misma imagen pueden moverse cada una a su velocidad, como un cielo y un mar. Elige el
Parallax2D que la tiene como textura, y en **bands**:

1. Elige **horizontal** (franjas una sobre otra, cada una con su velocidad a lo ancho) o **vertical** (una al lado de otra, cada
   una con su velocidad de arriba abajo).
2. Arrastra las líneas rojas de la vista hasta donde empieza cada banda, o escribe el punto.
3. Da a cada una su velocidad (**speed**): 0 se queda quieta en la pantalla y 100 se mueve con el nivel. **Add band** corta la
   última en dos.
4. Para una banda que se mueva sola, como unas nubes, usa su **autoscroll**, en puntos por fotograma: -0.25 es una deriva lenta
   hacia la izquierda.

Hasta 16 bandas horizontales comparten **uno** de los 4 TileMaps de la escena, si la imagen encaja en el desplazamiento por líneas de
la Saturn: **512, 256, 128 o 64 puntos de ancho**, hasta 288 de alto, con **repeat_x**, y entre los dos primeros mapas de la escena.
Si no, cada banda ocupa un TileMap propio: el inspector y la compilación dicen por qué. **Make it fit** hace una
copia de la imagen con un ancho que sí encaja, y la usa: mira cómo queda la unión, sobre todo si hay casas o árboles. Cada banda vertical siempre ocupa uno. Con esas
activa **repeat_y**, o dejarán un hueco al subir y bajar.

**scroll_x** y **autoscroll_x** (o **scroll_y** y **autoscroll_y**, si las bandas son verticales) son entonces solo para los nodos que
tiene debajo: cada banda se mueve solo por sus propios números.

## Seguir al jugador con una cámara

Abre la escena del jugador y añade un Camera2D bajo su primer nodo: la vista lo sigue. Activa **limit_to_map** y se detiene en
los últimos tiles de los TileMap de la escena, por muy largo que dibujes el nivel (los fondos no cuentan: un parallax distinto de 100, o
un Parallax2D); sin él, se detiene en los cuatro límites. Con la cámara elegida, un recuadro rosa muestra dónde es. Solo detiene la
vista: para que el jugador tampoco salga, pon un StaticBody2D al final. **smoothing** 3
arranca y frena con suavidad, y 0 no.

**O hazla un nodo del nivel**, con un script que recibe al jugador: así cada nivel tiene su cámara. Añade un Camera2D al nivel, el
último del árbol, y en su script:

```c
#include "project.h"

SCRIPT(PlayerCamera)
{
	EXPORT(Node *, target, NULL);   /* se elige en el inspector, entre los nodos de la escena */
	EXPORT(bool, follow_x, true);
	EXPORT(bool, follow_y, true);   /* desactivado: se queda a la altura donde la pongas */
};

void _process(Node *self)
{
	if (me->target == NULL) return;
	if (me->follow_x) self->x = global_x(me->target);
	if (me->follow_y) self->y = global_y(me->target);
}
```

Elige al jugador en **target**. Los límites siguen contando: una cámara en y 112 muestra los primeros 224 puntos del nivel.

## Mostrar vidas y salud

Lo que va en la pantalla y no en el nivel, como las vidas, va dentro de un **CanvasLayer**: la cámara no lo mueve, y se dibuja sobre
la escena sea cual sea el **z_index** de los sprites. Si hay varios, queda encima el de **layer** mayor; con -1 va detrás de los
sprites de la escena. Solo un TileMap con **front** queda por encima de todos.

Una **ProgressBar** es una barra que se llena de **min_value** a **max_value**. En un script, `progress_set_value($("Hud/Bar"), me->hp)`.

`demos/turtlo/scenes/hud.scene` es un ejemplo con imágenes: un caparazón por cada punto de salud, y las vidas. Turtlo envía la señal
`health_changed`, y el nivel la conecta con el HUD, así que ninguno necesita saber dónde está el otro.

## Lluvia, polvo y chispas

Un **CPUParticles2D** lanza muchos cuadrados o líneas pequeños: lluvia, nieve, polvo, chispas. Son un solo nodo, así que 60 gotas
no gastan más nodos que una, y cada una cuesta más o menos lo que dibujar una línea. La vista las muestra quietas, y la caja de
puntos es donde empiezan.

- **Lluvia**: un **emission_w** tan ancho como la pantalla, puesto encima de ella, **direction** 90 (abajo), **shape** line, y
  **preprocess** para que ya esté cayendo. Dos nodos, uno con gotas más pequeñas y oscuras y un **z_index** menor, dan profundidad.
- **Un estallido**: **one_shot** y **explosive** activados, **emitting** desactivado, y en un script `particles_restart($("Sparks"))`.

`demos/turtlo/scenes/rain.scene` es un ejemplo, que usa la pantalla de game over. Se mueven con su nodo, y no tocan nada.

## Un proyecto

| | |
|---|---|
| `project.saturnadot` | nombre, escena principal, color de fondo y acciones de entrada |
| `scenes/*.scene` | JSON: un árbol de nodos y sus conexiones de señales. Un nodo puede ser una instancia (`instance`) de otra escena |
| `scripts/*.c` | cada uno con un solo `SCRIPT(Nombre)`; se compilan todos |
| `assets/` | PNG y WAV |

Nodos: Node, Node2D, Sprite2D, AnimatedSprite2D, TileMap, Camera2D, CanvasLayer, Label, ColorRect, CharacterBody2D,
StaticBody2D, Area2D, Timer, AudioPlayer, Parallax2D, ProgressBar, CPUParticles2D. Sus propiedades están en `saturnadot_tools/nodes.py`.

CharacterBody2D, StaticBody2D y Area2D llevan su caja incluida: no hay que añadir un CollisionShape2D.

Los **grupos** son etiquetas: escríbelos en **groups**, en el inspector del nodo, separados por comas (`enemy, boss`).
Un Area2D en un grupo sirve para marcar un lugar que solo buscan algunos scripts, como dónde se dan la vuelta los enemigos.

**rotation** (en grados, como las agujas del reloj) y **scale** (1 es su tamaño) giran y agrandan un sprite respecto a la posición del
nodo, y solo cambian el dibujo: ni los nodos que tiene debajo ni ninguna caja. Lo gira el VDP1, así que en memoria basta un dibujo
para todos los ángulos, y cuesta dos o tres veces lo que un sprite normal en procesador, que es poco. El pixel art pequeño se ve
tosco en algunos ángulos: para pocas posiciones quedan mejor unos frames dibujados a mano.

Para reutilizar una parte de una escena, haz clic derecho en su nodo en **Scene tree** y elige **Save as scene...**: pasa a un
archivo de escena propio con todo lo que tiene debajo, y una instancia ocupa su lugar.
Para cambiar esa escena, pulsa la claqueta junto a la instancia en el árbol, u **Open scene** en el inspector o en el menú del
clic derecho.

## Un script

```c
#include "project.h"            /* el motor, tus ACTION_*, SIGNAL_* y scene_*, y las funciones de los otros scripts */

SIGNAL(died);                   /* una señal propia: SIGNAL_DIED */

SCRIPT(Player)                  /* los datos de cada nodo que usa este script: me */
{
	EXPORT(fx, speed, 2);   /* en el inspector; un int, un fx, un bool, un float o un String */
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
| `@export var n: int`, `b: bool` | `EXPORT(int, n, 3);`, `EXPORT(bool, b, true);` |
| `@export var title = "HELLO"` | `EXPORT(String, title, "HELLO");` Un texto para leer: `label_set_text($("Title"), "%s", me->title)` |
| `@export var waves: Array[int] = [5, 8]` | `EXPORT(int, waves[3], {5, 8});` De cualquier tipo, con tamaño fijo, hasta 64. Lo que no tiene valor es 0. `me->waves[i]` |
| `@export var target: Node2D` | `EXPORT(Node *, target, NULL);` Se elige en el inspector, o se arrastra allí desde **Scene tree**. Es NULL si no se elige ninguno, y cuando se libera |
| `@export_file var next_scene` | `EXPORT(ScenePath, next_scene, "scenes/level.scene");` Su ruta, que se elige en el inspector entre las escenas del proyecto, o se arrastra allí desde la pestaña **Scenes** |
| `speed` | `me->speed` |
| `$Sprite`, `get_node_or_null("../X")` | `$("Sprite")`, `get_node(self, "../X")` |
| `$JumpSound.play()` | `play("JumpSound")` |
| `scene.instantiate()` + `add_child` | `spawn(parent, &scene_coin, x, y)` |
| `queue_free()`, `change_scene_to_packed` | `queue_free(self)`, `change_scene(&scene_level)` |
| `change_scene_to_file(next_scene)` | `change_scene_to_file(me->next_scene)`, o con la ruta: `change_scene_to_file("scenes/level.scene")` |
| `died.emit()`, `connect` | `emit(SIGNAL_DIED)`, `signal_connect(...)` |
| `await get_tree().create_timer(2).timeout` | `after(self, 120, function)` |
| `move_and_slide()`, `is_on_floor()` | `move_and_slide(self)`, `self->body.on_floor` |
| `test_move(transform, motion)` | `test_move(self, x, y)` |
| `$CollisionShape2D.shape.size.y = 18` | `self->body.shape.height = 18` (y `x`, `y`, `width`; solo en CharacterBody2D) |
| `is_in_group("enemy")` | `is_in_group(node, GROUP_ENEMY)`, y también `add_to_group` y `remove_from_group` |
| `area.get_overlapping_areas()` | `area->area.overlaps[i]` y `area->area.count`, o `area_touching(area, GROUP_ENEMY)`: el primero de un grupo, o NULL |
| `$Sprite.rotation_degrees += 3` | `$("Sprite")->sprite.rotation += FX(3);` Nunca pasa de una vuelta |
| `$Sprite.scale = Vector2(2, 2)` | `$("Sprite")->sprite.scale = FX(2);` Un solo número para los dos lados |
| `$Bar.value = 5` | `progress_set_value($("Bar"), 5)` |
| `clamp`, `lerp`, `move_toward`, `sign` | los mismos nombres |

`me` funciona en cualquier función que tenga un `Node *self`. Las funciones de un script se pueden llamar desde los demás,
como `player_die(node)`, salvo que sean `static`. Una señal llama a una función `void name(Node *self, Node *other)` del
script del nodo al que está conectada; si no existe, el editor la añade al conectarla.

Los números con decimales son `fx`, de punto fijo 16.16: `FX(1.5)`, `fx_mul(a, b)`. El SH-2 no tiene FPU: `float` funciona, pero es lento;
mejor `fx`. Para usar un `EXPORT(float, ...)` con el motor, conviértelo en `fx` una vez, en `_ready`: `fx_from_float(me->speed)`.
Las velocidades se miden en píxeles por fotograma, no por segundo.

## Los límites de la Saturn, que la compilación comprueba cuando puede

- 256 nodos activos y 4 TileMaps por escena (cada uno ocupa un plano del VDP2).
- Los TileMaps van siempre debajo de los sprites, o encima de todos ellos con `front`; `z_index` ordena lo demás.
- El ancho del fotograma de un sprite es múltiplo de 8. Lo más barato es usar 15 colores o menos; como máximo, 4 texturas
  de 16 a 255 colores a la vez.
- 1 MB de memoria principal para el programa, los dibujos de todas las escenas y los mapas de tiles, y otro para los sonidos
  de todas las escenas. Si un juego no cabe, la compilación lo dice, y qué es lo más grande.
- 428 KB de sprites cargados a la vez. Se cargan la primera vez que se usan y se liberan con `change_scene`.
- Un Area2D detecta 8 objetos a la vez.

## Licencia

[MIT](LICENSE). Los tiles y fondos de Turtlo tienen sus propios autores y licencias, en su
[CREDITS.md](demos/turtlo/CREDITS.md). Janus se descarga aparte y tiene sus propias licencias, indicadas en su `LICENSES.md`.
