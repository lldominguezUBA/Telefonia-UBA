# Piloto de dos internos

El objetivo es poder marcar cinco dígitos en ambos sentidos, conversar y
verificar que la central conserve los dos registros de llamada. La cuenta
institucional administra el panel. Cada equipo se autentica en SIP con una
cuenta individual independiente de Outlook.

## Identidad institucional

En el directorio UBA, registrar una aplicación **Web** de un solo directorio.
Para el piloto local en el puerto 8025, el retorno exacto es
`http://localhost:8025/auth/microsoft/callback`. Para otros puertos cambiar
8025 por el puerto de la API elegido. Usar un navegador que permita cookies
Secure en localhost y abrir el panel con ese mismo nombre. Para un despliegue
fuera del equipo usar HTTPS. Ver [redirecciones de Microsoft](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url).

El administrador debe comprobar el ID de objeto del usuario en el directorio
correcto antes de vincularlo. Tomar el ID de directorio y el de aplicación de
la página de registro. Ingresar el valor del secreto únicamente en la terminal
privada. Para la instancia 12, desde la raíz del proyecto, ejecutar

```bash
export LAB_INSTANCIA=12 LAB_DIR=/tmp/uba-piloto-12
.venv/bin/python laboratorio/entra.py lldominguez@uba.ar
```

El asistente escribe `entra.json` en el directorio privado del piloto y usa
la credencial administrativa de laboratorio para vincular la cuenta existente.
La API lee el archivo sin reiniciar. Solo el laboratorio iniciado con
`UBA_ACCESO_LOCAL=1` acepta retorno HTTP en localhost. El formulario local
deja de estar disponible al configurar Microsoft. Mantener la cuenta admin
de recuperación separada. Validar en una ventana privada que se puede entrar,
consultar los permisos y salir. Comprobar que otra cuenta UBA sin vínculo
queda rechazada. La configuración guardada no garantiza que el secreto sea
válido hasta completar el flujo con Microsoft.

## Prueba de software

Con la instancia local 12 en ejecución y las variables del apartado anterior

```bash
.venv/bin/python laboratorio/probar_numeracion.py
.venv/bin/python laboratorio/probar_eco.py
```

La primera prueba registra dos clientes, verifica el enrutamiento, marca
50200 y 51000 entre sedes, comprueba RTP bidireccional y consulta los CDR.
La segunda comprueba retorno de audio PCMU y PCMA en *43.

## Equipos físicos

Confirmar la edición y el firmware SIP de cada equipo de laboratorio.
No retirar equipos de CUCM ni Webex. Confirmar con redes la IP privada
asignada al servidor en una VLAN aislada con conectividad de ida y vuelta.
La dirección de loopback, la VPN y el puente de virtualización no deben
suponerse accesibles desde los equipos. El perfil de prueba transmite SIP
y RTP sin cifrar. No exponerlo a la red pública.

Para este host, reutilizar la base local existente en otra instancia privada.
La carpeta de la instancia nueva debe estar libre y el puerto disponible.
El directorio anterior debe pertenecer al usuario actual y tener modo 700.
El siguiente ejemplo necesita definir primero LAB_IP con la dirección verificada.

```bash
export PGHOST=/tmp/uba-pg16/data PGPORT=55432 PGDATABASE=uba_sip_lab_9
export FS_BIN=/tmp/uba-fs/run FS_MOD=/tmp/uba-fs/usr/lib/freeswitch/mod
export LAB_ORIGEN=/tmp/uba-pg16/data/lab9 LAB_INSTANCIA=13
export LAB_DIR=/tmp/uba-fisicos-13 LAB_SOLO_FISICOS=1
export LAB_IP="${LAB_IP:?Falta la IP privada de la VLAN de prueba}"
.venv/bin/python laboratorio/iniciar.py
```

