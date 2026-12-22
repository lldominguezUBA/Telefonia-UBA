# Telefonía UBA

API de desarrollo para administrar el inventario de internos y equipos. El directorio y las rutas dinámicas solo incluyen internos activos. Las operaciones administrativas requieren una cuenta individual. Mantené el puerto limitado a localhost.

## Desarrollo en Ubuntu y traslado a otra VM

Trabajá desde la raíz del proyecto en Ubuntu. La API y PostgreSQL se ejecutan
en el mismo equipo con Compose. Para acceder desde ese equipo usá
http://127.0.0.1:8000/docs directamente. SSH es opcional para el desarrollo local.

Para trasladar el proyecto, cloná el repositorio en la nueva VM y seguí la
primera instalación. El volumen de PostgreSQL queda en el host original.
Si necesitás conservar internos y dispositivos, transferí una copia de la
base por un canal privado y restaurala antes de iniciar la API.
Mantené fuera de Git las copias de la base, el archivo .env y las claves SIP.
Configurá FreeSWITCH por separado y ajustá SIP_DOMINIO a la dirección
que usen los teléfonos para alcanzar el servidor.

## Primera instalación en un entorno nuevo

En una máquina con Docker y Compose v2, generá la clave local si falta y levantá los contenedores.

```bash
umask 077
test -e .env || printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)" > .env
docker compose config --quiet
docker compose up -d --build --wait
curl --retry 5 --retry-connrefused -fsS http://127.0.0.1:8000/salud
```

En un entorno existente, pedí autorización antes de recrear o reiniciar servicios. El script instalar.sh mantiene la prueba de conexión independiente de la API. Al iniciar, la API crea las tablas faltantes. Los cambios posteriores de esquema requerirán migraciones.

Desde Ubuntu podés acceder al puerto local de la VM con
`ssh -N -L 8000:127.0.0.1:8000 usuario@192.168.122.109`, reemplazando usuario por tu cuenta de Debian.

## Cuentas y alcance administrativo

En una instalación nueva ejecutá una sola vez `docker compose exec api python -m app.inicializar`
desde una terminal privada. El comando genera una credencial aleatoria para
admin, la muestra una vez y se niega a crear otro administrador si ya hay cuentas.
Guardala en un gestor de contraseñas. La API no permite el alta anónima.
En /docs usá Authorize y el esquema Administracion con nombre y credencial.
curl --user admin solicita la clave en la terminal. Usá HTTPS fuera de
loopback o un túnel SSH. No registres las cabeceras Authorization ni las
respuestas de creación y rotación. No hay inicio de sesión centralizado ni MFA.

El laboratorio de SQLite muestra la ubicación de admin.key al iniciar.
El laboratorio SIP crea la clave en $LAB_DIR/admin.key y las pruebas la
leen automáticamente. Usá una carpeta privada fuera del repositorio.
El modo LAB_INSTANCIA=N (4 a 99) permite laboratorios aislados con la base
uba_sip_lab_N, API en el puerto 8013 + N, SIP 15060 + 2N y RTP a partir
de 32000 + 200N. Usá las mismas variables en ambas terminales.

| Rol | Alcance inicial |
| --- | --- |
| superadmin | Todas las sedes, usuarios, simulación, troncales, catálogo y reglas entre sedes |
| admin_sede | Consulta de métricas, equipos e internos de sus sedes |
| tecnico | Alias anterior de admin_sede, con los mismos permisos de consulta |
| operador | Consulta de inventario y estado en sus sedes |
| auditor | Consulta global, incluida la auditoría, sin gestión de cuentas |
| usuario | Solo su MAC dentro del alcance asignado. Edita No molestar y horarios |

GET /yo informa la identidad actual. Los roles locales requieren sedes
(identificadores de GET /sedes). Por defecto abarcan todos sus bloques.
Para compartir dirección entre dependencias sin compartir permisos, indicá
explícitamente los inicios autorizados en bloques. Una lista vacía habilita
todos los bloques de las sedes elegidas. Los equipos sin asignar quedan bajo
administración central. El rol usuario también exige mac.

Ejemplo de POST /usuarios para un administrador limitado a un bloque

```json
{"nombre":"admin_ingenieria","rol":"admin_sede","sedes":["52850200"],"bloques":["52850200"]}
```

GET /usuarios lista cuentas sin credenciales. PUT /usuarios/{nombre}
reemplaza todos los datos salvo nombre y clave. Para desactivar, reenviá
el rol y el alcance con activo en false. No se permite editar el acceso
propio. POST /usuarios/{nombre}/rotar devuelve una nueva credencial y revoca
la anterior. La clave aleatoria de 256 bits solo se entrega al crear o rotar.

GET /auditoria devuelve cambios confirmados con usuario, fecha Unix UTC,
operación, recurso, identificadores y valores anteriores y nuevos. Admite
usuario, inicio y limite. La escritura se confirma en la misma transacción
que el cambio. No guarda claves ni sus resúmenes. La bitácora registra
cambios administrativos explícitos, no lecturas, accesos fallidos, bajas
en cascada ni operaciones SQL externas. No restaura cambios automáticamente.

