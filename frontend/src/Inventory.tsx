import DevicePage, { Photo, Badge, status, type Device } from "./Device";
import { matches } from "./api";
import { locationName } from "./catalog";
import Wizard from "./Wizard";
import { useState, useRef, useEffect } from "react";
import {
  api,
  pages,
  views,
  useQuery,
  message,
  type Notify,
  type Phone,
  type Extension,
} from "./api";
const headers = {
  telefonos: [
    "Dispositivo",
    "Modelo",
    "MAC",
    "Interno",
    "Descripción",
    "Estado",
    "IP",
  ],
  internos: [
    "Interno",
    "Número completo",
    "Dispositivo asignado",
    "Sede",
    "Estado",
  ],
};
type List = keyof typeof headers;
async function rows(view: List, signal: AbortSignal) {
  const devices = await pages<Device>("/estados", signal);
  // Compatibilidad con servidores que aún entregan los datos de inventario por separado.
  if (devices.some((d) => !d.fabricante)) {
    for (const d of devices)
      Object.assign(
        d,
        await api<Phone>(
          "/telefonos/" + encodeURIComponent(d.mac),
          "GET",
          undefined,
          signal,
        ),
      );
  }
  const assigned = new Map<string, Device[]>();
  if (view === "internos") {
    for (const d of devices)
      if (d.interno)
        assigned.set(d.interno, [...(assigned.get(d.interno) ?? []), d]);
    const records = (await pages<Extension>("/internos", signal)).map((i) => [
      i.extension,
      i.numero,
      assigned.get(i.numero)?.map(formatDevice).join(" / ") ?? "",
      locationName(i.sede, "Pendiente de vincular · " + i.sede),
      i.activo ? "Activo" : "Inactivo",
    ]);
    return { records, assigned };
  }
  return {
    assigned,
    records: devices.map((d) => [
      d.fabricante,
      d.modelo,
      d.mac,
      d.interno?.slice(-5) || "Sin asignar",
      d.descripcion || "",
      status(d.estado),
      d.ip || "Sin información",
    ]),
  };
}
function formatDevice(d: Device) {
  return (
    d.fabricante +
    " " +
    d.modelo +
    " · " +
    d.mac +
    (d.descripcion ? " · " + d.descripcion : "")
  );
}
export default function Inventory({
  view,
  admin,
  notify,
}: {
  view: List;
  admin: boolean;
  notify: Notify;
}) {
  const { data, error, reload } = useQuery(
    (signal) => rows(view, signal),
    view,
  );
  const [search, set] = useState(""),
    [pending, select] = useState<string[]>(),
    [busy, lock] = useState(false),
    [failure, report] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (pending) dialog.current?.showModal();
  }, [pending]);
  const currentDevice = () =>
    location.hash.match(/^#dispositivo\/([0-9a-f]{12})$/i)?.[1] ?? "";
  const [detail, setDetail] = useState(currentDevice);
  useEffect(() => {
    const sync = () => {
      setDetail(currentDevice());
      select(undefined);
    };
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  function show(mac: string) {
    if (mac) location.hash = "dispositivo/" + mac;
    else {
      history.replaceState(null, "", location.pathname + location.search);
      setDetail("");
    }
  }
  const [page, setPage] = useState(0);
  const filtered = (data?.records ?? []).filter((row) =>
    matches(row.join(" "), search),
  );
  const [target, open] = useState<string | null>();
  const current = Math.min(
    page,
    Math.max(0, Math.ceil(filtered.length / 50) - 1),
  );
  const manage = admin && view === "telefonos";
  async function confirmDelete() {
    if (!pending) return;
    const [fabricante, modelo, mac] = pending;
    lock(true);
    try {
      await api("/telefonos/" + encodeURIComponent(mac), "DELETE");
      select(undefined);
      show("");
      notify("¡Teléfono eliminado correctamente!", { fabricante, modelo, mac });
      reload();
    } catch (e) {
      report(message(e));
    } finally {
      lock(false);
    }
  }
  if (manage && target !== undefined)
    return (
      <Wizard
        address={target}
        notify={notify}
        close={() => open(undefined)}
        done={() => {
          if (target === null) set("");
          open(undefined);
          reload();
        }}
      />
    );
  return (
    <>
      {detail ? (
        <DevicePage
          key={detail}
          mac={detail}
          origin={views[view].toLowerCase()}
          back={() => show("")}
          remove={
            admin
              ? (d) => {
                  report("");
                  select([
                    d.fabricante,
                    d.modelo,
                    d.mac,
                    d.interno?.slice(-5) || "Sin asignar",
                  ]);
                }
              : undefined
          }
          saved={(d) => {
            notify("¡Cambios guardados!", d);
            reload();
          }}
        />
      ) : (
        <section id="inventario">
          <div className="cabecera">
            <h2 id="encabezado">{views[view]}</h2>
            <div className="herramientas">
              {manage && (
                <button id="nuevo" onClick={() => open(null)}>
                  + Agregar teléfono
                </button>
              )}
            </div>
          </div>
          <div className="filtros">
            <input
              type="search"
              id="busqueda"
              placeholder={
                view === "telefonos"
                  ? "Buscar por descripción, modelo, MAC, IP o interno"
                  : "Buscar en la tabla"
              }
              aria-label="Buscar en la tabla"
              value={search}
              onChange={(e) => {
                setPage(0);
                set(e.target.value);
              }}
            />
            <span id="total">{filtered.length} resultados</span>
            {filtered.length > 50 && (
              <>
                <button
                  disabled={!current}
                  onClick={() => setPage(current - 1)}
                >
                  Anterior
                </button>
                <span>
                  Página {current + 1} de {Math.ceil(filtered.length / 50)}
                </span>
                <button
                  disabled={(current + 1) * 50 >= filtered.length}
                  onClick={() => setPage(current + 1)}
                >
                  Siguiente
                </button>
              </>
            )}
          </div>
          <div className="tabla">
            <table>
              <thead id="columnas">
                <tr>
                  {headers[view].map((t) => (
                    <th key={t}>{t}</th>
                  ))}
                  {manage && <th>Acciones</th>}
                </tr>
              </thead>
              <tbody id="filas">
                {filtered
                  .slice(current * 50, current * 50 + 50)
                  .map((row, i) => (
                    <tr
                      key={row[view === "telefonos" ? 2 : 1]}
                      className={
                        view === "telefonos" ? "filaEquipo" : undefined
                      }
                      onClick={
                        view === "telefonos" ? () => show(row[2]) : undefined
                      }
                    >
                      {row.map((value, j) => (
                        <td key={j}>
                          {view === "internos" && j === 2 ? (
                            data?.assigned.get(row[1])?.map((d) => (
                              <a
                                key={d.mac}
                                className="enlaceEquipo"
                                href={
                                  "#dispositivo/" + encodeURIComponent(d.mac)
                                }
                              >
                                {formatDevice(d)}
                              </a>
                            ))
                          ) : view === "telefonos" && j === 0 ? (
                            <button
                              className="abrirFicha"
                              aria-label={
                                "Ver " + row[0] + " " + row[1] + " " + row[2]
                              }
                            >
                              <Photo name={row[0] + " " + row[1]} />
                              {value}
                            </button>
                          ) : view === "telefonos" && j === 5 ? (
                            <Badge label={value} />
                          ) : (
                            value
                          )}
                        </td>
                      ))}
                      {manage && (
                        <td onClick={(e) => e.stopPropagation()}>
                          <button
                            className="eliminar"
                            aria-label={"Eliminar teléfono " + row[2]}
                            onClick={() => {
                              report("");
                              select(row.map(String));
                            }}
                          >
                            Eliminar
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          <output id="errorVista" role="status">
            {error ?? (!data ? "Consultando…" : "")}
          </output>
        </section>
      )}
      {pending && (
        <dialog
          id="baja"
          ref={dialog}
          aria-labelledby="tituloBaja"
          aria-describedby="equipoBaja efectoBaja"
          onCancel={(e) => (busy ? e.preventDefault() : select(undefined))}
        >
          <h2 id="tituloBaja">¿Eliminar teléfono?</h2>
          <strong id="equipoBaja">
            {pending[0]} {pending[1]} · MAC {pending[2]} · Interno {pending[3]}
          </strong>
          <p id="efectoBaja">
            Se eliminarán el equipo y su configuración. El interno se conserva.
            Esta acción es irreversible.
          </p>
          <output id="errorBaja" role="alert">
            {failure}
          </output>
          <div className="acciones">
            <button
              id="cancelarBaja"
              autoFocus
              disabled={busy}
              onClick={() => select(undefined)}
            >
              Cancelar
            </button>
            <button id="confirmarBaja" disabled={busy} onClick={confirmDelete}>
              Eliminar teléfono
            </button>
          </div>
        </dialog>
      )}
    </>
  );
}
