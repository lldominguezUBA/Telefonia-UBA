"""Verifica que timbre el cliente indicado, con audio real en ambos sentidos."""
import json
import os
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError

from iniciar import autorizada, EQUIPOS, URL, SECRETARIA, api
from probar import Cliente, llamar
from probar_estado import cambiar


def probar():
    if not SECRETARIA:
        raise SystemExit("Requiere LAB_SECRETARIA=1")
    claves = json.loads((Path(os.environ["LAB_DIR"]) / "claves.json").read_text())
    origen, jefe, uno, dos = [Cliente(mac, claves[mac]) for mac in list(EQUIPOS)[:4]]
    numero = EQUIPOS[jefe.usuario]
    ruta = "/secretarias/" + numero
    try:
        api(ruta)
    except HTTPError as e:
        if e.code != 404:
            raise
    else:
        raise SystemExit("Ya existe una regla para el jefe de prueba")
    previo = api(f"/telefonos/{uno.usuario}/configuracion")
    clientes = [origen, jefe, uno, dos]
    for cliente in clientes:
        cliente.iniciar()
    regla = dict(asistentes=[EQUIPOS[uno.usuario], EQUIPOS[dos.usuario]],
                 timbrado="secuencial", segundos=5)
    req = autorizada(URL + ruta, json.dumps(regla).encode(),
                  {"Content-Type": "application/json"}, method="PUT")
    with urlopen(req, timeout=4) as r:
        assert r.status == 200
    try:
        llamar(origen, uno, numero)
        llamar(uno, jefe)
        cambiar(uno.usuario, {"no_molestar": True})
        llamar(origen, dos, numero)
        dos.iniciar(expira=0)
        llamar(origen, jefe)
    finally:
        cambiar(uno.usuario, previo)
        with urlopen(autorizada(URL + ruta, method="DELETE"), timeout=4) as r:
            assert r.status == 204
        for cliente in clientes:
            cliente.iniciar(expira=0)
            cliente.sip.close()
            cliente.rtp.close()


if __name__ == "__main__":
    probar()