GET /salud y la documentación son públicos. FreeSWITCH mantiene su propia
autenticación fs en POST /freeswitch/xml. Los perfiles HTTPS usan su servicio
independiente y credenciales por MAC.

## Numeración UBA

La extensión de cinco dígitos se convierte en número de ocho agregando 528.
Por ejemplo, 50200 identifica el mismo interno que 52850200. El campo
numero conserva los ocho dígitos como clave de inventario e historial.
GET /internos/50200 devuelve además extension y sede. Los identificadores
de sede y los inicios de bloque conservan ocho dígitos. GET /bloques incluye
extension_inicio y extension_fin.

La marcación SIP, el alta de internos, las asignaciones de equipo, los permisos
por sede, las reglas por interno, los grupos y el historial usan la misma
numeración. Los dígitos de destino de las transferencias por teclado son cinco.
El dialplan presenta el origen corto entre internos. No se alteran las MAC de
autenticación, los códigos de servicio ni la salida a celulares. Las troncales
de sede siguen enviando ocho dígitos hasta confirmar el formato de cada enlace.

El patrón de CUCM 740XX abarca 74000 a 74099. Es un subconjunto del bloque
73700 a 74099 de Lanari. La captura no demuestra cómo se transforman los
dígitos al salir ni cuál es la troncal. No se deriva automáticamente el bloque
a Webex. Para reproducir la prueba local ejecutá
`.venv/bin/python laboratorio/probar_numeracion.py` con las mismas variables
del iniciador. Verifica una llamada a 51000 y el historial en ambos formatos.

## Uso

Abrí http://127.0.0.1:8000/docs para consultar y probar las operaciones. El contrato está en /openapi.json.

```bash
curl --user admin -H 'Content-Type: application/json' -d '{"numero":"52850200","nombre":"Recepción"}' http://127.0.0.1:8000/sedes/52850200/internos
curl --user admin -H 'Content-Type: application/json' -d '{"mac":"02:00:00:00:00:01","fabricante":"Cisco","modelo":"7821","interno":"52850200"}' http://127.0.0.1:8000/dispositivos
```

GET /sedes agrupa los bloques por dirección exacta, sin unificar abreviaturas.
Se usa el inicio del primer bloque como identificador provisional. Las altas
admiten cinco u ocho dígitos dentro de un bloque UBA. POST /sedes/{sede}/internos
valida la sede elegida y GET en la misma ruta lista sus internos.
POST /internos deduce la sede por número. Los registros antiguos fuera de rango
se conservan con sede nula. El alta del interno es independiente del equipo.
 Cada equipo puede tener un interno y varios equipos pueden compartirlo. PUT reemplaza los datos editables. Un conflicto de unicidad o referencia devuelve 409, una consulta sin resultado devuelve 404 y los datos inválidos devuelven 422.

## Laboratorio local sin Docker

Con las dependencias instaladas en .venv, ejecutá desde la raíz del proyecto
`.venv/bin/python backend/laboratorio.py`. Abrí http://127.0.0.1:8010/docs.
El laboratorio crea una base SQLite temporal con siete internos de ejemplo tomados de los bloques UBA.
Los cambios se pierden al cerrar el proceso. El acceso XML y las troncales
están desactivados inicialmente en este modo.

```bash
curl --user admin -fsS http://127.0.0.1:8010/rutas/simular -H 'Content-Type: application/json' -d '{"mac":"020000000001","destino":"52851000"}'
```

POST /rutas/simular aplica la política del dialplan a la MAC indicada como
si estuviera autenticada. Devuelve origen, tipo, motivo y cantidad de equipos
de destino configurados. Un rechazo de política devuelve HTTP 200 con tipo
rechazo. El simulador no comprueba registros, disponibilidad ni audio.
Con Compose usá el puerto 8000 y configurá los datos SIP del entorno.

## Prueba local

Con las dependencias de backend/requirements.txt en .venv de Linux, ejecutá
`cd backend && ../.venv/bin/python -m unittest -v`.
La prueba llama a FastAPI por ASGI con SQLite en memoria y claves foráneas habilitadas.

## Registro SIP en laboratorio

