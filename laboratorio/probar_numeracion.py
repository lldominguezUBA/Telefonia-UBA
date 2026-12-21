"""Llamada de cinco dígitos y consulta del mismo CDR en los dos formatos."""
import json
import os
from pathlib import Path
import time

from iniciar import EQUIPOS, api
from probar import Cliente, llamar
from verificar_par import verificar


def probar(invertir=False):
    claves = json.loads((Path(os.environ["LAB_DIR"]) / "claves.json").read_text())
    a, b = [Cliente(mac, claves[mac]) for mac in list(EQUIPOS)[:2]]
    if invertir:
        a, b = b, a
    origen, destino = EQUIPOS[a.usuario], EQUIPOS[b.usuario]
    extension = api(f"/internos/{destino}")["extension"]
    assert len(extension) == 5 and api(f"/internos/{extension}")["numero"] == destino
    def historial(numero):
        return api(f"/internos/{numero}/llamadas?limite=1")
    antes = historial(destino)
    for cliente in (a, b):
        cliente.iniciar()
    try:
        verificar(a.usuario, b.usuario)
        llamar(a, b, marcado=extension)
    finally:
        for cliente in (a, b):
            cliente.iniciar(expira=0)
            cliente.sip.close()
            cliente.rtp.close()
    for _ in range(30):
        actuales = historial(extension)
        if actuales and actuales != antes:
            break
        time.sleep(.2)
    else:
        raise RuntimeError("No se recibió el CDR")
    [cdr] = actuales
    assert actuales == historial(destino)
    assert cdr["atendio"] == cdr["destino"] == destino
    assert cdr["origen"] == origen and cdr["extension_destino"] == extension
    print("Mismo registro para", extension, "y", destino)


if __name__ == "__main__":
    probar()
    probar(invertir=True)
