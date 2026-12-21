import json
import secrets
import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from alcatel import asignaciones, Servidor


class PruebaTftp(unittest.TestCase):
    def setUp(self):
        self.mac = "020000000011"
        self.clave = secrets.token_hex(32)
        self.carpeta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.claves = self.carpeta / "claves.json"
        self.claves.write_text(json.dumps({self.mac: self.clave}))
        self.ficha = dict(mac=self.mac, fabricante="Alcatel", modelo="4018", interno="52850200",
                          pantalla="Recepción\r\nproxy_addr=otro")
        self.interno = dict(activo=True, extension="50200")
        consulta = self.enterContext(patch("alcatel.api"))
        consulta.side_effect = lambda ruta: self.ficha if ruta.startswith("/telefonos/") else self.interno
        red = {"ip": "127.0.0.1", "sip": 15084}
        self.servidor = self.enterContext(Servidor(self.carpeta, red, {"127.0.0.1": self.mac}, 0))
        threading.Thread(target=self.servidor.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(self.servidor.shutdown)

    def descargar(self, nombre, operacion=1):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(2)
            sock.sendto(bytes([0, operacion]) + nombre.encode() + b"\0octet\0", self.servidor.server_address)
            cuerpo = bytearray()
            while True:
                paquete, origen = sock.recvfrom(516)
                if paquete[:2] == b"\0\x05":
                    return None
                self.assertEqual(paquete[:2], b"\0\x03")
                cuerpo.extend(paquete[4:])
                sock.sendto(b"\0\x04" + paquete[2:4], origen)
                if len(paquete) < 516:
                    return cuerpo

    def test_configuracion(self):
        comun = self.descargar("sipconfig.txt")
        self.assertIn(b"registrar_port=15084", comun)
        self.assertNotIn(b"password", comun)
        nombre = f"sipconfig-{self.mac}.txt"
        perfil = self.descargar(nombre)
        self.assertTrue(self.clave.encode() in perfil)
        self.assertEqual(perfil.count(b"proxy_addr="), 1)
        self.interno["activo"] = False
        self.assertIsNone(self.descargar(nombre))
        self.interno["activo"] = True
        self.claves.write_text("{}")
        self.assertIsNone(self.descargar(nombre))

    def test_restricciones(self):
        for nombre in ["claves.json", "../admin.key", "sipconfig-020000000022.txt", "noesip4018"]:
            self.assertIsNone(self.descargar(nombre))
        self.assertIsNone(self.descargar("sipconfig.txt", 2))
        self.ficha["modelo"] = "4038"
        self.assertIsNone(self.descargar("sipconfig.txt"))
        with self.assertRaises(ValueError):
            asignaciones([("10.8.1.30", self.mac), ("10.8.1.127", self.mac)])

    def test_binario_sintetico(self):
        carpeta = self.carpeta / "firmware"
        carpeta.mkdir()
        prueba = secrets.token_bytes(1024)
        (carpeta / "datsip4018").write_bytes(prueba)
        self.assertEqual(self.descargar("datsip4018"), prueba)
