"""API de demostración local con datos efímeros y sin acceso a la troncal."""
import argparse
import json
import os
import secrets
from tempfile import TemporaryDirectory

import uvicorn
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app import database as db
from app.bloques import bloque
from app.acceso import iniciar_admin
from pathlib import Path


def iniciar(puerto):
    numeros = ["52850200", "52851000", "52852600", "52854150", "52854700", "52870000", "52876700"]
    equipos = {f"02{i:010X}": n for i, n in enumerate(numeros, 1)}
    os.environ.update(SIP_DOMINIO="lab.invalid", FS_TOKEN="", SIP_GATEWAY="", SIP_CELULARES="",
                      SIP_CLAVES=json.dumps({mac: secrets.token_hex(32) for mac in equipos}))
    with TemporaryDirectory() as carpeta:
        db.engine = create_engine(f"sqlite:///{carpeta}/lab.db")

        @event.listens_for(db.engine, "connect")
        def activar_referencias(conexion, _):
            conexion.execute("PRAGMA foreign_keys=ON")

        db.Base.metadata.create_all(db.engine)
        with Session(db.engine) as sesion:
            ruta = Path(carpeta) / "admin.key"
            ruta.write_text(iniciar_admin(sesion))
            ruta.chmod(0o600)
            print(f"Usuario admin. Credencial temporal en {ruta}", flush=True)
            for numero in numeros:
                sesion.add(db.Interno(numero=numero, nombre=bloque(numero)["dependencia"], activo=True))
            sesion.flush()
            for mac, numero in equipos.items():
                sesion.add(db.Dispositivo(mac=mac, fabricante="Lab", modelo="SIP", interno=numero))
            sesion.commit()
        uvicorn.run("app.main:app", host="127.0.0.1", port=puerto)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--puerto", type=int, default=8010)
    iniciar(parser.parse_args().puerto)
