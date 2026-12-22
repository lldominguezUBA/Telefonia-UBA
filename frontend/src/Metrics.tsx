import { useState } from "react";
import { api, useQuery, type User } from "./api";
import { Multi } from "./Picker";
import { catalog } from "./catalog";
type Row = {
  sede: string;
  direccion: string;
  dependencias: string[];
  internos: number;
  activos: number;
  telefonos: number;
  registrados: number | null;
  sin_registro: number | null;
};
type Summary = {
  sedes: Row[];
  actualizado: string;
  simultaneas_unicas: number | null;
  estados?: {
    timbrando: number;
    en_conversacion: number;
    en_espera: number;
  } | null;
};
function Chart({
  title,
  items,
}: {
  title: string;
  items: [string, number | null][];
}) {
  const total = items.reduce((n, [, v]) => n + (v ?? 0), 0);
  return (
    <section className="grafico">
      <h3>{title}</h3>
      {items.map(([label, value]) => (
        <div key={label}>
          <div className="leyenda">
            <span>{label}</span>
            <b>{value ?? "—"}</b>
          </div>
          <progress aria-label={label} max={total || 1} value={value ?? 0} />
        </div>
      ))}
      {items.every(([, v]) => v == null) && (
        <small>Sin conexión con la central</small>
      )}
    </section>
  );
}
export default function Metrics({ user }: { user: User }) {
  const [chosen, set] = useState<string[] | null>(null);
  const all = ["superadmin", "auditor", "admin_sede", "tecnico"].includes(
    user.rol,
  );
  const summary = useQuery((signal) =>
    api<Summary>("/monitoreo/sedes", "GET", undefined, signal),
  );
  const sites = catalog(
    (summary.data?.sedes ?? []).map((r) => ({
      id: r.sede,
      direccion: r.direccion,
      names: r.dependencias,
    })),
    user.rol === "superadmin",
  );
  const first =
    user.sedes
      ?.map((id) => sites.find((o) => o.ids.includes(id)))
      .find(Boolean) ?? sites[0];
  const selection = chosen?.length ? chosen : all || !first ? [] : [first.id];
  const selected = sites.filter((s) => selection.includes(s.id));
  const ids = selected.flatMap((s) => s.ids);
  const key = ids.join(",");
  const detail = useQuery(
    (signal) =>
      key
        ? api<Summary>(
            "/monitoreo/sedes?sedes=" + encodeURIComponent(key),
            "GET",
            undefined,
            signal,
          )
        : Promise.resolve(null),
    key,
  );
  const result = selection.length ? detail.data : summary.data;
  const rows = result?.sedes ?? [];
  const sum = (
    k: "telefonos" | "registrados" | "sin_registro" | "internos" | "activos",
  ) => rows.reduce((n, r) => n + (r[k] ?? 0), 0);
  const known = rows.length && rows.every((r) => r.registrados != null);
  const states = result?.estados;
  const official = sites.filter((s) => s.id.startsWith("uba-"));
  const connected = official.filter((s) => s.ids.length).length;

  return (
    <section id="metricasPanel">
      <div className="cabecera">
        <h2>Métricas por sede</h2>
      </div>
      <div className="alcanceMetricas">
        <Multi
          id="sedeMetricas"
          label="Filtrar por sede"
          placeholder="Buscar por nombre o dirección"
          options={sites}
          values={selection}
          update={(v) => set(v.length ? v : null)}
        />
        {selected.length > 0 && all && (
          <button onClick={() => set(null)}>Ver todas</button>
        )}
      </div>
      {!selection.length && (
        <h3>
          {user.rol === "superadmin"
            ? "Todas las sedes"
            : "Todas las sedes autorizadas"}
        </h3>
      )}
      {selected.some((s) => !s.ids.length) && (
        <p>Hay sedes seleccionadas sin bloques telefónicos vinculados.</p>
      )}
      {summary.error || detail.error ? (
        <p role="alert">{summary.error || detail.error}</p>
      ) : selection.length && !ids.length ? null : !result ? (
        <p>Consultando…</p>
      ) : (
        <>
          <div className="indicadores">
            {[
              ["Dispositivos registrados", sum("telefonos")],
              ["Internos", sum("internos")],
              ["En línea", known ? sum("registrados") : "—"],
              ["Llamadas activas", result.simultaneas_unicas ?? "—"],
            ].map(([label, value]) => (
              <div key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
          <div className="graficos">
            {!selection.length && user.rol === "superadmin" && (
              <Chart
                title="Sedes del catálogo"
                items={[
                  ["Con bloques vinculados", connected],
                  ["Sin vincular", official.length - connected],
                ]}
              />
            )}
            <Chart
              title="Estado de los internos"
              items={[
                ["Activos", sum("activos")],
                ["Inactivos", sum("internos") - sum("activos")],
              ]}
            />
            <Chart
              title="Conexión SIP"
              items={[
                ["En línea", known ? sum("registrados") : null],
                ["Desconectados", known ? sum("sin_registro") : null],
              ]}
            />
            <Chart
              title="Llamadas en curso"
              items={[
                ["Timbrando", states?.timbrando ?? null],
                ["En conversación", states?.en_conversacion ?? null],
                ["En espera", states?.en_espera ?? null],
              ]}
            />
          </div>
          {result.actualizado && (
            <small>
              Actualizado a las{" "}
              {new Date(result.actualizado).toLocaleTimeString("es-AR")}
            </small>
          )}
          {!selection.length && user.rol === "superadmin" && (
            <small>
              El total incluye las ubicaciones telefónicas pendientes de
              vincular al catálogo.
            </small>
          )}
        </>
      )}
    </section>
  );
}
