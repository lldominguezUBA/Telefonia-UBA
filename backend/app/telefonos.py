"""Alta de teléfonos asignados y textos de aprovisionamiento por MAC."""
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import Field, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .acceso import validar_destino
from .bloques import sede_de
from .database import Dispositivo, Interno, TextosTelefono, session
from .schemas import Identificador, Datos, Mac, Numero
from .telefonia import modelos

router = APIRouter(prefix="/telefonos", tags=["Teléfonos"])
DB = Annotated[Session, Depends(session)]
Descripcion = Annotated[str, Field(max_length=250)]
Pantalla = Annotated[str, Field(max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$")]


class Telefono(Datos):
    modelo: str = Field(min_length=1, max_length=80)
    fabricante: str = Field(min_length=1, max_length=50)
    mac: Mac
    sede: Identificador
    interno: Numero
    descripcion: Descripcion = ""
    pantalla: Pantalla = ""


class CambiosTexto(Datos):
    descripcion: Descripcion | None = None
    pantalla: Pantalla | None = None

    @model_validator(mode="after")
    def validar(self):
        if not self.model_fields_set or any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError("Enviá al menos un texto. Usá una cadena vacía para borrarlo")
        return self


class Ficha(Datos):
    modelo: str
    fabricante: str
    mac: Mac
    sede: Identificador | None
    interno: Numero | None
    descripcion: str
    pantalla: str


def ficha(db, mac):
    equipo = db.get(Dispositivo, mac)
    if equipo is None:
        raise HTTPException(404, "Teléfono inexistente")
    textos = db.get(TextosTelefono, mac)
    return Ficha(modelo=equipo.modelo, fabricante=equipo.fabricante, mac=mac,
                 sede=sede_de(equipo.interno) if equipo.interno else None, interno=equipo.interno,
                 descripcion=textos.descripcion if textos else "", pantalla=textos.pantalla if textos else "")


@router.get("/alta", response_class=FileResponse, include_in_schema=False)
def formulario():
    return FileResponse(Path(__file__).with_name("telefonos.html"))


@router.post("", response_model=Ficha, status_code=201)
def alta(datos: Telefono, db: DB):
    """Valida modelo, MAC y pertenencia del interno activo a la sede. Guarda todo junto."""
    validar_destino(db, datos.interno)
    marca, modelo = datos.fabricante.title(), datos.modelo.upper()
    if modelo not in modelos(db).get(marca, {}):
        raise HTTPException(422, "Elegí un modelo del catálogo de ese fabricante")
    if db.get(Dispositivo, datos.mac):
        raise HTTPException(409, "La MAC ya está registrada")
    if sede_de(datos.interno) != datos.sede:
        raise HTTPException(422, "El interno no pertenece a la sede elegida")
    interno = db.get(Interno, datos.interno)
    if not interno or not interno.activo:
        raise HTTPException(422, "Elegí un interno activo de la sede")
    try:
        db.add(Dispositivo(mac=datos.mac, fabricante=marca, modelo=modelo, interno=datos.interno))
        db.flush()
        db.add(TextosTelefono(mac=datos.mac, descripcion=datos.descripcion, pantalla=datos.pantalla))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflicto de MAC o asignación") from None
    return ficha(db, datos.mac)


@router.get("/{mac}", response_model=Ficha)
def consultar(mac: Mac, db: DB):
    """Devuelve la ficha por MAC, incluidos los textos previstos para ese teléfono."""
    return ficha(db, mac)


@router.patch("/{mac}", response_model=Ficha)
def textos(mac: Mac, datos: CambiosTexto, db: DB):
    """Edita solo los textos enviados. No cambia interno, permisos ni identificador SIP."""
    ficha(db, mac)
    registro = db.get(TextosTelefono, mac) or TextosTelefono(mac=mac)
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        setattr(registro, campo, valor)
    db.add(registro)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "La ficha cambió, volvé a consultarla") from None
    return ficha(db, mac)
