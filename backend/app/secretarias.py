"""Delegación de llamadas por interno, sin encadenar desvíos."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AfterValidator, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import Asistente, Interno, Secretaria, session
from .bloques import completo
from .schemas import Datos, Numero

router = APIRouter(prefix="/secretarias", tags=["Jefe y secretaría"])
DB = Annotated[Session, Depends(session)]
Origen = Annotated[str, Field(pattern=r"^(?:[0-9]{1,8}|\+[1-9][0-9]{7,14})$"), AfterValidator(completo)]


class Regla(Datos):
    asistentes: list[Numero] = Field(min_length=1, max_length=20)
    activa: bool = True
    filtrar: Literal["todas", "internas", "externas"] = "todas"
    directos: list[Origen] = Field(default_factory=list, max_length=200)
    timbrado: Literal["simultaneo", "secuencial"] = "simultaneo"
    sin_respuesta: Literal["jefe", "rechazar"] = "jefe"
    segundos: int = Field(default=15, ge=5, le=90)

    @model_validator(mode="after")
    def unicos(self):
        if len(set(self.asistentes)) != len(self.asistentes):
            raise ValueError("Asistentes repetidos")
        return self


class FichaSecretaria(Regla):
    jefe: Numero


def leer(db, fila):
    numeros = db.scalars(select(Asistente.interno).where(Asistente.jefe == fila.jefe)
                         .order_by(Asistente.orden)).all()
    return FichaSecretaria(jefe=fila.jefe, asistentes=numeros, **fila.reglas)


@router.get("")
def listar(db: DB) -> list[FichaSecretaria]:
    """Lista las delegaciones de cada jefatura con sus asistentes en orden."""
    return [leer(db, fila) for fila in db.scalars(select(Secretaria).order_by(Secretaria.jefe))]


@router.get("/{jefe}")
def consultar(jefe: Numero, db: DB) -> FichaSecretaria:
    """Consulta la regla del interno del jefe."""
    fila = db.get(Secretaria, jefe)
    if not fila:
        raise HTTPException(404, "Jefatura sin configurar")
    return leer(db, fila)


def retirar_asistentes(db, jefe):
    for fila in db.scalars(select(Asistente).where(Asistente.jefe == jefe)):
        db.delete(fila)
    db.flush()


@router.put("/{jefe}")
def configurar(jefe: Numero, datos: Regla, db: DB) -> FichaSecretaria:
    """Crea o reemplaza el grupo. Los asistentes pueden llamar directamente al jefe."""
    if jefe in datos.asistentes:
        raise HTTPException(422, "El jefe no puede ser su propio asistente")
    numeros = [jefe, *datos.asistentes]
    activos = db.scalars(select(Interno.numero).where(Interno.numero.in_(numeros),
                         Interno.activo.is_(True)).order_by(Interno.numero).with_for_update()).all()
    if len(activos) != len(numeros):
        raise HTTPException(422, "El jefe y sus asistentes deben ser internos activos")
    try:
        db.merge(Secretaria(jefe=jefe, reglas=datos.model_dump(exclude={"asistentes"})))
        db.flush()
        retirar_asistentes(db, jefe)
        db.add_all(Asistente(jefe=jefe, interno=n, orden=i) for i, n in enumerate(datos.asistentes))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflicto al guardar la delegación") from None
    return FichaSecretaria(jefe=jefe, **datos.model_dump())


@router.delete("/{jefe}", status_code=204)
def eliminar(jefe: Numero, db: DB):
    """Retira la delegación sin borrar internos ni teléfonos."""
    fila = db.get(Secretaria, jefe)
    if not fila:
        raise HTTPException(404, "Jefatura sin configurar")
    retirar_asistentes(db, jefe)
    db.delete(fila)
    db.commit()


def delegacion(db, destino, origen, externa):
    fila = db.get(Secretaria, destino)
    if not fila or not fila.reglas["activa"]:
        return None
    regla = leer(db, fila)
    clase = "externas" if externa else "internas"
    if regla.filtrar not in ("todas", clase) or origen in regla.directos:
        return None
    if not externa and origen in regla.asistentes:
        return None
    return regla
