"""TFTP y HTTP de solo lectura para IP Touch 4018 EE en una red de pruebas aislada."""
import argparse
import sys
import json
import logging
import os
import re
import socket
import socketserver
import struct
import threading
import unicodedata
from pathlib import Path

from iniciar import PUERTO, api
from red import direccion

LOG = logging.getLogger("alcatel")
BINARIOS = {"bin4018", "noesip4018", "datsip4018"}
BLOQUE = 512


def asignaciones(pares):
    equipos = {}
    for ip, valor in pares:
        ip = direccion(ip)
        mac = valor.replace("-", "").replace(":", "").upper()
        if not re.fullmatch("[A-F0-9]{12}", mac) or ip in equipos or mac in equipos.values():
            raise ValueError("MAC inválida o asignación duplicada")
        equipos[ip] = mac
    return equipos


def perfil(red, mac=None, clave=None, texto=None):
    host, puerto = direccion(red["ip"]), int(red["sip"])
    if not 1 <= puerto <= 65535:
        raise ValueError("Puerto SIP inválido")
    lineas = ["[sip]", f"domain_name={host}", f"proxy_addr={host}", f"proxy_port={puerto}",
              f"registrar_addr={host}", f"registrar_port={puerto}", "sip_transport_mode=1",
              "preferred_vocoder=0,8", "register_expire=300"]
    if mac:
        if not re.fullmatch("[A-F0-9]{12}", mac) or not re.fullmatch("[a-f0-9]{64}", clave or ""):
            raise ValueError("Credencial no disponible")
        etiqueta = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
        etiqueta = re.sub(r"[^a-zA-Z0-9 ._-]", " ", etiqueta).strip()[:32]
        lineas.extend([f"authentication_realm={host}", f"authentication_name={mac.lower()}",
                       f"authentication_password={clave}", f"user_name={mac.lower()}",
                       f"display_name={etiqueta}"])
    return ("\r\n".join(lineas) + "\r\n").encode("ascii")


def contenido(carpeta, red, mac, nombre):
    nombre = nombre.lower()
    individual = f"sipconfig-{mac.lower()}.txt"
    if nombre not in {"sipconfig.txt", individual} | BINARIOS:
        raise FileNotFoundError
    equipo = api("/telefonos/" + mac)
    if (equipo["fabricante"].lower() != "alcatel" or equipo["modelo"] != "4018"
            or equipo["mac"] != mac or not equipo["interno"]):
        raise PermissionError
    interno = api("/internos/" + equipo["interno"])
    if not interno["activo"]:
        raise PermissionError
    clave = json.loads((carpeta / "claves.json").read_text()).get(mac)
    if not clave:
        raise PermissionError
    if nombre in BINARIOS:
        archivo = carpeta / "firmware" / nombre
        if (archivo.parent.is_symlink() or archivo.is_symlink() or not archivo.is_file()
                or not 0 < archivo.stat().st_size < BLOQUE * 65535):
            raise FileNotFoundError
        return archivo.read_bytes()
    if nombre == individual:
        return perfil(red, mac, clave, equipo["pantalla"] or interno["extension"])
    return perfil(red)


def transferir(sock, datos):
    sock.settimeout(1)
    for indice in range(len(datos) // BLOQUE + 1):
        paquete = struct.pack("!HH", 3, indice + 1) + datos[indice*BLOQUE:(indice+1)*BLOQUE]
        for _ in range(5):
            sock.send(paquete)
            try:
                respuesta = sock.recv(516)
            except TimeoutError:
                continue
            if respuesta == struct.pack("!HH", 4, indice + 1):
                break
            if respuesta.startswith(b"\x00\x05"):
                return False
        else:
            return False
    return True


class Solicitud(socketserver.BaseRequestHandler):
    def handle(self):
        origen = self.client_address[0]
        servidor = self.server
        mac = servidor.equipos[origen]
        datos = self.request[0]
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.bind((servidor.server_address[0], 0))
                sock.connect(self.client_address)
                campos = datos[2:].split(b"\0")
                if (datos[:2] != b"\x00\x01" or len(campos) < 3 or campos[-1]
                        or campos[1].lower() not in (b"octet", b"netascii")):
                    sock.send(b"\x00\x05\x00\x04Solo lectura\0")
                    return
                nombre = campos[0].decode("ascii", errors="replace")
                if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", nombre):
                    sock.send(b"\x00\x05\x00\x02Acceso denegado\0")
                    return
                try:
                    if nombre.lower() in BINARIOS and campos[1].lower() != b"octet":
                        raise PermissionError
                    cuerpo = contenido(servidor.carpeta, servidor.red, mac, nombre)
                except (OSError, ValueError, KeyError, TypeError):
                    LOG.warning("%s sin archivo autorizado %s", origen, nombre)
                    sock.send(b"\x00\x05\x00\x01No disponible\0")
                    return
                ok = transferir(sock, cuerpo)
                LOG.info("%s %s %s", origen, nombre, "entregado" if ok else "sin confirmar")
        except OSError:
            LOG.warning("%s transferencia interrumpida", origen)


class Servidor(socketserver.ThreadingUDPServer):
    daemon_threads = True

    def __init__(self, carpeta, red, equipos, puerto):
        self.carpeta, self.red, self.equipos = carpeta, red, equipos
        self.cupos = threading.BoundedSemaphore(6)
        super().__init__((direccion(red["ip"]), puerto), Solicitud)

    def verify_request(self, request, client_address):
        return client_address[0] in self.equipos and self.cupos.acquire(blocking=False)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.cupos.release()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--equipo", action="append", nargs=2, metavar=("IP", "MAC"))
    parser.add_argument("--http", action="store_true", help="HTTP en /DM/SIPTouch/")
    parser.add_argument("--puerto", type=int)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    carpeta = Path(os.environ["LAB_DIR"])
    red = json.loads((carpeta / "red.json").read_text())
    if red["api"] != PUERTO or carpeta.stat().st_mode & 0o077:
        parser.error("Revisá la instancia y los permisos del laboratorio")
    try:
        pares = args.equipo or json.loads((carpeta / "equipos.json").read_text()).items()
        equipos = asignaciones(pares)
        for mac in equipos.values():
            contenido(carpeta, red, mac, f"sipconfig-{mac}.txt")
        if args.http:
            import uvicorn
            from perfiles_http import aplicacion
            uvicorn.run(aplicacion(carpeta, red, equipos), host=direccion(red["ip"]),
                        port=args.puerto or 8080, proxy_headers=False, access_log=False,
                        server_header=False, limit_concurrency=12)
            sys.exit(0)
        with Servidor(carpeta, red, equipos, args.puerto or 1069) as servidor:
            LOG.info("TFTP en %s:%d", *servidor.server_address)
            servidor.serve_forever()
    except (OSError, ValueError, KeyError) as exc:
        parser.error(f"Revisá la red, la ficha 4018 y la cuenta SIP ({type(exc).__name__})")
