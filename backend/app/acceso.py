"""Autorización administrativa. Las credenciales se generan con 256 bits aleatorios."""
from hashlib import sha256
import secrets
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import Field, model_validator
from sqlalchemy import event, func, inspect, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .bloques import completo, BLOQUES, SEDES, SEDE_POR_BLOQUE, bloque
from .database import Auditoria, Dispositivo, Usuario, session, IdentidadMicrosoft, SesionWeb, Intento
from .schemas import Datos, Mac, normalizar_mac

router = APIRouter(tags=["Administración"])
DB = Annotated[Session, Depends(session)]
Nombre = Annotated[str, Field(max_length=64, pattern=r"^([a-zA-Z0-9_.-]+|[a-z0-9_.+-]+@([a-z0-9-]+\.)*uba\.ar)$")]
Rol = Literal["superadmin", "admin_sede", "tecnico", "operador", "auditor", "usuario"]
basic = HTTPBasic(scheme_name="Administracion", realm="Telefonia UBA", auto_error=False)


class Cuenta(Datos):
    rol: Rol
    sedes: list[str] = Field(default_factory=list)
    bloques: list[str] = Field(default_factory=list)
    mac: Mac | None = None
    activo: bool = True

    @model_validator(mode="after")
    def validar(self):
        if self.rol == "tecnico":
            self.rol = "admin_sede"
        local = self.rol in ("admin_sede", "tecnico", "operador", "usuario")
        if local != bool(self.sedes) or not set(self.sedes) <= SEDES.keys():
            raise ValueError("Indicá sedes válidas solo para roles locales")
        if any(SEDE_POR_BLOQUE.get(b) not in self.sedes for b in self.bloques):
            raise ValueError("Los bloques deben pertenecer a las sedes elegidas")
        if (self.rol == "usuario") != bool(self.mac):
            raise ValueError("Solo el usuario final requiere una MAC")
        return self


class Alta(Cuenta):
    nombre: Nombre


def publicar(u):
    return dict(nombre=u.nombre, rol="admin_sede" if u.rol == "tecnico" else u.rol, activo=u.activo, sedes=u.sedes,
                bloques=u.bloques, mac=u.mac)


def generar(u):
    clave = secrets.token_hex(32)
    u.resumen = sha256(clave.encode()).hexdigest()
    return clave


def iniciar_admin(db, nombre="admin"):
    if db.scalar(select(Usuario.nombre).limit(1)):
        raise ValueError("Ya hay cuentas administrativas")
    admin = Usuario(nombre=nombre, **Cuenta(rol="superadmin").model_dump())
    clave = generar(admin)
    db.info["auditar"] = ("consola", "ALTA", "/usuarios")
    db.add(admin)
    db.commit()
    db.info.pop("auditar", None)
    return clave


@event.listens_for(Session, "before_flush")
def registrar(db, contexto, instancias):
    if "auditar" not in db.info:
        return
    cambios = []
    for obj in [*db.new, *db.dirty, *db.deleted]:
        if isinstance(obj, (Auditoria, SesionWeb, Intento)):
            continue
        estado = inspect(obj)
        accion = "alta" if obj in db.new else "baja" if obj in db.deleted else "edicion"
        item = dict(tabla=obj.__tablename__, accion=accion,
                    id=[getattr(obj, c.key) for c in estado.mapper.primary_key], campos={})
        for col in estado.mapper.column_attrs:
            historial = estado.attrs[col.key].history
            if accion == "edicion" and not historial.has_changes():
                continue
            if col.key == "resumen":
                item["credencial_modificada"] = True
                continue
            valor = getattr(obj, col.key)
            anterior = historial.deleted[0] if historial.deleted else None
            item["campos"][col.key] = dict(antes=valor if accion == "baja" else anterior,
                                            despues=None if accion == "baja" else valor)
        if item["campos"] or item.get("credencial_modificada"):
            cambios.append(item)
    if cambios:
        actor, metodo, ruta = db.info["auditar"]
        db.add(Auditoria(usuario=actor, fecha=int(time.time()), accion=metodo,
                         recurso=ruta, registros=cambios))


