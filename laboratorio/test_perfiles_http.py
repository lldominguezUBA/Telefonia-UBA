import json
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from perfiles_http import aplicacion


class PerfilesHTTP(unittest.TestCase):
    def setUp(self):
        self.carpeta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.mac = "00809F000001"
        self.ruta = "/DM/SIPTouch/sipconfig-" + self.mac.lower() + ".txt"
        self.clave = secrets.token_hex(32)
        (self.carpeta / "claves.json").write_text(json.dumps({self.mac: self.clave}))
        self.ficha = dict(mac=self.mac, fabricante="Alcatel", modelo="4018",
                          interno="52850200", pantalla="")
        self.interno = dict(activo=True, extension="50200")
        api = self.enterContext(patch("alcatel.api"))
        api.side_effect = lambda ruta: self.ficha if ruta.startswith("/telefonos/") else self.interno
        app = aplicacion(self.carpeta, {"ip": "127.0.0.1", "sip": 15084}, {"testclient": self.mac})
        self.c = self.enterContext(TestClient(app, backend_options={"use_uvloop": True}))

    def test_perfil(self):
        r = self.c.get(self.ruta)
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r.headers["cache-control"])
        self.assertTrue(self.clave in r.text)
        self.assertIn("display_name=50200", r.text)
        self.assertIn("registrar_port=15084", r.text)
        self.assertNotIn("password", self.c.get("/DM/SIPTouch/sipconfig.txt").text)
        self.assertEqual(self.c.head(self.ruta).content, b"")
        self.interno["activo"] = False
        self.assertEqual(self.c.get(self.ruta).status_code, 404)

    def test_limites(self):
        for nombre in ["sipconfig-00809f000002.txt", "admin.key", "claves.json", "bin4018-header", "bin4018"]:
            self.assertEqual(self.c.get("/DM/SIPTouch/" + nombre).status_code, 404)
        self.assertEqual(self.c.post(self.ruta).status_code, 405)
        self.assertEqual(self.c.get("/openapi.json").status_code, 404)
        (self.carpeta / "firmware").mkdir()
        (self.carpeta / "firmware/bin4018").write_bytes(b"prueba")
        self.assertEqual(self.c.get("/DM/SIPTouch/bin4018").content, b"prueba")
        (self.carpeta / "claves.json").write_text("{}")
        self.assertEqual(self.c.get(self.ruta).status_code, 404)
