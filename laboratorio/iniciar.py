"""Levanta una API y una instancia de FreeSWITCH exclusivas de laboratorio."""
import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from urllib.request import Request, urlopen

import psycopg

from red import direccion, perfil

IP_SIP = direccion(os.getenv("LAB_IP", "127.0.0.1"))
BASE = Path(__file__).resolve().parent
PARALELO = os.getenv("LAB_PARALELO") == "1"
SECRETARIA = os.getenv("LAB_SECRETARIA") == "1"
PUERTO = "8015" if PARALELO else "8013"
SIP = 15062 if PARALELO else 15060
RTP = 32200 if PARALELO else 32000
if SECRETARIA:
    PUERTO, SIP, RTP = "8016", 15064, 32400
INSTANCIA = int(os.getenv("LAB_INSTANCIA", "0"))
if INSTANCIA:
    if not 4 <= INSTANCIA <= 99:
        sys.exit("LAB_INSTANCIA debe estar entre 4 y 99")
    PUERTO = str(8013 + INSTANCIA)
    SIP = 15060 + 2 * INSTANCIA
    RTP = 32000 + 200 * INSTANCIA
URL = "http://127.0.0.1:" + PUERTO
EQUIPOS = {"020000000001": "52850200", "020000000002": "52851000"}

if SECRETARIA:
    EQUIPOS.update({"020000000003": "52852600", "020000000004": "52854150"})
if os.getenv("LAB_CAPTURA") == "1":
    EQUIPOS["020000000005"] = "52850201"

def autorizada(*args, **kwargs):
    req = Request(*args, **kwargs)
    clave = (Path(os.environ["LAB_DIR"]) / "admin.key").read_text().strip()
    req.add_header("Authorization", "Basic " + base64.b64encode(("admin:" + clave).encode()).decode())
    return req


def api(ruta, datos=None):
    req = autorizada(URL + ruta, json.dumps(datos).encode() if datos else None,
                  {"Content-Type": "application/json"})
    with urlopen(req, timeout=3) as r:
        return json.load(r)


def iniciar():
    nombre = "uba_sip_lab_2" if PARALELO else "uba_sip_lab"
    if SECRETARIA:
        nombre = "uba_sip_secretaria"
    if INSTANCIA:
        nombre = f"uba_sip_lab_{INSTANCIA}"
    if os.getenv("PGDATABASE") != nombre or not os.getenv("PGHOST", "").startswith("/"):
        sys.exit(f"Usá una base local exclusiva {nombre} con PGHOST de socket Unix")
    carpeta = Path(os.environ["LAB_DIR"]).resolve()
    os.umask(0o077)
    carpeta.mkdir(mode=0o700)
    claves = {mac: secrets.token_hex(32) for mac in EQUIPOS}
    token = secrets.token_hex(32)
    cdr_token = secrets.token_hex(32)
    (carpeta / "claves.json").write_text(json.dumps(claves))
    plantilla = (BASE / "freeswitch.xml").read_text()
    plantilla = perfil(plantilla, IP_SIP, SIP, RTP, PUERTO)
    (carpeta / "red.json").write_text(json.dumps(dict(ip=IP_SIP, sip=SIP, rtp=[RTP, RTP+100], api=PUERTO)))
    (carpeta / "freeswitch.xml").write_text(plantilla.replace("TOKEN_LOCAL", token).replace("TOKEN_CDR", cdr_token))
    with psycopg.connect("") as db:
        print("PostgreSQL", db.execute("SHOW server_version").fetchone()[0], flush=True)
        if db.execute("SELECT to_regclass('internos')").fetchone()[0]:
            sys.exit("Se requiere una base de laboratorio vacía")
    env = dict(os.environ, FS_CORE_DB=str(carpeta / "db/core.db"),
               CDR_TOKEN=cdr_token, SOFIA_DB=str(carpeta / "db/sofia_reg_internal.db"),
               SOFIA_PID=str(carpeta / "run/freeswitch.pid"), SIP_DOMINIO=IP_SIP, FS_TOKEN=token,
               SIP_CLAVES_ARCHIVO=str(carpeta / "claves.json"), SIP_ECO_LAB="1")
    with (carpeta / "admin.key").open("x") as archivo:
        subprocess.run([sys.executable, "-m", "app.inicializar"], cwd=BASE.parent / "backend",
                       env=env, stdout=archivo, check=True)
    app = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app",
                            "--host", "127.0.0.1", "--port", PUERTO],
                           cwd=BASE.parent / "backend", env=env)
    try:
        for _ in range(50):
            time.sleep(.1)
            if app.poll() is not None:
                sys.exit("No se pudo iniciar la API")
            try:
                api("/salud")
                break
            except OSError:
                continue
        else:
            sys.exit("La API no respondió")
        for mac, numero in EQUIPOS.items():
            api("/internos", dict(numero=numero, nombre="Prueba " + numero))
            api("/dispositivos", dict(mac=mac, fabricante="Lab", modelo="SIP", interno=numero))
        args = [os.getenv("FS_BIN", "freeswitch"), "-nf", "-nonat", "-np", "-base", str(carpeta),
                "-conf", str(carpeta), "-mod", os.environ["FS_MOD"]]
        for sub in ("log", "run", "db", "temp", "certs"):
            (carpeta / sub).mkdir()
            args.extend(["-" + sub, str(carpeta / sub)])
        subprocess.run(args, check=True)
    finally:
        app.terminate()
        app.wait()


if __name__ == "__main__":
    iniciar()
