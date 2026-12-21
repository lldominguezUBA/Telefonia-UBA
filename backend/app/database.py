from sqlalchemy import ForeignKeyConstraint, BigInteger, JSON, event
from .bloques import BLOQUES
from sqlalchemy import create_engine, ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

# libpq toma la conexión de las variables PG* de Compose.
engine = create_engine("postgresql+psycopg://", pool_pre_ping=True)


class Base(DeclarativeBase):
    pass


class Interno(Base):
    __tablename__ = "internos"
    numero: Mapped[str] = mapped_column(String(8), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100))
    activo: Mapped[bool]


class Dispositivo(Base):
    __tablename__ = "dispositivos"
    mac: Mapped[str] = mapped_column(String(12), primary_key=True)
    fabricante: Mapped[str] = mapped_column(String(50))
    modelo: Mapped[str] = mapped_column(String(80))
    interno: Mapped[str | None] = mapped_column(ForeignKey("internos.numero"), index=True)


def session():
    with Session(engine, expire_on_commit=False) as db:
        yield db


class Troncal(Base):
    __tablename__ = "troncales"
    gateway: Mapped[str] = mapped_column(String(64), primary_key=True)
    descripcion: Mapped[str] = mapped_column(String(100))
    activa: Mapped[bool]
    tipo: Mapped[str] = mapped_column(String(20))
    prioridad: Mapped[int]
    bloques: Mapped[list[str]] = mapped_column(JSON)


@event.listens_for(Troncal.__table__, "after_create")
def preparar_troncales(tabla, conexion, **kwargs):
    """Solo al crear la tabla, sin reponer bajas ni pisar ediciones."""
    filas = [dict(gateway="uba_" + b["inicio"], descripcion=b["dependencia"],
                  activa=False, tipo="sede", prioridad=100, bloques=[b["inicio"]])
             for b in BLOQUES]
    for tipo in ("nacional", "internacional"):
        filas.append(dict(gateway="salida_" + tipo, descripcion=tipo.title(),
                          activa=False, tipo=tipo, prioridad=100, bloques=[]))
    conexion.execute(tabla.insert(), filas)


class PerfilTelefono(Base):
    __tablename__ = "perfiles_telefono"
    mac: Mapped[str] = mapped_column(ForeignKey("dispositivos.mac", ondelete="CASCADE"), primary_key=True)
    nivel: Mapped[str] = mapped_column(String(20))


class Modelo(Base):
    __tablename__ = "modelos"
    fabricante: Mapped[str] = mapped_column(String(50), primary_key=True)
    modelo: Mapped[str] = mapped_column(String(80), primary_key=True)
    requisitos: Mapped[str] = mapped_column(String(250))


class TextosTelefono(Base):
    __tablename__ = "textos_telefono"
    mac: Mapped[str] = mapped_column(ForeignKey("dispositivos.mac", ondelete="CASCADE"), primary_key=True)
    descripcion: Mapped[str] = mapped_column(String(250), default="")
    pantalla: Mapped[str] = mapped_column(String(100), default="")


class AjustesTelefono(Base):
    __tablename__ = "ajustes_telefono"
    mac: Mapped[str] = mapped_column(ForeignKey("dispositivos.mac", ondelete="CASCADE"), primary_key=True)
    datos: Mapped[dict] = mapped_column(JSON)


class IdentificacionSIP(Base):
    __tablename__ = "identificacion_sip"
    mac: Mapped[str] = mapped_column(ForeignKey("dispositivos.mac", ondelete="CASCADE"), primary_key=True)
    agente: Mapped[str] = mapped_column(String(512))
    observado: Mapped[int]


class Secretaria(Base):
    __tablename__ = "secretarias"
    jefe: Mapped[str] = mapped_column(ForeignKey("internos.numero"), primary_key=True)
    reglas: Mapped[dict] = mapped_column(JSON)


class Asistente(Base):
    __tablename__ = "asistentes"
    jefe: Mapped[str] = mapped_column(ForeignKey("secretarias.jefe", ondelete="CASCADE"), primary_key=True)
    interno: Mapped[str] = mapped_column(ForeignKey("internos.numero"), primary_key=True)
    orden: Mapped[int]


