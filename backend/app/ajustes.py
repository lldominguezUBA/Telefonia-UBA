"""Configuración por equipo y política de timbrado entrante."""
from datetime import datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import AjustesTelefono, Dispositivo, session
from .schemas import Datos, Mac

router = APIRouter(prefix="/telefonos", tags=["Teléfonos"])
DB = Annotated[Session, Depends(session)]
ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
Hora = Annotated[str, Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class Horario(Datos):
    dias: list[Annotated[int, Field(strict=True, ge=1, le=7)]] = Field(
        min_length=1, max_length=7, description="Días de inicio, lunes 1 a domingo 7")
    desde: Hora
    hasta: Hora

    @model_validator(mode="after")
    def validar(self):
        if self.desde == self.hasta or len(self.dias) != len(set(self.dias)):
            raise ValueError("Usá días distintos y horas de inicio y fin diferentes")
        return self

    def incluye(self, instante):
        dia, hora = instante.isoweekday(), instante.strftime("%H:%M")
        if self.desde < self.hasta:
            return dia in self.dias and self.desde <= hora < self.hasta
        anterior = 7 if dia == 1 else dia - 1
        return (dia in self.dias and hora >= self.desde) or (anterior in self.dias and hora < self.hasta)


class Boton(Datos):
    posicion: int = Field(strict=True, ge=1, le=128)
    funcion: Literal["marcacion_rapida", "blf", "no_molestar"]
    etiqueta: str = Field(min_length=1, max_length=80)
    destino: str | None = Field(default=None, pattern=r"^([0-9]{1,8}|\+[1-9][0-9]{7,14})$")

    @model_validator(mode="after")
    def validar(self):
        if (self.funcion == "no_molestar") != (self.destino is None):
            raise ValueError("Solo No molestar se configura sin destino")
        if self.funcion == "blf" and self.destino.startswith("+"):
            raise ValueError("BLF requiere un interno")
        return self


class Configuracion(Datos):
    no_molestar: bool = Field(default=False, strict=True)
    horarios: list[Horario] = Field(default_factory=list, max_length=64)
    botones: list[Boton] = Field(default_factory=list, max_length=128)
    firmware_manual: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def validar(self):
        if len({b.posicion for b in self.botones}) != len(self.botones):
            raise ValueError("Hay botones con la misma posición")
        return self

    def rechazo(self, instante):
        if self.no_molestar:
            return "no_molestar"
        if any(h.incluye(instante) for h in self.horarios):
            return "horario_de_rechazo"
        return None


def bloqueados(db, candidatos):
    if not candidatos:
        return set()
    instante = datetime.now(ZONA)
    filas = db.scalars(select(AjustesTelefono).where(AjustesTelefono.mac.in_(candidatos)))
    return {fila.mac for fila in filas if Configuracion(**fila.datos).rechazo(instante)}


@router.get("/{mac}/configuracion")
def configuracion(mac: Mac, db: DB) -> Configuracion:
    """Consulta horarios, No molestar, botones previstos y firmware declarado."""
    if not db.get(Dispositivo, mac):
        raise HTTPException(404, "Teléfono inexistente")
    fila = db.get(AjustesTelefono, mac)
    return Configuracion(**fila.datos) if fila else Configuracion()


@router.patch("/{mac}/configuracion")
def actualizar(mac: Mac, cambios: Configuracion, db: DB) -> Configuracion:
    """Actualiza solo los campos enviados. Cada lista reemplaza la anterior."""
    if db.info["actor"].rol == "usuario" and cambios.model_fields_set - {"no_molestar", "horarios"}:
        raise HTTPException(403, "Solo podés cambiar No molestar y horarios")
    if not cambios.model_fields_set:
        raise HTTPException(422, "Indicá los ajustes que querés modificar")
    equipo = db.get(Dispositivo, mac, with_for_update=True)
    if not equipo:
        raise HTTPException(404, "Teléfono inexistente")
    datos = configuracion(mac, db).model_dump()
    datos.update(cambios.model_dump(exclude_unset=True))
    db.merge(AjustesTelefono(mac=mac, datos=datos))
    db.commit()
    return Configuracion(**datos)
