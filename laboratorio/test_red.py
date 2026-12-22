import os
from pathlib import Path
import tempfile
import unittest
from xml.etree.ElementTree import fromstring

from red import direccion, perfil
from telefono import cambiar
from permisos import privado, proteger_prueba


class Red(unittest.TestCase):
    def test_solo_sip_en_red(self):
        plantilla = Path(__file__).with_name("freeswitch.xml").read_text()
        xml = fromstring(perfil(plantilla, "192.168.90.10", 15078, 33800, "8022"))
        params = {p.get("name"): p.get("value") for p in xml.iter("param")}
        for nombre in ("sip-ip", "rtp-ip", "challenge-realm", "force-register-domain",
                       "force-register-db-domain"):
            self.assertEqual(params[nombre], "192.168.90.10")
        for nombre in ("url", "gateway-url"):
            self.assertTrue(params[nombre].startswith("http://127.0.0.1:8022/"))
        self.assertEqual(params["rtp-end-port"], "33900")
        for ip in ("0.0.0.0", "255.255.255.255", "8.8.8.8", "no-es-ip"):
            with self.assertRaises(ValueError):
                direccion(ip)

    def test_cuentas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta)
            proteger_prueba(ruta)
            archivo = ruta / "claves.json"
            archivo.write_text("{}")
            mac = "020000000003"
            clave = cambiar(ruta, mac, False)
            self.assertEqual(len(clave), 64)
            self.assertTrue(clave == cambiar(ruta, mac, False))
            self.assertTrue(privado(archivo))
            cambiar(ruta, mac, True)
            self.assertEqual(archivo.read_text(), "{}")
            self.assertTrue(clave != cambiar(ruta, mac, False))


class Piloto(unittest.TestCase):
    def test_activar_y_revertir_error(self):
        import json
        from unittest.mock import patch
        from uuid import uuid4
        from entra import activar, PUERTO
        datos = [str(uuid4()) for _ in range(4)]
        usuario = dict(nombre="prueba@uba.ar", activo=True, oid=None)
        with tempfile.TemporaryDirectory() as tmp, patch("entra.api") as api, patch("entra.autorizada"), patch("entra.urlopen") as abrir:
            carpeta = Path(tmp)
            proteger_prueba(carpeta)
            (carpeta / "red.json").write_text(json.dumps(dict(api=PUERTO)))
            api.side_effect = [[usuario], {"configurado": False}, [usuario], {"configurado": True}]
            with self.assertRaises(ValueError):
                activar(carpeta, usuario["nombre"], *datos)
            archivo = carpeta / "entra.json"
            self.assertFalse(archivo.exists())
            abrir.return_value.__enter__.return_value.read.return_value = json.dumps(dict(oid=datos[2]))
            activar(carpeta, usuario["nombre"], *datos)
            self.assertTrue(privado(archivo))
            self.assertEqual(json.loads(archivo.read_text())["ENTRA_CLIENT_ID"], datos[1])
