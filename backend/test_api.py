import base64
import secrets
from unittest.mock import patch
from urllib.parse import urlencode
from xml.etree.ElementTree import fromstring
import asyncio
import json
import unittest

from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app import database, main
from app.rutas import resolver
from app.acceso import iniciar_admin


async def solicitar(metodo, ruta, datos, token=None, cuenta=None):
    headers = [(b"content-type", b"application/json")]
    body = json.dumps(datos).encode()
    if cuenta:
        headers.append((b"authorization", b"Basic " + base64.b64encode(cuenta.encode())))
    if token:
        headers = [(b"authorization", b"Basic " + base64.b64encode(("fs:" + token).encode())),
                   (b"content-type", b"application/x-www-form-urlencoded")]
        body = urlencode(datos).encode()
    mensajes = []

    async def recibir():
        return {"type": "http.request", "body": body}

    async def enviar(mensaje):
        mensajes.append(mensaje)

    ruta, _, consulta = ruta.partition("?")
    await main.app({
        "type": "http", "method": metodo, "path": ruta, "query_string": consulta.encode(),
        "headers": headers,
    }, recibir, enviar)
    if token and mensajes[0]["status"] == 200:
        return 200, fromstring(mensajes[1]["body"])
    return mensajes[0]["status"], json.loads(mensajes[1]["body"] or b"null")


