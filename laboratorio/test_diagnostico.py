import unittest

from diagnostico_tftp import pedido


class Diagnostico(unittest.TestCase):
    def test_lectura(self):
        for nombre in (b"noesip4018", b"datsip4018", b"sipconfig-00809FDA1F85.txt"):
            datos = b"\x00\x01/telefono/" + nombre + b"\0octet\0blksize\x001024\0"
            self.assertEqual(pedido(datos), nombre.decode())

    def test_ignora_otros(self):
        for paquete in (b"", b"\0\2archivo\0octet\0", b"\0\1archivo\0octet",
                        b"\0\1clave?valor\0octet\0", b"\0\1a\nb\0netascii\0"):
            self.assertIsNone(pedido(paquete))

    def test_cierra_tras_ambos_pedidos(self):
        from unittest.mock import patch
        from diagnostico_tftp import observar
        with patch("diagnostico_tftp.socket.socket") as crear, patch("builtins.print"):
            sock = crear.return_value.__enter__.return_value
            def solicitud(ip, nombre):
                return b"\x00\x01" + nombre + b"\0octet\0", (ip, 1000)
            a, b = "10.8.1.30", "10.8.1.249"
            sock.recvfrom.side_effect = [solicitud(a, b"sipconfig.txt"), solicitud(b, b"noesip4018"),
                                         solicitud(a, b"datsip4018")]
            observar("127.0.0.1", 1069, {a, b}, 60)
            self.assertEqual(sock.recvfrom.call_count, 3)
            crear.return_value.__exit__.assert_called_once()
