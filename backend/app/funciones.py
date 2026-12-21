"""Servicios de cada interno y grupos de captura por sede."""
from typing import Annotated
from fastapi import APIRouter, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .acceso import permitido, validar_destino
from .ajustes import DB
from .bloques import SEDES, sede_de
from .database import Desvio, GrupoCaptura, Interno, MiembroCaptura, Transferencia
from .schemas import Identificador, Datos, Numero

router = APIRouter(tags=["Funciones de llamada"])
Codigo = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")]


class Desvios(Datos):
    siempre: Numero | None = None
    ocupado: Numero | None = None
    sin_respuesta: Numero | None = None
    segundos: int = Field(default=20, ge=5, le=90, strict=True)

    @model_validator(mode="after")
    def validar(self):
        if self.siempre and (self.ocupado or self.sin_respuesta):
            raise ValueError("El desvío permanente excluye los condicionales")
        return self


class Transferencias(Datos):
    directa: bool = Field(default=False, strict=True)
    atendida: bool = Field(default=False, strict=True)


class Grupo(Datos):
    nombre: str = Field(min_length=1, max_length=100)
    activo: bool = True
    miembros: list[Numero] = Field(min_length=2, max_length=100)


def interno(db, numero):
    if not db.get(Interno, numero):
        raise HTTPException(404, "Interno inexistente")


def confirmar(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflicto de asignación de internos") from None


def destinos(regla):
    return {n for n in (regla.siempre, regla.ocupado, regla.sin_respuesta) if n}


@router.get("/internos/{numero}/desvios")
def ver_desvios(numero: Numero, db: DB) -> Desvios:
    """Consulta el desvío permanente o los destinos por ocupado y falta de respuesta."""
    interno(db, numero)
    fila = db.get(Desvio, numero)
    if fila:
        for n in destinos(fila):
            validar_destino(db, n)
    return Desvios.model_validate(fila) if fila else Desvios()


@router.put("/internos/{numero}/desvios")
def guardar_desvios(numero: Numero, datos: Desvios, db: DB) -> Desvios:
    """Reemplaza los desvíos. Un objeto vacío los elimina. Se permite un único salto."""
    ver_desvios(numero, db)
    nuevos = destinos(datos)
    if numero in nuevos:
        raise HTTPException(422, "No se puede desviar al propio interno")
    for n in nuevos:
        validar_destino(db, n)
    if nuevos:
        activos = db.scalars(select(Interno.numero).where(Interno.numero.in_(nuevos | {numero}),
                             Interno.activo.is_(True)).order_by(Interno.numero).with_for_update()).all()
        if len(activos) != len(nuevos)+1:
            raise HTTPException(422, "Se requieren internos activos")
        for fila in db.scalars(select(Desvio)):
            if fila.numero in nuevos or (fila.numero != numero and numero in destinos(fila)):
                raise HTTPException(409, "No se permiten cadenas ni ciclos de desvíos")
        db.merge(Desvio(numero=numero, **datos.model_dump()))
    elif fila := db.get(Desvio, numero):
        db.delete(fila)
    confirmar(db)
    return datos


@router.get("/internos/{numero}/transferencias")
def ver_transferencias(numero: Numero, db: DB) -> Transferencias:
    """Consulta si se admite transferencia directa y atendida para el interno."""
    interno(db, numero)
    fila = db.get(Transferencia, numero)
    return Transferencias.model_validate(fila) if fila else Transferencias()


@router.put("/internos/{numero}/transferencias")
def guardar_transferencias(numero: Numero, datos: Transferencias, db: DB) -> Transferencias:
    """Habilita o deshabilita cada tipo de transferencia para todos los equipos del interno."""
    interno(db, numero)
    db.merge(Transferencia(numero=numero, **datos.model_dump()))
    confirmar(db)
    return datos


def ficha_grupo(db, fila):
    miembros = db.scalars(select(MiembroCaptura.numero).where(
        MiembroCaptura.sede == fila.sede, MiembroCaptura.codigo == fila.codigo)
        .order_by(MiembroCaptura.numero)).all()
    if all(permitido(db.info["actor"], n) for n in miembros):
        return dict(sede=fila.sede, codigo=fila.codigo, nombre=fila.nombre, activo=fila.activo, miembros=miembros)


@router.get("/sedes/{sede}/capturas")
def grupos(sede: Identificador, db: DB):
    """Lista grupos cuyos miembros están en el alcance de la cuenta."""
    if sede not in SEDES:
        raise HTTPException(404, "Sede inexistente")
    filas = db.scalars(select(GrupoCaptura).where(GrupoCaptura.sede == sede).order_by(GrupoCaptura.codigo))
    return [grupo for fila in filas if (grupo := ficha_grupo(db, fila))]


@router.get("/sedes/{sede}/capturas/{codigo}")
def consultar(sede: Identificador, codigo: Codigo, db: DB):
    """Consulta un grupo por su código local de sede."""
    fila = db.get(GrupoCaptura, (sede, codigo))
    if not fila or not (grupo := ficha_grupo(db, fila)):
        raise HTTPException(404, "Grupo inexistente o fuera de alcance")
    return grupo


@router.put("/sedes/{sede}/capturas/{codigo}")
def configurar(sede: Identificador, codigo: Codigo, datos: Grupo, db: DB):
    """Crea o reemplaza un grupo. Un interno puede pertenecer a un solo grupo."""
    if sede not in SEDES:
        raise HTTPException(404, "Sede inexistente")
    if len(set(datos.miembros)) != len(datos.miembros):
        raise HTTPException(422, "Hay miembros repetidos")
    for n in datos.miembros:
        if sede_de(n) != sede:
            raise HTTPException(422, "Todos los internos deben pertenecer a la sede")
        validar_destino(db, n)
    activos = db.scalars(select(Interno.numero).where(Interno.numero.in_(datos.miembros),
                         Interno.activo.is_(True)).order_by(Interno.numero).with_for_update()).all()
    if len(activos) != len(datos.miembros):
        raise HTTPException(422, "Todos los miembros deben estar activos")
    anteriores = set()
    if db.get(GrupoCaptura, (sede, codigo), with_for_update=True):
        anteriores = set(consultar(sede, codigo, db)["miembros"])
    db.merge(GrupoCaptura(sede=sede, codigo=codigo, nombre=datos.nombre, activo=datos.activo))
    try:
        db.flush()
        for n in anteriores - set(activos):
            db.delete(db.get(MiembroCaptura, n))
        for n in set(activos) - anteriores:
            db.add(MiembroCaptura(numero=n, sede=sede, codigo=codigo))
        confirmar(db)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Grupo en modificación") from None
    return consultar(sede, codigo, db)


@router.delete("/sedes/{sede}/capturas/{codigo}", status_code=204)
def eliminar(sede: Identificador, codigo: Codigo, db: DB):
    """Elimina el grupo y conserva todos los internos."""
    grupo = consultar(sede, codigo, db)
    for n in grupo["miembros"]:
        db.delete(db.get(MiembroCaptura, n))
    db.flush()
    db.delete(db.get(GrupoCaptura, (sede, codigo)))
    confirmar(db)