class Inventario(unittest.TestCase):
    def setUp(self):
        motor = create_engine("sqlite://", poolclass=StaticPool,
                              connect_args={"check_same_thread": False})
        self.addCleanup(motor.dispose)
        self.addCleanup(setattr, database, "engine", database.engine)
        database.engine = motor
        with motor.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        database.Base.metadata.create_all(motor)
        with database.Session(motor) as db:
            self.admin = "admin:" + iniciar_admin(db)
        self.cuenta = self.admin

    def pedir(self, metodo, ruta, estado, datos=None):
        codigo, cuerpo = asyncio.run(solicitar(metodo, ruta, datos, cuenta=None if ruta == "/freeswitch/xml" else self.cuenta))
        self.assertEqual(codigo, estado, cuerpo)
        return cuerpo

    def test_reasignacion_inventario(self):
        origen, destino = "52850200", "52851000"
        mac = "020000000003"
        for n in (origen, destino):
            self.pedir("POST", "/internos", 201, dict(numero=n, nombre="Prueba"))
        modelo = dict(modelo="7821", fabricante="Cisco")
        self.pedir("POST", "/telefonos", 201, dict(modelo, mac=mac, sede=origen,
                   interno=origen, descripcion="Mesa", pantalla="Recepción"))
        self.pedir("PUT", "/dispositivos/" + mac, 200, dict(modelo, interno=destino))
        ficha = self.pedir("GET", "/telefonos/" + mac, 200)
        self.assertEqual(ficha, dict(modelo, mac=mac, interno=destino, sede=destino,
                                    descripcion="Mesa", pantalla="Recepción"))
        self.assertTrue(self.pedir("GET", "/internos/" + origen, 200)["activo"])

    def test_inventario(self):
        self.pedir("GET", "/salud", 200)
        interno = dict(numero="52850200", nombre="Mesa")
        equipo = dict(mac="aa:bb:cc:00:11:22", modelo="X", fabricante="Cisco", interno="52850200")
        ruta = "/dispositivos/AABBCC001122"
        self.pedir("POST", "/internos", 422, dict(interno, numero="abc"))
        self.pedir("POST", "/dispositivos", 422, dict(equipo, mac="abc"))
        self.pedir("POST", "/dispositivos", 409, equipo)
        self.pedir("POST", "/internos", 201, interno)
        self.pedir("POST", "/internos", 409, interno)
        self.assertEqual(self.pedir("GET", "/internos", 200)[0]["numero"], "52850200")
        self.pedir("PUT", "/internos/52850200", 200, dict(nombre="Mesa", activo=False))
        self.assertFalse(self.pedir("GET", "/internos/52850200", 200)["activo"])
        self.pedir("POST", "/dispositivos", 201, equipo)
        self.pedir("POST", "/dispositivos", 409, dict(equipo, mac="AABBCC001122"))
        self.assertEqual(len(self.pedir("GET", "/dispositivos", 200)), 1)
        self.pedir("DELETE", "/internos/52850200", 409)
        self.pedir("PUT", ruta, 200, dict(modelo="X", fabricante="Cisco"))
        self.assertIsNone(self.pedir("GET", ruta, 200)["interno"])
        self.pedir("DELETE", "/internos/52850200", 204)
        self.pedir("DELETE", ruta, 204)
        self.pedir("GET", ruta, 404)

    def test_telefonia(self):
        token = secrets.token_hex(32)
        dominio = "lab.invalid"
        claves = {}
        for numero in ("52850201", "52851000"):
            self.pedir("POST", "/internos", 201, dict(numero=numero, nombre="Lab"))
        modelos = self.pedir("GET", "/modelos", 200)
        self.assertEqual(set(modelos["Cisco"]), {"7821", "8845", "8851", "9841", "9861"})
        self.assertEqual(set(modelos["Alcatel"]), {"4018", "4038"})
        for marca, opciones in modelos.items():
            for modelo in opciones:
                mac = f"02A00000{modelo}"
                claves[mac] = secrets.token_hex(32)
                self.pedir("POST", "/dispositivos", 201, dict(
                    fabricante=marca, modelo=modelo, mac=mac,
                    interno="52850201" if modelo == "4018" else "52851000"))

        def consulta(datos):
            estado, doc = asyncio.run(solicitar("POST", "/freeswitch/xml", datos, token))
            self.assertEqual(estado, 200)
            return doc

        def llamada(destino, autorizado="true"):
            doc = consulta({"section": "dialplan", "Caller-Context": "uba",
                            "Caller-Destination-Number": destino,
                            "variable_sip_auth_username": "02a000004018",
                            "variable_sip_auth_realm": dominio,
                            "variable_sip_authorized": autorizado})
            return doc.findall(".//action")[-1].attrib

        self.pedir("POST", "/freeswitch/xml", 401, {})
        with patch.dict("os.environ", FS_TOKEN=token, SIP_DOMINIO=dominio,
                        SIP_CLAVES=json.dumps(claves), SIP_GATEWAY="lab", SIP_CELULARES=""):
            for mac, clave in claves.items():
                datos = dict(section="directory", user=mac.lower(), domain=dominio)
                self.assertEqual(consulta(datos).find(".//param").get("value"), clave)
            self.assertEqual(llamada("52851000")["data"].count("sofia_contact"), 6)
            self.assertEqual(llamada("52851000", "false")["application"], "hangup")
            celular = "+5491100000000"
            self.assertEqual(llamada(celular)["application"], "hangup")
            self.pedir("POST", "/troncales", 201, dict(gateway="lab", descripcion="Lab",
                                                       activa=True, tipo="nacional"))
            self.pedir("PUT", "/dispositivos/02A000004018/perfil", 200, dict(nivel="nacional"))
            self.assertEqual(llamada(celular)["data"], "sofia/gateway/lab/" + celular)
            self.assertEqual(llamada(celular + ",x")["application"], "hangup")
            self.pedir("PUT", "/internos/52851000", 200, dict(nombre="Lab", activo=False))
            self.assertIsNone(consulta(datos).find(".//user"))
            self.assertEqual(llamada("52851000")["application"], "hangup")

    def test_simular(self):
        mac = "020000000001"
        celular = "+5491100000000"

        def simular(destino, estado=200):
            return self.pedir("POST", "/rutas/simular", estado,
                              dict(mac="02:00:00:00:00:01", destino=destino))

        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid", SIP_CELULARES="",
                        SIP_CLAVES=json.dumps({mac: secrets.token_hex(32)})):
            self.assertEqual(simular("52850200")["motivo"], "origen_sin_cuenta_activa")
            self.pedir("POST", "/internos", 201, dict(numero="52850200", nombre="Lab"))
            self.pedir("POST", "/dispositivos", 201, dict(
                fabricante="Cisco", modelo="7821", mac=mac, interno="52850200"))
            self.assertEqual(simular("1")["motivo"], "destino_sin_cuenta_activa")
            self.assertEqual(simular(celular)["motivo"], "celulares_no_habilitados")
            self.assertEqual(simular(celular + " ")["motivo"], "formato_no_admitido")
            self.pedir("PUT", f"/dispositivos/{mac}/perfil", 200, dict(nivel="nacional"))
            self.assertEqual(simular(celular)["motivo"], "sin_troncal_activa")
            for invalida in ("[", "[]"):
                with patch.dict("os.environ", SIP_CLAVES=invalida):
                    simular("52850200", 503)

    def test_catalogo_y_comunicacion(self):
        catalogo = self.pedir("GET", "/modelos", 200)
        nuevo = dict(fabricante="Cisco", modelo="7821", requisitos="Validar firmware SIP")
        self.pedir("POST", "/modelos", 409, nuevo)
        nuevo.update(fabricante="Lab", modelo="Extra")
        self.pedir("POST", "/modelos", 201, nuevo)
        self.pedir("POST", "/modelos", 409, nuevo)
        equipos = {}
        for marca, modelos in self.pedir("GET", "/modelos", 200).items():
            for modelo in modelos:
                numero = str(52850201 + len(equipos))
                mac = "0200" + numero
                equipos[mac] = numero
                self.pedir("POST", "/internos", 201, dict(numero=numero, nombre="Prueba"))
                self.pedir("POST", "/dispositivos", 201, dict(
                    fabricante=marca, modelo=modelo, mac=mac, interno=numero))
        self.assertEqual(len(equipos), 8)
        claves = {mac: secrets.token_hex(32) for mac in equipos}
        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid", SIP_CLAVES=json.dumps(claves)):
            for mac, origen in equipos.items():
                for destino in equipos.values():
                    if origen != destino:
                        resultado = self.pedir("POST", "/rutas/simular", 200, dict(mac=mac, destino=destino))
                        self.assertEqual((resultado["tipo"], resultado["equipos_destino"]), ("interno", 1))

    def test_bloques(self):
        bloques = self.pedir("GET", "/bloques", 200)
        self.assertEqual(len(bloques), 79)
        self.assertEqual(len({b["dependencia"] for b in bloques}), 23)
        self.assertEqual(sum(b["lineas"] for b in bloques), 15760)
        anterior = ""
        for b in bloques:
            self.assertLess(anterior, b["inicio"])
            self.assertEqual(int(b["fin"]) - int(b["inicio"]) + 1, b["lineas"])
            anterior = b["fin"]
        troncales = self.pedir("GET", "/troncales", 200)
        self.assertEqual(len(troncales), 81)
        self.assertFalse(any(t["activa"] for t in troncales))

    def test_rutas_de_todos_los_bloques(self):
        with database.Session(database.engine) as db:
            bloques = self.pedir("GET", "/bloques", 200)
            db.query(database.Troncal).filter_by(tipo="sede").update({"activa": True})
            for i, bloque in enumerate(bloques):
                origen = bloques[i-1]["inicio"]
                for destino in (bloque["inicio"], bloque["fin"]):
                    ruta = resolver(db, "lab", destino, {"lab": (origen, "")}, "lab.invalid")
                    self.assertEqual(ruta.puente, f"sofia/gateway/uba_{bloque['inicio']}/{destino}")

    def test_troncales(self):
        token = secrets.token_hex(32)
        mac, otra = "020000000001", "020000000002"
        numero = "52850200"
        self.pedir("POST", "/internos", 201, dict(numero=numero, nombre="Lab"))
        claves = {m: secrets.token_hex(32) for m in (mac, otra)}
        for m in claves:
            self.pedir("POST", "/dispositivos", 201, dict(
                fabricante="Cisco", modelo="7821", mac=m, interno=numero))

        def ruta(destino, equipo=mac):
            return self.pedir("POST", "/rutas/simular", 200, dict(mac=equipo, destino=destino))

        def activar(nombre):
            url = "/troncales/" + nombre
            datos = self.pedir("GET", url, 200)
            datos.pop("gateway")
            self.pedir("PUT", url, 200, dict(datos, activa=True))

        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid", FS_TOKEN=token,
                        SIP_CLAVES=json.dumps(claves)):
            self.assertEqual(ruta("52870000")["motivo"], "sin_troncal_activa")
            activar("uba_52870000")
            self.assertEqual(ruta("52870000")["tipo"], "sede")
            self.assertEqual(ruta("52870999")["tipo"], "sede")
            self.assertEqual(ruta("52871000")["tipo"], "rechazo")
            self.assertEqual(ruta("52852500")["tipo"], "rechazo")
            alta = dict(descripcion="Sede", tipo="sede", bloques=["52870000"],
                        activa=True, gateway="principal", prioridad=1)
            self.pedir("POST", "/troncales", 422, dict(alta, gateway="a/b"))
            self.pedir("POST", "/troncales", 422, dict(alta, bloques=["52870001"]))
            self.pedir("POST", "/troncales", 201, alta)
            self.pedir("POST", "/troncales", 409, alta)
            self.assertEqual(ruta("52870000")["troncal"], "principal")
            self.pedir("DELETE", "/troncales/principal", 204)
            self.pedir("GET", "/troncales/principal", 404)
            activar("salida_nacional")
            activar("salida_internacional")
            celular, exterior = "+5491100000000", "+12025550100"
            perfil = f"/dispositivos/{mac}/perfil"
            self.assertEqual(self.pedir("GET", perfil, 200)["nivel"], "local")
            self.assertEqual(ruta(celular)["tipo"], "rechazo")
            entrada = dict(troncal="salida_nacional", origen=exterior, destino="+5411" + numero)
            def entrante(**cambios):
                return self.pedir("POST", "/rutas/simular-entrada", 200, dict(entrada, **cambios))
            self.assertEqual(entrante()["tipo"], "rechazo")
            self.assertEqual(entrante(troncal="uba_52870000", origen="52870003")["equipos_destino"], 2)
            self.assertEqual(entrante(troncal="uba_52870000", origen="52871001")["tipo"], "rechazo")
            self.pedir("PUT", perfil, 200, dict(nivel="nacional"))
            self.assertEqual(entrante()["equipos_destino"], 1)
            self.assertEqual(entrante(destino=celular)["tipo"], "rechazo")
            self.assertEqual(ruta(celular)["tipo"], "celular")
            self.assertEqual(ruta(celular, otra)["tipo"], "rechazo")
            self.assertEqual(ruta(exterior)["tipo"], "rechazo")
            self.pedir("PUT", perfil, 200, dict(nivel="internacional"))
            self.assertEqual(ruta(exterior)["tipo"], "internacional")
            self.assertEqual(ruta(celular)["tipo"], "celular")
            self.assertEqual(ruta("+541100000000")["tipo"], "rechazo")
            campos = {"section": "dialplan", "Caller-Context": "uba_entrada",
                      "Caller-Destination-Number": numero, "Caller-Caller-ID-Number": exterior,
                      "variable_sip_gateway_name": "salida_nacional"}
            estado, doc = asyncio.run(solicitar("POST", "/freeswitch/xml", campos, token))
            self.assertEqual(estado, 200)
            puente = doc.find(".//action[@application='bridge']").get("data")
            self.assertIn(mac, puente)
            self.assertNotIn(otra, puente)
            self.pedir("PUT", perfil, 200, dict(nivel="local"))
            self.assertEqual(ruta(exterior)["tipo"], "rechazo")
            self.assertEqual(entrante()["tipo"], "rechazo")

    def test_sede_sin_modelo(self):
        sedes = self.pedir("GET", "/sedes", 200)
        self.assertEqual(sum(len(s["bloques"]) for s in sedes), 79)
        datos = dict(numero="52850200", nombre="Recepción")
        ruta = "/sedes/52850200/internos"
        self.pedir("POST", "/sedes/52851000/internos", 422, datos)
        self.pedir("POST", "/internos", 422, dict(datos, numero="52852500"))
        self.assertEqual(self.pedir("POST", ruta, 201, datos)["sede"], "52850200")
        self.assertEqual(self.pedir("GET", "/sedes/52851000/internos", 200), [])
        self.assertEqual(len(self.pedir("GET", ruta, 200)), 1)
        mac = "020000000001"
        self.pedir("POST", "/dispositivos", 201, dict(mac=mac, fabricante="Lab",
                                                     modelo="Generico", interno=datos["numero"]))
        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid",
                        SIP_CLAVES=json.dumps({mac: secrets.token_hex(32)})):
            self.assertEqual(self.pedir("POST", "/rutas/simular", 200,
                                        dict(mac=mac, destino=datos["numero"]))["tipo"], "interno")

    def test_alta_telefono_y_textos(self):
        numero = "52850200"
        mac = "020000000003"
        ruta = "/telefonos/" + mac
        alta = dict(modelo="7821", fabricante="Cisco", mac="02:00:00:00:00:03",
                    sede=numero, interno=numero, descripcion="Mesa de entradas", pantalla="Recepción")
        self.pedir("POST", "/telefonos", 422, alta)
        self.pedir("POST", "/internos", 201, dict(numero=numero, nombre="Lab"))
        self.pedir("POST", "/telefonos", 422, dict(alta, sede="52851000"))
        self.pedir("POST", "/telefonos", 422, dict(alta, fabricante="Alcatel"))
        self.pedir("POST", "/telefonos", 422, dict(alta, mac="xx"))
        self.assertEqual(self.pedir("POST", "/telefonos", 201, alta), dict(alta, mac=mac))
        self.pedir("POST", "/telefonos", 409, alta)
        otra = "020000000004"
        self.pedir("POST", "/telefonos", 201, dict(alta, mac=otra, fabricante="Alcatel", modelo="4018"))
        self.pedir("PATCH", ruta, 200, dict(pantalla="Guardia"))
        self.assertEqual(self.pedir("GET", "/telefonos/" + otra, 200)["pantalla"], "Recepción")
        self.assertEqual(self.pedir("GET", ruta, 200)["descripcion"], alta["descripcion"])
        self.pedir("PATCH", ruta, 422, dict(pantalla="a\nb"))
        self.pedir("PATCH", ruta, 422, dict(interno="52851000"))
        self.pedir("PATCH", ruta, 200, dict(descripcion=""))
        self.assertEqual(self.pedir("GET", ruta, 200)["pantalla"], "Guardia")
        self.pedir("DELETE", "/dispositivos/" + mac, 204)
        self.pedir("GET", ruta, 404)
        self.pedir("DELETE", "/telefonos/" + otra, 204)
        self.pedir("GET", "/dispositivos/" + otra, 404)
        self.pedir("GET", "/internos/" + numero, 200)

    def test_horarios_y_no_molestar(self):
        from datetime import datetime
        from app.ajustes import Horario, ZONA
        noche = dict(dias=[7], desde="22:00", hasta="06:00")
        horario = Horario(**noche)
        for dia, hora, esperado in [(20, 21, False), (20, 22, True), (21, 5, True),
                                    (21, 6, False), (21, 23, False)]:
            self.assertEqual(horario.incluye(datetime(2026, 12, dia, hora, tzinfo=ZONA)), esperado)
        mac, otra = "020000000001", "020000000002"
        ruta = "/telefonos/" + mac
        cfg = ruta + "/configuracion"
        numero = "52850200"
        self.pedir("POST", "/internos", 201, dict(numero=numero, nombre="Lab"))
        claves = {m: secrets.token_hex(32) for m in (mac, otra)}
        for m in claves:
            self.pedir("POST", "/dispositivos", 201, dict(
                fabricante="Cisco", modelo="7821", mac=m, interno=numero))
        boton = dict(posicion=1, funcion="blf", etiqueta="Recepción", destino=numero)
        self.pedir("PATCH", cfg, 422, dict(botones=[boton, boton]))
        self.pedir("PATCH", cfg, 422, dict(horarios=[dict(noche, hasta="22:00")]))
        self.pedir("PATCH", cfg, 200, dict(botones=[boton], horarios=[noche], firmware_manual="v2"))
        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid", SIP_CLAVES=json.dumps(claves),
                        SOFIA_DB=""), patch("app.ajustes.datetime") as reloj, patch("app.presencia.datetime", reloj):
            def simular():
                return self.pedir("POST", "/rutas/simular", 200, dict(mac=mac, destino=numero))
            reloj.now.return_value = datetime(2026, 12, 21, 5, tzinfo=ZONA)
            self.assertEqual(simular()["equipos_destino"], 1)
            estado = self.pedir("GET", ruta + "/estado", 200)
            self.assertEqual(estado["estado"], "desconocido")
            self.assertEqual(estado["rechazo"], "horario_de_rechazo")
            reloj.now.return_value = datetime(2026, 12, 21, 6, tzinfo=ZONA)
            self.assertEqual(simular()["equipos_destino"], 2)
            cambio = self.pedir("PATCH", cfg, 200, dict(no_molestar=True))
            self.assertEqual(cambio["botones"], [boton])
            self.assertEqual(simular()["equipos_destino"], 1)
            self.pedir("PATCH", cfg.replace(mac, otra), 200, dict(no_molestar=True))
            self.assertEqual(simular()["motivo"], "rechazo_por_configuracion")
        self.pedir("DELETE", ruta, 204)
        self.pedir("GET", cfg, 404)
        self.pedir("GET", "/internos/" + numero, 200)
        self.pedir("POST", "/dispositivos", 201, dict(fabricante="Cisco", modelo="7821", mac=mac))
        self.assertEqual(self.pedir("GET", cfg, 200)["botones"], [])

    def test_estado_registro(self):
        import sqlite3
        import time
        from tempfile import TemporaryDirectory
        from app.presencia import recordar, version
        mac = "02A000000001"
        self.pedir("POST", "/dispositivos", 201, dict(fabricante="Lab", modelo="SIP", mac=mac))
        self.assertIsNone(version("Cisco 7821"))
        carpeta = self.enterContext(TemporaryDirectory())
        with patch.dict("os.environ", SOFIA_DB=carpeta+"/sofia.db",
                                                        SIP_DOMINIO="lab.invalid", SOFIA_PID=""):
            def estado():
                return self.pedir("GET", "/estados", 200)[0]
            self.assertEqual(estado()["estado"], "desconocido")
            con = sqlite3.connect(carpeta+"/sofia.db")
            self.addCleanup(con.close)
            con.execute("CREATE TABLE sip_registrations(sip_user,user_agent,expires,profile_name,sip_host)")
            for perfil, segundos in (("external", 60), ("internal", -1)):
                con.execute("INSERT INTO sip_registrations VALUES(?,?,?,?,?)",
                            (mac.lower(), "Lab FW/2.5", int(time.time())+segundos, perfil, "lab.invalid"))
            con.commit()
            self.assertEqual(estado()["estado"], "sin_registro")
            con.execute("UPDATE sip_registrations SET expires=?", (int(time.time())+60,))
            con.commit()
            recordar()
            self.assertEqual(estado()["firmware_informado"], "2.5")
            self.assertIsNone(estado()["ip"])
            con.execute("ALTER TABLE sip_registrations ADD COLUMN network_ip TEXT")
            con.execute("UPDATE sip_registrations SET network_ip='192.0.2.7'")
            con.commit()
            self.assertEqual(estado()["ip"], "192.0.2.7")
            con.execute("DELETE FROM sip_registrations")
            con.commit()
            self.assertEqual(estado()["ultimo_firmware"], "2.5")
            self.assertIsNone(estado()["firmware_informado"])

    def test_secretaria(self):
        numeros = ["52850200", "52851000", "52852600", "52854150"]
        macs = [f"02000000000{i}" for i in range(4)]
        origen, jefe, uno, dos = numeros
        for n, m in zip(numeros, macs):
            self.pedir("POST", "/internos", 201, dict(numero=n, nombre="Lab"))
            self.pedir("POST", "/dispositivos", 201, dict(
                fabricante="Lab", modelo="SIP", mac=m, interno=n))
        ruta = "/secretarias/" + jefe
        regla = dict(asistentes=[uno, dos])
        for lista in ([jefe], [uno, uno], ["999"]):
            self.pedir("PUT", ruta, 422, dict(asistentes=lista))
        self.pedir("PUT", ruta, 200, regla)
        self.assertEqual(self.pedir("GET", ruta, 200)["asistentes"], [uno, dos])
        claves = {mac: secrets.token_hex(32) for mac in macs}
        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid", SIP_CLAVES=json.dumps(claves)):
            def simular(mac=macs[0]):
                return self.pedir("POST", "/rutas/simular", 200, dict(mac=mac, destino=jefe))
            self.assertEqual(simular()["etapas"], [[uno, dos], [jefe]])
            self.assertEqual(simular(macs[2])["motivo"], "permitido")
            self.pedir("PUT", ruta, 200, dict(regla, timbrado="secuencial"))
            self.assertEqual(simular()["etapas"], [[uno], [dos], [jefe]])
            self.pedir("PUT", ruta, 200, dict(regla, directos=[origen]))
            self.assertEqual(simular()["etapas"], [])
            self.pedir("PUT", ruta, 200, dict(regla, filtrar="externas", sin_respuesta="rechazar"))
            self.assertEqual(simular()["motivo"], "permitido")
            self.pedir("POST", "/troncales", 201, dict(gateway="lab", descripcion="Lab",
                                                       activa=True, tipo="nacional"))
            def entrada():
                return self.pedir("POST", "/rutas/simular-entrada", 200,
                                  dict(troncal="lab", origen="+12025550100", destino=jefe))
            self.pedir("PUT", "/dispositivos/" + macs[2] + "/perfil", 200, dict(nivel="nacional"))
            self.assertEqual(entrada()["tipo"], "rechazo")
            self.pedir("PUT", "/dispositivos/" + macs[1] + "/perfil", 200, dict(nivel="nacional"))
            self.assertEqual(entrada()["etapas"], [[uno]])
            self.pedir("PATCH", "/telefonos/" + macs[2] + "/configuracion", 200, dict(no_molestar=True))
            self.assertEqual(entrada()["tipo"], "rechazo")
            self.pedir("DELETE", ruta, 204)
            self.assertEqual(entrada()["motivo"], "permitido")

    def test_perfil_mpp(self):
        from app.aprovisionamiento import app
        mac, n = "020000000001", "52850200"
        clave, token = secrets.token_hex(32), secrets.token_hex(32)
        ficha = dict(modelo="7821", edicion="MPP", firmware="lab", token=token)
        self.pedir("POST", "/internos", 201, dict(numero=n, nombre="Lab"))
        self.pedir("POST", "/telefonos", 201, dict(
            modelo="7821", fabricante="Cisco", mac=mac, sede=n, interno=n, pantalla="A & B"))

        async def descargar(codigo, secreto=token, esquema="https"):
            mensajes = []
            async def enviar(m):
                mensajes.append(m)
            async def recibir():
                return {"type": "http.request", "body": b""}
            auth = b"Basic " + base64.b64encode((mac + ":" + secreto).encode())
            await app({"type": "http", "method": "GET", "scheme": esquema,
                       "path": f"/mpp/{mac}.xml", "query_string": b"",
                       "headers": [(b"authorization", auth)]}, recibir, enviar)
            self.assertEqual(mensajes[0]["status"], codigo)
            if codigo == 200:
                self.assertIn(b"no-store", dict(mensajes[0]["headers"])[b"cache-control"])
                return fromstring(mensajes[1]["body"])
            self.assertNotIn(clave.encode(), mensajes[1]["body"])

        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid", SIP_CLAVES=json.dumps({mac: clave}),
                        MPP_EQUIPOS=json.dumps({mac: ficha})):
            asyncio.run(descargar(403, esquema="http"))
            asyncio.run(descargar(403, secreto=secrets.token_hex(32)))
            asyncio.run(descargar(409))
            cfg = f"/telefonos/{mac}/configuracion"
            boton = dict(posicion=2, funcion="marcacion_rapida", etiqueta="Jefe", destino="52851000")
            self.pedir("PATCH", cfg, 200, dict(firmware_manual="lab", botones=[boton]))
            xml = asyncio.run(descargar(200))
            self.assertEqual(xml.findtext("Display_Name_1_"), "A & B")
            self.assertTrue(xml.findtext("Password_1_") == clave)
            self.assertIn("52851000", xml.findtext("Extended_Function_2_"))
            self.pedir("PATCH", cfg, 200, dict(botones=[dict(boton, posicion=3)]))
            asyncio.run(descargar(409))

    def test_roles_y_auditoria(self):
        n, fuera = "52850200", "52851000"
        mac, otra = "020000000001", "020000000002"
        self.cuenta = None
        self.pedir("GET", "/salud", 200)
        self.pedir("GET", "/internos", 401)
        self.cuenta = "admin:" + secrets.token_hex(32)
        self.pedir("GET", "/yo", 401)
        self.cuenta = self.admin
        for numero, equipo in [(n, mac), (fuera, otra)]:
            self.pedir("POST", "/internos", 201, dict(numero=numero, nombre="Inicial"))
            self.pedir("POST", "/dispositivos", 201, dict(
                mac=equipo, fabricante="Lab", modelo="SIP", interno=numero))

        def cuenta(rol, **opciones):
            self.cuenta = self.admin
            datos = dict(nombre=rol, rol=rol, **opciones)
            clave = self.pedir("POST", "/usuarios", 201, datos)["clave"]
            self.cuenta = rol + ":" + clave
            return clave

        token = cuenta("admin_sede", sedes=[n], bloques=[n])
        self.assertEqual([i["numero"] for i in self.pedir("GET", "/internos", 200)], [n])
        self.assertEqual(len(self.pedir("GET", "/sedes", 200)), 1)
        self.assertEqual(len(self.pedir("GET", "/bloques", 200)), 1)
        self.assertEqual(len(self.pedir("GET", "/estados", 200)), 1)
        self.pedir("GET", "/usuarios", 403)
        self.pedir("GET", "/auditoria", 403)
        self.pedir("GET", "/troncales", 403)
        self.pedir("GET", "/internos/" + fuera, 403)
        self.pedir("GET", "/sedes/" + fuera + "/internos", 403)
        self.pedir("GET", "/telefonos/" + otra, 404)
        self.pedir("DELETE", "/dispositivos/" + otra, 403)
        self.pedir("DELETE", "/telefonos/" + mac, 403)
        self.pedir("POST", "/internos", 403, dict(numero="52851001", nombre="Ajeno"))
        self.pedir("PUT", "/dispositivos/" + mac, 403, dict(
            fabricante="Lab", modelo="SIP", interno=fuera))
        self.pedir("PUT", "/internos/" + n, 403, dict(nombre="Nuevo"))
        self.pedir("PUT", "/dispositivos/" + mac + "/perfil", 403, dict(nivel="nacional"))
        self.cuenta = self.admin
        self.pedir("PUT", "/internos/" + n, 200, dict(nombre="Nuevo"))
        self.pedir("PUT", "/dispositivos/" + mac + "/perfil", 200, dict(nivel="nacional"))
        cuenta("tecnico", sedes=[n])
        self.pedir("PUT", "/dispositivos/" + mac + "/perfil", 403, dict(nivel="internacional"))
        cuenta("operador", sedes=[n])
        self.pedir("GET", "/dispositivos/" + mac, 200)
        self.pedir("DELETE", "/dispositivos/" + mac, 403)
        cuenta("usuario", sedes=[n, fuera], mac=mac)
        self.pedir("GET", "/telefonos/" + otra, 404)
        self.pedir("GET", "/estados", 403)
        self.pedir("PATCH", "/telefonos/" + mac + "/configuracion", 200, dict(no_molestar=True))
        self.pedir("PATCH", "/telefonos/" + mac + "/configuracion", 403, dict(botones=[]))
        cuenta("auditor")
        self.pedir("DELETE", "/internos/" + n, 403)
        eventos = self.pedir("GET", "/auditoria", 200)
        self.assertNotIn(token, json.dumps(eventos))
        self.assertNotIn("resumen", json.dumps(eventos))
        edicion = next(e for e in eventos if e["usuario"] == "admin" and e["recurso"] == "/internos/{numero}")
        self.assertEqual(edicion["registros"][0]["campos"]["nombre"], dict(antes="Inicial", despues="Nuevo"))
        self.cuenta = self.admin
        self.pedir("PUT", "/usuarios/admin", 409, dict(rol="auditor"))
        nueva = self.pedir("POST", "/usuarios/admin_sede/rotar", 200)["clave"]
        self.cuenta = "admin_sede:" + token
        self.pedir("GET", "/yo", 401)
        self.cuenta = "admin_sede:" + nueva
        self.pedir("GET", "/yo", 200)
        self.cuenta = self.admin
        self.pedir("PUT", "/usuarios/admin_sede", 200, dict(rol="admin_sede", sedes=[n], activo=False))
        self.cuenta = "admin_sede:" + nueva
        self.pedir("GET", "/yo", 401)

    def test_historial(self):
        from uuid import uuid4
        origen, destino, asistente = "52850200", "52851000", "52852600"
        mac = "020000000003"
        for numero in (origen, destino, asistente):
            self.pedir("POST", "/internos", 201, dict(numero=numero, nombre="Prueba"))
        self.pedir("POST", "/dispositivos", 201,
                   dict(mac=mac, fabricante="Lab", modelo="SIP", interno=asistente))
        ruta = lambda n: f"/internos/{n}/llamadas"
        datos = dict(uuid=str(uuid4()), uba_origen=origen, uba_destino=destino, uba_entrada="0",
                     uba_motivo="secretaria", hangup_cause="NORMAL_CLEARING",
                     start_uepoch="1700000000000000", answer_uepoch="1700000002000000",
                     end_uepoch="1700000005000000", bridge_channel=f"sofia/internal/{mac}@lab")
        secreto = secrets.token_hex(32)
        with patch.dict("os.environ", CDR_TOKEN=secreto):
            def cdr(v, codigo=200):
                return self.pedir("POST", "/freeswitch/cdr", codigo, {"variables": v})
            cdr(datos, 403)
            self.cuenta = "cdr:" + secreto
            self.assertEqual(cdr(datos)["resultado"], "guardada")
            self.assertEqual(cdr(datos)["resultado"], "duplicada")
            self.assertEqual(cdr(dict(datos, uuid=str(uuid4()), direction="outbound"))["resultado"], "omitida")
            cdr(dict(datos, end_uepoch="1"), 422)
            for causa in ("NO_ANSWER", "USER_BUSY", "CALL_REJECTED", "NETWORK_OUT_OF_ORDER"):
                cdr(dict(datos, uuid=str(uuid4()), answer_uepoch="0", hangup_cause=causa))
            cdr(dict(datos, uuid=str(uuid4()), uba_entrada="1", uba_troncal="sede", answer_uepoch="0",
                     hangup_cause="NO_ANSWER"))
        self.cuenta = self.admin
        salidas = self.pedir("GET", ruta(origen), 200)
        self.assertEqual(len(salidas), 5)
        self.assertEqual({s["estado"] for s in salidas},
                         {"atendida", "perdida", "ocupado", "rechazada", "fallida"})
        self.assertEqual(self.pedir("GET", ruta(origen)+"?sentido=entrante", 200), [])
        self.assertEqual(len(self.pedir("GET", ruta(destino)+"?sentido=entrante", 200)), 6)
        self.assertEqual(len(self.pedir("GET", ruta(destino)+"?estado=perdida&limite=1", 200)), 1)
        self.assertEqual(self.pedir("GET", ruta(destino)+"?desde=2024-01-01T00:00:00Z", 200), [])
        self.pedir("GET", ruta(destino)+"?desde=2024-01-01T00:00:00", 422)
        self.pedir("DELETE", "/telefonos/" + mac, 204)
        self.pedir("DELETE", "/internos/" + asistente, 204)
        [recibida] = self.pedir("GET", ruta(asistente), 200)
        self.assertEqual(recibida["id"], datos["uuid"])
        self.assertEqual(recibida["destino"], destino)
        self.assertEqual(recibida["atendio"], asistente)
        self.assertEqual(recibida["espera_ms"], 2000)
        self.assertEqual(recibida["conversacion_ms"], 3000)
        for rol, codigo in [("admin_sede", 403), ("tecnico", 403), ("operador", 403)]:
            self.cuenta = self.admin
            cuenta = self.pedir("POST", "/usuarios", 201, dict(nombre=rol, rol=rol, sedes=[origen]))
            self.cuenta = rol + ":" + cuenta["clave"]
            self.pedir("GET", ruta(origen), codigo)
            self.pedir("GET", ruta(destino), 403)

    def test_monitoreo_por_sede(self):
        origen, vecino, otra = "52850200", "52850201", "52851000"
        macs = [f"02000000000{i}" for i in range(4)]
        for n in (origen, vecino, otra):
            self.pedir("POST", "/internos", 201, dict(numero=n, nombre="Lab"))
        for m, n in zip(macs, [origen, vecino, otra, otra]):
            self.pedir("POST", "/dispositivos", 201, dict(mac=m, interno=n, fabricante="Lab", modelo="SIP"))

        def canal(uid, indice, grupo=None):
            return dict(uuid=uid, name=f"sofia/internal/{macs[indice]}@lab",
                        direction="outbound" if grupo else "inbound", context="uba",
                        created_epoch=100, call_created_epoch=None, call_uuid=grupo,
                        dest=otra if uid == "a" else vecino, callstate="RINGING")

        filas = [canal("a", 0), canal("b", 2, "a"), canal("c", 3, "a"),
                 canal("d", 0), canal("e", 1, "d")]
        filas[3].update(callstate="ACTIVE", call_created_epoch=105)
        ruta = f"/sedes/{origen}/monitoreo"
        with patch("app.monitoreo.canales", return_value=filas), patch(
                "app.monitoreo.registros", return_value={macs[0]: ("", 0)}):
            resumen = self.pedir("GET", "/monitoreo/sedes", 200)
            self.assertEqual(resumen["simultaneas_unicas"], 2)
            self.assertEqual(sum(resumen["estados"].values()), 2)
            detalle = self.pedir("GET", ruta, 200)
            self.assertEqual(detalle["en_conversacion"], 1)
            self.assertEqual(detalle["timbrando"], 1)
            self.assertEqual(detalle["registrados"], 1)
            self.assertEqual(detalle["sin_registro"], 1)
            self.assertEqual(detalle["llamadas"][0]["receptores"], [otra])
            self.assertEqual(detalle["llamadas"][1]["internos_locales"], [origen, vecino])
            local_user = self.pedir("POST", "/usuarios", 201, dict(
                nombre="local", rol="usuario", mac=macs[0], sedes=[origen]))
            self.cuenta = "local:" + local_user["clave"]
            alcance = self.pedir("GET", f"/monitoreo/sedes?sedes={origen},{otra}", 200)
            self.assertEqual([r["sede"] for r in alcance["sedes"]], [origen])
            self.assertEqual(alcance["sedes"][0]["internos"], 2)
            self.assertNotIn("llamadas", alcance["sedes"][0])
            self.assertEqual(self.pedir("GET", f"/monitoreo/sedes?sedes={otra}", 200)["sedes"], [])
            self.pedir("GET", ruta, 403)
            self.cuenta = self.admin
            usuario = self.pedir("POST", "/usuarios", 201, dict(nombre="oper", rol="operador",
                                    sedes=[origen], bloques=[origen]))
            self.cuenta = "oper:" + usuario["clave"]
            self.assertEqual(len(self.pedir("GET", "/monitoreo/sedes", 200)["sedes"]), 1)
            self.pedir("GET", f"/sedes/{otra}/monitoreo", 403)
            local = self.pedir("GET", ruta, 200)
            self.assertNotIn(otra, json.dumps(local))
            self.assertEqual(local["llamadas"][0]["receptores"], [])
        with patch("app.monitoreo.canales", return_value=None), patch("app.monitoreo.registros", return_value=None):
            resultado = self.pedir("GET", ruta, 200)
            self.assertIsNone(resultado["simultaneas"])
            self.assertIsNone(resultado["registrados"])
            self.assertIsNone(resultado["llamadas"])

    def test_cinco_digitos(self):
        from app.bloques import BLOQUES, completo, corto, sede_de
        extensiones = set()
        for b in BLOQUES:
            for n in range(int(b["inicio"]), int(b["fin"]) + 1):
                extension = corto(str(n))
                self.assertEqual(len(extension), 5)
                self.assertEqual(completo(extension), str(n))
                extensiones.add(extension)
        self.assertEqual(len(extensiones), 15760)
        self.assertEqual(sede_de(completo("74099")), "52873700")
        self.assertNotEqual(sede_de(completo("74100")), "52873700")
        self.pedir("POST", "/internos", 422, dict(numero="52500", nombre="Hueco"))
        claves = {}
        for i, ext in enumerate(["50200", "51000", "74000", "52800", "70000"]):
            ficha = self.pedir("POST", "/internos", 201, dict(numero=ext, nombre="Lab"))
            self.assertEqual((ficha["extension"], ficha["numero"]), (ext, "528"+ext))
            self.assertEqual(ficha, self.pedir("GET", "/internos/528"+ext, 200))
            self.assertEqual(ficha, self.pedir("GET", "/internos/"+ext, 200))
            mac = f"02000000000{i}"
            claves[mac] = secrets.token_hex(32)
            self.pedir("POST", "/dispositivos", 201, dict(mac=mac, interno=ext, modelo="SIP", fabricante="Lab"))
        self.pedir("POST", "/internos", 409, dict(numero="52850200", nombre="Repetido"))
        self.pedir("PUT", "/internos/51000/desvios", 200, dict(siempre="74000"))
        self.pedir("PUT", "/secretarias/74000", 200, dict(asistentes=["70000"], directos=["50200"]))
        token = secrets.token_hex(32)
        with patch.dict("os.environ", SIP_DOMINIO="lab.invalid", FS_TOKEN=token, SIP_CLAVES=json.dumps(claves)):
            def simular(d):
                return self.pedir("POST", "/rutas/simular", 200, dict(mac="020000000000", destino=d))
            for ext in ("51000", "74000", "52800", "70000"):
                self.assertEqual(simular(ext), simular("528"+ext))
                self.assertEqual(simular(ext)["tipo"], "interno")
            self.assertEqual(simular("52500")["tipo"], "rechazo")
            self.assertEqual(simular("51000")["desvio"], "52874000")
            self.assertEqual(simular("74000")["motivo"], "permitido")
            datos = {"section": "dialplan", "Caller-Context": "uba",
                     "Caller-Destination-Number": "51000", "variable_sip_auth_username": "020000000000",
                     "variable_sip_auth_realm": "lab.invalid", "variable_sip_authorized": "true"}
            estado, doc = asyncio.run(solicitar("POST", "/freeswitch/xml", datos, token))
            self.assertEqual(estado, 200)
            acciones = [a.get("data") for a in doc.findall(".//action")]
            self.assertIn("uba_destino=52851000", acciones)
            self.assertIn("effective_caller_id_number=50200", acciones)
            self.assertIn("020000000002", acciones[-1])
        cuenta = self.pedir("POST", "/usuarios", 201, dict(nombre="local", rol="admin_sede", sedes=["52850200"]))
        self.cuenta = "local:" + cuenta["clave"]
        self.pedir("GET", "/internos/50200", 200)
        self.pedir("GET", "/internos/51000", 403)

    def test_cuentas_dinamicas_y_eco(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        mac = "0200000000AB"
        token = secrets.token_hex(32)
        self.pedir("POST", "/internos", 201, dict(numero="50200", nombre="Lab"))
        self.pedir("POST", "/dispositivos", 201, dict(mac=mac, fabricante="Lab", modelo="SIP", interno="50200"))
        datos = {"section": "dialplan", "Caller-Context": "uba",
                 "Caller-Destination-Number": "*43", "variable_sip_auth_username": mac.lower(),
                 "variable_sip_auth_realm": "lab.invalid", "variable_sip_authorized": "true"}

        def accion():
            estado, doc = asyncio.run(solicitar("POST", "/freeswitch/xml", datos, token))
            self.assertEqual(estado, 200)
            return doc.findall(".//action")[-1].get("application")

        with TemporaryDirectory() as ruta:
            archivo = Path(ruta) / "claves.json"
            archivo.write_text(json.dumps({mac: secrets.token_hex(32)}))
            with patch.dict("os.environ", FS_TOKEN=token, SIP_DOMINIO="lab.invalid",
                            SIP_CLAVES_ARCHIVO=str(archivo), SIP_ECO_LAB="0"):
                self.assertEqual(accion(), "hangup")
                with patch.dict("os.environ", SIP_ECO_LAB="1"):
                    self.assertEqual(accion(), "echo")
                    datos["variable_sip_authorized"] = "false"
                    self.assertEqual(accion(), "hangup")
                    datos["variable_sip_authorized"] = "true"
                    archivo.write_text("{}")
                    self.assertEqual(accion(), "hangup")
