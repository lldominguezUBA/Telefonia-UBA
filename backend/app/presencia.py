"""Consulta de solo lectura de los registros Sofia del perfil internal."""
import asyncio
from ipaddress import ip_address
from contextlib import closing
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re
import sqlite3
import time

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import database
from .acceso import filtrar
from .ajustes import Configuracion, DB, ZONA
from .database import AjustesTelefono, Dispositivo, IdentificacionSIP, TextosTelefono
from .schemas import Mac

router = APIRouter(tags=["Estado SIP"])


def version(agente):
    """Solo marcadores explícitos de firmware. El User-Agent no autentica la versión."""
    dato = re.search(r"\b(?:firmware|fw)[ /:=]+([a-z0-9][a-z0-9._()+-]{0,98})", agente, re.I)
    return dato[1] if dato else None


def direccion(valor):
    try:
        return str(ip_address(valor)) if valor else None
    except ValueError:
        return None


def registros():
    ruta, dominio = os.getenv("SOFIA_DB"), os.getenv("SIP_DOMINIO")
    if not ruta or not dominio:
        return None
    try:
        pid = os.getenv("SOFIA_PID")
        if pid:
            proceso = int(Path(pid).read_text().strip())
            if proceso <= 0 or os.name == "nt":  # os.kill no consulta el PID en Windows
                return None
            os.kill(proceso, 0)
        uri = Path(ruta).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.3)) as conexion:
            columnas = {r[1] for r in conexion.execute("PRAGMA table_info(sip_registrations)")}
            campo = "network_ip" if "network_ip" in columnas else "NULL"
            filas = conexion.execute(f"""
                SELECT sip_user, user_agent, expires, {campo} FROM sip_registrations
                WHERE profile_name='internal' AND sip_host=? AND expires>?
                ORDER BY expires
            """, (dominio, int(time.time())))
            return {usuario.upper(): ((agente or "")[:512], int(expira), direccion(ip))
                    for usuario, agente, expira, ip in filas if usuario}
    except (OSError, ValueError, sqlite3.Error):
        return None


def recordar():
    activos = registros()
    if not activos:
        return
    with Session(database.engine) as db:
        equipos = db.scalars(select(Dispositivo.mac).where(Dispositivo.mac.in_(activos.keys())))
        conocidos = {f.mac: f for f in db.scalars(select(IdentificacionSIP))}
        for mac in equipos:
            agente = activos[mac][0]
            previo = conocidos.get(mac)
            if agente and (not previo or previo.agente != agente):
                db.merge(IdentificacionSIP(mac=mac, agente=agente, observado=int(time.time())))
        db.commit()


async def monitor():
    while True:
        try:
            await asyncio.to_thread(recordar)
        except SQLAlchemyError as error:
            logging.warning("No se pudo guardar la identificación SIP (%s)", type(error).__name__)
        await asyncio.sleep(5)


def fecha(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc) if timestamp else None


def estados(db, equipos):
    activos = registros()
    macs = [e.mac for e in equipos]
    textos = {t.mac: t for t in db.scalars(select(TextosTelefono).where(TextosTelefono.mac.in_(macs)))}
    anteriores = {a.mac: a for a in db.scalars(select(IdentificacionSIP).where(IdentificacionSIP.mac.in_(macs)))}
    ajustes = {a.mac: Configuracion(**a.datos) for a in db.scalars(
        select(AjustesTelefono).where(AjustesTelefono.mac.in_(macs)))}
    ahora = datetime.now(ZONA)
    for equipo in equipos:
        mac = equipo.mac
        registro = (activos or {}).get(mac, ("", None))
        agente, expira = registro[:2]
        ip = registro[2] if len(registro) > 2 else None
        texto = textos.get(mac)
        previo = anteriores.get(mac)
        config = ajustes.get(mac, Configuracion())
        yield dict(mac=mac, interno=equipo.interno, ip=ip,
                   fabricante=equipo.fabricante, modelo=equipo.modelo,
                   descripcion=texto.descripcion if texto else "",
                   estado="desconocido" if activos is None else ("en_linea" if expira else "sin_registro"),
                   registro_hasta=fecha(expira), rechazo=config.rechazo(ahora),
                   user_agent=agente or None, firmware_informado=version(agente),
                   firmware_manual=config.firmware_manual or None,
                   ultimo_agente=previo.agente if previo else None,
                   ultimo_firmware=version(previo.agente) if previo else None,
                   agente_observado_desde=fecha(previo.observado) if previo else None)


@router.get("/telefonos/{mac}/estado")
def estado(mac: Mac, db: DB):
    """Consulta registro vigente, rechazo de llamadas y versiones informada y manual."""
    equipo = db.get(Dispositivo, mac)
    if not equipo:
        raise HTTPException(404, "Teléfono inexistente")
    return next(estados(db, [equipo]))


@router.get("/estados")
def listar(db: DB, inicio: int = Query(0, ge=0), limite: int = Query(50, ge=1, le=200)):
    """Lista el estado SIP actual de los equipos por MAC, incluidos los no registrados."""
    equipos = db.scalars(filtrar(db, select(Dispositivo), Dispositivo.interno).order_by(Dispositivo.mac).offset(inicio).limit(limite)).all()
    return list(estados(db, equipos))
