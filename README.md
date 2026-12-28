# Chispa · mascota de búsqueda con Gemini para Windows

Chispa es una mascota virtual que vive en tu escritorio y actúa como un buscador personal
"glorificado": le haces una pregunta, busca en la web de forma gratuita (sin clave ni
registro adicional) y **Gemini** redacta la respuesta apoyándose en esos resultados, con las
fuentes enlazadas al final. Si la búsqueda web falla, Chispa te avisa en la respuesta y
contesta con el conocimiento del modelo (sin fuentes en directo) en lugar de dejarte sin
respuesta. No es un agente: no toca tu agenda, tus archivos ni nada por el estilo. Solo
pregunta → respuesta.

Su aspecto es el de un pequeño personaje encapuchado de pixel art con atuendo azul y azul
oscuro —recoloreado a partir de la hoja de sprites `assets/rzqLOX.png`— y un resplandor
azul tenue a su alrededor. Al arrancar entra en escena con su animación de
*desvanecimiento* reproducida al revés (de las partículas al personaje completo); al
ocultarla o salir, se deshace en partículas.

## Puesta en marcha

1. Descarga o clona el repositorio en una carpeta local, por ejemplo
   `C:\Users\tu-usuario\gemini-pet`. El repositorio **no incluye** `.venv`, `config.json` ni
   ninguna clave de API.
2. Crea el entorno virtual e instala las dependencias (solo la primera vez):
   ```powershell
   python -m venv .venv
   .venv\Scripts\pip install -r requirements.txt
   ```
3. Consigue una clave gratuita de Gemini en Google AI Studio: <https://aistudio.google.com/apikey>
4. Arranca Chispa con doble clic en **`iniciar.bat`** (sin ventana de consola) o, si quieres
   ver errores en pantalla, ejecuta `.venv\Scripts\python.exe pet.py`. La primera vez se
   crea `config.json` con los valores por defecto y `api_key` vacía; como aún no hay clave,
   Chispa muestra un diálogo de bienvenida pidiéndote **tu propia clave de API de Gemini**.
   Pulsa *Abrir Google AI Studio ↗* (se abre la página oficial en tu navegador), crea allí
   tu clave gratuita, cópiala y pégala en el campo (se ve enmascarada) con `Ctrl+V` o con el
   botón *Pegar*. Después pulsa *Probar y guardar* (o pulsa `Enter`): Chispa comprueba la
   clave con una petición mínima a Gemini y, si es válida, la guarda en tu `config.json`
   local y ya puedes preguntar sin reiniciar.
   - Si Google rechaza la clave, el diálogo no se cierra y te avisa para que la revises o
     crees otra.
   - Si no hay conexión o Gemini tarda demasiado (~9 s), no te bloquea: avisa y cambia el
     botón a *Guardar sin comprobar* para que puedas guardarla igualmente.
5. Si pulsas *Más tarde* (o `Esc`), Chispa arranca igualmente y te recordará la clave en el siguiente
   inicio (o al preguntar). Puedes añadirla cuando quieras desde clic derecho en Chispa o en
   el icono de la bandeja → *Ajustes…* → sección **CLAVE DE API** → *Guardar*. También puedes
   copiar `config.example.json` a `config.json` y rellenar `"api_key"`, o definir la variable
   de entorno `GEMINI_API_KEY` (tiene prioridad sobre `config.json`).
   El diálogo de bienvenida solo aparece si no hay ninguna clave disponible (ni en
   `config.json` ni en `GEMINI_API_KEY`/`GOOGLE_API_KEY`); con `--startup` no se muestra
   porque Chispa arranca minimizada en la bandeja. La clave se guarda solo en tu
   `config.json` local (que está en `.gitignore` y no se sube al repositorio).
   `config.json` se relee en cada pregunta: no hace falta reiniciar.
   Para la búsqueda web **no hace falta clave**: usa `ddgs`, que ya viene instalado en `.venv`.
6. Si quieres que se abra sola (minimizada en la bandeja) al iniciar sesión en Windows,
   activa la casilla *Iniciar Chispa automáticamente al iniciar sesión* en *Ajustes…*.
   Para probar ese modo a mano: `.venv\Scripts\pythonw.exe pet.py --startup`.

El modelo por defecto es `gemini-3.5-flash-lite`. Si tu cuenta no lo reconoce, cambia `model`
en `config.json` por otro disponible en tu cuenta (puedes ver la lista en Google AI Studio).
La app no necesita reiniciarse: `config.json` se relee en cada pregunta.

## Uso

- **Preguntar**: clic en Chispa, doble clic en el icono de la bandeja del sistema, o pulsa
  el atajo global `Ctrl+Shift+Espacio` cuando esté oculta (configurable, ver abajo).
  La caja pasa a primer plano de verdad al abrirse, aunque otra aplicación o un juego
  tuviera el foco, y deja el cursor listo para escribir. Escribe y pulsa `Enter` (o el
  botón *Preguntar*). `Esc` cierra la caja sin enviar.
