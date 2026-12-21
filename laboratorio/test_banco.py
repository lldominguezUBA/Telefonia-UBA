from unittest import TestCase
from banco import configuracion, URL
from alcatel import asignaciones


class Banco(TestCase):
    def test_opciones(self):
        equipos = asignaciones([("192.168.240.11", "020000000011"), ("192.168.240.12", "020000000012")])
        conf = configuracion("enxprueba", equipos)
        self.assertIn("interface=enxprueba\n", conf)
        self.assertIn("dhcp-ignore=tag:!known", conf)
        self.assertEqual(conf.count("dhcp-host="), 2)
        valor = bytes.fromhex(conf.split("dhcp-option-force=43,")[1].strip().replace(":", ""))
        self.assertEqual(valor[:2], bytes([67, len(URL)]))
        self.assertEqual(valor[2:].decode("ascii"), URL)

    def test_rechaza_interfaz_actual_y_comodines(self):
        for interfaz in ("enp1s0", "lo", "*", "eth*", "virbr0", "eth0\nport=53"):
            with self.assertRaises(ValueError):
                configuracion(interfaz, {})
