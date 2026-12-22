"""Carga local de sedes, bloques e internos desde los catálogos cotejados."""
import csv
import json
import sys

import windows as w


def read(name):
    return json.loads((w.root / name).read_text(encoding="utf8"))


def load():
    sites = read("frontend/src/sedes.json")
    blocks = read("backend/app/bloques.json")
    linked = {key: s for s in sites for key in s["ids"]}
    if len(linked) != sum(len(s["ids"]) for s in sites):
        raise ValueError("Ubicación vinculada a más de una sede")
    keys, numbers, report = {}, {}, []
    for b in blocks:
        start, end = b["inicio"], b["fin"]
        key = keys.setdefault(b["direccion"], start)
        site = linked.get(key, {})
        if int(end) - int(start) + 1 != b["lineas"]:
            raise ValueError(start)
        for n in range(int(start), int(end)+1):
            if str(n) in numbers:
                raise ValueError("Rango repetido")
            numbers[str(n)] = start
        report.append((start, end, b["lineas"], b["dependencia"], b["direccion"],
                       key, site.get("id"), site.get("nombre"), site.get("direccion")))
    if not set(linked) <= set(keys.values()) or len(numbers) != 15760:
        raise ValueError("Revisar catálogo y numeración")
    w.prepare()
    with w.psycopg.connect() as db:
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("""CREATE TABLE IF NOT EXISTS sedes_uba (
            id text PRIMARY KEY, nombre text NOT NULL, direccion text NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS bloques_telefonicos (
            inicio varchar(8) PRIMARY KEY, fin varchar(8) NOT NULL,
            lineas integer NOT NULL CHECK(lineas=fin::int-inicio::int+1 AND lineas>0),
            dependencia text NOT NULL, direccion_origen text NOT NULL,
            ubicacion_id varchar(8) NOT NULL, sede_id text REFERENCES sedes_uba(id),
            EXCLUDE USING gist (int4range(inicio::int,fin::int,'[]') WITH &&))""")
        cur = db.cursor()
        cur.executemany("INSERT INTO sedes_uba VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                        [(s["id"],s["nombre"],s["direccion"]) for s in sites])
        cur.executemany("""INSERT INTO bloques_telefonicos VALUES (%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (inicio) DO NOTHING""", [r[:7] for r in report])
        if set(db.execute("SELECT * FROM bloques_telefonicos")) != {r[:7] for r in report}:
            raise ValueError("Los bloques guardados difieren. Revisar antes de actualizar")
        if set(db.execute("SELECT * FROM sedes_uba")) != {(s["id"],s["nombre"],s["direccion"]) for s in sites}:
            raise ValueError("El catálogo guardado difiere")
        inserted = db.execute("""INSERT INTO internos(numero,nombre,activo)
            SELECT n::text, 'Interno ' || right(n::text,5), true
            FROM bloques_telefonicos b, generate_series(b.inicio::int,b.fin::int) n
            ON CONFLICT(numero) DO NOTHING""").rowcount
        db.execute("""CREATE OR REPLACE VIEW internos_por_bloque_uba AS
            SELECT i.numero, right(i.numero,5) AS extension, i.nombre, i.activo,
                   b.inicio, b.fin, b.dependencia, b.ubicacion_id, b.direccion_origen,
                   s.id AS sede_id, s.nombre AS sede, s.direccion
            FROM internos i JOIN bloques_telefonicos b ON i.numero BETWEEN b.inicio AND b.fin
            LEFT JOIN sedes_uba s ON s.id=b.sede_id""")
        got = db.execute("SELECT numero,inicio FROM internos_por_bloque_uba").fetchall()
        if len(got) != len(numbers) or dict(got) != numbers:
            raise ValueError("La verificación de los internos falló")
    print("Altas:",inserted,"Verificados:",len(got))
    with (w.home / "Revision-bloques-UBA.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.writer(f,delimiter=";")
        writer.writerow(["Inicio","Fin","Líneas","Dependencia","Dirección del bloque",
                         "ID telefónico","ID sede","Sede del catálogo","Dirección oficial","Revisión"])
        for row in report:
            writer.writerow([*row, "Verificar Lugano" if row[0]=="52877250" else
                             "Propuesta" if row[6] else "Sin vincular"])
        for s in sites:
            if not s["ids"]:
                writer.writerow(["","",0,"","","",s["id"],s["nombre"],s["direccion"],"Sin bloque"])


if __name__ == "__main__":
    load()
