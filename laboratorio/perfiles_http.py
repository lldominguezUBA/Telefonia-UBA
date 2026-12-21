"""Perfiles Alcatel para un segmento de prueba aislado, sin acceso al panel."""
import logging
from urllib.error import HTTPError

from fastapi import FastAPI, Request, Response

from alcatel import BINARIOS, contenido

LOG = logging.getLogger("alcatel")
CABECERAS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


def aplicacion(carpeta, red, equipos):
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, redirect_slashes=False)

    @app.api_route("/DM/SIPTouch/{nombre}", methods=["GET", "HEAD"])
    def descargar(nombre: str, request: Request):
        """Solo entrega archivos del 4018 asignado a la IP de origen."""
        ip = request.client.host if request.client else None
        mac = equipos.get(ip)
        nombre = nombre.lower()
        if not mac or request.url.query or nombre not in BINARIOS | {
                "sipconfig.txt", f"sipconfig-{mac.lower()}.txt"}:
            return Response(status_code=404, headers=CABECERAS)
        try:
            datos = contenido(carpeta, red, mac, nombre)
        except HTTPError as exc:
            return Response(status_code=404 if exc.code == 404 else 503, headers=CABECERAS)
        except (FileNotFoundError, PermissionError):
            LOG.warning("Archivo no disponible para %s (%s)", ip, nombre)
            return Response(status_code=404, headers=CABECERAS)
        except (OSError, ValueError, KeyError, TypeError):
            return Response(status_code=503, headers=CABECERAS)
        tipo = "application/octet-stream" if nombre in BINARIOS else "text/plain"
        LOG.info("Perfil HTTP solicitado por %s (%s)", ip, nombre)
        return Response(datos, media_type=tipo, headers=CABECERAS)

    return app
