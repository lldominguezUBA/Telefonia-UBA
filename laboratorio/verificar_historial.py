"""Contrasta los historiales de los cuatro internos tras probar_secretaria y probar_estado."""
from iniciar import api, EQUIPOS, SECRETARIA


def historial(numero, filtros):
    return api(f"/internos/{numero}/llamadas?{filtros}")


if __name__ == "__main__":
    if not SECRETARIA:
        raise SystemExit("Se requiere LAB_SECRETARIA=1")
    origen, jefe, primero, segundo = EQUIPOS.values()
    realizadas = historial(origen, "sentido=saliente")
    recibidas = historial(jefe, "sentido=entrante")
    assert len({r["id"] for r in recibidas}) == len(recibidas)
    for asistente in (primero, segundo):
        atendidas = historial(asistente, "sentido=entrante&estado=atendida")
        assert any(r["destino"] == jefe and r["atendio"] == asistente
                   and r["origen"] == origen and r["conversacion_ms"] > 0
                   and r["id"] in {x["id"] for x in realizadas}
                   and r["id"] in {x["id"] for x in recibidas} for r in atendidas)
    rechazos = historial(jefe, "estado=rechazada")
    assert any(r["motivo"] == "rechazo_por_configuracion" and r["conversacion_ms"] == 0
               for r in rechazos)
    print(f"{len(recibidas)} llamadas entrantes a jefatura, {len(rechazos)} rechazadas.")
    print("Origen, destino, asistentes y tiempos verificados.")