def permitido(u, numero):
    if u.rol in ("superadmin", "auditor"):
        return True
    fila = bloque(numero) if numero else None
    return bool(fila and SEDE_POR_BLOQUE[fila["inicio"]] in u.sedes
                and (not u.bloques or fila["inicio"] in u.bloques))


def validar_destino(db, numero):
    if not permitido(db.info["actor"], numero):
        raise HTTPException(403, "Interno fuera de alcance")


def rangos(db):
    return [b for b in BLOQUES if permitido(db.info["actor"], b["inicio"])]


def filtrar(db, consulta, campo):
    if db.info["actor"].rol in ("superadmin", "auditor"):
        return consulta
    condiciones = [campo.between(b["inicio"], b["fin"]) for b in rangos(db)]
    return consulta.where(func.length(campo) == 8, or_(False, *condiciones))


LECTURA = {"/monitoreo/sedes", "/sedes/{sede}/monitoreo", "/sedes", "/bloques", "/internos", "/internos/{numero}", "/sedes/{sede}/internos",
           "/dispositivos", "/dispositivos/{mac}", "/dispositivos/{mac}/perfil", "/modelos",
           "/telefonos/{mac}", "/telefonos/{mac}/estado", "/telefonos/{mac}/configuracion", "/estados"}
CONSULTA_SEDE = {"/monitoreo/sedes", "/sedes", "/bloques", "/internos",
                 "/internos/{numero}", "/sedes/{sede}/internos", "/dispositivos",
                 "/dispositivos/{mac}", "/telefonos/{mac}", "/telefonos/{mac}/estado",
                 "/estados"}


def autorizado(u, ruta, metodo):
    if u.rol == "superadmin" or ruta in ("/yo", "/auth/salir"):
        return True
    if u.rol in ("admin_sede", "tecnico"):
        return metodo == "GET" and ruta in CONSULTA_SEDE
    if ruta in {"/internos/{numero}/desvios", "/internos/{numero}/transferencias",
                "/sedes/{sede}/capturas", "/sedes/{sede}/capturas/{codigo}"}:
        return metodo == "GET" and u.rol == "auditor"
    if ruta == "/internos/{numero}/llamadas":
        return metodo == "GET" and u.rol == "auditor"
    if u.rol == "auditor":
        return metodo == "GET" and ruta in LECTURA | {
            "/auditoria", "/troncales", "/troncales/{gateway}", "/secretarias", "/secretarias/{jefe}"}
    if u.rol == "usuario":
        return (ruta == "/monitoreo/sedes" and metodo == "GET"
                or ruta == "/telefonos/{mac}/configuracion" and metodo in ("GET", "PATCH")
                or ruta in ("/telefonos/{mac}", "/telefonos/{mac}/estado") and metodo == "GET")
    return u.rol == "operador" and metodo == "GET" and ruta in LECTURA


def proteger(request: Request, response: Response, db: DB,
             cred: Annotated[HTTPBasicCredentials | None, Depends(basic)]):
    ruta = request.scope["route"].path
    if ruta in ("/salud", "/freeswitch/xml", "/freeswitch/cdr"):
        return
    if ruta in ("/", "/telefonos/alta", "/auth/microsoft", "/auth/microsoft/callback"):
        return
    origen = request.headers.get("origin")
    if (request.headers.get("sec-fetch-site") == "cross-site"
            or origen and origen != str(request.base_url).rstrip("/")):
        raise HTTPException(403, "Origen no autorizado")
    if ruta in ("/auth/sesion", "/auth/laboratorio"):
        return
    if cred:
        u = db.get(Usuario, cred.username) if len(cred.username) <= 64 else None
        if (not u or not u.activo or db.get(IdentidadMicrosoft, u.nombre) or
                not secrets.compare_digest(sha256(cred.password.encode()).hexdigest(), u.resumen)):
            raise HTTPException(401, "Credencial inválida", headers={"WWW-Authenticate": 'Basic realm="Telefonia UBA"'})
    else:
        u = desde_cookie(request, db)
        if not u and request.headers.get("x-uba"):
            raise HTTPException(401, "Sesión vencida")
        if not u:
            raise HTTPException(401, "Credencial inválida", headers={"WWW-Authenticate": 'Basic realm="Telefonia UBA"'})
        if request.method != "GET" and request.headers.get("x-uba") != "1":
            raise HTTPException(403, "Falta encabezado de sesión")
    response.headers["Cache-Control"] = "private, no-store"
    if not autorizado(u, ruta, request.method):
        raise HTTPException(403, "Operación no permitida")
    db.info["actor"] = u
    if request.method != "GET":
        db.info["auditar"] = (u.nombre, request.method, ruta)
    params = request.path_params
    if u.rol in ("superadmin", "auditor"):
        return
    if "sede" in params and params["sede"] not in u.sedes:
        raise HTTPException(403, "Sede fuera de alcance")
    if "numero" in params:
        validar_destino(db, completo(params["numero"]))
    if "mac" in params:
        try:
            mac = normalizar_mac(params["mac"])
        except ValueError:
            raise HTTPException(422, "MAC inválida") from None
        equipo = db.get(Dispositivo, mac, with_for_update=request.method != "GET")
        if not equipo or not permitido(u, equipo.interno) or (u.rol == "usuario" and mac != u.mac):
            raise HTTPException(404, "Equipo inexistente o fuera de alcance")


