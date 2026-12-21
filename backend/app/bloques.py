"""Bloques validados de la hoja Bloques Telefónicos, filas 5 a 83."""
import json
from pathlib import Path

BLOQUES = json.loads(Path(__file__).with_name("bloques.json").read_text(encoding="utf8"))
INICIOS = {b["inicio"] for b in BLOQUES}


def bloque(numero):
    if len(numero) == 8 and numero.isascii() and numero.isdigit():
        return next((b for b in BLOQUES if b["inicio"] <= numero <= b["fin"]), None)


# Una misma dirección puede reunir bloques de distintas dependencias.
SEDES = {}
SEDE_POR_BLOQUE = {}
_por_direccion = {}
for fila in BLOQUES:
    fila["extension_inicio"] = fila["inicio"][3:]
    fila["extension_fin"] = fila["fin"][3:]
    clave = _por_direccion.setdefault(fila["direccion"], fila["inicio"])
    sede = SEDES.setdefault(clave, {"id": clave, "direccion": fila["direccion"], "bloques": []})
    sede["bloques"].append(fila)
    SEDE_POR_BLOQUE[fila["inicio"]] = clave


def sede_de(numero):
    rango = bloque(numero)
    return SEDE_POR_BLOQUE[rango["inicio"]] if rango else None


def completo(numero: str) -> str:
    """Expande solo cinco dígitos ASCII. La asignación se valida contra los bloques."""
    if len(numero) == 5 and numero.isascii() and numero.isdigit():
        return "528" + numero
    return numero


def corto(numero: str) -> str:
    """Devuelve la marcación corta de un número UBA o conserva el valor externo."""
    if numero.startswith("528") and bloque(numero):
        return numero[3:]
    return numero
