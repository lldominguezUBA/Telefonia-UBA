from fastapi.staticfiles import StaticFiles
from .web_uba import router as web, WEB
import asyncio
import os
from contextlib import asynccontextmanager, suppress
from .presencia import monitor, router as presencia
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .acceso import proteger, filtrar, rangos, validar_destino, router as acceso
from .telefonia import router
from .historial import router as historial
from .funciones import router as funciones
from .monitoreo import router as monitoreo
from .secretarias import router as secretarias
from .ajustes import router as ajustes
from .telefonos import router as telefonos
from .bloques import BLOQUES, SEDES, sede_de
from .database import PerfilTelefono, Troncal, Base, Dispositivo, Interno, engine, session
from .schemas import Identificador, InternoConSede, Perfil, AltaTroncal, DatosTroncal, Gateway, AltaDispositivo, AltaInterno, DatosDispositivo, DatosInterno, Mac, Numero


@asynccontextmanager
async def lifespan(app):
    Base.metadata.create_all(engine)
    tarea = asyncio.create_task(monitor()) if os.getenv("SOFIA_DB") else None
    try:
        yield
    finally:
        if tarea:
            tarea.cancel()
            with suppress(asyncio.CancelledError):
                await tarea


app = FastAPI(title="Telefonía UBA", lifespan=lifespan, dependencies=[Depends(proteger)])
app.mount("/static", StaticFiles(directory=WEB), name="static")
app.include_router(web)
app.include_router(acceso)
app.include_router(historial)
app.include_router(funciones)
app.include_router(monitoreo)
app.include_router(router)
app.include_router(telefonos)
app.include_router(ajustes)
app.include_router(presencia)
app.include_router(secretarias)
DB = Annotated[Session, Depends(session)]
Limite = Annotated[int, Query(ge=1, le=200)]
Inicio = Annotated[int, Query(ge=0)]


def buscar(db, tabla, clave):
    registro = db.get(tabla, clave)
    if registro is None:
        raise HTTPException(404, "Registro inexistente")
    return registro


def guardar(db, registro, cambios=None):
    if cambios:
        for campo, valor in cambios.model_dump().items():
            setattr(registro, campo, valor)
    db.add(registro)
    confirmar(db)
    return registro