La API 8026 queda en loopback. El panel 8025 comparte el inventario PostgreSQL.
Usar solamente el proceso 8026 para consultar registros, eco y rutas físicas.
La instancia 13 usa SIP UDP 15086 y RTP UDP 34600 a 34700. Revisar
`red.json`. No se abre el firewall automáticamente. Los datos y claves en
/tmp pueden perderse al reiniciar el host. Las instancias no comparten claves
SIP. Esta instancia comienza sin clientes de software habilitados.

1. Registrar en el inventario las dos MAC y modelos con internos activos
   distintos. Si una ficha ya existe, revisar su interno antes de usarla.
2. En otra terminal, exportar las mismas variables de laboratorio y definir
   MAC_A y MAC_B con las MAC físicas. Obtener las claves en privado.

```bash
.venv/bin/python laboratorio/telefono.py "$MAC_A"
.venv/bin/python laboratorio/telefono.py "$MAC_B"
```

3. Configurar el servidor y dominio con la IP de la VLAN, el puerto del perfil,
   usuario y autenticación con la MAC en minúsculas sin separadores, la clave
   individual y G.711. El plan del aparato debe enviar cinco dígitos y *43.
4. Ejecutar el diagnóstico y probar eco en ambos equipos.

```bash
.venv/bin/python laboratorio/verificar_par.py "$MAC_A" "$MAC_B"
```

5. Marcar entre internos en ambos sentidos. Comprobar timbrado, identificación
   de quien llama, voz en ambos sentidos, corte y los dos registros de historial.
   No hay salida a celulares en esta prueba. Para retirar una credencial usar
   `telefono.py "$MAC_A" --revocar` y repetir con el otro equipo.

## Descarga de configuración del IP Touch 4018 Extended Edition

