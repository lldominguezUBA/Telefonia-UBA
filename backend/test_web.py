import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import database, main
from app.acceso import iniciar_admin


class AccesoWeb(unittest.TestCase):
    def setUp(self):
        motor = create_engine("sqlite://", poolclass=StaticPool,
                              connect_args={"check_same_thread": False})
        self.addCleanup(motor.dispose)
        self.enterContext(patch.object(database, "engine", motor))
        database.Base.metadata.create_all(motor)
        with Session(motor) as db:
            self.admin = ("admin", iniciar_admin(db))
        self.client = TestClient(main.app, base_url="https://uba.test", follow_redirects=False, backend_options={"use_uvloop": True})
        self.tid, self.cid, self.oid = [str(uuid4()) for _ in range(3)]
        self.enterContext(patch.dict(os.environ, ENTRA_TENANT_ID=self.tid,
            ENTRA_CLIENT_ID=self.cid, ENTRA_CLIENT_SECRET=str(uuid4()),
            ENTRA_REDIRECT_URI="https://uba.test/auth/microsoft/callback"))
        self.ms = self.enterContext(patch("app.web_uba.aplicacion")).return_value
        self.ms.initiate_auth_code_flow.return_value = {"auth_uri": "https://login.microsoftonline.com/", "state": "abc"}
        self.claims = {"tid": self.tid, "aud": self.cid, "oid": self.oid}
        self.ms.acquire_token_by_auth_code_flow.return_value = {"id_token_claims": self.claims}
        self.cuenta = {"rol": "tecnico", "sedes": ["52850200"]}
        r = self.client.post("/usuarios", auth=self.admin, json=dict(self.cuenta, nombre="prueba"))
        self.clave = r.json()["clave"]

    def vincular(self):
        r = self.client.put("/usuarios/prueba/microsoft", auth=self.admin, json={"oid": self.oid})
        self.assertEqual(r.status_code, 200, r.text)

    def entrar(self, state="abc"):
        r = self.client.get("/auth/microsoft")
        self.assertEqual(r.status_code, 303)
        return self.client.post("/auth/microsoft/callback", data={"code": "codigo", "state": state})

    def test_sesion(self):
        self.vincular()
        self.assertEqual(self.client.get("/yo", auth=("prueba", self.clave)).status_code, 401)
        self.assertEqual(self.entrar().headers["location"], "/")
        self.assertEqual(self.client.get("/auth/sesion").json()["usuario"]["rol"], "admin_sede")
        self.assertEqual(self.client.get("/usuarios").status_code, 403)
        self.assertEqual(self.client.post("/auth/salir").status_code, 403)
        self.assertEqual(self.client.post("/auth/salir", headers={"X-UBA": "1"}).status_code, 200)
        self.assertIsNone(self.client.get("/auth/sesion").json()["usuario"])

    def test_denegar(self):
        self.assertIn("error", self.entrar().headers["location"])
        self.vincular()
        self.assertIn("error", self.entrar("otro").headers["location"])
        self.claims["tid"] = str(uuid4())
        self.assertIn("error", self.entrar().headers["location"])
        self.assertIsNone(self.client.get("/auth/sesion").json()["usuario"])

    def test_baja(self):
        self.vincular()
        self.entrar()
        r = self.client.put("/usuarios/prueba", auth=self.admin, json=dict(self.cuenta, activo=False))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(self.client.get("/auth/sesion").json()["usuario"])
        self.assertIn("error", self.entrar().headers["location"])

    def test_administracion_por_correo(self):
        datos = dict(self.cuenta, nombre="prueba@uba.ar")
        r = self.client.post("/accesos", auth=self.admin, json=datos)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertNotIn("clave", r.json())
        self.assertEqual(self.client.post("/accesos", auth=self.admin, json=datos).status_code, 409)
        self.assertEqual(self.client.post("/accesos", auth=self.admin,
                          json=dict(datos, nombre="otro@example.org")).status_code, 422)
        cuentas = self.client.get("/accesos", auth=self.admin).json()
        self.assertIn(datos["nombre"], [u["nombre"] for u in cuentas])
        self.assertTrue(all("clave" not in u and "resumen" not in u for u in cuentas))
        r = self.client.put("/usuarios/prueba%40uba.ar/microsoft", auth=self.admin, json={"oid": self.oid})
        self.assertEqual(r.status_code, 200)
        self.entrar()
        self.assertEqual(self.client.get("/yo").json()["nombre"], datos["nombre"])
        self.assertEqual(self.client.get("/accesos").status_code, 403)
        self.assertEqual(self.client.post("/accesos", headers={"X-UBA": "1"}, json=datos).status_code, 403)
        self.assertEqual(self.client.put("/usuarios/admin", auth=self.admin, json=self.cuenta).status_code, 409)

    def test_sede_solo_consulta(self):
        for numero in ("52850200", "52851000"):
            r = self.client.post("/internos", auth=self.admin, json={"numero": numero, "nombre": "Prueba"})
            self.assertEqual(r.status_code, 201)
            r = self.client.post("/dispositivos", auth=self.admin, json={
                "mac": "0200" + numero, "interno": numero, "fabricante": "Lab", "modelo": "SIP"})
            self.assertEqual(r.status_code, 201)
        self.vincular()
        self.entrar()
        self.assertEqual([s["sede"] for s in self.client.get("/monitoreo/sedes").json()["sedes"]], ["52850200"])
        self.assertEqual([s["interno"] for s in self.client.get("/dispositivos").json()], ["52850200"])
        self.assertEqual([s["numero"] for s in self.client.get("/internos").json()], ["52850200"])
        for ruta in ("/sedes/52851000/internos", "/internos/51000", "/usuarios", "/accesos",
                     "/internos/50200/llamadas", "/telefonos/020052850200/configuracion"):
            self.assertEqual(self.client.get(ruta).status_code, 403, ruta)
        for ruta in ("/telefonos", "/internos", "/dispositivos", "/usuarios"):
            r = self.client.post(ruta, headers={"X-UBA": "1"}, json={})
            self.assertEqual(r.status_code, 403, ruta)

    def test_ingreso_visual(self):
        r = self.client.get("/telefonos/alta")
        self.assertEqual(r.headers["location"], "/")
        self.assertNotIn("www-authenticate", r.headers)
        self.assertFalse(self.client.get("/auth/sesion").json()["laboratorio"])
        r = self.client.post("/auth/laboratorio", headers={"X-UBA": "1"},
                             json={"nombre": "prueba", "clave": self.clave})
        self.assertEqual(r.status_code, 403)

    def test_retorno_local_piloto(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        import json
        from app.web_uba import configuracion
        with TemporaryDirectory() as carpeta:
            archivo = Path(carpeta) / "entra.json"
            self.enterContext(patch.dict(os.environ, UBA_ACCESO_LOCAL="1", ENTRA_ARCHIVO=str(archivo)))
            config = dict(ENTRA_TENANT_ID=self.tid, ENTRA_CLIENT_ID=self.cid,
                          ENTRA_CLIENT_SECRET=str(uuid4()))
            for host in ("localhost:8025", "uba.test", "localhost.ejemplo.org", "localhost@ejemplo.org"):
                uri = f"http://{host}/auth/microsoft/callback"
                archivo.write_text(json.dumps(dict(config, ENTRA_REDIRECT_URI=uri)))
                from app.privacidad import proteger_prueba
                proteger_prueba(archivo)
                self.assertEqual(bool(configuracion()), host == "localhost:8025")
                if os.name == "nt":
                    import subprocess
                    subprocess.run(["icacls", archivo, "/grant", "*S-1-1-0:R"],
                                   check=True, stdout=subprocess.DEVNULL)
                else:
                    archivo.chmod(0o644)
                self.assertIsNone(configuracion())
                archivo.unlink()
