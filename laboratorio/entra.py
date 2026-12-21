"""Activa Microsoft Entra en el piloto local y vincula una cuenta existente."""
import argparse
from getpass import getpass
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen
from uuid import UUID

from iniciar import api, autorizada, PUERTO, URL


def activar(carpeta, cuenta, tenant, cliente, oid, secreto):
    destino = carpeta / "entra.json"
    if not secreto or destino.exists() or destino.is_symlink():
        raise ValueError("Falta el secreto o ya existe una configuración de Entra")
    if carpeta.stat().st_mode & 0o077 or carpeta.stat().st_uid != os.getuid():
        raise ValueError("El directorio del laboratorio debe ser privado")
    if json.loads((carpeta / "red.json").read_text())["api"] != PUERTO:
        raise ValueError("LAB_DIR y LAB_INSTANCIA no coinciden")
    usuarios = api("/accesos")
    usuario = next((u for u in usuarios if u["nombre"] == cuenta), None)
    if (not usuario or not usuario["activo"] or usuario["oid"] or cuenta == "admin"
            or any(u["oid"] == oid for u in usuarios)):
        raise ValueError("Revisá la cuenta activa y los vínculos existentes")
    config = dict(ENTRA_TENANT_ID=tenant, ENTRA_CLIENT_ID=cliente, ENTRA_CLIENT_SECRET=secreto,
                  ENTRA_REDIRECT_URI=f"http://localhost:{PUERTO}/auth/microsoft/callback")
    with NamedTemporaryFile(mode="w", dir=carpeta) as temporal:
        json.dump(config, temporal)
        temporal.flush()
        os.link(temporal.name, destino)
    try:
        if not api("/auth/sesion")["configurado"]:
            raise ValueError("La API no reconoció la configuración local")
        peticion = autorizada(URL + "/usuarios/" + quote(cuenta, safe="") + "/microsoft",
                              json.dumps({"oid": oid}).encode(),
                              {"Content-Type": "application/json"}, method="PUT")
        with urlopen(peticion, timeout=5) as respuesta:
            if json.load(respuesta)["oid"] != oid:
                raise ValueError("No se pudo verificar el vínculo")
    except (HTTPError, ValueError):
        destino.unlink()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cuenta")
    args = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("Ejecutá esto en una terminal privada")
    print(f"Aplicación Web de un solo directorio. Retorno http://localhost:{PUERTO}/auth/microsoft/callback")
    try:
        tenant = str(UUID(input("ID de directorio UBA: ").strip()))
        cliente = str(UUID(input("ID de aplicación: ").strip()))
        oid = str(UUID(input("ID de objeto del usuario en ese directorio: ").strip()))
        print("Se deshabilitará el ingreso local de", args.cuenta, "y se cerrarán sus sesiones.")
        if input("Para confirmar, repetí el correo: ").strip() != args.cuenta:
            parser.error("No coincide el correo")
        activar(Path(os.environ["LAB_DIR"]), args.cuenta, tenant, cliente, oid,
                getpass("Valor del secreto de aplicación: ").strip())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Vínculo guardado. Probá el ingreso institucional en http://localhost:{PUERTO}/")
