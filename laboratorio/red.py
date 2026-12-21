"""Parámetros del perfil SIP aislado. La API siempre queda en loopback."""
from ipaddress import IPv4Address, IPv4Network
from xml.etree import ElementTree as ET

PRIVADAS = tuple(IPv4Network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def direccion(valor):
    ip = IPv4Address(valor)
    if not ip.is_loopback and not any(ip in red for red in PRIVADAS):
        raise ValueError("Usá una IP privada asignada al host en el laboratorio")
    return str(ip)


def perfil(plantilla, ip, sip, rtp, puerto_api):
    raiz = ET.fromstring(plantilla)
    for param in raiz.iter("param"):
        nombre = param.get("name")
        if nombre in ("sip-ip", "rtp-ip", "challenge-realm", "force-register-domain",
                      "force-register-db-domain"):
            param.set("value", direccion(ip))
        elif nombre in ("gateway-url", "url"):
            param.set("value", param.get("value").replace(":8013/", f":{puerto_api}/"))
        elif nombre in ("sip-port", "rtp-start-port", "rtp-end-port"):
            param.set("value", str({"sip-port": sip, "rtp-start-port": rtp, "rtp-end-port": rtp+100}[nombre]))
    return ET.tostring(raiz, encoding="unicode")
