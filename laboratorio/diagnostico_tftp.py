"""Observa nombres de archivos TFTP solicitados sin servir archivos ni contestar."""
import argparse
from datetime import datetime
from ipaddress import IPv4Address
import json
import re
import socket
from time import monotonic

from red import direccion


def pedido(datos):
    if datos[:2] != b"\x00\x01" or not datos.endswith(b"\x00"):
        return None
    campos = datos[2:].split(b"\x00")
    if len(campos) < 3 or campos[1].lower() not in (b"octet", b"netascii"):
        return None
    nombre = campos[0].split(b"/")[-1]
    if not re.fullmatch(rb"[a-zA-Z0-9_.-]{1,100}", nombre):
        return None
    return nombre.decode("ascii")


def observar(ip, puerto, permitidos, segundos):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind((ip, puerto))
        print(f"Escuchando {ip}:{puerto} UDP hasta {segundos} segundos", flush=True)
        fin = monotonic() + segundos
        pendientes = set(permitidos)
        vistos = set()
        while (restante := fin - monotonic()) > 0:
            sock.settimeout(restante)
            try:
                datos, (origen, _) = sock.recvfrom(1024)
            except TimeoutError:
                break
            if origen not in permitidos:
                continue
            archivo = pedido(datos)
            if archivo and (origen, archivo) not in vistos:
                vistos.add((origen, archivo))
                print(json.dumps(dict(hora=datetime.now().astimezone().isoformat(timespec="seconds"),
                                      ip=origen, archivo=archivo)), flush=True)
                if archivo.lower() in {"noesip4018", "datsip4018", "noe4018", "dat4018"}:
                    pendientes.discard(origen)
                    if not pendientes:
                        return


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ip", type=IPv4Address, required=True)
    parser.add_argument("--telefono", type=direccion, action="append", required=True)
    parser.add_argument("--puerto", type=int, default=1069)
    parser.add_argument("--segundos", type=int, default=60)
    args = parser.parse_args()
    if args.ip.is_unspecified or args.ip.is_multicast or not 1 <= args.segundos <= 120:
        parser.error("Indicá una interfaz concreta y una duración de hasta dos minutos")
    observar(str(args.ip), args.puerto, set(args.telefono), args.segundos)
