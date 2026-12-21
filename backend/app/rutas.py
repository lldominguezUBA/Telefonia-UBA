"""Política común para el dialplan y la simulación administrativa."""
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from sqlalchemy import select

from .database import Troncal, Interno, PerfilTelefono, Desvio
from .ajustes import bloqueados
from .bloques import bloque, completo
from .schemas import Mac
from .secretarias import delegacion


class ConsultaRuta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mac: Mac
    destino: str = Field(min_length=1, max_length=32)


class ResultadoRuta(BaseModel):
    origen: str | None
    troncal: str | None = None
    tipo: Literal["interno", "sede", "celular", "internacional", "entrada", "rechazo"]
    motivo: str
    equipos_destino: int = 0
    desvio: str | None = None
    etapas: list[list[str]] = Field(default_factory=list)


@dataclass(frozen=True)
class Ruta:
    resultado: ResultadoRuta
    puente: str | None = None


class ConsultaEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")
    troncal: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    origen: str = Field(min_length=1, max_length=16)
    destino: str = Field(min_length=1, max_length=16)


def rechazo(origen, motivo):
    return Ruta(ResultadoRuta(origen=origen, tipo="rechazo", motivo=motivo))


def destino_directo(db, origen, destino, usuarios, dominio, tipo, permitidos=None):
    candidatos = [cuenta for cuenta, (numero, _) in usuarios.items()
                  if numero == destino and (permitidos is None or cuenta.upper() in permitidos)]
    if not candidatos:
        return rechazo(origen, "sin_equipos_habilitados")
    excluidos = bloqueados(db, [c.upper() for c in candidatos])
    puentes = [
        "${sofia_contact(internal/" + cuenta + "@" + dominio + ")}"
        for cuenta in candidatos if cuenta.upper() not in excluidos
    ]
    if not puentes:
        return rechazo(origen, "rechazo_por_configuracion")
    return Ruta(ResultadoRuta(origen=origen, tipo=tipo, motivo="permitido",
                              equipos_destino=len(puentes)), ",".join(puentes))


def contactos(db, origen, destino, usuarios, dominio, tipo, permitidos=None):
    politica = db.get(Desvio, destino)
    if politica and politica.siempre:
        jefe = db.get(Interno, destino)
        if not jefe or not jefe.activo:
            return rechazo(origen, "interno_inactivo")
        if permitidos is not None and not any(
                n == destino and u.upper() in permitidos for u, (n, _) in usuarios.items()):
            return rechazo(origen, "sin_equipos_habilitados")
        if politica.siempre == origen:
            return rechazo(origen, "retorno_al_origen")
        ruta = sin_desviar(db, origen, politica.siempre, usuarios, dominio, tipo, permitidos)
        ruta.resultado.desvio = politica.siempre
        if ruta.puente:
            ruta.resultado.motivo = "desvio_permanente"
        return ruta
    return sin_desviar(db, origen, destino, usuarios, dominio, tipo, permitidos)


def sin_desviar(db, origen, destino, usuarios, dominio, tipo, permitidos=None):
    regla = delegacion(db, destino, origen, permitidos is not None)
    def directo(numero):
        return destino_directo(db, origen, numero, usuarios, dominio, tipo, permitidos)

    if not regla:
        return directo(destino)
    jefe = db.get(Interno, destino)
    if not jefe or not jefe.activo:
        return rechazo(origen, "jefe_inactivo")
    # La entrada externa requiere permiso tanto en la línea original como en cada destino.
    if permitidos is not None and not any(
            n == destino and u.upper() in permitidos for u, (n, _) in usuarios.items()):
        return rechazo(origen, "sin_equipos_habilitados")
    grupos = ([regla.asistentes] if regla.timbrado == "simultaneo"
              else [[n] for n in regla.asistentes])
    if regla.sin_respuesta == "jefe":
        grupos.append([destino])
    etapas, intentos = [], []
    cantidad = 0
    for grupo in grupos:
        numeros, contactos_grupo = [], []
        for numero in grupo:
            ruta = directo(numero)
            if ruta.puente:
                numeros.append(numero)
                cantidad += ruta.resultado.equipos_destino
                contactos_grupo.extend(f"[leg_timeout={regla.segundos}]" + p
                                        for p in ruta.puente.split(","))
        if contactos_grupo:
            etapas.append(numeros)
            intentos.append(",".join(contactos_grupo))
    if not intentos:
        return rechazo(origen, "secretaria_sin_destinos")
    resultado = ResultadoRuta(origen=origen, tipo=tipo, motivo="secretaria",
                              equipos_destino=cantidad, etapas=etapas)
    return Ruta(resultado, "|".join(intentos))


def resolver(db, usuario, destino, usuarios, dominio):
    """Prioriza internos locales y nunca desvía un interno inactivo a otra sede."""
    if usuario not in usuarios:
        return rechazo(None, "origen_sin_cuenta_activa")
    origen = usuarios[usuario][0]
    destino = completo(destino)
    asignado = bloque(destino)
    if re.fullmatch("[0-9]{1,8}", destino):
        if db.get(Interno, destino):
            return contactos(db, origen, destino, usuarios, dominio, "interno")
        if not asignado:
            return rechazo(origen, "destino_sin_cuenta_activa")
        tipo = servicio = "sede"
    else:
        perfil = db.get(PerfilTelefono, usuario.upper())
        nivel = perfil.nivel if perfil else "local"
        if re.fullmatch(r"\+549[0-9]{10}", destino):
            if nivel not in ("nacional", "internacional"):
                return rechazo(origen, "celulares_no_habilitados")
            tipo, servicio = "celular", "nacional"
        elif re.fullmatch(r"\+(?!54)[1-9][0-9]{7,14}", destino):
            if nivel != "internacional":
                return rechazo(origen, "internacional_no_habilitado")
            tipo = servicio = "internacional"
        else:
            return rechazo(origen, "formato_no_admitido")

    consulta = (select(Troncal).where(Troncal.activa.is_(True), Troncal.tipo == servicio)
                .order_by(Troncal.prioridad, Troncal.gateway))
    for t in db.scalars(consulta):
        if asignado and asignado["inicio"] not in t.bloques:
            continue
        return Ruta(ResultadoRuta(origen=origen, tipo=tipo, motivo="permitido", troncal=t.gateway),
                    f"sofia/gateway/{t.gateway}/{destino}")
    return rechazo(origen, "sin_troncal_activa")


def entrada(db, gateway, origen, destino, usuarios, dominio):
    """Termina llamadas de troncales confiables exclusivamente en equipos locales."""
    troncal = db.get(Troncal, gateway) if gateway else None
    if not troncal or not troncal.activa:
        return rechazo(origen, "troncal_no_habilitada")
    destino = completo(destino)
    if destino.startswith("+5411"):
        destino = destino[5:]
    if not bloque(destino):
        return rechazo(origen, "destino_fuera_de_bloque")
    permitidos = None
    if troncal.tipo == "sede":
        origen = completo(origen)
        asignado = bloque(origen)
        if not asignado or asignado["inicio"] not in troncal.bloques:
            return rechazo(origen, "origen_fuera_de_bloque")
    else:
        if not re.fullmatch(r"\+[1-9][0-9]{7,14}", origen):
            return rechazo(origen, "origen_externo_invalido")
        permitidos = set(db.scalars(select(PerfilTelefono.mac).where(
            PerfilTelefono.nivel.in_(["nacional", "internacional"]))))
    return contactos(db, origen, destino, usuarios, dominio, "entrada", permitidos)
