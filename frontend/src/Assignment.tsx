import { useState } from "react";
import {
  api,
  pages,
  useQuery,
  message,
  type Site,
  type Extension,
  type Phone,
} from "./api";
import { catalog, locationName } from "./catalog";
import type { Device } from "./Device";
import Picker from "./Picker";

export function useExtensions(
  sites: { id: string; ids: string[] }[],
  site: string,
  number: string,
) {
  const linked = sites.find((s) => s.id === site)?.ids ?? [];
  const extensions = useQuery(
    async (signal) =>
      (
        await Promise.all(
          linked.map(async (id) =>
            (
              await pages<Extension>(
                "/sedes/" + encodeURIComponent(id) + "/internos",
                signal,
              )
            )
              .filter((i) => i.activo)
              .map((i) => ({ ...i, source: id })),
          ),
        )
      ).flat(),
    linked.join(","),
  );
  const active = extensions.data?.find((i) => i.numero === number);
  return { linked, extensions, active };
}

export default function Assignment({
  device,
  cancel,
  done,
}: {
  device: Device;
  cancel: () => void;
  done: (d: Device) => void;
}) {
  const [site, choose] = useState(""),
    [number, select] = useState(""),
    [busy, lock] = useState(false),
    [error, report] = useState("");
  const source = useQuery(async (signal) =>
    Promise.all([
      api<Site[]>("/sedes", "GET", undefined, signal),
      pages<Phone>("/dispositivos", signal),
    ]),
  );
  const sites = catalog(
    (source.data?.[0] ?? []).map((s) => ({
      id: s.id,
      direccion: s.direccion,
      names: s.bloques.map((b) => b.dependencia),
    })),
    true,
  );
  const { linked, extensions, active } = useExtensions(sites, site, number);
  const destination = sites.find((s) => s.id === site);
  const others =
    source.data?.[1].filter(
      (p) => p.interno === number && p.mac !== device.mac,
    ) ?? [];
  const current = device.interno?.slice(-5) ?? "Sin asignar";
  const valid =
    active &&
    active.numero !== device.interno &&
    linked.includes(active.source);
  async function move() {
    if (!valid || !active || busy) return;
    const next = active.numero;
    if (
      !confirm(
        "¿Asignar " +
          device.fabricante +
          " " +
          device.modelo +
          " (" +
          device.mac +
          ") al interno " +
          next.slice(-5) +
          " de " +
          destination?.label +
          "?" +
          (others.length
            ? " Compartirá el interno con otros dispositivos."
            : ""),
      )
    )
      return;
    lock(true);
    report("");
    try {
      const path = "/dispositivos/" + encodeURIComponent(device.mac);
      const [original, target] = await Promise.all([
        api<Phone>(path),
        api<Extension>("/internos/" + next),
      ]);
      if (
        original.interno !== device.interno ||
        original.modelo !== device.modelo ||
        original.fabricante !== device.fabricante
      )
        throw Error(
          "La ficha cambió. Volvé a abrir el dispositivo antes de continuar.",
        );
      if (
        !target.activo ||
        target.sede !== active.source ||
        target.numero !== next
      )
        throw Error("El interno ya no está disponible en esa sede.");
      const updated = await api<Phone>(path, "PUT", {
        fabricante: original.fabricante,
        modelo: original.modelo,
        interno: next,
      });
      done({ ...device, interno: updated.interno, sede: active.source });
    } catch (e) {
      report(message(e));
      lock(false);
    }
  }
  return (
    <section id="reasignar">
      <h2>Cambiar interno o sede</h2>
      <p>
        {device.fabricante} {device.modelo} · {device.mac}
      </p>
      <div className="origenEquipo">
        <b>Asignación actual</b>
        <p>
          {current} ·{" "}
          {device.sede
            ? locationName(device.sede, "Ubicación " + device.sede)
            : "Sin sede"}
        </p>
      </div>
      <fieldset disabled={busy}>
        <Picker
          id="sedeDestino"
          label="Sede de destino"
          placeholder="Buscar sede, dependencia o dirección"
          options={sites}
          value={site}
          change={(id) => {
            choose(id);
            select("");
            report("");
          }}
        />
        {site && !!linked.length && (
          <Picker
            key={site}
            id="internoDestino"
            label="Nuevo interno"
            placeholder="Buscar número o nombre"
            options={(extensions.data ?? [])
              .filter(
                (i) => linked.includes(i.source) && i.numero !== device.interno,
              )
              .map((i) => ({
                id: i.numero,
                label: i.extension + " · " + i.nombre,
                keywords: i.numero,
              }))}
            value={number}
            change={(id) => {
              select(id);
              report("");
            }}
          />
        )}
        {site && !linked.length && (
          <p>Esta sede todavía no tiene bloques vinculados.</p>
        )}
        {!!linked.length &&
          extensions.data &&
          !extensions.data.some((i) => i.numero !== device.interno) && (
            <p>No hay otros internos activos en esta sede.</p>
          )}
        {valid && (
          <div className="origenEquipo">
            <b>Nuevo destino</b>
            <p>
              {number.slice(-5)} · {destination?.label}
            </p>
            <p>
              El equipo conserva su MAC, descripción y texto de pantalla. El
              interno anterior se conserva.
            </p>
            {others.length > 0 && (
              <p role="status">
                Este interno ya tiene {others.length} dispositivo(s).
                Compartirán la asignación.
              </p>
            )}
          </div>
        )}
        <output role="alert">
          {error || source.error || extensions.error}
        </output>
        <div className="acciones">
          <button type="button" onClick={cancel}>
            Cancelar
          </button>
          <button
            type="button"
            id="confirmarAsignacion"
            disabled={!valid}
            onClick={move}
          >
            {busy ? "Guardando…" : "Confirmar cambio"}
          </button>
        </div>
      </fieldset>
    </section>
  );
}
