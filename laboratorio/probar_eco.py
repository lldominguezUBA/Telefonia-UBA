"""Comprueba registro, autenticación, audio de retorno y baja en el laboratorio."""
import json
import os
from pathlib import Path
import re
import struct
import time

from iniciar import EQUIPOS, IP_SIP, RTP, api
from probar import Cliente, cabecera, recibir


def probar(codec):
    mac = next(iter(EQUIPOS))
    clave = json.loads((Path(os.environ["LAB_DIR"]) / "claves.json").read_text())[mac]
    cliente = Cliente(mac, clave)
    if codec == 8:
        cliente.sdp = cliente.sdp.replace("AVP 0", "AVP 8").replace("0 PCMU", "8 PCMA")
    try:
        cliente.iniciar()
        cliente.iniciar("*43")
        ok = recibir(cliente.sip)
        assert ok.startswith("SIP/2.0 200")
        cliente.para = cabecera(ok, "To")
        cliente.uri = re.search(r"<([^>]+)>", cabecera(ok, "Contact"))[1]
        cliente.enviar("ACK")
        puerto = int(re.search(r"m=audio (\d+)", ok)[1])
        assert RTP <= puerto <= RTP+100
        assert f"c=IN IP4 {IP_SIP}" in ok
        assert api(f"/telefonos/{mac}/estado")["estado"] == "en_linea"
        for i in range(25):
            audio = bytes([42+i]) * 160
            paquete = struct.pack("!BBHII", 128, codec, i, i*160, 777) + audio
            cliente.rtp.sendto(paquete, (IP_SIP, puerto))
            time.sleep(.02)
        recibidos = set()
        cliente.rtp.settimeout(1)
        for _ in range(25):
            paquete, par = cliente.rtp.recvfrom(4096)
            if par[0] == IP_SIP and paquete[1] & 127 == codec:
                muestra = paquete[-1]
                if 42 <= muestra < 67 and paquete.endswith(bytes([muestra])*160):
                    recibidos.add(muestra)
            if len(recibidos) >= 10:
                break
        assert len(recibidos) >= 10
        print("Eco verificado con", "PCMA" if codec else "PCMU")
        cliente.seq += 1
        cliente.enviar("BYE")
        assert recibir(cliente.sip).startswith("SIP/2.0 200")
    finally:
        cliente.iniciar(expira=0)
        cliente.sip.close()
        cliente.rtp.close()


if __name__ == "__main__":
    probar(0)
    probar(8)
