"""Comprueba registro, identificación y rechazo en clientes ficticios del laboratorio."""
import json
import os
from pathlib import Path
import time
from urllib.request import urlopen

from iniciar import autorizada, EQUIPOS, URL, api
from probar import Cliente, cabecera, llamar, recibir


def cambiar(mac, cambios):
    req = autorizada(URL + f"/telefonos/{mac}/configuracion", json.dumps(cambios).encode(),
                  {"Content-Type": "application/json"}, method="PATCH")
    with urlopen(req, timeout=3) as r:
        return json.load(r)


def esperar(mac, estado):
    for _ in range(30):
        dato = api(f"/telefonos/{mac}/estado")
        if dato["estado"] == estado:
            print(dato)
            return dato
        time.sleep(.2)
    raise RuntimeError(dato)


def probar():
    claves = json.loads((Path(os.environ["LAB_DIR"]) / "claves.json").read_text())
    a, b = [Cliente(mac, claves[mac]) for mac in list(EQUIPOS)[:2]]
    previo = api(f"/telefonos/{b.usuario}/configuracion")
    for cliente in (a, b):
        cliente.iniciar()
    try:
        dato = esperar(b.usuario, "en_linea")
        assert dato["firmware_informado"] == "1.2.3"
        cambiar(b.usuario, {"no_molestar": True})
        assert esperar(b.usuario, "en_linea")["rechazo"] == "no_molestar"
        a.iniciar(EQUIPOS[b.usuario])
        rechazo = recibir(a.sip)
        assert rechazo.startswith(("SIP/2.0 603", "SIP/2.0 403"))
        a.enviar("ACK", para=cabecera(rechazo, "To"), misma_rama=True)
        cambiar(b.usuario, {"no_molestar": False, "horarios": []})
        llamar(a, b)
        time.sleep(5)
    finally:
        cambiar(b.usuario, previo)
        for cliente in (a, b):
            cliente.iniciar(expira=0)
            cliente.sip.close()
            cliente.rtp.close()
    assert esperar(b.usuario, "sin_registro")["ultimo_firmware"] == "1.2.3"


if __name__ == "__main__":
    probar()