- **Interruptor «Web» en la caja de pregunta**: a la derecha de la caja de texto hay un
  interruptor (encendido en azul = búsqueda web activada; apagado en gris = desactivada)
  que decide si esa pregunta incluye `web_search`. Encendido, Chispa busca fuentes en la
  web antes de responder; apagado, responde directamente con Gemini, sin búsqueda ni
  fuentes. El estado se guarda al instante en `config.json` (`web_search`), se recuerda
  entre preguntas y sesiones, y se sincroniza si editas `config.json` a mano. Pulsarlo no
  quita el foco de la caja de texto, así que puedes escribir y alternarlo sin soltar el
  teclado.
- **Llamar u ocultar con el atajo**: el atajo global alterna entre llamar a Chispa y
  minimizarla. Si la caja de pregunta está cerrada (o Chispa está oculta), la llama: la
  vuelve a mostrar con su animación de entrada si hacía falta y abre la caja de pregunta.
  Si la caja ya está abierta, el mismo atajo la minimiza con el desvanecimiento y cierra
  la caja y la burbuja. El siguiente atajo la vuelve a llamar.
- **Minimizar con un clic fuera**: un clic en cualquier otro sitio (el escritorio, otra
  ventana o la zona transparente alrededor de Chispa) la minimiza con su desvanecimiento y
  cierra la caja y la burbuja. Los clics sobre la propia Chispa, su caja de pregunta, la
  burbuja o sus menús no la ocultan; si el diálogo *Ajustes de Chispa* o el de bienvenida
  para la clave de API está abierto, un clic fuera tampoco la minimiza.
- **Ajustes (clave de API, atajo y controles deslizantes)**: clic derecho sobre Chispa o en
  el icono de bandeja → *Ajustes…* (el diálogo se titula *Ajustes de Chispa*). Incluye:
  - *Clave de API*: campo enmascarado para pegar la clave de Gemini. Al pulsar *Guardar* se
    escribe en `api_key` de `config.json`, que es local y está ignorado por git. Puedes
    dejarlo vacío si usas la variable de entorno `GEMINI_API_KEY`. *Restaurar* no borra la
    clave.
  - *Atajo global*: haz clic en la caja, pulsa la tecla o combinación que quieras (por
    ejemplo `F8`, `Ctrl+Alt+F9`, `Ctrl+Shift+Espacio`) y pulsa *Guardar*. Se aplica al
    instante, sin reiniciar. Si la tecla no sirve (solo un modificador, una tecla no
    soportada…), el diálogo lo indica con un aviso ámbar; si el sistema no deja registrar
    la combinación, se conserva el atajo anterior y no se guarda nada.
  - *Tamaño del personaje* (`50 %`–`100 %`, es decir, de `0,5×` a `1×`: `1×` es el
    máximo y el valor por defecto), *Fuerza del ragdoll al arrastrar* (`100 %`–`200 %`:
    `100 %` es el mínimo y el valor por defecto) y *Tamaño de letra de las respuestas*
    (`8`–`18 pt`). Los tres se previsualizan en vivo mientras mueves el deslizador;
    *Cancelar* restaura los valores anteriores y *Guardar* los aplica y los escribe en
    `config.json`. *Restaurar* vuelve a los valores por defecto (atajo
    `Ctrl+Shift+Espacio`, `100 %`, `100 %` y `10 pt`).
  - *Inicio en Windows*: la casilla *Iniciar Chispa automáticamente al iniciar sesión*.
    Al guardarla, Chispa se registra para arrancar sola al entrar en tu sesión de Windows
    y lo hace **minimizada**: solo aparece su icono en la bandeja del sistema (sin
    personaje, burbuja ni caja de pregunta). El atajo global y el clic en el icono de la
    bandeja la llaman cuando la necesites. Desmarca la casilla y guarda para desactivarlo.
    La casilla refleja el estado real del Registro de Windows; si el sistema no deja
    escribir en él, el diálogo muestra el motivo y no cierra.
  - El diálogo se abre cuando termina de cerrarse el menú y pasa a primer plano de verdad,
    aunque delante haya un juego u otra ventana a pantalla completa. Mientras está abierto,
    el atajo global se ignora para que puedas capturar cualquier combinación sin que la
    mascota se oculte.
- **Mover**: arrastra a Chispa; mientras la llevas, el personaje se comporta como un
  muñeco de trapo (ragdoll): el cuerpo se inclina y se rezaga según la trayectoria del
  ratón, las patitas lo siguen con retraso y, al soltarla, se balancea hasta quedar
  erguido. La posición se recuerda entre sesiones. La fuerza del ragdoll se ajusta con un
  deslizador en *Ajustes…*: `100 %` es el mínimo (el ragdoll de siempre) y `200 %` el
  máximo (el doble de inclinación, vaivén y rezago).
