"""Habilita o revoca la cuenta SIP de una MAC del laboratorio, sin reiniciar."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
from tempfile import NamedTemporaryFile

from iniciar import api, PUERTO
from ipaddress import IPv4Address


def cambiar(carpeta, mac, revocar):
    archivo = carpeta / "claves.json"
    if os.name == "nt":
        from permisos import privado
        if not privado(carpeta) or not privado(archivo):
            raise ValueError("Permisos de laboratorio inseguros")
    with (carpeta / "cuentas.lock").open("a") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        claves = json.loads(archivo.read_text())
        if revocar:
            claves.pop(mac, None)
        elif mac in claves:
            return claves[mac]
        else:
            claves[mac] = secrets.token_hex(32)
        with NamedTemporaryFile(mode="w", dir=carpeta, delete=False) as temporal:
            json.dump(claves, temporal)
        os.replace(temporal.name, archivo)
        return claves.get(mac)


def iniciar():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mac")
    parser.add_argument("--revocar", action="store_true")
    args = parser.parse_args()
    mac = args.mac.replace(":", "").replace("-", "").upper()
    if not re.fullmatch("[0-9A-F]{12}", mac):
        parser.error("MAC inválida")
    carpeta = Path(os.environ["LAB_DIR"])
    red = json.loads((carpeta / "red.json").read_text())
    if red["api"] != PUERTO:
        parser.error("El laboratorio no coincide con LAB_DIR")
    if args.revocar:
        cambiar(carpeta, mac, True)
        print("Cuenta retirada del directorio. El contacto SIP anterior puede tardar en vencer.")
        return
    if not os.isatty(1):
        parser.error("La clave se muestra solo en una terminal interactiva privada")
    equipo = api("/telefonos/" + mac)
    if os.getenv("LAB_SOLO_FISICOS") == "1":
        if IPv4Address(red["ip"]).is_loopback:
            parser.error("El servidor SIP debe tener una IP accesible desde los teléfonos")
        if equipo["fabricante"] == "Lab":
            parser.error("Seleccioná la MAC física registrada en el inventario")
    if not equipo["interno"]:
        parser.error("Asigná un interno antes de habilitar la cuenta")
    interno = api("/internos/" + equipo["interno"])
    if not interno["activo"]:
        parser.error("El interno está desactivado")
    clave = cambiar(carpeta, mac, False)
    print(f"Servidor y dominio SIP {red['ip']}   Puerto UDP {red['sip']}")
    print("Usuario SIP y de autenticación", mac.lower())
    print("Clave SIP", clave)
    print("Etiqueta", interno["extension"], "  Prueba de eco *43")


if __name__ == "__main__":
    iniciar()
