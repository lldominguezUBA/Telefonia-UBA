"""Prepara un banco aislado. No modifica interfaces ni inicia servicios."""
import argparse
import json
from pathlib import Path
import re
import secrets
import subprocess

from alcatel import asignaciones

HOST = "192.168.240.10"
URL = f"http://{HOST}:8080/DM/SIPTouch/"
IPS = ("192.168.240.11", "192.168.240.12")


def configuracion(interfaz, equipos):
    if (not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,14}", interfaz)
            or interfaz in ("lo", "enp1s0") or interfaz.startswith(("br-", "virbr", "docker", "tun", "veth"))):
        raise ValueError("Usá una interfaz Ethernet dedicada al banco")
    opciones = ["port=0", "no-resolv", "no-hosts", "bind-interfaces",
                f"interface={interfaz}", "except-interface=lo",
                "dhcp-range=192.168.240.0,static,255.255.255.0,30m", "dhcp-ignore=tag:!known",
                "dhcp-option=option:router", "dhcp-option=option:dns-server",
                "leasefile-ro", "log-dhcp", "log-facility=-"]
    for ip, mac in equipos.items():
        fisica = bytes.fromhex(mac).hex(":")
        opciones.append(f"dhcp-host={fisica},{ip}")
    # El 4018 EE usa la subopción 67 de la opción 43 para recibir la URL.
    valor = bytes([67, len(URL)]) + URL.encode("ascii")
    opciones.append("dhcp-option-force=43," + valor.hex(":"))
    return "\n".join(opciones) + "\n"


def preparar(carpeta, interfaz, macs):
    equipos = asignaciones(zip(IPS, macs, strict=True))
    texto = configuracion(interfaz, equipos)
    carpeta.mkdir(mode=0o700)
    (carpeta / "equipos.json").write_text(json.dumps(equipos))
    claves = {mac: secrets.token_hex(32) for mac in equipos.values()}
    archivo = carpeta / "claves.json"
    archivo.touch(mode=0o600)
    archivo.write_text(json.dumps(claves))
    archivo = carpeta / "equipos.json"
    archivo.chmod(0o600)
    conf = carpeta / "dnsmasq.conf"
    conf.write_text(texto)
    subprocess.run(["/usr/sbin/dnsmasq", "--test", "--conf-file=-"], input=texto, text=True, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("carpeta", type=Path)
    parser.add_argument("interfaz")
    parser.add_argument("macs", nargs=2)
    args = parser.parse_args()
    try:
        preparar(args.carpeta, args.interfaz, args.macs)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print("Preparación completada. DHCP sigue apagado.")
