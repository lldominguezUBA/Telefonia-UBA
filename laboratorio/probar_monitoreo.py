"""Verifica el monitoreo de dos sedes durante una llamada local de prueba."""
import json
import os
from pathlib import Path
import time

from iniciar import EQUIPOS, api
from probar import Cliente, llamar


def probar():
    claves = json.loads((Path(os.environ["LAB_DIR"]) / "claves.json").read_text())
    a, b = [Cliente(mac, claves[mac]) for mac in list(EQUIPOS)[:2]]
    origen, destino = EQUIPOS[a.usuario], EQUIPOS[b.usuario]
    identificadores = set()

    def comprobar(estado):
        for _ in range(25):
            resumen = api("/monitoreo/sedes")
            sedes = [s for s in resumen["sedes"] if s["sede"] in (origen, destino)]
            if (len(sedes) == 2 and resumen["simultaneas_unicas"] == 1
                    and all(s[estado] == 1 and s["registrados"] == 1 for s in sedes)):
                break
            time.sleep(.1)
        else:
            raise RuntimeError((estado, sedes))
        for n in (origen, destino):
            detalle = api(f"/sedes/{n}/monitoreo")
            [llamada] = detalle["llamadas"]
            assert llamada["estado"] == estado
            assert llamada["internos_locales"] == [n]
            assert llamada["origen"] == origen and llamada["receptores"] == [destino]
            identificadores.add(llamada["id"])
        print(estado, "una llamada en cada sede y una en el total")

    for cliente in (a, b):
        cliente.iniciar()
    try:
        llamar(a, b, observar=comprobar)
        assert len(identificadores) == 1
    finally:
        for cliente in (a, b):
            cliente.iniciar(expira=0)
            cliente.sip.close()
            cliente.rtp.close()
    for _ in range(30):
        if api("/monitoreo/sedes")["simultaneas_unicas"] == 0:
            print("Sin llamadas después del corte")
            return
        time.sleep(.1)
    raise RuntimeError("La llamada sigue visible")


if __name__ == "__main__":
    probar()
