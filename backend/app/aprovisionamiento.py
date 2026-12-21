"""Servicio HTTPS exclusivo para perfiles de equipos previamente autorizados."""
import json
import os
import re
import secrets
from typing import Annotated
from xml.etree.ElementTree import Element, SubElement, tostring

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy.orm import Session

from .bloques import corto
from .ajustes import configuracion
from .database import Dispositivo, TextosTelefono, session
from .schemas import Mac
from .telefonia import cuentas, dominio_sip

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
TECLAS = {"7821": 2, "8845": 5, "8851": 5}


def autorizar(mac, credencial):
    try:
        lista = json.loads(os.getenv("MPP_EQUIPOS") or "{}")
    except ValueError:
        raise HTTPException(503, "Revisar configuración MPP") from None
    ficha = lista.get(mac) if isinstance(lista, dict) else None
    token = ficha.get("token") if isinstance(ficha, dict) else None
    if (not isinstance(token, str) or not re.fullmatch("[a-f0-9]{64}", token)
            or credencial.username.upper() != mac
            or not secrets.compare_digest(credencial.password, token)):
        raise HTTPException(403)
    return ficha


def perfil_mpp(equipo, numero, clave, dominio, pantalla, botones):
    raiz = Element("flat-profile")
    def parametro(nombre, valor):
        SubElement(raiz, nombre, ua="na").text = valor

    usuario = equipo.mac.lower()
    for nombre, valor in {
        "Line_Enable_1_": "Yes", "Register_1_": "Yes", "Proxy_1_": dominio,
        "User_ID_1_": usuario, "Use_Auth_ID_1_": "Yes", "Auth_ID_1_": usuario,
        "Password_1_": clave, "Display_Name_1_": pantalla or corto(numero),
        "Extension_1_": "1", "Short_Name_1_": pantalla or corto(numero),
    }.items():
        parametro(nombre, valor)
    for b in botones:
        if (b.funcion != "marcacion_rapida" or not 2 <= b.posicion <= TECLAS[equipo.modelo]
                or re.search(r"[;$@=,\x00-\x1f]", b.etiqueta)):
            raise HTTPException(409, "Botón no admitido por la plantilla MPP")
        parametro(f"Extension_{b.posicion}_", "Disabled")
        parametro(f"Extended_Function_{b.posicion}_", f"fnc=sd;ext={b.destino}@$PROXY;nme={b.etiqueta}")
    return tostring(raiz, encoding="utf-8", xml_declaration=True)


@app.get("/mpp/{mac}.xml")
def descargar(mac: Mac, request: Request,
              credencial: Annotated[HTTPBasicCredentials, Depends(HTTPBasic())],
              db: Annotated[Session, Depends(session)]):
    """Entrega exclusivamente la línea activa de la MAC autenticada y aprobada."""
    if request.scope.get("scheme") != "https":
        raise HTTPException(403)
    ficha = autorizar(mac, credencial)
    equipo = db.get(Dispositivo, mac)
    if (not equipo or equipo.fabricante.title() != "Cisco" or equipo.modelo not in TECLAS
            or ficha.get("modelo") != equipo.modelo or ficha.get("edicion") != "MPP"):
        raise HTTPException(409, "Equipo sin plantilla MPP aprobada")
    ajustes = configuracion(mac, db)
    if not ajustes.firmware_manual or ajustes.firmware_manual != ficha.get("firmware"):
        raise HTTPException(409, "Verificá el firmware antes de aprovisionar")
    cuenta = dict(cuentas(db)).get(mac.lower())
    if not cuenta or secrets.compare_digest(cuenta[1], credencial.password):
        raise HTTPException(409, "Se requiere una cuenta SIP activa con clave independiente")
    textos = db.get(TextosTelefono, mac)
    xml = perfil_mpp(equipo, *cuenta, dominio_sip(), textos.pantalla if textos else "", ajustes.botones)
    return Response(xml, media_type="application/xml", headers={"Cache-Control": "private, no-store"})
