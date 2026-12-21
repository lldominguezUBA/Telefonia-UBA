import re
from typing import Annotated, Literal

from pydantic import computed_field, AfterValidator, BaseModel, ConfigDict, Field, model_validator

from .bloques import INICIOS, sede_de, completo, corto

Identificador = Annotated[str, Field(pattern=r"^[0-9]{8}$")]
Numero = Annotated[str, Field(pattern=r"^([0-9]{5}|[0-9]{8})$"), AfterValidator(completo)]


def normalizar_mac(value: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{12}|[0-9a-fA-F]{2}([:-])[0-9a-fA-F]{2}(?:\1[0-9a-fA-F]{2}){4}", value):
        raise ValueError("MAC inválida")
    return value.replace(":", "").replace("-", "").upper()


Mac = Annotated[str, AfterValidator(normalizar_mac)]


class Datos(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, from_attributes=True)


class DatosInterno(Datos):
    nombre: str = Field(min_length=1, max_length=100)
    activo: bool = True


class AltaInterno(DatosInterno):
    numero: Numero


class InternoConSede(AltaInterno):
    @computed_field
    @property
    def extension(self) -> str | None:
        return corto(self.numero) if self.sede else None

    @computed_field
    @property
    def sede(self) -> str | None:
        return sede_de(self.numero)


class DatosDispositivo(Datos):
    fabricante: str = Field(min_length=1, max_length=50)
    modelo: str = Field(min_length=1, max_length=80)
    interno: Numero | None = None


class AltaDispositivo(DatosDispositivo):
    mac: Mac


Gateway = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class DatosTroncal(Datos):
    descripcion: str = Field(min_length=1, max_length=100)
    activa: bool = False
    tipo: Literal["sede", "nacional", "internacional"]
    prioridad: int = Field(default=100, ge=1, le=9999)
    bloques: list[Identificador] = Field(default_factory=list, description="Inicios de bloques de sede")

    @model_validator(mode="after")
    def validar_bloques(self):
        if (self.tipo == "sede") != bool(self.bloques):
            raise ValueError("Solo las troncales de sede requieren bloques")
        if len(set(self.bloques)) != len(self.bloques) or not set(self.bloques) <= INICIOS:
            raise ValueError("Bloques desconocidos o duplicados")
        return self


class Perfil(Datos):
    nivel: Literal["local", "nacional", "internacional"]


class AltaTroncal(DatosTroncal):
    gateway: Gateway


class AltaModelo(Datos):
    fabricante: str = Field(min_length=1, max_length=50)
    modelo: str = Field(min_length=1, max_length=80)
    requisitos: str = Field(min_length=1, max_length=250)
