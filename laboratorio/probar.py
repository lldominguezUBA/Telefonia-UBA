"""Dos clientes SIP efímeros para el laboratorio exclusivo en loopback."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import struct
import time

from iniciar import EQUIPOS, IP_SIP, SIP, RTP

HOST = IP_SIP
PBX = (HOST, SIP)


def cabecera(msg, nombre):
    valor = re.search(rf"^{nombre}: *([^\r\n]+)", msg, re.M | re.I)
    if not valor:
        raise ValueError(f"Falta {nombre} en {msg.splitlines()[0]}")
    return valor[1]


def enviar(sock, direccion, lineas, cuerpo=""):
    headers = list(lineas)
    if cuerpo:
        headers.append("Content-Type: application/sdp")
    headers.append(f"Content-Length: {len(cuerpo)}")
    sock.sendto(("\r\n".join(headers) + "\r\n\r\n" + cuerpo).encode(), direccion)


def udp():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, 0))
    sock.settimeout(4)
    return sock


def recibir(sock):
    while True:
        datos, par = sock.recvfrom(65535)
        if par != PBX:
            continue
        msg = datos.decode()
        print(msg.splitlines()[0], flush=True)
        if not msg.startswith("SIP/2.0 1"):
            return msg


def digest(reto, metodo, uri, usuario, clave):
    campos = dict(re.findall(r'(\w+)="([^"]*)"', reto))
    realm, nonce = campos["realm"], campos["nonce"]
    assert realm == HOST
    def h(texto):
        return hashlib.md5(texto.encode()).hexdigest()
    a1, a2 = h(f"{usuario}:{realm}:{clave}"), h(f"{metodo}:{uri}")
    cnonce = secrets.token_hex(8)
    qop = "qop" in campos
    extra = f'00000001:{cnonce}:auth:' if qop else ""
    respuesta = h(f"{a1}:{nonce}:{extra}{a2}")
    valor = (f'Digest username="{usuario}", realm="{realm}", nonce="{nonce}", '
             f'uri="{uri}", response="{respuesta}", algorithm=MD5')
    if qop:
        valor += f', qop=auth, nc=00000001, cnonce="{cnonce}"'
    return valor


class Cliente:
    def __init__(self, usuario, clave):
        self.sip, self.rtp = udp(), udp()
        self.usuario, self.clave = usuario, clave
        self.local = f"{HOST}:{self.sip.getsockname()[1]}"
        self.contacto = f"<sip:{usuario}@{self.local}>"
        self.sdp = (f"v=0\r\no=lab 1 1 IN IP4 {HOST}\r\ns=lab\r\nc=IN IP4 {HOST}\r\n"
                    f"t=0 0\r\nm=audio {self.rtp.getsockname()[1]} RTP/AVP 0\r\n"
                    "a=rtpmap:0 PCMU/8000\r\na=sendrecv\r\n")

    def iniciar(self, numero=None, expira=120):
        metodo = "INVITE" if numero else "REGISTER"
        self.uri = f"sip:{numero}@{HOST}:{SIP}" if numero else f"sip:{HOST}:{SIP}"
        self.de = f"<sip:{self.usuario}@{HOST}>;tag={secrets.token_hex(6)}"
        self.para = f"<sip:{numero or self.usuario}@{HOST}>"
        self.id = secrets.token_hex(12)
        self.seq = 1
        self.enviar(metodo, [f"Expires: {expira}"] if not numero else [])
        reto = recibir(self.sip)
        codigo = "407" if numero else "401"
        if not reto.startswith("SIP/2.0 " + codigo):
            raise RuntimeError("Se esperaba un desafío SIP " + codigo)
        if numero:
            self.enviar("ACK", para=cabecera(reto, "To"), misma_rama=True)
        auth = digest(cabecera(reto, "Proxy-Authenticate" if numero else "WWW-Authenticate"),
                      metodo, self.uri, self.usuario, self.clave)
        self.seq += 1
        extra = ["Proxy-Authorization: " + auth] if numero else ["Authorization: " + auth, f"Expires: {expira}"]
        self.enviar(metodo, extra)
        if not numero:
            assert recibir(self.sip).startswith("SIP/2.0 200")

    def enviar(self, metodo, extra=(), para=None, misma_rama=False):
        if not misma_rama:
            self.rama = "z9hG4bK" + secrets.token_hex(8)
        enviar(self.sip, PBX, [f"{metodo} {self.uri} SIP/2.0",
               f"Via: SIP/2.0/UDP {self.local};branch={self.rama};rport",
               "User-Agent: UBA-Lab Firmware/1.2.3", "Max-Forwards: 70", "From: " + self.de, "To: " + (para or self.para),
               "Call-ID: " + self.id, f"CSeq: {self.seq} {metodo}", "Contact: " + self.contacto,
               *extra], self.sdp if metodo == "INVITE" else "")

    def responder(self, msg, atender=False, timbrar=False):
        headers = ["SIP/2.0 180 Ringing" if timbrar else "SIP/2.0 200 OK"]
        for nombre in ("Via", "From", "To", "Call-ID", "CSeq"):
            valor = cabecera(msg, nombre)
            if nombre == "To" and (atender or timbrar):
                if timbrar or not getattr(self, "tag", None):
                    self.tag = secrets.token_hex(6)
                valor += ";tag=" + self.tag
                if atender:
                    self.tag = None
            headers.append(nombre + ": " + valor)
        enviar(self.sip, PBX, headers + ["Contact: " + self.contacto], self.sdp if atender else "")


def audio(cliente, sdp, marca):
    puerto = int(re.search(r"m=audio (\d+)", sdp)[1])
    assert RTP <= puerto <= RTP + 100
    for i in range(35):
        paquete = struct.pack("!BBHII", 128, 0, i, i * 160, marca) + bytes([marca]) * 160
        cliente.rtp.sendto(paquete, (HOST, puerto))
        time.sleep(.02)
        yield


def llamar(a, b, marcado=None, observar=None):
    for cliente in (a, b):
        while select.select([cliente.rtp], [], [], 0)[0]:
            cliente.rtp.recvfrom(4096)
    destino = marcado or EQUIPOS[b.usuario]
    print(EQUIPOS[a.usuario], "marca", destino, "atiende", EQUIPOS[b.usuario], flush=True)
    a.iniciar(destino)
    solicitud = recibir(b.sip)
    assert solicitud.startswith("INVITE ")
    if observar:
        b.responder(solicitud, timbrar=True)
        observar("timbrando")
    b.responder(solicitud, True)
    ok = recibir(a.sip)
    assert ok.startswith("SIP/2.0 200")
    a.para = cabecera(ok, "To")
    a.uri = re.search(r"<([^>]+)>", cabecera(ok, "Contact"))[1]
    a.enviar("ACK")
    assert recibir(b.sip).startswith("ACK ")
    for _ in zip(audio(a, ok, 55), audio(b, solicitud, 99)):
        pass
    for cliente, marca in ((a, 99), (b, 55)):
        for _ in range(40):
            paquete, par = cliente.rtp.recvfrom(4096)
            if par[0] == HOST and paquete.endswith(bytes([marca]) * 160):
                break
        else:
            raise RuntimeError("No llegó el audio esperado")
    print("RTP PCMU recibido en ambos sentidos")
    if observar:
        observar("en_conversacion")
    a.seq += 1
    a.enviar("BYE")
    assert recibir(a.sip).startswith("SIP/2.0 200")
    bye = recibir(b.sip)
    assert bye.startswith("BYE ")
    b.responder(bye)


if __name__ == "__main__":
    claves = json.loads((Path(os.environ["LAB_DIR"]) / "claves.json").read_text())
    a, b = [Cliente(mac, claves[mac]) for mac in list(EQUIPOS)[:2]]
    for cliente in (a, b):
        cliente.iniciar()
    try:
        llamar(a, b)
        llamar(b, a)
    finally:
        for cliente in (a, b):
            cliente.iniciar(expira=0)
            cliente.sip.close()
            cliente.rtp.close()
