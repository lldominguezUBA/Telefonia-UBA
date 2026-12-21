import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import parse_qs
from xml.etree.ElementTree import Element, SubElement, tostring

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPBasic
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from .schemas import AltaModelo
from sqlalchemy.orm import Session

from . import maniobras
from .bloques import completo, corto
from .rutas import ConsultaEntrada, entrada, ConsultaRuta, ResultadoRuta, resolver
from .database import Modelo, Dispositivo, Interno, session

router = APIRouter()
MODELOS = {
    "Alcatel": {"4018": "Verificar Extended Edition y modo SIP",
                "4038": "Verificar Extended Edition y modo SIP"},
    "Cisco": {"7821": "Verificar firmware MPP", "8845": "Verificar firmware MPP",
              "8851": "Verificar firmware MPP", "9841": "Validar PhoneOS con FreeSWITCH",
              "9861": "Validar PhoneOS con FreeSWITCH"},
}


@router.get("/modelos")
def modelos(db: Session = Depends(session)):
    """Lista modelos previstos y requisitos pendientes de comprobación."""
    catalogo = {marca: opciones.copy() for marca, opciones in MODELOS.items()}
    for fila in db.scalars(select(Modelo).order_by(Modelo.fabricante, Modelo.modelo)):
        catalogo.setdefault(fila.fabricante, {})[fila.modelo] = fila.requisitos
    return catalogo


