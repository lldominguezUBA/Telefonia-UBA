"""Acceso institucional de un único directorio Entra ID."""
import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import msal
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from requests import RequestException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool
from urllib.parse import parse_qs

from .acceso import Alta, crear, DB, Nombre, desde_cookie, huella, obtener, publicar, revocar
from .database import Usuario, IdentidadMicrosoft, Intento, SesionWeb

WEB = Path(__file__).with_name("web")
router = APIRouter(tags=["Acceso institucional"])
COOKIE = "__Host-uba-flujo"
CABECERAS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def configuracion():
    try:
        valores = os.environ
        archivo = os.getenv("ENTRA_ARCHIVO")
        if archivo and Path(archivo).exists():
            ruta = Path(archivo)
            if ruta.is_symlink() or ruta.stat().st_mode & 0o077 or ruta.stat().st_uid != os.getuid():
                return None
            valores = json.loads(ruta.read_text())
        tenant = str(UUID(valores["ENTRA_TENANT_ID"]))
        cliente = str(UUID(valores["ENTRA_CLIENT_ID"]))
        secreto = valores["ENTRA_CLIENT_SECRET"]
        uri = valores["ENTRA_REDIRECT_URI"]
        url = urlsplit(uri)
        local = (archivo and os.getenv("UBA_ACCESO_LOCAL") == "1"
                 and uri == f"http://localhost:{url.port}/auth/microsoft/callback")
        if (isinstance(secreto, str) and secreto and (url.scheme == "https" or local)
                and url.hostname and url.username is None
                and url.path == "/auth/microsoft/callback" and not url.query and not url.fragment):
            return tenant, cliente, secreto, uri
    except (KeyError, ValueError, TypeError, OSError, AttributeError):
        pass
    return None


def aplicacion(config):
    tenant, cliente, secreto, _ = config
    return msal.ConfidentialClientApplication(
        cliente, authority=f"https://login.microsoftonline.com/{tenant}",
        client_credential=secreto, exclude_scopes=["offline_access"], timeout=10)


