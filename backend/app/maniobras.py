"""Acciones XML privadas del plan de marcación UBA."""
import re
from uuid import UUID
from xml.etree.ElementTree import SubElement

from sqlalchemy import select

from .bloques import completo
from .database import Desvio, GrupoCaptura, MiembroCaptura, PerfilTelefono, Transferencia
from .monitoreo import canales, interno
from .rutas import contactos, sin_desviar

FALLOS = {"USER_BUSY": "ocupado", "NO_ANSWER": "sin_respuesta",
          "NO_USER_RESPONSE": "sin_respuesta", "ALLOTTED_TIMEOUT": "sin_respuesta",
          "USER_NOT_REGISTERED": "sin_respuesta", "SUBSCRIBER_ABSENT": "sin_respuesta"}


def accion(xml, app, data):
    SubElement(xml, "action", application=app, data=data)


def rechazar(xml):
    accion(xml, "hangup", "CALL_REJECTED")


def captura(db, xml, usuario, usuarios):
    numero = usuarios[usuario][0]
    miembro = db.get(MiembroCaptura, numero)
    if not miembro or not db.get(GrupoCaptura, (miembro.sede, miembro.codigo)).activo:
        return rechazar(xml)
    grupo = set(db.scalars(select(MiembroCaptura.numero).where(
        MiembroCaptura.sede == miembro.sede, MiembroCaptura.codigo == miembro.codigo)))
    grupo.discard(numero)
    equipos = {u.upper(): n for u, (n, _) in usuarios.items() if n in grupo}
    filas = canales() or []
    objetivos = {f["call_uuid"] for f in filas if f["direction"] == "outbound"
                 and f["callstate"] in ("RINGING", "EARLY") and interno(f, equipos)}
    for f in filas:
        if (f["uuid"] not in objetivos or f["direction"] != "inbound" or f["call_created_epoch"]
                or f["callstate"] not in ("RINGING", "EARLY") or f["context"] not in ("uba", "uba_entrada")):
            continue
        if f["context"] == "uba_entrada":
            perfil = db.get(PerfilTelefono, usuario.upper())
            if not perfil or perfil.nivel not in ("nacional", "internacional"):
                continue
        accion(xml, "set", "intercept_unanswered_only=true")
        accion(xml, "set", "intercept_unbridged_only=true")
        accion(xml, "intercept", str(UUID(f["uuid"])))
        return
    rechazar(xml)


def puente(db, xml, ruta, destino, local):
    if not ruta or not ruta.puente:
        return rechazar(xml)
    if ruta.resultado.tipo == "interno" and local:
        for tecla, modo in [(1, "directa"), (2, "atendida")]:
            accion(xml, "bind_meta_app", f"{tecla} ab s execute_extension::{modo} XML uba_teclas")
    desvio = db.get(Desvio, destino) if ruta.resultado.tipo in ("interno", "entrada") else None
    condicional = desvio and not desvio.siempre and ruta.resultado.motivo != "secretaria"
    if condicional:
        accion(xml, "set", "continue_on_fail=" + ",".join(FALLOS))
        accion(xml, "set", "hangup_after_bridge=true")
        accion(xml, "set", f"call_timeout={desvio.segundos}")
    accion(xml, "bridge", ruta.puente)
    if condicional:
        accion(xml, "execute_extension", destino + "_${originate_disposition} XML uba_fallo")


def fallo(db, xml, campos, destino, usuarios, dominio):
    numero, _, causa = destino.partition("_")
    if not re.fullmatch("[0-9]{8}", numero) or causa not in FALLOS:
        return rechazar(xml)
    politica = db.get(Desvio, numero)
    objetivo = getattr(politica, FALLOS[causa], None)
    origen = campos.get("variable_uba_origen")
    if not objetivo or not origen or objetivo == origen:
        return rechazar(xml)
    permitidos = None
    if campos.get("variable_uba_entrada") == "1":
        permitidos = set(db.scalars(select(PerfilTelefono.mac).where(
            PerfilTelefono.nivel.in_(["nacional", "internacional"]))))
    ruta = sin_desviar(db, origen, objetivo, usuarios, dominio, "interno", permitidos)
    if not ruta.puente:
        return rechazar(xml)
    accion(xml, "set", "uba_motivo=desvio_" + FALLOS[causa])
    accion(xml, "unset", "call_timeout")
    accion(xml, "bridge", ruta.puente)


def transferir(db, xml, campos, destino, usuarios, dominio):
    canal = campos.get("Channel-Name") or campos.get("Caller-Channel-Name", "")
    m = re.match(r"^sofia/internal/([a-fA-F0-9]{12})@", canal)
    cuenta = m[1].lower() if m else None
    modo, _, numero = destino.partition("_")
    if cuenta not in usuarios or modo not in ("directa", "atendida"):
        return accion(xml, "log", "NOTICE Transferencia no autorizada")
    origen = usuarios[cuenta][0]
    permiso = db.get(Transferencia, origen)
    if not permiso or not getattr(permiso, modo):
        return accion(xml, "log", "NOTICE Transferencia deshabilitada")
    if destino == modo:
        accion(xml, "unset", "uba_digitos")
        accion(xml, "read", "5 5 silence_stream://250 uba_digitos 10000 #")
        accion(xml, "execute_extension", modo + "_${uba_digitos} XML uba_teclas")
        return
    numero = completo(numero)
    if not re.fullmatch("[0-9]{8}", numero) or numero == origen:
        return accion(xml, "log", "NOTICE Destino de transferencia invalido")
    ruta = contactos(db, origen, numero, usuarios, dominio, "interno")
    if not ruta.puente:
        return accion(xml, "log", "NOTICE Destino de transferencia no disponible")
    if modo == "atendida":
        accion(xml, "att_xfer", ruta.puente)
    else:
        accion(xml, "transfer", f"-bleg {origen}_{numero} XML uba_directa")


def directa(db, xml, destino, usuarios, dominio):
    if not re.fullmatch("[0-9]{8}_[0-9]{8}", destino):
        return rechazar(xml)
    origen, numero = destino.split("_")
    permiso = db.get(Transferencia, origen)
    if not permiso or not permiso.directa:
        return rechazar(xml)
    ruta = contactos(db, origen, numero, usuarios, dominio, "interno")
    if not ruta.puente:
        return rechazar(xml)
    accion(xml, "bridge", ruta.puente)
