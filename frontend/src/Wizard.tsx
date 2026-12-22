import { useExtensions } from "./Assignment";
import Picker from "./Picker";
import { catalog as directory } from "./catalog";
import { useEffect, useState, useRef, type FormEvent } from "react";
import {
  api,
  useQuery,
  message,
  type Phone,
  type Site,
  type Notify,
} from "./api";
export const steps = [
  "Modelo",
  "Dirección MAC",
  "Sede e interno",
  "Descripción y pantalla",
];
type Catalog = Record<string, Record<string, string>>;
export default function Wizard({
  address,
  notify,
  close,
  done,
}: {
  address: string | null;
  notify: Notify;
  close: () => void;
  done: () => void;
}) {
  const edit = address !== null;
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (edit) void lookup();
  }, []);
  const [model, choose] = useState(""),
    [mac, setMac] = useState(address ?? ""),
    [site, setSite] = useState(""),
    [number, setNumber] = useState("");
  const [phone, setPhone] = useState<Phone>(),
    [description, describe] = useState(""),
    [screen, display] = useState("");
  const [error, report] = useState(""),
    [busy, lock] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    title.current?.focus();
  }, [step]);
  const catalog = useQuery(async () =>
    edit
      ? null
      : Promise.all([api<Catalog>("/modelos"), api<Site[]>("/sedes")]),
  );
  const models = Object.entries(catalog.data?.[0] ?? {}).flatMap(
    ([brand, list]) =>
      Object.entries(list).map(([name, note]) => ({
        brand,
        name,
        note,
        id: JSON.stringify([brand, name]),
      })),
  );
  const selected = models.find((m) => m.id === model);
  const sites = directory(
    (catalog.data?.[1] ?? []).map((s) => ({
      id: s.id,
      direccion: s.direccion,
      names: s.bloques.map((b) => b.dependencia),
    })),
    true,
  );
  const { linked, extensions, active } = useExtensions(sites, site, number);
  async function lookup() {
    if (!mac.trim()) return report("Ingresá la dirección MAC.");
    lock(true);
    report("");
    try {
      const p = await api<Phone>(
        "/telefonos/" + encodeURIComponent(mac.trim()),
      );
      setPhone(p);
      describe(p.descripcion || "");
      display(p.pantalla || "");
    } catch (e) {
      report(message(e));
    } finally {
      lock(false);
    }
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    report("");
    if (edit && !phone) return lookup();
    if (
      !edit &&
      step === 1 &&
      !/^(?:[0-9a-f]{12}|[0-9a-f]{2}([:-])[0-9a-f]{2}(?:\1[0-9a-f]{2}){4})$/i.test(
        mac.trim(),
      )
    )
      return report("Ingresá los 12 caracteres hexadecimales de la MAC.");
    if (!edit && step < 3) return setStep(step + 1);
    if (!edit && (!selected || !active))
      return report("Elegí un modelo y un interno activo.");
    lock(true);
    try {
      const texts = { descripcion: description, pantalla: screen };
      const result = edit
        ? await api<Phone>(
            "/telefonos/" + encodeURIComponent(phone!.mac),
            "PATCH",
            texts,
          )
        : await api<Phone>("/telefonos", "POST", {
            ...texts,
            fabricante: selected!.brand,
            modelo: selected!.name,
            mac: mac.trim(),
            sede: active!.source,
            interno: number,
          });
      notify(
        edit ? "¡Cambios guardados!" : "¡Teléfono registrado correctamente!",
        result,
      );
      done();
    } catch (e) {
      report(message(e));
    } finally {
      lock(false);
    }
  }
  return (
    <section id="asistente" aria-labelledby="titulo">
      <button
        className="cerrarAlta"
        type="button"
        disabled={busy}
        onClick={close}
        aria-label={edit ? "Volver a ficha" : "Volver a dispositivos"}
      >
        {edit ? "← Volver a ficha" : "← Volver a dispositivos"}
      </button>
      <small id="paso">
        {edit
          ? "TELÉFONO · " + mac
          : "ALTA DE TELÉFONO · PASO " + (step + 1) + " DE 4"}
      </small>
      <h2 id="titulo" ref={title} tabIndex={-1}>
        {edit ? "Editar descripción" : steps[step]}
      </h2>
      <form id="f" onSubmit={submit}>
        {!edit && step === 0 && (
          <div id="catalogo">
            <Picker
              id="modelo"
              label="Modelo"
              placeholder="Buscar fabricante o modelo"
              value={model}
              change={choose}
              options={models.map((m) => ({
                id: m.id,
                label: m.brand + " " + m.name,
              }))}
            />
            <small id="nota">{selected?.note}</small>
          </div>
        )}
        {step === 1 && (
          <label id="direccion">
            Dirección MAC
            <input
              id="mac"
              placeholder="02:00:00:00:00:03"
              maxLength={17}
              required
              autoComplete="off"
              value={mac}
              disabled={busy}
              onChange={(e) => {
                setMac(e.target.value);
                setPhone(undefined);
                report("");
              }}
            />
          </label>
        )}
        {edit && !phone && !busy && (
          <button type="button" id="buscar" disabled={busy} onClick={lookup}>
            Buscar teléfono
          </button>
        )}
        {step === 2 && (
          <div id="ubicacion">
            <Picker
              id="sede"
              label="Sede"
              placeholder="Buscar sede, dependencia o dirección"
              options={sites}
              value={site}
              change={(id) => {
                setSite(id);
                setNumber("");
              }}
            />
            {site && (
              <Picker
                key={site}
                id="interno"
                label="Interno"
                placeholder="Buscar número o nombre"
                options={(extensions.data ?? []).map((i) => ({
                  id: i.numero,
                  label: i.extension + " · " + i.nombre,
                  keywords: i.numero,
                }))}
                value={number}
                change={setNumber}
              />
            )}
          </div>
        )}
        {(phone || step === 3) && (
          <div id="textos">
            <strong id="resumen">
              {phone
                ? phone.fabricante +
                  " " +
                  phone.modelo +
                  " · " +
                  (phone.interno || "Sin interno")
                : [
                    selected?.brand + " " + selected?.name,
                    mac,
                    sites.find((s) => s.id === site)?.label,
                    active?.extension,
                    active?.nombre,
                  ].join(" · ")}
            </strong>
            <label>
              Descripción administrativa
              <textarea
                id="descripcion"
                rows={2}
                maxLength={250}
                placeholder="Recepción, planta baja"
                value={description}
                onChange={(e) => describe(e.target.value)}
              />
            </label>
            <label>
              Texto de pantalla
              <input
                id="pantalla"
                maxLength={100}
                placeholder="Recepción UBA"
                value={screen}
                onChange={(e) => display(e.target.value)}
              />
              <small>
                Se guarda para el aprovisionamiento. La pantalla física depende
                del modelo y firmware.
              </small>
            </label>
          </div>
        )}
        <div className="acciones">
          {step > 0 && (
            <button
              type="button"
              id="anterior"
              disabled={busy}
              onClick={() => {
                report("");
                setStep(step - 1);
              }}
            >
              Anterior
            </button>
          )}
          <button
            id="guardar"
            disabled={
              busy ||
              (edit && !phone) ||
              (!edit && step === 0 && !selected) ||
              (step === 2 && !active)
            }
          >
            {edit
              ? "Guardar cambios"
              : step === 3
                ? "Registrar teléfono"
                : "Siguiente"}
          </button>
        </div>
        <output role="status" className="error" id="estado">
          {error ||
            catalog.error ||
            extensions.error ||
            (step === 2 && site && !linked.length
              ? "Esta sede todavía no tiene bloques vinculados."
              : step === 2 && site && extensions.data?.length === 0
                ? "Esta sede no tiene internos activos disponibles."
                : "")}
        </output>
      </form>
    </section>
  );
}