@router.get("/yo")
def yo(db: DB):
    """Devuelve la identidad y el alcance de la cuenta autenticada."""
    return publicar(db.info["actor"])


@router.get("/usuarios")
def listar(db: DB):
    """Lista usuarios sin exponer credenciales."""
    return [publicar(u) for u in db.scalars(select(Usuario).order_by(Usuario.nombre))]


def verificar_equipo(db, datos):
    if datos.mac:
        equipo = db.get(Dispositivo, datos.mac)
        if not equipo or not permitido(datos, equipo.interno):
            raise HTTPException(422, "MAC inexistente o fuera del alcance indicado")


@router.post("/usuarios", status_code=201)
def crear(datos: Alta, db: DB):
    """Crea una cuenta y entrega su credencial aleatoria una sola vez."""
    verificar_equipo(db, datos)
    u = Usuario(**datos.model_dump())
    clave = generar(u)
    db.add(u)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Cuenta existente o dispositivo inexistente") from None
    return dict(**publicar(u), clave=clave)


def obtener(db, nombre):
    u = db.get(Usuario, nombre)
    if not u:
        raise HTTPException(404, "Cuenta inexistente")
    return u


@router.put("/usuarios/{nombre}")
def editar(nombre: Nombre, datos: Cuenta, db: DB):
    """Reemplaza rol y alcance. Usá activo=false para revocar acceso."""
    if db.info["actor"].nombre == nombre:
        raise HTTPException(409, "No podés modificar tu propio rol o estado")
    verificar_equipo(db, datos)
    u = obtener(db, nombre)
    revocar(db, nombre)
    for campo, valor in datos.model_dump().items():
        setattr(u, campo, valor)
    db.commit()
    return publicar(u)


@router.post("/usuarios/{nombre}/rotar")
def rotar(nombre: Nombre, db: DB):
    """Invalida la credencial anterior y devuelve la nueva una sola vez."""
    u = obtener(db, nombre)
    clave = generar(u)
    db.commit()
    return dict(nombre=nombre, clave=clave)


@router.get("/auditoria")
def historial(db: DB, usuario: Nombre | None = None, inicio: int = Query(0, ge=0),
              limite: int = Query(50, ge=1, le=200)):
    """Historial de cambios confirmados, del más reciente al más antiguo. Fecha Unix UTC."""
    consulta = select(Auditoria)
    if usuario:
        consulta = consulta.where(Auditoria.usuario == usuario)
    return db.scalars(consulta.order_by(Auditoria.id.desc()).offset(inicio).limit(limite)).all()


def revocar(db, nombre):
    db.execute(SesionWeb.__table__.delete().where(SesionWeb.nombre == nombre))


def huella(valor):
    return sha256(valor.encode()).hexdigest()


def desde_cookie(request, db):
    valor = request.cookies.get("__Host-uba")
    if not valor:
        return None
    sesion = db.get(SesionWeb, huella(valor))
    if sesion and sesion.vence > time.time():
        usuario = db.get(Usuario, sesion.nombre)
        if usuario and usuario.activo:
            return usuario