class Usuario(Base):
    __tablename__ = "usuarios_admin"
    nombre: Mapped[str] = mapped_column(String(64), primary_key=True)
    resumen: Mapped[str] = mapped_column(String(64))
    rol: Mapped[str] = mapped_column(String(32))
    sedes: Mapped[list[str]] = mapped_column(JSON)
    bloques: Mapped[list[str]] = mapped_column(JSON)
    mac: Mapped[str | None] = mapped_column(ForeignKey("dispositivos.mac", ondelete="SET NULL"))
    activo: Mapped[bool]


class Auditoria(Base):
    __tablename__ = "auditoria"
    id: Mapped[int] = mapped_column(primary_key=True)
    fecha: Mapped[int]
    usuario: Mapped[str] = mapped_column(String(64), index=True)
    accion: Mapped[str] = mapped_column(String(12))
    recurso: Mapped[str] = mapped_column(String(80))
    registros: Mapped[list[dict]] = mapped_column(JSON)


class Llamada(Base):
    """Instantánea al cierre, independiente de bajas posteriores de internos."""
    __tablename__ = "llamadas"
    uuid: Mapped[str] = mapped_column(String(36), primary_key=True)
    origen: Mapped[str] = mapped_column(String(16), index=True)
    destino: Mapped[str] = mapped_column(String(16), index=True)
    atendio: Mapped[str | None] = mapped_column(String(8), index=True)
    inicio: Mapped[int] = mapped_column(BigInteger, index=True)
    duracion_ms: Mapped[int] = mapped_column(BigInteger)
    conversacion_ms: Mapped[int] = mapped_column(BigInteger)
    estado: Mapped[str] = mapped_column(String(20))
    causa: Mapped[str] = mapped_column(String(80))
    motivo: Mapped[str] = mapped_column(String(80))
    troncal: Mapped[str | None] = mapped_column(String(64))
    entrada: Mapped[bool]


class Desvio(Base):
    __tablename__ = "desvios"
    numero: Mapped[str] = mapped_column(ForeignKey("internos.numero", ondelete="CASCADE"), primary_key=True)
    siempre: Mapped[str | None] = mapped_column(ForeignKey("internos.numero"))
    ocupado: Mapped[str | None] = mapped_column(ForeignKey("internos.numero"))
    sin_respuesta: Mapped[str | None] = mapped_column(ForeignKey("internos.numero"))
    segundos: Mapped[int]


class Transferencia(Base):
    __tablename__ = "transferencias"
    numero: Mapped[str] = mapped_column(ForeignKey("internos.numero", ondelete="CASCADE"), primary_key=True)
    directa: Mapped[bool]
    atendida: Mapped[bool]


class GrupoCaptura(Base):
    __tablename__ = "grupos_captura"
    sede: Mapped[str] = mapped_column(String(8), primary_key=True)
    codigo: Mapped[str] = mapped_column(String(32), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100))
    activo: Mapped[bool]


class MiembroCaptura(Base):
    __tablename__ = "miembros_captura"
    numero: Mapped[str] = mapped_column(ForeignKey("internos.numero"), primary_key=True)
    sede: Mapped[str] = mapped_column(String(8))
    codigo: Mapped[str] = mapped_column(String(32))
    __table_args__ = (ForeignKeyConstraint(["sede", "codigo"],
                      ["grupos_captura.sede", "grupos_captura.codigo"], ondelete="CASCADE"),)


class IdentidadMicrosoft(Base):
    __tablename__ = "identidades_microsoft"
    nombre: Mapped[str] = mapped_column(ForeignKey("usuarios_admin.nombre"), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(36))
    oid: Mapped[str] = mapped_column(String(36), unique=True)


class SesionWeb(Base):
    __tablename__ = "sesiones_web"
    resumen: Mapped[str] = mapped_column(String(64), primary_key=True)
    nombre: Mapped[str] = mapped_column(ForeignKey("usuarios_admin.nombre"), index=True)
    vence: Mapped[int] = mapped_column(BigInteger)


class Intento(Base):
    __tablename__ = "intentos_microsoft"
    resumen: Mapped[str] = mapped_column(String(64), primary_key=True)
    flujo: Mapped[dict] = mapped_column(JSON)
    vence: Mapped[int] = mapped_column(BigInteger)