- **Mirada que sigue al puntero**: los ojos blancos de Chispa se deslizan por la cara
  negra hacia donde esté el ratón (hasta 3 px a los lados y de 2 px hacia arriba a 3 px
  hacia abajo, en coordenadas del cuadro), tanto en reposo como al pensar, responder o
  mientras la arrastras. Se centran si el puntero está sobre su cara y miran al máximo
  cuando está a unos 150 px (ajustado al tamaño elegido).
- **Respuestas**: aparecen en una burbuja encima de la mascota, en streaming. Mientras
  busca, la burbuja muestra *Buscando en la web…*; después llega la respuesta con sus
  enlaces (incluidas las *Fuentes*) para abrir en el navegador. La `×` cierra la burbuja.
  Si la búsqueda web no está disponible (por ejemplo, porque los buscadores limitan las
  peticiones), la respuesta llega igualmente y al final aparece un aviso en cursiva
  indicando que no lleva fuentes en directo. Si Gemini devuelve un error temporal
  (500/502/503/504) antes de empezar a escribir, se reintenta hasta dos veces en silencio.
- **Menú** (clic derecho sobre Chispa o en la bandeja): *Preguntar…*, *Ocultar a Chispa* /
  *Mostrar a Chispa* (la oculta o la muestra con el desvanecimiento), *Ajustes…*,
  *Nueva conversación* (borra el contexto) y *Salir*.
- **Animaciones de Chispa**:
  - *Entrada*: al arrancar la app, al volver a mostrarla o al preguntar si estaba oculta,
    reproduce al revés el desvanecimiento (las partículas se reúnen hasta formar el
    personaje).
  - *Salida*: al elegir *Ocultar a Chispa*, al minimizar con el atajo, al preguntar
    estando oculta o al cerrar con *Salir*, se deshace en partículas (desvanecimiento)
    antes de ocultarse o cerrarse.
  - *En reposo (levitación mágica)*: Chispa flota despacio y en silencio sobre el suelo
    (un vaivén vertical suave de ~3,8 s, siempre unos píxeles por encima de su pose base,
    con la respiración de 2 cuadros de la primera fila de la hoja). Debajo hay un halo
    azulado y un aro mágico con runas que giran lentamente; a su alrededor orbitan tres
    estrellas, ascienden motas de luz y aparecen destellos de cuatro puntas. Toda la
    decoración se mueve a cámara muy lenta y queda dentro de la máscara de clics.
  - *Arrastre*: al arrastrarla con el ratón el cuadro de reposo se divide en cuerpo y
    patitas y ambos se mueven como un ragdoll: el cuerpo gira alrededor del punto
    agarrado según la trayectoria (no solo la velocidad: también importa dónde la
    agarras), se desplaza ligeramente respecto al cursor y las patitas cuelgan de la
    cadera con un resorte más blando, llegando después que el cuerpo. Al soltarla se
    balancea y vuelve solo a la pose erguida. La fuerza del efecto se regula en *Ajustes…*.
    La decoración mágica del reposo (halo, aro con runas, estrellas en órbita, motas y
    destellos) sigue visible y animándose mientras la arrastras y se asienta, y los ojos
    giran con el cuerpo sin dejar de mirar al puntero.
  - *Pensando (cavilación mágica)*: mientras busca la respuesta, Chispa se balancea
    sobre sus pies como si cavilara: todo el personaje (con sus ojos y destellos) gira
    suavemente ±2,8° alrededor de su base, se mece ±1,2 px a los lados y sube un poco
    más, sin dejar de levitar sobre el suelo mágico. A su alrededor aparece magia de
    concentración: un aura azulada que late con ondas que se expanden tras ella, un anillo
    de runas inclinado que rodea sus hombros (la mitad pasa por detrás y la otra por
    delante) con cinco runas que orbitan, nueve motas de luz que ascienden en espiral
    desde los pies hasta la cabeza, dos signos de interrogación pixelados que flotan y se
    desvanecen a los lados y, cada 2,6 s, un destello dorado de «idea» que surge, crece y
    se apaga junto a la capucha. El balanceo completa un ciclo de 2,4 s y la magia se
    anima a 20 fps; los ojos siguen al puntero también durante esta etapa y, si la
    arrastras mientras piensa, manda el ragdoll y al soltarla retoma el balanceo.
  - *Respondiendo*: alterna los cuadros de reposo con la levitación y chispas azuladas.

## Configuración (`config.json`)

