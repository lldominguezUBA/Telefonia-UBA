"""Comprueba dos registros y simula la marcación de cinco dígitos sin llamar."""
import argparse
import json
import os
from pathlib import Path
import re

from iniciar import api, PUERTO


def verificar(a, b):
    lineas = []
    for mac in (a, b):
        equipo = api("/telefonos/" + mac + "/estado")
        if not equipo["interno"]:
            raise ValueError(f"{mac} no tiene interno")
        interno = api("/internos/" + equipo["interno"])
        numero = interno["extension"]
        print(mac, numero, equipo["estado"], "firmware", equipo["firmware_informado"] or "sin informar")
        if not interno["activo"] or not numero or len(numero) != 5 or equipo["rechazo"]:
            raise ValueError(f"Revisá la asignación o el rechazo de llamadas de {mac}")
        lineas.append((mac, numero, equipo["estado"]))
    if lineas[0][1] == lineas[1][1]:
        raise ValueError("Para esta prueba se requieren internos distintos")
    for origen, destino in (lineas, lineas[::-1]):
        ruta = api("/rutas/simular", dict(mac=origen[0], destino=destino[1]))
        print(origen[1], "→", destino[1], ruta["motivo"], "equipos", ruta["equipos_destino"])
        if (ruta["tipo"] != "interno" or ruta["desvio"] or ruta["etapas"]
                or ruta["equipos_destino"] != 1):
            raise ValueError("Revisá la ruta, los desvíos y las cuentas compartidas")
    if any(estado != "en_linea" for _, _, estado in lineas):
        raise ValueError("Verificá el registro SIP de ambos equipos")
    print("Marcá *43 en cada teléfono y después probá los dos sentidos.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mac", nargs=2)
    args = parser.parse_args()
    macs = [m.replace(":", "").replace("-", "").upper() for m in args.mac]
    if not all(re.fullmatch("[A-F0-9]{12}", m) for m in macs):
        parser.error("MAC inválida")
    red = json.loads((Path(os.environ["LAB_DIR"]) / "red.json").read_text())
    if red["api"] != PUERTO:
        parser.error("LAB_DIR y LAB_INSTANCIA no coinciden")
    try:
        verificar(*macs)
    except ValueError as exc:
        parser.error(str(exc))