@router.post("/modelos", status_code=201, response_model=AltaModelo)
def crear_modelo(datos: AltaModelo, db: Session = Depends(session)):
    """Incorpora un modelo al catálogo SIP sin certificar edición ni firmware."""
    datos.fabricante = datos.fabricante.title()
    datos.modelo = datos.modelo.upper()
    if datos.modelo in MODELOS.get(datos.fabricante, {}):
        raise HTTPException(409, "Modelo incluido en el catálogo inicial")
    db.add(Modelo(**datos.model_dump()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Modelo ya registrado") from None
    return datos


def cuentas(db):
    try:
        archivo = os.getenv("SIP_CLAVES_ARCHIVO")
        contenido = Path(archivo).read_text() if archivo else os.getenv("SIP_CLAVES") or "{}"
        claves = json.loads(contenido)
    except (ValueError, OSError):
        raise HTTPException(503, "Configuración SIP inválida") from None
    if not isinstance(claves, dict):
        raise HTTPException(503, "Configuración SIP inválida")
    consulta = (select(Dispositivo).join(Interno).where(Interno.activo.is_(True), Dispositivo.mac.in_(list(claves)))
                .order_by(Dispositivo.mac))
    for equipo in db.scalars(consulta):
        clave = claves.get(equipo.mac)
        if (re.fullmatch("[A-F0-9]{12}", equipo.mac)
                and isinstance(clave, str) and re.fullmatch("[a-f0-9]{64}", clave)):
            yield equipo.mac.lower(), (equipo.interno, clave)


def directorio(doc, dominio, usuario, cuenta):
    if not cuenta:
        SubElement(SubElement(doc, "section", name="result"), "result", status="not found")
        return
    numero, clave = cuenta
    domain = SubElement(SubElement(doc, "section", name="directory"), "domain", name=dominio)
    user = SubElement(domain, "user", id=usuario)
    SubElement(SubElement(user, "params"), "param", name="password", value=clave)
    variables = SubElement(user, "variables")
    for nombre, valor in [("user_context", "uba"), ("effective_caller_id_number", numero)]:
        SubElement(variables, "variable", name=nombre, value=valor)


def dominio_sip():
    dominio = os.getenv("SIP_DOMINIO", "")
    if not re.fullmatch("[A-Za-z0-9.-]+", dominio):
        raise HTTPException(503, "Dominio SIP sin configurar")
    return dominio


@router.post("/rutas/simular", response_model=ResultadoRuta)
def simular(datos: ConsultaRuta, db: Session = Depends(session)):
    """Evalúa la ruta por MAC sin cursar llamadas ni comprobar registros SIP."""
    dominio = dominio_sip()
    return resolver(db, datos.mac.lower(), datos.destino, dict(cuentas(db)), dominio).resultado


@router.post("/rutas/simular-entrada", response_model=ResultadoRuta)
def simular_entrada(datos: ConsultaEntrada, db: Session = Depends(session)):
    """Evalúa una entrada de troncal sin originar llamadas ni devolver secretos."""
    return entrada(db, datos.troncal, datos.origen, datos.destino,
                   dict(cuentas(db)), dominio_sip()).resultado


def dialplan(db, doc, campos, usuarios, dominio):
    contexto = campos.get("Caller-Context", "")
    extension = SubElement(SubElement(SubElement(doc, "section", name="dialplan"),
                                      "context", name=contexto), "extension", name="uba")
    condicion = SubElement(extension, "condition")
    origen = campos.get("variable_sip_auth_username")
    destino = campos.get("Caller-Destination-Number", "")
    if contexto == "uba_fallo":
        return maniobras.fallo(db, condicion, campos, destino, usuarios, dominio)
    if contexto == "uba_teclas":
        return maniobras.transferir(db, condicion, campos, destino, usuarios, dominio)
    if contexto == "uba_directa":
        return maniobras.directa(db, condicion, destino, usuarios, dominio)
    destino = completo(destino)
    ruta = None
    if (contexto == "uba" and campos.get("variable_sip_authorized") == "true"
            and campos.get("variable_sip_auth_realm") == dominio and origen in usuarios):
        if destino == "*43" and os.getenv("SIP_ECO_LAB") == "1":
            SubElement(condicion, "action", application="answer")
            SubElement(condicion, "action", application="echo")
            return
        if destino == "*8":
            return maniobras.captura(db, condicion, origen, usuarios)
        ruta = resolver(db, origen, destino, usuarios, dominio)
        if ruta.puente:
            SubElement(condicion, "action", application="set",
                       data="effective_caller_id_number=" + (corto(usuarios[origen][0])
                             if ruta.resultado.tipo == "interno" else usuarios[origen][0]))
    elif contexto == "uba_entrada":
        ruta = entrada(db, campos.get("variable_sip_gateway_name"),
                       campos.get("Caller-Caller-ID-Number", ""), destino, usuarios, dominio)
        if destino.startswith("+5411"):
            destino = destino[5:]
    if ruta:
        resultado = ruta.resultado
        troncal = campos.get("variable_sip_gateway_name") if contexto == "uba_entrada" else resultado.troncal
        valores = {"origen": resultado.origen, "destino": destino, "motivo": resultado.motivo,
                   "entrada": "1" if contexto == "uba_entrada" else "0", "troncal": troncal}
        for nombre, valor in valores.items():
            if valor and re.fullmatch(r"[+A-Za-z0-9_-]{1,80}", valor):
                SubElement(condicion, "action", application="set", data=f"uba_{nombre}={valor}")
    maniobras.puente(db, condicion, ruta, destino, contexto == "uba")


async def formulario(request: Request, auth=Depends(HTTPBasic())):
    token = os.getenv("FS_TOKEN")
    if not token or auth.username != "fs" or not secrets.compare_digest(auth.password, token):
        raise HTTPException(403)
    datos = parse_qs((await request.body()).decode("utf8", errors="replace"))
    return {k: v[0] for k, v in datos.items()}


@router.post("/freeswitch/xml", response_class=Response)
def xml(campos: dict = Depends(formulario), db: Session = Depends(session)):
    """Atiende consultas privadas de directorio y dialplan de mod_xml_curl."""
    dominio = dominio_sip()
    doc = Element("document", type="freeswitch/xml")
    usuarios = dict(cuentas(db))
    if campos.get("section") == "directory":
        usuario = campos.get("user", "")
        valido = campos.get("domain", campos.get("key_value")) == dominio
        directorio(doc, dominio, usuario, usuarios.get(usuario) if valido else None)
    elif campos.get("section") == "dialplan":
        dialplan(db, doc, campos, usuarios, dominio)
    else:
        raise HTTPException(400)
    return Response(tostring(doc), media_type="application/xml", headers={"Cache-Control": "no-store"})
