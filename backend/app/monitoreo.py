"""Instantáneas por sede de los canales y registros de la central local."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import sqlite3

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from .acceso import filtrar, rangos
from .ajustes import DB
from .bloques import completo, corto, SEDES, SEDE_POR_BLOQUE, sede_de
from .database import Dispositivo, Interno
from .presencia import registros
from .schemas import Identificador

router = APIRouter(tags=["Monitoreo por sede"])


def canales():
    ruta = os.getenv("FS_CORE_DB")
    if not ruta:
        return None
    try:
        pid = os.getenv("SOFIA_PID")
        if pid:
            proceso = int(Path(pid).read_text().strip())
            if proceso <= 0 or os.name == "nt":  # os.kill no consulta el PID en Windows
                return None
            os.kill(proceso, 0)
        uri = Path(ruta).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.3)) as con:
            con.row_factory = sqlite3.Row
            return con.execute("""
                SELECT c.uuid, c.call_uuid, c.direction, c.name, c.created_epoch,
                       c.context, c.callstate, c.dest, c.cid_num, b.call_created_epoch
                FROM channels c LEFT JOIN calls b ON b.caller_uuid=c.uuid
                WHERE c.callstate NOT IN ('HANGUP','DOWN')
                ORDER BY c.created_epoch, c.uuid
            """).fetchall()
    except (OSError, ValueError, sqlite3.Error):
        return None


def interno(canal, equipos):
    cuenta = re.match(r"^sofia/internal/([0-9a-fA-F]{12})(?:@|$)", canal["name"] or "")
    return equipos.get(cuenta[1].upper()) if cuenta else None


def numero(valor):
    return valor if re.fullmatch(r"\+?[0-9]{1,15}", valor or "") else None


def agrupar(filas, equipos, globales, ahora):
    """Conserva el canal inicial y agrupa sus ramas, incluso antes de la respuesta."""
    ramas = defaultdict(list)
    for fila in filas:
        if fila["direction"] == "outbound":
            ramas[fila["call_uuid"]].append(fila)

    for canal in filas:
        if canal["direction"] != "inbound" or canal["context"] not in ("uba", "uba_entrada"):
            continue
        uid = canal["uuid"]
        externa = canal["context"] == "uba_entrada"
        origen = None if externa else interno(canal, equipos)
        destinos = {n for rama in ramas[uid] if (n := interno(rama, equipos))}
        participantes = destinos | ({origen} if origen else set())
        if not participantes:
            continue
        estado = canal["callstate"]
        if estado in ("HELD", "UNHELD", "RING_WAIT"):
            fase = "en_espera"
        elif canal["call_created_epoch"] or estado == "ACTIVE":
            fase = "en_conversacion"
        else:
            fase = "timbrando"
        inicio = int(canal["created_epoch"])
        conexion = canal["call_created_epoch"]
        marcado = numero(canal["dest"])
        if marcado:
            marcado = completo(marcado)
        if externa and marcado and marcado.startswith("+5411"):
            marcado = marcado[5:]
        detalle = dict(id=uid, estado=fase, inicio=datetime.fromtimestamp(inicio, timezone.utc),
                       duracion_segundos=max(0, ahora-inicio),
                       conversacion_segundos=max(0, ahora-int(conexion)) if conexion else None,
                       origen=numero(canal["cid_num"]) if externa and globales else origen,
                       marcado=marcado if globales or marcado in destinos else None,
                       receptores=sorted(destinos))
        yield detalle, participantes


def instantanea(db, sede=None, seleccion=None):
    visibles = {}
    for b in rangos(db):
        clave = SEDE_POR_BLOQUE[b["inicio"]]
        if (sede is not None and clave != sede) or (seleccion is not None and clave not in seleccion):
            continue
        item = visibles.setdefault(clave, dict(sede=clave, direccion=SEDES[clave]["direccion"],
                                              dependencias=[], telefonos=0, registrados=0, internos=0, activos=0))
        if b["dependencia"] not in item["dependencias"]:
            item["dependencias"].append(b["dependencia"])
    if sede is not None and not visibles:
        raise HTTPException(404, "Sede inexistente o sin bloques visibles")

    consulta_internos = select(Interno.numero, Interno.activo)
    for numero_interno, habilitado in db.execute(filtrar(db, consulta_internos, Interno.numero)):
        item = visibles.get(sede_de(numero_interno))
        if item:
            item["internos"] += 1
            item["activos"] += int(habilitado)
    activos = registros()
    filas = canales()
    fecha = datetime.now(timezone.utc)
    consulta = select(Dispositivo.mac, Dispositivo.interno).where(Dispositivo.interno.is_not(None))
    equipos = dict(db.execute(filtrar(db, consulta, Dispositivo.interno)).all())
    ubicaciones = {n: sede_de(n) for n in set(equipos.values())}
    for mac, n in equipos.items():
        item = visibles.get(ubicaciones[n])
        if item:
            item["telefonos"] += 1
            if activos is not None and mac in activos:
                item["registrados"] += 1

    por_sede = defaultdict(list)
    estados = dict(timbrando=0, en_conversacion=0, en_espera=0)
    total = 0
    globales = db.info["actor"].rol in ("superadmin", "auditor")
    for llamada, participantes in agrupar(filas or [], equipos, globales, int(fecha.timestamp())):
        locales = defaultdict(list)
        for n in sorted(participantes):
            clave = ubicaciones[n]
            if clave in visibles:
                locales[clave].append(n)
        if locales:
            total += 1
            estados[llamada["estado"]] += 1
        for clave, numeros in locales.items():
            por_sede[clave].append(dict(llamada, internos_locales=numeros,
                                        extensiones_locales=[corto(n) for n in numeros]))

    for clave, item in visibles.items():
        if activos is None:
            item["registrados"] = None
        item["sin_registro"] = item["telefonos"]-item["registrados"] if activos is not None else None
        llamadas = por_sede[clave]
        item["simultaneas"] = len(llamadas) if filas is not None else None
        for estado in ("timbrando", "en_conversacion", "en_espera"):
            item[estado] = sum(c["estado"] == estado for c in llamadas) if filas is not None else None
        if sede is not None:
            item["llamadas"] = llamadas if filas is not None else None
    respuesta = dict(actualizado=fecha, canales_disponibles=filas is not None,
                     registros_disponibles=activos is not None)
    if sede is not None:
        return dict(respuesta, **visibles[sede])
    return dict(respuesta, estados=estados if filas is not None else None, simultaneas_unicas=total if filas is not None else None,
                sedes=list(visibles.values()))


@router.get("/monitoreo/sedes")
def resumen(db: DB, sedes: str | None = None):
    """Actividad actual por sede autorizada. El total cuenta una vez cada llamada visible."""
    # El filtro solo reduce los bloques autorizados por rangos(db).
    return instantanea(db, seleccion=set(sedes.split(",")) if sedes is not None else None)


@router.get("/sedes/{sede}/monitoreo")
def detalle(sede: Identificador, db: DB):
    """Muestra internos participantes y tiempos de las llamadas en curso de una sede."""
    return instantanea(db, sede)