def confirmar(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Clave duplicada o conflicto de referencias entre registros")


@app.get("/salud")
def salud(db: DB):
    """Verifica la conexión a la base de datos."""
    db.execute(select(1))
    return {"estado": "ok"}


@app.get("/internos", response_model=list[InternoConSede])
def internos(db: DB, inicio: Inicio = 0, limite: Limite = 50):
    """Lista internos por número en orden lexicográfico."""
    return db.scalars(filtrar(db, select(Interno), Interno.numero).order_by(Interno.numero).offset(inicio).limit(limite)).all()


@app.post("/internos", response_model=InternoConSede, status_code=201)
def crear_interno(datos: AltaInterno, db: DB):
    """Asigna automáticamente la sede según el bloque del número UBA."""
    if not sede_de(datos.numero):
        raise HTTPException(422, "Número fuera de los bloques de la UBA")
    validar_destino(db, datos.numero)
    return guardar(db, Interno(**datos.model_dump()))


@app.get("/internos/{numero}", response_model=InternoConSede)
def ver_interno(numero: Numero, db: DB):
    """Consulta el nombre y estado administrativo del interno."""
    return buscar(db, Interno, numero)


@app.put("/internos/{numero}", response_model=InternoConSede)
def editar_interno(numero: Numero, datos: DatosInterno, db: DB):
    """Reemplaza nombre y estado. Si se omite activo, queda habilitado."""
    return guardar(db, buscar(db, Interno, numero), datos)


@app.delete("/internos/{numero}", status_code=204)
def borrar_interno(numero: Numero, db: DB):
    """Elimina el interno si no tiene dispositivos asignados."""
    db.delete(buscar(db, Interno, numero))
    confirmar(db)


@app.get("/dispositivos", response_model=list[AltaDispositivo])
def dispositivos(db: DB, inicio: Inicio = 0, limite: Limite = 50):
    """Lista los equipos por dirección MAC."""
    return db.scalars(filtrar(db, select(Dispositivo), Dispositivo.interno).order_by(Dispositivo.mac).offset(inicio).limit(limite)).all()


@app.post("/dispositivos", response_model=AltaDispositivo, status_code=201)
def crear_dispositivo(datos: AltaDispositivo, db: DB):
    """Registra una MAC única con o sin interno asignado."""
    validar_destino(db, datos.interno)
    return guardar(db, Dispositivo(**datos.model_dump()))


@app.get("/dispositivos/{mac}", response_model=AltaDispositivo)
def ver_dispositivo(mac: Mac, db: DB):
    """Busca una MAC con o sin separadores."""
    return buscar(db, Dispositivo, mac)


@app.put("/dispositivos/{mac}", response_model=AltaDispositivo)
def editar_dispositivo(mac: Mac, datos: DatosDispositivo, db: DB):
    """Reemplaza los datos del equipo. Omitir interno quita la asignación."""
    validar_destino(db, datos.interno)
    return guardar(db, buscar(db, Dispositivo, mac), datos)


@app.delete("/telefonos/{mac}", status_code=204, tags=["Teléfonos"])
@app.delete("/dispositivos/{mac}", status_code=204)
def borrar_dispositivo(mac: Mac, db: DB):
    """Elimina el equipo y conserva su interno."""
    db.delete(buscar(db, Dispositivo, mac))
    confirmar(db)


@app.get("/troncales", response_model=list[AltaTroncal])
def troncales(db: DB):
    """Lista gateways administrados en orden de prioridad y nombre."""
    return db.scalars(select(Troncal).order_by(Troncal.prioridad, Troncal.gateway)).all()


@app.get("/bloques")
def bloques(db: DB):
    """Lista rangos inclusivos de ocho dígitos, dependencia y dirección."""
    return rangos(db)


@app.get("/dispositivos/{mac}/perfil", response_model=Perfil)
def ver_perfil(mac: Mac, db: DB):
    """Devuelve el permiso del teléfono. Sin configuración se aplica local."""
    buscar(db, Dispositivo, mac)
    return db.get(PerfilTelefono, mac) or Perfil(nivel="local")


@app.put("/dispositivos/{mac}/perfil", response_model=Perfil)
def editar_perfil(mac: Mac, datos: Perfil, db: DB):
    """Asigna permisos a la MAC sin afectar otros equipos del mismo interno."""
    buscar(db, Dispositivo, mac)
    return guardar(db, db.get(PerfilTelefono, mac) or PerfilTelefono(mac=mac), datos)


@app.post("/troncales", response_model=AltaTroncal, status_code=201)
def crear_troncal(datos: AltaTroncal, db: DB):
    """Asocia una ruta a un gateway existente de FreeSWITCH sin almacenar credenciales."""
    return guardar(db, Troncal(**datos.model_dump()))


@app.get("/troncales/{gateway}", response_model=AltaTroncal)
def ver_troncal(gateway: Gateway, db: DB):
    """Consulta el estado administrativo y los bloques asociados."""
    return buscar(db, Troncal, gateway)


@app.put("/troncales/{gateway}", response_model=AltaTroncal)
def editar_troncal(gateway: Gateway, datos: DatosTroncal, db: DB):
    """Reemplaza la ruta y sus bloques. Omitir activa deshabilita la salida."""
    registro = buscar(db, Troncal, gateway)
    return guardar(db, registro, datos)


@app.delete("/troncales/{gateway}", status_code=204)
def borrar_troncal(gateway: Gateway, db: DB):
    """Elimina la ruta administrativa y conserva la configuración de Sofia."""
    db.delete(buscar(db, Troncal, gateway))
    confirmar(db)


@app.get("/sedes")
def listar_sedes(db: DB):
    """Agrupa bloques y dependencias por dirección exacta de la planilla."""
    visibles = {b["inicio"] for b in rangos(db)}
    return [dict(s, bloques=filas) for s in SEDES.values()
            if (filas := [b for b in s["bloques"] if b["inicio"] in visibles])]


@app.get("/sedes/{sede}/internos", response_model=list[InternoConSede])
def internos_sede(sede: Identificador, db: DB, inicio: Inicio = 0, limite: Limite = 50):
    """Consulta internos asignados a cualquier bloque de la sede."""
    if sede not in SEDES:
        raise HTTPException(404, "Sede inexistente")
    rangos = [Interno.numero.between(b["inicio"], b["fin"]) for b in SEDES[sede]["bloques"]]
    return db.scalars(filtrar(db, select(Interno), Interno.numero).where(or_(*rangos), func.length(Interno.numero) == 8)
                      .order_by(Interno.numero).offset(inicio).limit(limite)).all()


@app.post("/sedes/{sede}/internos", response_model=InternoConSede, status_code=201)
def alta_en_sede(sede: Identificador, datos: AltaInterno, db: DB):
    """Da de alta un interno sin requerir teléfono ni modelo."""
    if sede not in SEDES:
        raise HTTPException(404, "Sede inexistente")
    if sede_de(datos.numero) != sede:
        raise HTTPException(422, "El número no pertenece a esta sede")
    return crear_interno(datos, db)
