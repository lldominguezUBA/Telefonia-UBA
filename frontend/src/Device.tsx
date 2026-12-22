import Assignment from "./Assignment";
import { useState } from "react";
import { message } from "./api";
import { api, useQuery, type Phone } from "./api";
import { locationName } from "./catalog";
export type Device = Phone & {
  ip?: string | null;
  estado?: string;
  sede?: string;
  registro_hasta?: string;
  firmware_informado?: string;
};
export function status(state?: string) {
  return state === "en_linea"
    ? "En línea"
    : state === "sin_registro"
      ? "Desconectado"
      : "Sin información";
}
export function Badge({ label }: { label: string }) {
  return (
    <span
      className={
        "conexion " +
        (label === "En línea"
          ? "conectado"
          : label === "Desconectado"
            ? "desconectado"
            : "")
      }
    >
      {label}
    </span>
  );
}
const images: Record<string, string> = {
  "cisco 7821": "7821.png",
  "cisco 8845": "8845.png",
  "cisco 8851": "8851.png",
  "cisco 9841": "9841.png",
  "cisco 9861": "9861.png",
  "alcatel 4018": "4018.png",
  "alcatel 4038": "4038.png",
};
export function Photo({ name }: { name: string }) {
  const image = images[name.trim().replace(/\s+/g, " ").toLowerCase()];
  return image ? (
    <img
      className="fotoEquipo"
      alt={name}
      src={"/static/img/equipos/" + image}
    />
  ) : (
    <svg
      className="fotoEquipo"
      viewBox="0 0 160 120"
      role="img"
      aria-label={"Ilustración de teléfono de escritorio, " + name}
    >
      <rect x="18" y="10" width="128" height="100" fill="#34445a" rx="10" />
      <rect x="56" y="18" width="78" height="34" rx="3" fill="#bed9e9" />
      <path
        fill="#19263a"
        d="M9 17Q9 5 22 5H36Q47 5 47 15V30Q47 37 39 38V80Q47 81 47 90V103Q47 115 36 115H20Q9 115 9 103Z"
      />
      {Array.from({ length: 12 }, (_, i) => (
        <rect
          key={i}
          x={58 + (i % 3) * 15}
          y={61 + Math.floor(i / 3) * 11}
          width="11"
          height="7"
          rx="2"
          fill="#d0d9e4"
        />
      ))}
      <circle
        cx="119"
        cy="78"
        r="13"
        stroke="#b3c3cd"
        strokeWidth="4"
        fill="none"
      />
    </svg>
  );
}
export default function DevicePage({
  mac,
  back,
  origin,
  remove,
  saved,
}: {
  mac: string;
  back: () => void;
  origin: string;
  remove?: (device: Device) => void;
  saved: (device: Device) => void;
}) {
  const [busy, lock] = useState(false);
  const [failure, report] = useState("");
  const [moving, move] = useState(false);
  const [updated, update] = useState<Device>();
  const { data: initial, error } = useQuery(async (signal) => {
    const [info, state] = await Promise.all([
      api<Device>(
        "/telefonos/" + encodeURIComponent(mac),
        "GET",
        undefined,
        signal,
      ),
      api<Device>(
        "/telefonos/" + encodeURIComponent(mac) + "/estado",
        "GET",
        undefined,
        signal,
      ),
    ]);
    return { ...info, ...state };
  }, mac);
  const data = updated ?? initial;
  return (
    <>
      {data && remove && moving && (
        <Assignment
          device={data}
          cancel={() => move(false)}
          done={(result) => {
            update(result);
            saved(result);
            move(false);
          }}
        />
      )}
      <section hidden={moving} id="fichaEquipo">
        <div className="cabecera">
          <button disabled={busy} onClick={back}>
            ← Volver a {origin}
          </button>
          {remove && data && (
            <button
              id="cambiarAsignacion"
              disabled={busy}
              onClick={() => move(true)}
            >
              Cambiar interno o sede
            </button>
          )}
        </div>
        {!data ? (
          <output>{error ?? "Consultando…"}</output>
        ) : (
          <div className="detalleEquipo">
            <Photo name={data.fabricante + " " + data.modelo} />
            <div>
              <h2>
                {data.fabricante} {data.modelo}
              </h2>
              <Badge label={status(data.estado)} />
              <dl>
                {[
                  ["Descripción", data.descripcion || "Sin descripción"],
                  ["Modelo", data.modelo],
                  ["Interno", data.interno?.slice(-5) || "Sin asignar"],
                  [
                    "Sede",
                    data.sede
                      ? locationName(data.sede, "Pendiente de vincular")
                      : "Sin asignar",
                  ],
                  ["Dirección MAC", data.mac],
                  ["Dirección IP", data.ip || "Sin información"],
                  [
                    "Registro SIP",
                    data.estado === "en_linea"
                      ? "Vigente"
                      : data.estado === "sin_registro"
                        ? "Sin registro"
                        : "Sin información",
                  ],
                  ["Texto de pantalla", data.pantalla || "—"],
                  [
                    "Firmware informado",
                    data.firmware_informado || "Sin información",
                  ],
                ]
                  .filter(
                    ([key]) =>
                      !remove ||
                      !["Descripción", "Texto de pantalla"].includes(key),
                  )
                  .map(([key, value]) => (
                    <div key={key}>
                      <dt>{key}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
              </dl>
              {remove && (
                <form
                  id="editarFicha"
                  onSubmit={async (e) => {
                    e.preventDefault();
                    const form = new FormData(e.currentTarget);
                    lock(true);
                    report("");
                    try {
                      const result = await api<Device>(
                        "/telefonos/" + encodeURIComponent(mac),
                        "PATCH",
                        {
                          descripcion: form.get("descripcion"),
                          pantalla: form.get("pantalla"),
                        },
                      );
                      saved(result);
                    } catch (error) {
                      report(message(error));
                    } finally {
                      lock(false);
                    }
                  }}
                >
                  <label>
                    Descripción
                    <textarea
                      rows={2}
                      id="descripcion"
                      name="descripcion"
                      maxLength={250}
                      defaultValue={data.descripcion}
                      disabled={busy}
                    />
                  </label>
                  <label>
                    Texto de pantalla
                    <input
                      id="pantalla"
                      name="pantalla"
                      maxLength={100}
                      defaultValue={data.pantalla}
                      disabled={busy}
                    />
                  </label>
                  <div className="acciones">
                    <button
                      className="eliminar"
                      type="button"
                      disabled={busy}
                      onClick={() => remove(data)}
                    >
                      Eliminar dispositivo
                    </button>
                    <button id="guardar" disabled={busy}>
                      {busy ? "Guardando…" : "Guardar cambios"}
                    </button>
                  </div>
                  {failure && <output role="alert">{failure}</output>}
                </form>
              )}
            </div>
          </div>
        )}
      </section>
    </>
  );
}