Solo para equipos de prueba con modo SIP confirmado. Ver la
[guía de instalación 4008/4018 EE](https://studylib.net/doc/18553001/ip-touch-4008-4018-extended-edition---alcatel).
Este perfil no está validado para el 4038 ni convierte equipos NOE.
En una red aislada, después de los pasos de alta y habilitación SIP, definí
IP_A, IP_B, MAC_A y MAC_B según el inventario y las asignaciones confirmadas.
Con las variables de la instancia física, ejecutá

```bash
.venv/bin/python laboratorio/alcatel.py --equipo "$IP_A" "$MAC_A" --equipo "$IP_B" "$MAC_B"
```

Para un único 4018 omití el segundo par. El servidor escucha en la dirección
SIP de red.json y usa UDP 1069. En IP parameters seleccioná TFTP, DL @ igual
a esa dirección, Use default port en No y DL port 1069 si el firmware lo admite.
El puerto de descarga es independiente del SIP. Las respuestas TFTP usan un
puerto UDP dinámico. La IP de origen debe llegar al servidor sin traducción.
TFTP no cifra ni autentica. La lista IP/MAC limita las solicitudes pero no
impide suplantación. Usá únicamente una red de pruebas aislada y claves
temporales. No lo expongas en la interfaz pública ni en la VLAN de producción.

El servicio consulta el inventario y claves.json en cada pedido. Genera
sipconfig.txt sin secretos y sipconfig-MAC.txt con credencial individual.
No guarda perfiles en disco. Si el equipo pide noesip4018 o datsip4018,
verificá la versión y obtené ambos binarios compatibles del proveedor antes
de colocarlos en el directorio privado $LAB_DIR/firmware. No se incluyen
en Git. La descarga confirmada no garantiza registro SIP ni audio. Verificar
con verificar_par.py y las pruebas de llamada. Finalizar el servidor con
Ctrl+C al terminar las pruebas.

Si ya se preparó una carpeta privada con equipos.json (mapa IP a MAC
normalizada) y claves.json (mapa MAC a clave), definir LAB_PREPARADO con
su ruta antes de iniciar la instancia física con LAB_SOLO_FISICOS=1.
El iniciador copia únicamente esas credenciales y verifica las fichas.
En ese caso se puede omitir --equipo al ejecutar alcatel.py. Confirmar las
asignaciones vigentes de DHCP antes de cada prueba y retirar la copia
de preparación tras activar la instancia para evitar reutilizar claves revocadas.

## Alternativa HTTP para 4018 EE

En una red aislada de pruebas, con los perfiles y las cuentas SIP preparados
como se indicó arriba, ejecutar en lugar del receptor TFTP

```bash
.venv/bin/python laboratorio/alcatel.py --http --puerto 8080 --equipo "$IP_A" "$MAC_A" --equipo "$IP_B" "$MAC_B"
```

En el menú autorizado de descarga seleccionar HTTP, dirección de la instancia
física, puerto 8080 y ruta /DM/SIPTouch/. Conservar DHCP para la dirección IP
si el firmware permite seleccionar el destino de descarga por separado.
Si el menú está bloqueado, gestionar el acceso administrativo o usar el
procedimiento de recuperación autorizado del fabricante. Cambiar de VLAN
por sí solo no selecciona este servidor.

GET y HEAD admiten sipconfig.txt y sipconfig-<mac>.txt con MAC sin separadores.
El perfil individual usa la identidad SIP local de laboratorio y requiere
que coincidan IP, ficha de inventario, interno activo y clave. Las IP deben
revalidarse si cambia la concesión DHCP. El HTTP sin cifrar no autentica
el dispositivo. No publicar en IP pública ni en redes compartidas.
Los archivos bin4018, noesip4018 y datsip4018 se sirven únicamente si el
operador instala las versiones autorizadas en $LAB_DIR/firmware. No se
generan archivos -header ni se incluye firmware. La compatibilidad del flujo
de arranque requiere verificación física. Ctrl+C finaliza el proceso.

## Banco temporal sin conexión a la UBA

Usar tres puertos de un switch aislado sin uplink, en una única VLAN
sin etiquetar. Conectar los dos 4018 con alimentación PoE y una segunda
placa Ethernet del host. No puentear la interfaz ni compartir Internet.
Comprobar que la red 192.168.240.0/24 no esté ya en uso. Si un teléfono
etiqueta su tráfico, verificar el puerto en el banco antes de continuar.

Configurar manualmente en la interfaz dedicada 192.168.240.10/24 sin
gateway, sin DNS y sin ruta predeterminada. Usar su nombre real en INTERFAZ.
Con el cable conectado solamente al switch aislado, generar una carpeta
nueva por prueba. El generador nunca inicia el servicio.

```bash
export LAB_PREPARADO="$(mktemp -d)/banco"
.venv/bin/python laboratorio/banco.py "$LAB_PREPARADO" "${INTERFAZ:?Falta placa dedicada}" "$MAC_A" "$MAC_B"
```

Las reservas .11 y .12 siguen el orden de MAC_A y MAC_B. El perfil
anuncia la URL HTTP por opción 43, subopción 67. No se ofrece gateway
ni DNS. Usar el apartado de equipos físicos con LAB_IP=192.168.240.10,
LAB_PREPARADO y LAB_SOLO_FISICOS=1. Iniciar primero FreeSWITCH con la API
y luego alcatel.py --http en otra terminal con el entorno de la instancia.
Antes de arrancar DHCP verificar el nombre de interfaz de dnsmasq.conf y
el aislamiento físico. En una terminal en primer plano, solo en ese banco

```bash
sudo /usr/sbin/dnsmasq --keep-in-foreground --conf-file=- --pid-file= < "$LAB_PREPARADO/dnsmasq.conf"
```

Conectar los teléfonos y revisar concesiones, solicitudes HTTP y registro.
Detener el proceso con Ctrl+C antes de reconectar cables a cualquier otra red.
No modificar el servicio dnsmasq del sistema. Si no hay solicitudes HTTP,
verificar si el firmware acepta la opción de URL o conserva un destino fijo.
