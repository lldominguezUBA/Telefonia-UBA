"""Historial por interno, una fila por canal de origen de FreeSWITCH."""
from datetime import datetime, timezone
import os
import re
import secrets
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .bloques import corto, sede_de
from .database import Dispositivo, Llamada, session
from .schemas import Numero

router = APIRouter(tags=["Historial de llamadas"])
DB = Annotated[Session, Depends(session)]
Estado = Literal["atendida", "perdida", "rechazada", "ocupado", "fallida"]
Sentido = Literal["entrante", "saliente"]


def clasificar(causa, atendida):
    if atendida:
        return "atendida"
    if causa in {"CALL_REJECTED", "INCOMING_CALL_BARRED", "OUTGOING_CALL_BARRED"}:
        return "rechazada"
    if causa == "USER_BUSY":
        return "ocupado"
    if causa in {"NO_ANSWER", "NO_USER_RESPONSE", "ORIGINATOR_CANCEL", "ALLOTTED_TIMEOUT",
                 "SUBSCRIBER_ABSENT", "USER_NOT_REGISTERED"}:
        return "perdida"
    return "fallida"


def receptor(db, v):
    canal = v.get("bridge_channel") or v.get("last_bridge_channel") or ""
    match = re.match(r"^sofia/internal/([a-fA-F0-9]{12})(?:@|$)", canal)
    if match:
        equipo = db.get(Dispositivo, match[1].upper())
        if equipo:
            return equipo.interno
    return None


def construir(db, v):
    uid = str(UUID(str(v["uuid"])))
    inicio, fin = int(v["start_uepoch"]), int(v["end_uepoch"])
    respuesta = int(v.get("answer_uepoch") or 0)
    if not 0 < inicio <= fin < 253402300799000000 or respuesta and not inicio <= respuesta <= fin:
        raise ValueError("Rango temporal inválido")
    causa = v.get("hangup_cause") or "UNKNOWN"
    motivo = v["uba_motivo"]
    troncal = v.get("uba_troncal") or None
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{1,80}", t) for t in (causa, motivo)):
        raise ValueError("Causa inválida")
    if troncal and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", troncal):
        raise ValueError("Troncal inválida")
    origen = v.get("uba_origen", "")
    destino = v.get("uba_destino", "")
    if not re.fullmatch(r"\+?[0-9]{1,15}", origen):
        origen = "desconocido"
    if not re.fullmatch(r"\+?[0-9]{1,15}", destino):
        destino = "invalido"
    return Llamada(uuid=uid, origen=origen, destino=destino, entrada=v["uba_entrada"] == "1",
                   atendio=receptor(db, v) if respuesta else None, inicio=inicio,
                   duracion_ms=(fin-inicio)//1000,
                   conversacion_ms=(fin-respuesta)//1000 if respuesta else 0,
                   estado=clasificar(causa, respuesta), causa=causa, motivo=motivo, troncal=troncal)


@router.post("/freeswitch/cdr", status_code=200)
async def recibir(request: Request, db: DB,
                  cred: Annotated[HTTPBasicCredentials, Depends(HTTPBasic(scheme_name="CDR"))]):
    """Recibe JSON de mod_json_cdr. Excluye canales secundarios y reintentos duplicados."""
    token = os.getenv("CDR_TOKEN")
    if not token or cred.username != "cdr" or not secrets.compare_digest(token, cred.password):
        raise HTTPException(403)
    try:
        cuerpo = await request.json()
        v = cuerpo["variables"]
        if not isinstance(v, dict):
            raise ValueError
        if "uba_motivo" not in v or v.get("direction") == "outbound":
            return {"resultado": "omitida"}
        llamada = construir(db, v)
    except (ValueError, TypeError, KeyError, OverflowError):
        raise HTTPException(422, "Registro de llamada inválido") from None
    uid = llamada.uuid
    db.add(llamada)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if not db.get(Llamada, uid):
            raise
        return {"resultado": "duplicada"}
    return {"resultado": "guardada"}


def vista(fila, numero):
    return dict(id=fila.uuid, fecha=datetime.fromtimestamp(fila.inicio/1_000_000, timezone.utc),
                sentido="saliente" if not fila.entrada and fila.origen == numero else "entrante",
                origen=fila.origen, destino=fila.destino, atendio=fila.atendio,
                extension_origen=corto(fila.origen) if sede_de(fila.origen) else None,
                extension_destino=corto(fila.destino) if sede_de(fila.destino) else None,
                extension_atendio=corto(fila.atendio) if fila.atendio else None,
                sede_origen=sede_de(fila.origen), sede_destino=sede_de(fila.destino),
                estado=fila.estado, duracion_ms=fila.duracion_ms, conversacion_ms=fila.conversacion_ms,
                espera_ms=fila.duracion_ms-fila.conversacion_ms, causa=fila.causa,
                motivo=fila.motivo, troncal=fila.troncal)


@router.get("/internos/{numero}/llamadas")
def historial(numero: Numero, db: DB, sentido: Sentido | None = None, estado: Estado | None = None,
              desde: datetime | None = None, hasta: datetime | None = None,
              inicio: int = Query(0, ge=0), limite: int = Query(50, ge=1, le=200)):
    """Historial del origen, número marcado o interno que atendió. Desde inclusivo, hasta exclusivo."""
    if any(d and d.tzinfo is None for d in (desde, hasta)) or (desde and hasta and hasta <= desde):
        raise HTTPException(422, "Indicá fechas con zona horaria y hasta posterior a desde")
    salida = (Llamada.origen == numero) & Llamada.entrada.is_(False)
    entrada = or_(Llamada.destino == numero, Llamada.atendio == numero) & ~salida
    consulta = select(Llamada).where({"saliente": salida, "entrante": entrada,
                                      None: or_(salida, entrada)}[sentido])
    if estado:
        consulta = consulta.where(Llamada.estado == estado)
    if desde:
        consulta = consulta.where(Llamada.inicio >= int(desde.timestamp()*1_000_000))
    if hasta:
        consulta = consulta.where(Llamada.inicio < int(hasta.timestamp()*1_000_000))
    filas = db.scalars(consulta.order_by(Llamada.inicio.desc(), Llamada.uuid).offset(inicio).limit(limite))
    return [vista(fila, numero) for fila in filas]