El teléfono envía REGISTER a FreeSWITCH. FastAPI responde a las consultas de
[mod_xml_curl](https://developer.signalwire.com/freeswitch/integration/xml-curl/).
El alta administrativa por sí sola no registra un teléfono.

1. Consultá GET /modelos. Verificá el modo SIP y el firmware de cada equipo.
   El catálogo es informativo. La cuenta SIP requiere interno activo, MAC y clave.
2. Creá dos internos activos y asignales equipos distintos mediante POST /dispositivos.
   Para los siete modelos iniciales usá Alcatel o Cisco y los cuatro dígitos del modelo. POST /modelos permite agregar fabricante, modelo y requisitos de verificación. El alta no certifica compatibilidad.
3. En el .env privado del servidor definí SIP_DOMINIO (por ejemplo 192.168.122.109 para la VM original), FS_TOKEN
   y SIP_CLAVES. Generá el token y cada clave por separado con
   `openssl rand -hex 32`. SIP_CLAVES es un objeto JSON de MAC en mayúsculas
   sin separadores a clave individual. Por ejemplo, reemplazá los marcadores en
   `SIP_CLAVES='{"020000000001":"<clave1>","020000000002":"<clave2>"}'`.
   Mantené permisos 600. No compartas salidas de Compose con secretos.
4. En una instancia aislada de FreeSWITCH en el mismo host, prepará este binding
   dentro de bindings en xml_curl.conf.xml. Sustituí TOKEN_LOCAL en la copia privada.

```xml
<binding name="uba">
  <param name="gateway-url" value="http://127.0.0.1:8000/freeswitch/xml" bindings="directory|dialplan"/>
  <param name="gateway-credentials" value="fs:TOKEN_LOCAL"/>
  <param name="auth-scheme" value="basic"/>
</binding>
```

5. Usá mod_xml_curl y el perfil Sofia internal con autenticación digest para
   REGISTER e INVITE, sin bypass por ACL, con dominio y realm iguales a SIP_DOMINIO.
   Aislá el directorio y las rutas de ejemplo para evitar accesos por reglas locales.
   El binding acepta los contextos uba y uba_entrada. Reservá el segundo para troncales autenticadas.
   No expongas la API administrativa a la LAN. El XML contiene secretos.
   Pedí autorización antes de reiniciar servicios.
6. En cada teléfono configurá como servidor SIP la IP del servidor SIP y el puerto
   del perfil internal. Usá la MAC en minúsculas sin separadores como usuario
   SIP y de autenticación, la clave individual y el interno como etiqueta.
   Comprobá los registros con `fs_cli -x 'sofia status profile internal reg'`.
   Marcá el otro interno y verificá timbrado, identificación y audio bidireccional.
   Si varios equipos comparten interno, se intenta llamar a todos en paralelo.

## Bloques UBA y troncales

GET /bloques devuelve los 79 rangos inclusivos de la planilla
BLOQUES_TELEFONICOS_Y_DIRECCIONES_SEDES.xlsx, hoja Bloques Telefónicos, filas
5 a 83. Son 15.760 números de 23 dependencias. El catálogo de app/bloques.json
no crea abonados ni presupone que cada dirección tenga una central propia.

Al crear la tabla se preparan 79 rutas lógicas de sede (uba_ seguido del
inicio del bloque), salida_nacional y salida_internacional, todas inactivas.
GET y POST /troncales permiten consultar y crear. GET, PUT y DELETE
/troncales/{gateway} operan sobre una ruta. PUT reemplaza todos los datos
excepto gateway. El nombre debe coincidir con un gateway de Sofia configurado
por separado. Para una central que sirve varios bloques, indicá sus inicios
en la lista bloques de una misma troncal. Ejemplo de POST /troncales

```json
{"gateway":"ingenieria","descripcion":"Ingeniería","tipo":"sede","bloques":["52850200","52850350","52850400"],"prioridad":10,"activa":false}
```

Marcá cinco u ocho dígitos sin guiones. Un interno configurado localmente tiene
prioridad, incluso si está inactivo (se rechaza). Si no existe se consulta el
bloque exacto, sin cubrir huecos. Entre rutas activas se elige la de menor
prioridad numérica y luego por nombre. Se envían los ocho dígitos completos.
No hay reintento automático. Las troncales nacional e internacional usan
bloques vacíos. Creá los gateways y verificá permisos, tarifas e identificación
del proveedor antes de habilitarlas. Los permisos previos de SIP_GATEWAY
y SIP_CELULARES se reemplazaron por la administración por teléfono.
Al actualizar, las salidas quedan cerradas hasta configurarlas por API.

## Permisos por teléfono

GET y PUT /dispositivos/{mac}/perfil consultan y cambian el nivel con
`{"nivel":"nacional"}`. El permiso acompaña a la MAC al cambiar de interno.
Revisalo al reasignar un equipo. Eliminar el dispositivo elimina su permiso.

| Nivel | Internos y sedes | Celulares argentinos | Recibir externas, incluidas internacionales | Llamar al exterior |
| --- | --- | --- | --- | --- |
| local (inicial) | Sí | No | No | No |
| nacional | Sí | Sí | Sí | No |
| internacional | Sí | Sí | Sí | Sí |

Se admite +549 y diez dígitos para celulares. Para el exterior se exige +
y entre 8 y 15 dígitos sin el prefijo argentino 54. La validación es sintáctica.
Las salidas a fijos argentinos quedan fuera de estas reglas.

POST /rutas/simular-entrada acepta por ejemplo
`{"troncal":"salida_nacional","origen":"+12025550100","destino":"52850200"}`.
Las entradas solo terminan en equipos locales. El destino puede llevar +5411.
El origen de sede debe pertenecer a uno de sus bloques. Los demás orígenes
deben llegar normalizados con +. Se filtra cada MAC aunque comparta interno.

En FreeSWITCH reservá uba_entrada para gateways de confianza autenticados
y restringidos por red. Verificá que Sofia establezca variable_sip_gateway_name
desde la configuración confiable y Caller-Caller-ID-Number con el origen.
No aceptes estos valores como prueba de identidad desde clientes externos.
Nunca asignes ese contexto a teléfonos. Mantené la API administrativa en localhost.

## Integración local con PostgreSQL y FreeSWITCH

La prueba requiere PostgreSQL local por socket privado con permiso para crear
una base vacía, las dependencias del backend y FreeSWITCH con mod_sofia,
mod_xml_curl, mod_dialplan_xml, mod_dptools, mod_commands y mod_console.
No se ejecuta como parte de Compose. Usá una instancia de desarrollo exclusiva.
Ajustá las rutas a tu instalación. Ejecutá desde la raíz del proyecto.

```bash
export PGHOST=/var/run/postgresql PGPORT=5432 PGDATABASE=uba_sip_lab
export FS_BIN=/usr/bin/freeswitch FS_MOD=/usr/lib/freeswitch/mod
export LAB_DIR="$(mktemp -d)/sip"
createdb uba_sip_lab
.venv/bin/python laboratorio/iniciar.py
```

En otra terminal usá el mismo valor de LAB_DIR y ejecutá
`.venv/bin/python laboratorio/probar.py`. El iniciador requiere una carpeta
nueva fuera del repositorio y una base sin tablas de internos. Genera las
claves privadas en la carpeta del laboratorio. No publiques esa carpeta.
La API escucha en 127.0.0.1:8013 y Sofia en 127.0.0.1:15060.
La prueba registra dos clientes de software, llama en ambos sentidos entre
52850200 y 52851000, comprueba muestras sintéticas PCMU por RTP y retira los
registros. Se puede repetir con el laboratorio en ejecución. PostgreSQL guarda
el inventario y las reglas. Sofia conserva sus propios registros locales.
La prueba no usa troncales externas ni comprueba firmware o audio de equipos físicos.

## Alta y edición de teléfonos

Abrí / en la API local e ingresá como administrador general. Elegí modelo y fabricante, ingresá la MAC,
seleccioná la sede y uno de sus internos activos. Los campos descripción
administrativa y texto de pantalla se guardan por MAC en textos_telefono.
La sede se obtiene del interno. El cambio de textos conserva los permisos y
el identificador de llamada. El alta no genera claves SIP ni envía cambios al
equipo físico. Los límites de 250 y 100 caracteres son de la aplicación.

POST /telefonos registra un equipo asignado. Ejemplo para un interno ya creado

```json
{"modelo":"7821","fabricante":"Cisco","mac":"02:00:00:00:00:03","sede":"52850200","interno":"52850200","descripcion":"Mesa de entradas","pantalla":"Recepción"}
```

GET /telefonos/{mac} consulta la ficha incluso para dispositivos anteriores.
PATCH /telefonos/{mac} acepta descripcion, pantalla o ambos. Una cadena vacía
borra el texto. Para inventario sin asignación se conserva POST /dispositivos.

## Configuración y estado por MAC

GET /telefonos/{mac}/configuracion devuelve los ajustes. PATCH sobre esa ruta
modifica solo los campos enviados. Una lista nueva reemplaza la anterior y una
lista vacía la limpia. Ejemplo para el laboratorio

```json
{
  "no_molestar": false,
  "horarios": [{"dias":[1,2,3,4,5],"desde":"19:00","hasta":"08:00"}],
  "botones": [
    {"posicion":1,"funcion":"marcacion_rapida","etiqueta":"Recepción","destino":"52850200"},
    {"posicion":2,"funcion":"blf","etiqueta":"Guardia","destino":"52851000"},
    {"posicion":3,"funcion":"no_molestar","etiqueta":"Silencio"}
  ],
  "firmware_manual": ""
}
```

Los días de inicio van del lunes (1) al domingo (7), hora de Buenos Aires.
El inicio está incluido y el fin excluido. Una franja de viernes 19 a 08
termina el sábado. El indicador manual tiene prioridad sobre los horarios.
Ambos excluyen ese equipo del timbrado de llamadas nuevas, incluidas las de
troncal. Si nadie puede atender se rechaza la llamada. Los botones son
configuración para futuro aprovisionamiento. Su cantidad física, BLF y la
sincronización de teclas dependen del modelo, edición y firmware.

DELETE /telefonos/{mac} elimina el equipo, textos, perfil, ajustes y último
agente observado. Conserva el interno y los demás teléfonos. Deja de incluir
la MAC en el directorio y las rutas dinámicas. No corta llamadas en curso,
no borra la clave en SIP_CLAVES ni elimina el contacto vigente de Sofia.
Retirá o rotá la clave antes de reutilizar una MAC.

GET /estados lista teléfonos con inicio y limite. GET /telefonos/{mac}/estado
consulta uno. El perfil internal debe usar el archivo SQLite de Sofia que
lee la API en modo solo lectura mediante SOFIA_DB. El laboratorio local
configura automáticamente esa ruta y SOFIA_PID. El PID solo sirve cuando
ambos procesos comparten espacio de procesos. Compose por defecto no monta
el archivo. Sin acceso al origen de datos el estado es desconocido.

En línea significa registro vigente. Un corte abrupto puede tardar hasta el
vencimiento del registro en reflejarse. El monitor observa el User-Agent
cada cinco segundos y conserva el último agente no vacío en PostgreSQL.
Solo extrae versiones explícitas marcadas con Firmware o FW. El valor
declarado por el cliente no acredita compatibilidad. firmware_manual es
independiente y una cadena vacía lo limpia.

Con el laboratorio de prueba iniciado y LAB_DIR definido, ejecutá
`.venv/bin/python laboratorio/probar_estado.py` para verificar registro,
rechazo SIP, audio y desconexión. Usa cuentas de prueba y una versión
sintética. Para iniciar un segundo laboratorio aislado definí LAB_PARALELO=1
en ambas terminales, usá otra carpeta LAB_DIR y una base vacía uba_sip_lab_2.
La API paralela usa 8015, SIP 15062 y RTP 32200 a 32300.

## Jefe y secretaría

Cada jefe conserva su interno. La regla puede dirigir sus llamadas a uno o
más internos de asistencia de cualquier sede administrada por la misma central.
GET /secretarias lista las reglas. GET, PUT y DELETE /secretarias/{jefe}
consultan, reemplazan y eliminan una regla. Ejemplo para PUT /secretarias/52851000

```json
{
  "activa": true,
  "asistentes": ["52852600", "52854150"],
  "filtrar": "todas",
  "directos": ["52850201"],
  "timbrado": "secuencial",
  "segundos": 15,
  "sin_respuesta": "jefe"
}
```

- filtrar admite todas, internas (incluye sedes) y externas (troncal pública).
- directos contiene números exactos sin guiones. Los asistentes pueden llamar
  al jefe directamente. No uses el identificador externo como autenticación.
- timbrado admite simultaneo o secuencial en el orden de la lista. Cada intento
  tiene un límite por tramo, sujeto también al tiempo global de la central.
- sin_respuesta admite jefe o rechazar. Se evita encadenar reglas de asistentes.
  Cada destino conserva sus horarios y No molestar. Para entradas públicas
  se exige un equipo con permiso externo en el jefe y en cada interno que atiende.
- POST /rutas/simular y /rutas/simular-entrada muestran etapas en orden.
  Cada lista interior representa internos que timbran juntos. La simulación
  no garantiza que el equipo esté registrado o que conteste.
- Para la prueba de cuatro clientes usá LAB_SECRETARIA=1 en las dos terminales,
  otra carpeta LAB_DIR y la base nueva uba_sip_secretaria. Iniciá el laboratorio
  como antes y ejecutá .venv/bin/python laboratorio/probar_secretaria.py.
  Usa API 8016, SIP 15064 y RTP 32400 a 32500. Quita la regla de prueba al terminar.

El diseño toma como referencias [Webex Calling](https://help.webex.com/en-us/article/k0k19bb)
y [CUCM Manager Assistant](https://www.cisco.com/c/en/us/td/docs/voice_ip_comm/cucm/managed_services/12_5_1/cucm_b_manager-assistant-user-guide-1251.pdf).
No hay conexión a servicios de Cisco ni suplantación del identificador del jefe.

## Aprovisionamiento experimental Cisco MPP

El servicio opcional de Compose perfiles solo publica GET /mpp/{mac}.xml.
La API administrativa se mantiene en localhost. El perfil mpp está desactivado
por defecto. Antes de iniciarlo en un entorno nuevo, completá estos pasos.

1. Verificá físicamente la edición MPP y la versión en un 7821, 8845 o 8851.
   Registrá la versión exacta como firmware_manual en PATCH /telefonos/{mac}/configuracion.
   Asigná un interno activo y una clave individual en SIP_CLAVES.
2. Configurá en el entorno privado MPP_EQUIPOS con un objeto JSON indexado
   por MAC en mayúsculas sin separadores. Cada valor tiene modelo (cadena),
   edicion (MPP), firmware (igual a firmware_manual) y token. Generá un token
   independiente con openssl rand -hex 32 para cada teléfono. Nunca guardes
   tokens, XML descargados ni claves privadas en Git. Quitá el acceso y
   rotá ambas claves al dar de baja un equipo.
3. MPP_TLS_DIR debe ser un directorio exclusivo con cert.pem y key.pem.
   Usá un certificado válido para el nombre del servidor y confiable para el teléfono.
   MPP_IP predetermina 127.0.0.1. Para hardware elegí una IP de la red de
   aprovisionamiento aislada. Restringí su acceso. SIP_DOMINIO debe ser
   alcanzable por el teléfono. El perfil presupone el puerto SIP por defecto.
4. En una instalación nueva ejecutá docker compose --profile mpp up -d --build.
   Configurá la regla de perfil HTTPS del teléfono para descargar
   https://servidor:8443/mpp/MAC.xml con autenticación Basic, usuario MAC
   y contraseña token. No pongas credenciales en la URL. Verificá la política
   de resincronización del equipo y el registro después de aplicar el perfil.

La plantilla genera línea 1, proxy, usuario, clave, texto y marcación rápida
en teclas libres (2 en 7821, 2 a 5 en 8845 y 8851). Un botón no admitido
bloquea la descarga con 409. BLF, tecla No molestar, eliminación de teclas
preexistentes, actualización de firmware y descubrimiento DHCP quedan pendientes.
No se validó aún la aplicación física. Referencia de [Cisco MPP](https://www.cisco.com/c/en/us/td/docs/voice_ip_comm/cuipph/MPP/common/ag_desk_mpp_6800_7800_8800/tpcc_b_cisco-ip-desk-phone-multiplatform.pdf).

## Historial de llamadas por interno

GET /internos/{numero}/llamadas devuelve llamadas terminadas, ordenadas de
más reciente a más antigua. Pueden consultarlas superadmin y auditor
dentro de su alcance. El historial pertenece al número, incluso tras la baja o
reasignación del interno. El rol usuario no lo hereda al recibir un teléfono.

```bash
curl --user admin 'http://127.0.0.1:8018/internos/52851000/llamadas?sentido=entrante&estado=atendida&limite=20'
```

- sentido admite entrante y saliente. estado admite atendida, perdida,
  rechazada, ocupado y fallida. Una llamada perdida corresponde a falta de
  respuesta, cancelación o indisponibilidad informada por la central.
- desde es inclusivo y hasta exclusivo. Enviá fechas ISO 8601 con zona
  horaria, por ejemplo 2026-12-01T00:00:00-03:00. inicio y limite permiten
  paginar, con 50 filas por defecto y 200 como máximo.
- fecha está en UTC. duracion_ms incluye espera y conversación. En llamadas
  sin respuesta la espera coincide con la duración. causa proviene de
  FreeSWITCH y motivo identifica la decisión de enrutamiento.
- La misma llamada aparece con idéntico id en el origen local, el número
  marcado y el interno que atendió, si se pudo identificar por la MAC del
  canal de destino al cierre. Los intentos individuales a asistentes que no
  contestaron no crean llamadas adicionales. No se almacena audio.

### Recepción desde FreeSWITCH

El laboratorio genera CDR_TOKEN automáticamente. En una instalación propia
generá un secreto distinto de FS_TOKEN con openssl rand -hex 32 y guardalo
en el entorno privado de la API. Verificá que exista mod_json_cdr. Usá como
referencia la configuración json_cdr.conf de laboratorio/freeswitch.xml.
Adaptá la URL al puerto real de la API (8000 en Compose) y reemplazá TOKEN_CDR
solo en la copia privada. Usá loopback o transporte cifrado y autenticado.
No publiques las credenciales, los directorios de errores ni los CDR crudos.

El módulo envía POST /freeswitch/cdr con usuario cdr y CDR_TOKEN, JSON sin
codificar y log-b-leg desactivado. La API guarda únicamente los campos del
historial y descarta registros sin la marca del dialplan UBA. El UUID del
canal de origen evita duplicados ante reintentos. No se importan llamadas
anteriores. Si se agotan los reintentos revisá el directorio privado de
errores de FreeSWITCH. No hay reprocesamiento automático ni purga programada.
Antes de producción definí los plazos de conservación y permisos de acceso.

Para repetir la comprobación en una instancia nueva con LAB_SECRETARIA=1,
ejecutá en orden laboratorio/probar_secretaria.py, laboratorio/probar_estado.py
y laboratorio/verificar_historial.py con Python del entorno y las mismas
variables de laboratorio. El último script solo consulta los historiales.

## Monitoreo de llamadas por sede

GET /monitoreo/sedes consulta una instantánea con todas las sedes visibles,
sus dependencias y dirección. GET /sedes/{sede}/monitoreo agrega el detalle
de las llamadas en curso. Usá el identificador de GET /sedes. Ejemplos para
el laboratorio con LAB_INSTANCIA=6

```bash
curl --user admin http://127.0.0.1:8019/monitoreo/sedes
curl --user admin http://127.0.0.1:8019/sedes/52850200/monitoreo
```

La API lee los datos en cada consulta. Para actualizar un tablero se puede
consultar cada dos segundos. No hay streaming ni una interfaz nueva.
Superadministradores y auditores ven ambas puntas. Administradores de sede,
técnicos y operadores ven solo las sedes, bloques e internos permitidos.
Los extremos fuera del alcance se omiten. El rol usuario no accede al tablero.

- telefonos cuenta equipos del inventario con interno asignado en esa sede.
  registrados y sin_registro se calculan según los registros SIP vigentes.
- simultaneas incluye timbrando, en_conversacion y en_espera. Una llamada
  entre dos sedes se contabiliza una vez en cada una y una sola vez en
  simultaneas_unicas. El timbrado paralelo no multiplica llamadas.
- El detalle reúne los canales por identificador. internos_locales indica
  quién participa en esa sede. receptores incluye los internos asociados a
  canales de destino de FreeSWITCH, que pueden diferir del número marcado
  por una regla de secretaría. Los tiempos se expresan en segundos.
- La fuente es core.db de la instancia local de FreeSWITCH con seguimiento
  de canales habilitado. FS_CORE_DB y SOFIA_DB son rutas a archivos SQLite
  de solo lectura para la API. SOFIA_PID permite comprobar el proceso local.
  El laboratorio SIP configura las tres variables. Compose no monta estas
  bases por defecto. Si una fuente no está disponible, sus contadores son
  null y la bandera de disponibilidad correspondiente es falsa.

Para probar una llamada con el laboratorio vacío de tráfico, ejecutá
`.venv/bin/python laboratorio/probar_monitoreo.py` con el mismo LAB_DIR,
LAB_INSTANCIA y LAB_SECRETARIA del iniciador. Comprueba timbrado, conversación,
audio bidireccional y cierre. Las llamadas terminadas se consultan en el historial.

## Primer teléfono SIP en una red aislada

La instancia de prueba escucha por defecto en loopback. Una dirección 127.x.x.x
solo sirve en Ubuntu. Para un equipo físico usá una instancia nueva de
laboratorio con LAB_IP igual a la IPv4 privada de Ubuntu en una red aislada
accesible desde el teléfono. No uses la IP del teléfono. La API y las llamadas
HTTP de FreeSWITCH a la API siguen en 127.0.0.1. No se modifica el firewall.
La prueba usa SIP y RTP sin cifrar. No la expongas a Internet ni a producción.

1. Elegí un teléfono disponible para pruebas. Confirmá modelo, edición,
   versión y modo SIP antes de tocar el equipo. No desvincules ni reinicies
   un equipo en servicio. No hace falta acceso a Webex, CUCM ni a una troncal.
2. Seguí la sección de integración local, definiendo también LAB_IP antes de
   ejecutar laboratorio/iniciar.py. Verificá que red.json dentro de LAB_DIR
   indique la IP esperada, el puerto SIP y el rango RTP. Usá las mismas
   variables de entorno para el resto de los comandos. Para clientes físicos
   hace falta conectividad SIP UDP y RTP en ambos sentidos.
3. En la API local autenticada, elegí un interno libre de cinco dígitos dentro
   de una sede y crealo. Registrá el modelo y la MAC en /telefonos/alta.
   Las cuentas 50200 y 51000 ya se usan para clientes sintéticos.
4. En una terminal privada ejecutá
   `.venv/bin/python laboratorio/telefono.py AA:BB:CC:DD:EE:FF` con la MAC real.
   Mostrará solo la cuenta elegida. La clave SIP queda en claves.json con
   permisos 600. El archivo privado SIP_CLAVES_ARCHIVO tiene prioridad sobre
   SIP_CLAVES. Los cambios se leen sin reiniciar servicios. Nunca compartas
   las claves ni incluyas LAB_DIR en Git.
5. Configurá la línea SIP del teléfono con esa IP y puerto, MAC normalizada
   como usuario y autenticación, clave individual y extensión como etiqueta.
   Usá G.711 PCMU o PCMA. Comprobá GET /telefonos/{mac}/estado. Al marcar
   *43 y hablar deberías escuchar tu voz. Esta función requiere una cuenta
   autenticada y SIP_ECO_LAB=1, activada solo por el iniciador de laboratorio.
   Asegurate de que el plan de marcación del aparato envíe *43 y los cinco
   dígitos completos. Con otro equipo registrado probá ambos sentidos.
6. Para retirar la clave usá
   `.venv/bin/python laboratorio/telefono.py AA:BB:CC:DD:EE:FF --revocar`.
   No afecta llamadas en curso. Retirá también la clave al borrar una MAC.
   Para comprobar el eco automáticamente con una cuenta de software usá
   `.venv/bin/python laboratorio/probar_eco.py`. No ejecuta pruebas físicas.

### Acceso web con cuenta UBA

La portada está en `/`. El servicio usa Microsoft Entra ID mediante MSAL y
el flujo de código con PKCE. El formulario de Microsoft recibe la contraseña.
La aplicación guarda el intento durante un máximo de 10 minutos de validez
y genera una sesión propia de 8 horas. El próximo inicio limpia filas vencidas.
La sesión usa una cookie Secure y HttpOnly. Salir cierra solamente Telefonía.

1. En el directorio de la UBA registrá una aplicación de tipo **Web** para
   cuentas de esta organización. Registrá la URL HTTPS exacta de retorno.
   El proxy debe conservar Host y comunicar el esquema HTTPS a Uvicorn
   desde una IP de proxy de confianza. Evitá registrar cuerpos del callback.
2. Configurá las variables de la API en el entorno privado de despliegue.
   `ENTRA_TENANT_ID` es el ID de directorio, `ENTRA_CLIENT_ID` el ID de aplicación,
   `ENTRA_CLIENT_SECRET` el valor del secreto y `ENTRA_REDIRECT_URI` la URL
   completa, por ejemplo `https://telefonia.example.org/auth/microsoft/callback`.
   No publiques el secreto en Git ni lo incluyas en el frontend.
3. Al iniciar, la API agrega las tablas de identidades, intentos y sesiones.
   Conservá una cuenta administrativa local para gestionar los vínculos.
   Creá el usuario con `POST /usuarios` si todavía no existe y definí su rol
   y alcance. Buscá en Entra el ID de objeto **del usuario** en el directorio UBA.
4. Como superadmin vinculá otra cuenta mediante el siguiente ejemplo.
   curl solicita la clave administrativa por consola.

```bash
curl --user admin --request PUT "$API/usuarios/$USUARIO/microsoft" \
  --header 'Content-Type: application/json' --data "{\"oid\":\"$OID\"}"
```

El vínculo deshabilita Basic para esa cuenta. Repetir el PUT con otro ID
reasigna la identidad y revoca sus sesiones. Para suspender el acceso usá
`PUT /usuarios/{nombre}` con el rol y alcance completos y `activo=false`.
Los permisos se consultan en la base en cada pedido. Una baja solo en Entra
puede dejar vigente la sesión local hasta su vencimiento.

- `GET /auth/sesion` informa si hay configuración y devuelve la cuenta vigente.
- `GET /auth/microsoft` inicia el acceso. Microsoft vuelve por
  `POST /auth/microsoft/callback` con form_post.
- `POST /auth/salir` invalida la sesión. Las escrituras con cookie requieren
  el encabezado `X-UBA: 1` y el mismo origen.
- El alta por pasos requiere superadmin e internos activos.
  `/telefonos/alta` redirige a la portada institucional.

Para probar instalá `backend/requirements-test.txt` y ejecutá
`python -m unittest -q` desde backend. Las pruebas simulan Microsoft y usan SQLite.

### Usuarios y permisos

El administrador general abre **Usuarios y permisos** en el menú izquierdo.
Puede preparar una cuenta con correo UBA en minúsculas (hasta 64 caracteres),
cambiar su rol y alcance, suspenderla y vincular su identidad de Microsoft.
Guardar el correo no envía una invitación ni habilita el ingreso por sí solo.
Para vincular, volvé a abrir la cuenta e ingresá el ID de objeto de Entra.
La cuenta propia queda fuera de edición. Usá otro administrador para vincularla.

- **Administrador general** administra todas las sedes y delega permisos.
- **Auditor** consulta información global y auditoría.
- **Administrador de sede**, **técnico** y **operador** tienen alcance por sede
  y, opcionalmente, por bloque. El operador tiene acceso de consulta.
- **Usuario** requiere la MAC del equipo asignado.

Solo el administrador general puede consultar `GET /accesos` y crear con
`POST /accesos` (mismo cuerpo que `POST /usuarios`, con correo UBA como
nombre y sin clave en la respuesta). La edición usa `PUT /usuarios/{nombre}`.
Los cambios se registran en la auditoría.

La interfaz ofrece dos roles para altas nuevas. **Administrador general** tiene
control total y **Administrador de sede** consulta métricas agregadas, teléfonos
e internos de su alcance. Las cuentas técnico existentes tienen los mismos
permisos de lectura que administrador de sede. Los demás roles históricos
se conservan para compatibilidad. El acceso web inicia en `/` con Microsoft.
Para pruebas aisladas sin Entra, `UBA_ACCESO_LOCAL=1` habilita el formulario
de laboratorio únicamente en loopback, con la clave local de la API.
Usar localhost en un navegador que admita cookies Secure sobre loopback.

Guía de pruebas para [Entra ID y dos teléfonos físicos](laboratorio/PILOTO.md).

## Desarrollo nativo en Windows 11

Usar Python 3.12 con .venv en la raiz del repositorio y PostgreSQL 16
para Windows en ..\Telefonia-Entorno\pgsql (bin, lib y share).
Desde PowerShell en la raiz, con las dependencias de backend/requirements-test.txt
instaladas en .venv, ejecutar:

    .\.venv\Scripts\python.exe windows.py api

El iniciador crea la base local en el primer uso y arranca PostgreSQL
en 127.0.0.1:55432 si hace falta. Guarda datos y claves en
..\Telefonia-Entorno\privado fuera del repositorio. No compartir esa carpeta.
Abrir http://127.0.0.1:8000/docs y verificar /salud.
Ctrl+C detiene la API en la consola. PostgreSQL sigue activo.
Para crear el primer administrador, ejecutar una sola vez en una consola privada
y guardar la clave que aparece en pantalla.

    .\.venv\Scripts\python.exe windows.py admin

Pruebas locales sin llamadas reales:

    .\.venv\Scripts\python.exe -m unittest discover -s backend
    .\.venv\Scripts\python.exe -m unittest discover -s laboratorio

Este iniciador no arranca FreeSWITCH. En Windows, SOFIA_PID deja el estado
sin determinar porque la consulta de procesos del laboratorio es POSIX.

## Panel React

El panel de http://127.0.0.1:8000/ usa React 19 y TypeScript. FastAPI sirve
el HTML y los recursos compilados desde backend/app/web. Node solo se usa
para desarrollar y compilar. El panel conserva las sesiones y rutas de la API.
La autenticacion depende de la configuracion del servidor.

En esta PC, para habilitar Node en la sesion de PowerShell:

    $env:Path="D:\Telefonia-Entorno\node-v22.24.0-win-x64;"+$env:Path

Desde frontend, con Node 22.12 o superior de la rama 22:

    npm ci
    npm run build

Para recompilar al guardar, ejecutar npm run dev y recargar la pagina de
FastAPI. Editar los componentes en frontend/src y conservar en Git el HTML
generado y su paquete en backend/app/web/react junto con el codigo fuente.
Los estilos institucionales se mantienen en backend/app/web.

Con FastAPI activo en el puerto 8000 y Microsoft Edge instalado, npm test
ejecuta Playwright. Las operaciones administrativas usan respuestas simuladas.

El iniciador windows.py api habilita el ingreso local por defecto en
http://127.0.0.1:8000/ si Entra no esta configurado. Para deshabilitarlo,
definir UBA_ACCESO_LOCAL=0 antes del arranque. La cuenta inicial es admin.
Guardar la clave en un gestor privado. No volver a inicializar si ya existe.