@router.get("/", include_in_schema=False)
def inicio():
    return FileResponse(WEB / "index.html", headers={**CABECERAS,
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"})


@router.get("/auth/sesion")
def sesion(request: Request, response: Response, db: DB):
    """Estado del acceso web y permisos vigentes."""
    response.headers.update(CABECERAS)
    u = desde_cookie(request, db)
    return {"usuario": publicar(u) if u else None, "configurado": bool(configuracion()), "laboratorio": laboratorio(request)}


def volver(error=False):
    r = RedirectResponse("/?error=acceso" if error else "/", 303, headers=CABECERAS)
    r.delete_cookie(COOKIE, secure=True, httponly=True, samesite="none")
    return r


@router.get("/auth/microsoft")
def iniciar(request: Request, db: DB):
    """Inicia el flujo de código con PKCE y respuesta por POST."""
    config = configuracion()
    if not config or str(request.base_url) + "auth/microsoft/callback" != config[3]:
        return volver(True)
    try:
        flujo = aplicacion(config).initiate_auth_code_flow(
            [], redirect_uri=config[3], response_mode="form_post")
    except (ValueError, RequestException):
        return volver(True)
    ahora = int(time.time())
    for tabla in (Intento, SesionWeb):
        db.execute(delete(tabla).where(tabla.vence <= ahora))
    valor = secrets.token_urlsafe(32)
    db.add(Intento(resumen=huella(valor), flujo=flujo, vence=ahora + 600))
    db.commit()
    r = RedirectResponse(flujo["auth_uri"], 303, headers=CABECERAS)
    r.set_cookie(COOKIE, valor, 600, secure=True, httponly=True, samesite="none")
    return r


@router.post("/auth/microsoft/callback")
async def callback(request: Request, db: DB):
    """Canjea el código una sola vez sin guardar los tokens de Microsoft."""
    if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        return volver(True)
    cuerpo = bytearray()
    async for parte in request.stream():
        cuerpo.extend(parte)
        if len(cuerpo) > 32768:
            return volver(True)
    try:
        campos = parse_qs(cuerpo.decode(), max_num_fields=30)
    except ValueError:
        return volver(True)
    return await run_in_threadpool(completar, request, db, {k: v[0] for k, v in campos.items()})


def completar(request, db, campos):
    config = configuracion()
    valor = request.cookies.get(COOKIE)
    if (not config or not valor or not campos.get("code")
            or str(request.base_url) + "auth/microsoft/callback" != config[3]):
        return volver(True)
    flujo = db.scalar(delete(Intento).where(Intento.resumen == huella(valor),
                      Intento.vence > int(time.time())).returning(Intento.flujo))
    db.commit()
    if not flujo or flujo["state"] != campos.get("state"):
        return volver(True)
    try:
        resultado = aplicacion(config).acquire_token_by_auth_code_flow(flujo, campos)
        claims = resultado.get("id_token_claims") or {}
        if claims.get("tid") != config[0] or claims.get("aud") != config[1]:
            return volver(True)
        oid = str(UUID(str(claims.get("oid"))))
    except (ValueError, RequestException, RuntimeError):
        return volver(True)
    identidad = db.scalar(select(IdentidadMicrosoft).filter_by(
        tenant=config[0], oid=oid).with_for_update())
    if not identidad or not obtener(db, identidad.nombre).activo:
        return volver(True)
    return abrir(db, identidad.nombre)


def abrir(db, nombre):
    clave = secrets.token_urlsafe(32)
    db.add(SesionWeb(resumen=huella(clave), nombre=nombre,
                     vence=int(time.time()) + 28800))
    db.commit()
    r = volver()
    r.set_cookie("__Host-uba", clave, 28800, secure=True, httponly=True, samesite="lax")
    return r


@router.post("/auth/salir")
def salir(request: Request, response: Response, db: DB):
    """Cierra la sesión de Telefonía en este navegador."""
    db.execute(delete(SesionWeb).where(
        SesionWeb.resumen == huella(request.cookies.get("__Host-uba", ""))))
    db.commit()
    response.delete_cookie("__Host-uba", secure=True, httponly=True)
    return {"ok": True}


class Vinculo(BaseModel):
    oid: UUID


@router.put("/usuarios/{nombre}/microsoft")
def vincular(nombre: Nombre, datos: Vinculo, db: DB):
    """Superadmin vincula una cuenta local al ID de objeto del directorio."""
    obtener(db, nombre)
    config = configuracion()
    if not config:
        raise HTTPException(503, "Falta configurar Microsoft Entra")
    if db.info["actor"].nombre == nombre:
        raise HTTPException(409, "Otro administrador debe gestionar tu vínculo")
    db.merge(IdentidadMicrosoft(nombre=nombre, tenant=config[0], oid=str(datos.oid)))
    try:
        revocar(db, nombre)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Identidad ya asignada") from None
    return datos


@router.get("/accesos")
def accesos(db: DB):
    """Lista cuentas y vínculos de Entra para el administrador general."""
    consulta = select(Usuario, IdentidadMicrosoft).outerjoin(IdentidadMicrosoft).order_by(Usuario.nombre)
    return [dict(**publicar(u), oid=i.oid if i else None) for u, i in db.execute(consulta)]


@router.post("/accesos", status_code=201)
def preparar(datos: Alta, db: DB):
    """Prepara una cuenta institucional sin emitir una clave local al navegador."""
    if "@" not in datos.nombre:
        raise HTTPException(422, "Ingresá un correo institucional de la UBA")
    resultado = crear(datos, db)
    resultado.pop("clave")
    return resultado

def laboratorio(request):
    return (os.getenv("UBA_ACCESO_LOCAL") == "1" and not configuracion() and not (os.getenv("ENTRA_ARCHIVO") and Path(os.environ["ENTRA_ARCHIVO"]).exists())
            and request.url.hostname in ("localhost", "127.0.0.1")
            and request.client and request.client.host in ("127.0.0.1", "::1"))


class AccesoLocal(BaseModel):
    nombre: Nombre
    clave: str


@router.post("/auth/laboratorio")
def local(datos: AccesoLocal, request: Request, db: DB):
    """Prueba local explícita sin Microsoft, solo en el equipo de laboratorio."""
    if not laboratorio(request) or request.headers.get("x-uba") != "1":
        raise HTTPException(403, "Acceso de laboratorio deshabilitado")
    u = db.get(Usuario, datos.nombre)
    if (not u or not u.activo or db.get(IdentidadMicrosoft, u.nombre)
            or not secrets.compare_digest(huella(datos.clave), u.resumen)):
        raise HTTPException(401, "Cuenta o clave de laboratorio inválida")
    return abrir(db, u.nombre)