`config.json` es local y está en `.gitignore`: contiene tu clave y tus preferencias, y no
se sube al repositorio. `config.example.json` es la plantilla sin secretos con los valores
por defecto (cópiala como `config.json` o deja que la app lo cree sola al arrancar).

| Clave | Descripción |
| --- | --- |
| `api_key` | Clave de Gemini. Si falta al arrancar, Chispa la pide con el diálogo de bienvenida; también se puede pegar desde *Ajustes… → Clave de API*. Se acepta `GEMINI_API_KEY` o `GOOGLE_API_KEY` en el entorno (tienen prioridad). |
| `model` | Modelo de Gemini a usar. Por defecto `gemini-3.5-flash-lite`. |
| `system_instruction` | Personalidad e instrucciones de la mascota. `{fecha}` se sustituye por la fecha de hoy. |
| `hotkey` | Atajo global que alterna entre llamar a Chispa y minimizarla: con la caja de pregunta cerrada (o Chispa oculta) la muestra si hace falta y abre la caja; con la caja abierta la oculta con el desvanecimiento cerrando caja y burbuja. Acepta una tecla suelta o una combinación (ver ejemplos abajo). `""` lo desactiva (siempre queda el clic y la bandeja). Los cambios se aplican **en caliente**, sin reiniciar. |
| `pet_scale` | Escala del sprite: de `0.5` (mitad de tamaño) a `1.0` (`1×`, máximo y valor por defecto; se recorta a ese rango). En *Ajustes…* se muestra como `50 %`–`100 %`. Se aplica **en caliente** desde *Ajustes…* o al editar `config.json`. |
| `ragdoll_strength` | Fuerza del ragdoll al arrastrar: de `1.0` (`100 %`, mínimo y valor por defecto) a `2.0` (`200 %`, el doble de efecto). En *Ajustes…* se muestra como `100 %`–`200 %`. Se aplica **en caliente**. |
| `answer_font_size` | Tamaño de letra de la burbuja de respuesta en puntos: de `8` a `18` (`10` por defecto). En *Ajustes…* se muestra como `8 pt`–`18 pt`. Se aplica **en caliente**. |
| `web_search` | `true` (por defecto) busca en la web antes de responder; `false` responde solo con el conocimiento de Gemini, sin fuentes. Se cambia al instante con el interruptor **Web** de la caja de pregunta (que lo guarda aquí) o editando `config.json`. |
| `tavily_api_key` | Opcional. Clave de [Tavily](https://tavily.com) (plan gratuito con 1.000 créditos al mes) para una búsqueda más fiable que `ddgs`. También se acepta `TAVILY_API_KEY` en el entorno (tiene prioridad). Si está vacía o falla, se usa `ddgs`. |
| `max_history_turns` | Nº de intercambios que recuerda para repreguntas (0 = sin memoria). Por defecto 8. |
| `start_with_windows` | `true` si está activado el inicio automático con Windows (se guarda desde *Ajustes…*; la fuente de verdad es la entrada `Chispa` de `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`). Al arrancar así, Chispa queda minimizada en la bandeja. Por defecto `false`. |
| `pet_pos` | Última posición de la mascota; la gestiona la app. |

### Atajos (`hotkey`)

Se usa la sintaxis de la librería `keyboard`: modificadores `ctrl`, `alt`, `shift`,
`windows` unidos con `+` a una tecla. Mayúsculas y espacios dan igual (`Ctrl + Shift +
Space` es lo mismo que `ctrl+shift+space`). Ejemplos válidos:

- Combinaciones: `ctrl+shift+space`, `ctrl+alt+f9`, `alt+delete`, `ctrl+page up`,
  `windows+a`, `shift+f8`, `ctrl+enter`.
- Una sola tecla: `f8`, `f9`, `a`, `space` (¡con cuidado: se dispararía al escribir!).

Puedes cambiarlo de tres formas, todas sin reiniciar:

1. Menú *Ajustes…* (recomendado: captura la combinación por ti y guarda también los
   deslizadores de tamaño, ragdoll y letra).
2. Editando `hotkey` en `config.json` con la app abierta: se detecta en ~1 segundo y se
   vuelve a registrar solo (avisa con una notificación).
3. Si el valor no es válido o el sistema no deja registrarlo, se muestra un aviso y se
   conserva el atajo anterior que estuviera funcionando.

## Personalización

- **Personalidad**: edita `system_instruction` (tono, longitud de las respuestas, idioma…).
- **Búsqueda web**: apaga el interruptor **Web** de la caja de pregunta (o pon
  `"web_search": false` en `config.json`) si quieres respuestas solo del modelo (más
  rápidas, sin fuentes). Con `true` (por defecto), Chispa busca primero y Gemini contesta
  apoyándose en lo encontrado.
- **Tamaño, ragdoll y letra**: lo más cómodo es abrir *Ajustes…* y mover los deslizadores
  (se previsualizan en vivo; *Guardar* los recuerda). También puedes editar en
  `config.json` `"pet_scale"` (0.5–1.0), `"ragdoll_strength"` (1.0–2.0) y
  `"answer_font_size"` (8–18 pt) con la app abierta: se aplican solos en ~1 segundo, sin
  reiniciar.
- **Arte integrado**: el personaje principal se recorta de `assets/rzqLOX.png`, una hoja de
  8 columnas × 9 filas de cuadros de 192×192 px. Se cargan solo la primera fila para el
  reposo (cuadros 0–1) y la fila 7 para el desvanecimiento (cuadros 48–51); el cuadro 0
  se reutiliza entero (girado) para el balanceo de «pensando» y el ragdoll del arrastre
  lo parte en cuerpo y patitas. El atuendo rojo
  original se recolorea en
  tiempo de ejecución a azul / azul oscuro (`SHEET_OUTFIT_COLORS` en `pet.py`, que solo
  sustituye los tres tonos rojos exactos) y se le añade un resplandor azul tenue dibujado
  por Qt; el archivo `rzqLOX.png` no se modifica. Si el personaje nuevo no está, se usa el
  gato antiguo (`assets/cat.png` y, si existe, `assets/cat_roar.png`), que se regenera con
  `tools/make_sprite.py` (necesita Pillow: `pip install pillow` en el entorno).
- **Arte propio de reemplazo**: si quieres otro personaje, pon `assets/pet.gif` (animado)
  o `assets/pet.png` (estático, con fondo transparente) y se usará en lugar de Chispa. En
  ese modo la mascota ocupa una ventana de 190×190 px (tamaño recomendado del arte:
  178×178 px o proporcional) y no tiene la animación de desvanecimiento ni los estados
  del personaje de la hoja. Prioridad: `pet.gif` → `pet.png` → `rzqLOX.png` →
  `cat.png`/`cat_roar.png` → respaldo vectorial.

## Cómo funciona

- `pet.py` está hecho con **PySide6** (interfaz), **google-genai** (Gemini), **ddgs**
  (búsqueda web gratuita, sin clave) y **keyboard** (atajo global).
- La mascota es una ventana sin marco, transparente y siempre encima. En el modo pixel art
  se pinta sin suavizado y con píxeles enteros; una máscara calculada a partir de los
  cuadros usados (reposo y desvanecimiento), los destellos, el resplandor, la decoración
  mágica del reposo (halo, aro con runas, órbita, motas y destellos) y la de «pensando»
  (aura con ondas, anillo de runas, motas en espiral, destello de idea, signos de
  interrogación y 16 poses muestreadas del balanceo del personaje) hace que solo el
  personaje y su magia reciban clics (el resto del rectángulo deja pasar los clics al
  escritorio). La máscara tiene en cuenta el desplazamiento vertical de la levitación.
  Mientras dura el ragdoll del arrastre la máscara se retira para que las partes
  inclinadas no se recorten y se vuelve a aplicar al quedar erguido; la decoración mágica
  se sigue pintando detrás y delante del personaje durante todo el arrastre y el
  asentamiento, igual que en reposo.
- Los ojos del personaje de la hoja siguen al puntero: al cargar la hoja se borran los
  ojos blancos originales de los cuadros de reposo (la cara es negra) y se pintan aparte
  como dos rectángulos blancos de 6×12 px sobre un pequeño `pixmap` de 42×28 px que se
  dibuja con la misma rejilla y el mismo desplazamiento fraccionario que el cuadro, para
  que no queden restos ni saltos al levitar o respirar. Un temporizador de 16 ms
  (`_gaze_timer`, activo solo mientras Chispa está visible) consulta `QCursor.pos()` y
  calcula el vector desde el centro de la cara; el desplazamiento se satura a
  `150 × escala` px lógicos y se redondea a píxeles del cuadro (máximo ±3 en horizontal,
  −2/+3 en vertical), siempre dentro de la cara negra. El centro de la cara tiene en
  cuenta la levitación y, durante el ragdoll, la rotación y el desplazamiento elástico del
  cuerpo. Los `pixmaps` de ojos se cachean por desplazamiento.
- El reposo se repinta cada 50 ms (20 fps) para que la levitación y la magia se muevan
  con suavidad: un reloj propio (`_idle_tick`) da el vaivén vertical
  (`IDLE_LEVITATE_PERIOD`, `IDLE_LEVITATE_LIFT`, `IDLE_LEVITATE_AMP`), mientras que la
  respiración de la hoja y los destellos de pensar/hablar conservan su ritmo lento
  original. El estado «pensando» usa ese mismo reloj de 50 ms con su propio contador
  (`_tick`, que `set_state` vuelve a poner a 0 al entrar): `_thinking_motion(t)` calcula
  el giro (±2,8° sobre el pivote de los pies, en `(90, 183)`), la deriva horizontal
  (±1,2 px) y la flotación extra (hasta 1,8 px, con ciclo de 1,2 s) del balanceo, y
  `_paint_sheet` dibuja el cuadro 0 dentro de esa transformación para que los ojos y los
  destellos giren con el cuerpo. La magia de concentración se pinta aparte, anclada a la
  base: `_paint_thinking_back` dibuja detrás el aura con degradado y las ondas expansivas,
  la mitad trasera del anillo de runas y las motas que ascienden en espiral;
  `_paint_thinking_front` dibuja delante el resto de motas, la mitad delantera del anillo
  con sus runas en órbita, el destello dorado de idea y los signos de interrogación.
  La levitación y la magia del reposo siguen activas debajo. El arrastre reevalúa la
  fuerza en cada paso: `ragdoll_strength` escala la
  amplitud máxima de giro, el desplazamiento elástico y las ganancias (de `1.0` = 100 %,
  el ragdoll de siempre, a `2.0` = 200 %, el doble); el margen de `48` px lógicos por lado
  de la ventana deja sitio al resplandor y a la inclinación máxima sin recortes. La
  ventana mide `(192 + 2×48) × escala` píxeles (288 px a `1×`, 144 px a `0,5×`). Los
  cambios de *Ajustes…* se previsualizan en vivo y, si se cancela o
  falla el registro del atajo, se restauran; el vigilante de `config.json` no pisa la
  vista previa mientras el diálogo está abierto.
- El personaje de `assets/rzqLOX.png` se recorta y recolorea en memoria; el resplandor es
  una silueta azul difuminada que se dibuja detrás. La entrada y la salida son la misma
  secuencia de desvanecimiento en sentidos opuestos (51→48 para entrar y 48→51 para
  salir). El arrastre usa un ragdoll de dos piezas (cuerpo y patitas) con muelles
  amortiguados: el par de giro depende del punto agarrado respecto al centro de masas,
  las patitas están acopladas al giro del cuerpo y el desplazamiento elástico hace que el
  muñeco se rezague respecto al cursor. El gato de respaldo conserva
  su animación de entrada propia dibujada por código (círculo de invocación, caída en
  llamas, ondas expansivas y partículas) y se oculta al instante al salir.
- El atajo global se registra con `keyboard.add_hotkey` y actúa como interruptor entre
  llamar y minimizar: con la caja de pregunta cerrada la abre (mostrando antes a Chispa
  con su entrada si estaba oculta); con la caja abierta oculta a Chispa con el
  desvanecimiento y cierra caja y burbuja. Al
  cambiarlo se quita el anterior y se registra el nuevo; `pet.py` vigila `config.json`
  cada ~1,2 s para detectar ediciones manuales. Mientras el diálogo *Ajustes de Chispa*
  está abierto, el atajo actual se ignora para que puedas pulsar cualquier combinación
  sin que la caja se abra o la mascota se oculte. El diálogo se abre cuando el menú ya se
  cerró, se fuerza a primer plano con la API de Windows (`AttachThreadInput` +
  `SetForegroundWindow`) para que las teclas lleguen aunque otra app tenga el foco, y
  solo guarda `config.json` (atajo y los tres deslizadores) si el atajo nuevo se registra
  correctamente; si falla, se mantiene el anterior y se restauran los ajustes visuales.
- El inicio automático usa la clave `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`
  (solo para el usuario actual, sin permisos de administrador) con el valor `Chispa`:
  `"<ruta>\.venv\Scripts\pythonw.exe" "<ruta>\pet.py" --startup`. Se usa `pythonw.exe`
  para que no se abra ninguna consola y rutas absolutas para que funcione aunque Windows
  lance el comando desde otro directorio. Al arrancar con `--startup`, `main()` quita esa
  bandera de los argumentos de Qt y crea el controlador en modo minimizado: no muestra a
  Chispa ni reproduce su entrada, no abre burbuja ni caja de pregunta y no sondea clics
  fuera; sí registra el atajo global y deja visible el icono de la bandeja (con *Mostrar a
  Chispa*). El primer clic en la bandeja, el atajo o *Preguntar…* la muestran con su
  animación de entrada como siempre. La casilla de *Ajustes…* lee el estado real del
  Registro al abrirse y solo lo modifica al pulsar *Guardar*; si el atajo nuevo no se
  puede registrar, se revierte también el cambio de inicio automático y no se guarda nada.
- Primer arranque sin clave: `main()` llama a `PetController.prompt_api_key_if_needed()`
  antes de `app.exec()`. Si no hay clave disponible (ni en `config.json` ni en
  `GEMINI_API_KEY`/`GOOGLE_API_KEY`) y no se arrancó con `--startup`, abre
  `FirstRunKeyDialog`: campo enmascarado, botón *Abrir Google AI Studio ↗* (abre
  `https://aistudio.google.com/apikey` en el navegador), botón *Pegar* (toma la clave del
  portapapeles y quita espacios/saltos), pasos numerados y botones *Probar y guardar* /
  *Más tarde*. Al guardar, `validate_gemini_key()` comprueba la clave en segundo plano con
  una petición mínima (`models.list` con `page_size=1`, timeout de 8 s) usando
  `google-genai`: si es válida se acepta y escribe solo `api_key` en `config.json` (sin
  tocar el resto de ajustes) y actualiza la configuración en caliente; si Google la rechaza
  (401/403, `API_KEY_INVALID`, etc.) no se cierra y se muestra el error; si no se puede
  comprobar (sin conexión, timeout, 5xx) se ofrece *Guardar sin comprobar*; un 429 se
  considera clave válida. Con *Más tarde* no guarda nada y la clave se vuelve a pedir en el
  siguiente inicio sin clave. Mientras el diálogo está abierto se ignoran el atajo global y
  el clic fuera. *Ajustes… → Clave de API* sigue guardando al instante sin validar.
- La caja de pregunta usa el mismo forzado de primer plano al mostrarse (al instante y
  con reintentos a 0 y 90 ms) y devuelve el foco a su `QLineEdit` en cada activación de
  la ventana; así las teclas van a Chispa y no a la aplicación que estaba delante.
- El clic fuera se detecta sin ganchos globales: un temporizador de 15 ms consulta con la
  API de Windows (`GetAsyncKeyState`) si se acaba de pulsar algún botón del ratón
  (izquierdo, derecho, central o los laterales) y mira la posición del cursor. Si el
  punto no cae sobre Chispa (según su máscara de clics), su caja, la burbuja, un diálogo,
  un menú abierto ni la bandeja, llama a `hide_pet()`: misma salida que el atajo. El
  sondeo se detiene mientras Chispa está oculta y se reanuda al mostrarla, ignorando el
  clic que ya estuviera pulsado en ese momento. Mientras el diálogo *Ajustes de Chispa*
  está abierto o abriéndose, o el de bienvenida para la clave de API está abierto, el
  sondeo no minimiza a Chispa.
- Cada pregunta sigue este flujo: primero se busca en la web con `ddgs` (si `web_search`
  está activo; el interruptor **Web** de la caja fija y guarda ese ajuste en el momento),
  después los resultados se le pasan a Gemini como contexto y la respuesta llega en
  streaming y se pinta como Markdown. Con el interruptor apagado no se llama al buscador
  ni se añade contexto web: Gemini responde directamente a partir de su conocimiento y del
  historial.
- `ddgs` consulta buscadores por scraping (sin API oficial). En la práctica muchos
  buscadores están caídos o bloqueados (DuckDuckGo responde con un desafío anti-bots,
  Startpage/Mojeek piden captcha…). Para no encadenar esperas, Chispa lanza en paralelo
  una tanda rápida (dos peticiones a Yahoo y una a Brave) y usa los resultados de la
  primera que acierte, sin esperar al resto. Yahoo a veces contesta «No results found» de
  forma intermitente; si falla la tanda rápida, se lanza otra al instante y, a la vez, el
  modo «auto» de `ddgs` como respaldo más lento. Gana siempre la primera petición que
  devuelva resultados y toda la búsqueda tiene un tope de 9 s. Si tienes
  `tavily_api_key`, se usa primero Tavily (API oficial con plan gratuito) y `ddgs` queda
  como respaldo.
- Las *Fuentes* son los resultados que el modelo cita en su respuesta (enlaces Markdown);
  si no cita ninguno, se listan los resultados consultados. Las URLs las ponen los
  buscadores, no el modelo.
- Para repreguntas cortas ("¿y mañana?", "¿y el precio?") la consulta de búsqueda incluye
  la pregunta anterior para que tenga contexto.
- Si la búsqueda falla o no devuelve resultados, antes de descartar la pregunta se responde
  sin ella: la respuesta se pinta en streaming con una nota al final y se guarda en el
  historial con normalidad. Tras un fallo de búsqueda, Chispa responde directamente sin
  buscar durante 2 minutos para no hacer esperar en cada pregunta; pasado ese tiempo vuelve
  a intentar la búsqueda.
- Se guarda el historial reciente para repreguntas ("¿y quién lo dirigió?"). *Nueva
  conversación* lo borra.
- Las dependencias están instaladas en `.venv` (en este equipo se creó con
  `--system-site-packages` para reutilizar el PySide6 que ya estaba). `.venv` no se sube al
  repositorio; en otro equipo créalo con `python -m venv .venv` y
  `.venv\Scripts\pip install -r requirements.txt`.

## Límites y avisos

- Es un prototipo de uso personal: la clave se guarda en texto plano en `config.json`
  (local, ignorado por git mediante `.gitignore`); no compartas ese archivo ni lo subas al
  repositorio. Si alguna vez se filtra una clave, revócala en Google AI Studio y crea otra.
- El nivel gratuito de Gemini tiene cuotas y límites que pueden cambiar con el tiempo. La
  generación de texto con `gemini-3.5-flash-lite` funciona en el plan gratuito, pero el
  *grounding* de Google Search no está incluido en algunas cuentas; por eso Chispa usa su
  propia búsqueda web gratuita en lugar del grounding de Google.
- `ddgs` no es una API oficial: hace peticiones a las webs de los buscadores y estos pueden
  limitar, bloquear o cambiar su formato en cualquier momento. Por eso se lanzan varias
  peticiones en paralelo con reintentos acotados por tiempo y buscadores de respaldo, y
  por eso a veces verás el aviso de que la respuesta va sin fuentes en directo. Si te pasa
  a menudo y quieres algo más estable, crea una cuenta gratuita en Tavily (1.000 créditos
  al mes, sin tarjeta) y pon su clave en `tavily_api_key`; Chispa la usará
  automáticamente.
- Tavily también tiene límite mensual de créditos: si se agota o la clave falla, Chispa
  vuelve a `ddgs` sola.
- Los modelos concretos disponibles dependen de tu cuenta y cambian con el tiempo (por
  ejemplo, `gemini-2.5-flash` o `gemini-flash-latest` pueden responder 404 a cuentas
  nuevas). Si ves un 404, elige otro modelo en `config.json`.
- El atajo global puede no funcionar si la ventana en primer plano está elevada (ejecutada
  como administrador). Si lo necesitas, ejecuta también la mascota como administrador.
- Algunas combinaciones con la tecla Windows (`windows+a`, etc.) chocan con atajos del
  propio Windows: elígelas con cuidado. Las teclas sueltas como `f8` o `space` se disparan
  en cualquier ventana; para el día a día se recomienda una combinación con `ctrl`/`alt`.
- El soporte de teclas especiales depende de la librería `keyboard`; los nombres más
  habituales (`space`, `enter`, `esc`, `tab`, `delete`, `insert`, `home`, `end`,
  `page up`, `page down`, flechas, `f1`–`f24`, letras, dígitos y signos de puntuación)
  están soportados por el diálogo.
- Probado en Windows con Python 3.11, PySide6 6.11.1, google-genai 3.12.0 y ddgs 9.16.1.

## Problemas frecuentes

- **"Me falta la clave de Gemini"** → abre *Ajustes…* y pega la clave en la sección
  **CLAVE DE API** (o revisa `api_key` / la variable de entorno) y vuelve a preguntar (no
  hace falta reiniciar).
- **"La clave de API no es válida"** → copia la clave completa desde AI Studio.
- **El diálogo de bienvenida rechaza la clave** → comprueba que la copiaste entera (mejor
  con el botón *Pegar* o `Ctrl+V`) o crea una nueva en Google AI Studio. Si el problema es
  que no hay conexión, Chispa te ofrecerá *Guardar sin comprobar*.
- **"No encontré el modelo…"** → cambia `model` en `config.json`.
- **Cuota agotada** → espera un momento o revisa los límites de tu cuenta de Gemini. Si lo
  que falla es la búsqueda web, Chispa ya responde sin fuentes con un aviso; tras 2 minutos
  lo vuelve a intentar (y si añades una clave gratuita de Tavily en `tavily_api_key`, la
  búsqueda es más fiable).
- **El atajo no responde** → abre *Ajustes…*, pulsa de nuevo la combinación y guarda.
  Recuerda que el atajo llama a Chispa (abre la caja de pregunta o la muestra si estaba
  oculta) y, si la caja ya está abierta, la minimiza; pulsa otra vez para llamarla. Si el
  sistema no acepta la combinación verás el motivo en el diálogo o en la notificación de
  la bandeja. Comprueba también que `hotkey` no sea `""` y que la ventana en primer plano
  no sea de una app elevada (administrador).
- **No arranca sola al iniciar sesión** → abre *Ajustes…* y comprueba que la casilla de
  inicio automático esté marcada y guarda; si moviste la carpeta de Chispa o recreaste
  `.venv`, desmarca, guarda, vuelve a marcar y guarda para reescribir la ruta. Windows
  también puede haberla desactivado desde *Administrador de tareas → Aplicaciones de
  inicio*: actívala allí. La entrada está en
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (valor `Chispa`).
- Para ver errores de arranque, ejecuta `.venv\Scripts\python.exe pet.py` desde una consola.
  Para probar el modo minimizado: `.venv\Scripts\python.exe pet.py --startup`.
