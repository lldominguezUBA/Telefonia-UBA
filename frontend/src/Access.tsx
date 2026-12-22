import { Multi } from "./Picker";
import { catalog, locationName } from "./catalog";
import { useState, type FormEvent } from "react";
import { api, useQuery, message, roles, type User, type Site } from "./api";
export default function Access({ self }: { self: string }) {
  const { data, error, reload } = useQuery(() =>
    Promise.all([api<User[]>("/accesos"), api<Site[]>("/sedes")]),
  );
  const [search, find] = useState(""),
    [status, filter] = useState(""),
    [role, choose] = useState("");
  const [editing, edit] = useState<User | null>(),
    [notice, tell] = useState("");
  const users = data?.[0] ?? [],
    sites = data?.[1] ?? [];
  const list = users
    .map((u) => ({
      u,
      state: u.activo ? "Activa" : "Suspendida",
      scope:
        sites
          .filter((s) => u.sedes.includes(s.id))
          .map((s) => s.direccion)
          .join(" · ") || "Toda la UBA",
    }))
    .filter(
      ({ u, state, scope }) =>
        (!role || role === u.rol) &&
        (!status || status === state) &&
        (u.nombre + " " + scope)
          .toLowerCase()
          .includes(search.trim().toLowerCase()),
    );
  function open(u: User | null) {
    tell("");
    edit(u);
  }
  return (
    <section id="accesos">
      <small>ADMINISTRACIÓN</small>
      <div className="cabecera">
        <h2 id="tituloAcceso">
          {editing === undefined
            ? "Usuarios y permisos"
            : editing
              ? "Editar usuario"
              : "Agregar usuario"}
        </h2>
        {editing === undefined && (
          <button id="agregar" disabled={!data} onClick={() => open(null)}>
            + Agregar usuario
          </button>
        )}
      </div>
      {editing === undefined ? (
        <div id="cuentas">
          <div className="filtros">
            <input
              id="buscarCuenta"
              type="search"
              placeholder="Buscar por cuenta o sede"
              aria-label="Buscar por cuenta o sede"
              value={search}
              onChange={(e) => find(e.target.value)}
            />
            <select
              id="filtroEstado"
              aria-label="Estado"
              value={status}
              onChange={(e) => filter(e.target.value)}
            >
              <option value="">Todos los estados</option>
              <option>Activa</option>
              <option>Suspendida</option>
            </select>
            <select
              id="filtroRol"
              aria-label="Rol"
              value={role}
              onChange={(e) => choose(e.target.value)}
            >
              <option value="">Todos los roles</option>
              {Object.entries(roles).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
            <span id="cantidad">{list.length} resultados</span>
          </div>
          <div className="tabla">
            <table>
              <thead>
                <tr>
                  <th>Estado</th>
                  <th>Cuenta</th>
                  <th>Rol</th>
                  <th>Alcance</th>
                  <th>Microsoft</th>
                </tr>
              </thead>
              <tbody id="lista">
                {list.map(({ u, state, scope }) => (
                  <tr key={u.nombre}>
                    <td>
                      <span className={u.activo ? "estado activa" : "estado"}>
                        {state}
                      </span>
                    </td>
                    <td>
                      <button
                        disabled={self === u.nombre}
                        onClick={() => open(u)}
                      >
                        {u.nombre}
                        {self === u.nombre ? " (vos)" : ""}
                      </button>
                    </td>
                    <td>{roles[u.rol] || u.rol}</td>
                    <td>{scope}</td>
                    <td>{u.oid ? "Vinculado" : "Sin vincular"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <Editor
          user={editing}
          sites={sites}
          finish={(text) => {
            edit(undefined);
            tell(text);
            if (text) reload();
          }}
        />
      )}
      <output id="resultado" role="status">
        {error || (!data ? "Cargando usuarios…" : notice)}
      </output>
    </section>
  );
}
function Editor({
  user,
  sites,
  finish,
}: {
  user: User | null;
  sites: Site[];
  finish: (text: string) => void;
}) {
  const [role, setRole] = useState(user?.rol || "admin_sede"),
    [ids, setIds] = useState(user?.sedes || []),
    [blocks, setBlocks] = useState(user?.bloques || []);
  const [busy, lock] = useState(false),
    [failure, report] = useState("");
  const groups = catalog(
    sites.map((s) => ({ id: s.id, direccion: s.direccion, names: [] })),
  );
  const chosenGroups = groups.filter((g) =>
    g.ids.some((id) => ids.includes(id)),
  );
  const pending = ids.filter((id) => !groups.some((g) => g.ids.includes(id)));
  const scoped = !["superadmin", "auditor"].includes(role);
  const ranges = (values: string[]) =>
    sites.filter((s) => values.includes(s.id)).flatMap((s) => s.bloques);
  const options = new Set([
    "admin_sede",
    "superadmin",
    user?.rol || "admin_sede",
  ]);
  async function save(e: FormEvent<HTMLFormElement>, link = false) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const nombre =
      user?.nombre || String(form.get("correo")).trim().toLowerCase();
    const path = "/usuarios/" + encodeURIComponent(nombre);
    if (!link && scoped && !ids.length)
      return report("Elegí al menos una sede.");
    const params = {
      rol: role,
      activo: form.has("activo"),
      sedes: scoped ? ids : [],
      bloques: scoped ? blocks : [],
      mac: role === "usuario" ? form.get("mac") : null,
    };
    if (link) {
      if (
        !confirm(
          "¿Vincular " +
            nombre +
            " con este ID? Se deshabilitará el acceso local y se cerrarán sus sesiones.",
        )
      )
        return;
    } else {
      if (
        role === "superadmin" &&
        !confirm(
          "¿Otorgar acceso total a " +
            nombre +
            ", incluida la gestión de usuarios?",
        )
      )
        return;
      if (
        user?.bloques.length &&
        !params.bloques.length &&
        params.sedes.length &&
        !confirm("¿Permitir todos los bloques de las sedes seleccionadas?")
      )
        return;
    }
    lock(true);
    try {
      if (link)
        await api(path + "/microsoft", "PUT", {
          oid: String(form.get("oid")).trim(),
        });
      else if (user) await api(path, "PUT", params);
      else await api("/accesos", "POST", { nombre, ...params });
      finish(
        link ? "Cuenta vinculada." : "Permisos guardados para " + nombre + ".",
      );
    } catch (e) {
      report(message(e));
    } finally {
      lock(false);
    }
  }
  return (
    <>
      <form id="permiso" onSubmit={(e) => save(e)}>
        <h3>Datos de la cuenta</h3>
        <label>
          Correo UBA
          <input
            name="correo"
            id="correo"
            type="email"
            required
            maxLength={64}
            placeholder="usuario@uba.ar"
            defaultValue={user?.nombre}
            disabled={!!user}
          />
        </label>
        <h3>Rol y alcance</h3>
        <label>
          Permiso
          <select
            id="perfil"
            value={role}
            onChange={(e) => setRole(e.target.value)}
          >
            {[...options].map((r) => (
              <option key={r} value={r}>
                {roles[r] || r}
              </option>
            ))}
          </select>
        </label>
        <p id="ayudaRol">
          {role === "admin_sede"
            ? "Solo consulta de métricas, teléfonos e internos de las sedes asignadas."
            : role === "superadmin"
              ? "Acceso total a todas las sedes y a la administración de usuarios."
              : "Rol anterior conservado para esta cuenta."}
        </p>
        {scoped && (
          <div id="alcance">
            <Multi
              id="destinos"
              label="Sedes"
              placeholder="Buscar sede, dependencia o dirección"
              options={[
                ...groups,
                ...pending.map((id) => ({
                  id,
                  label: locationName(id, "Bloque pendiente " + id),
                })),
              ]}
              values={[...chosenGroups.map((g) => g.id), ...pending]}
              update={(values) => {
                const next = values.flatMap((value) => {
                  const group = groups.find((g) => g.id === value);
                  if (!group) return [value];
                  return chosenGroups.includes(group)
                    ? group.ids.filter((id) => ids.includes(id))
                    : group.ids;
                });
                setIds(next);
                setBlocks(
                  blocks.filter((id) =>
                    ranges(next).some((b) => b.inicio === id),
                  ),
                );
              }}
            />
            <Multi
              id="rangos"
              label="Bloques permitidos"
              placeholder="Buscar bloque o dependencia"
              options={ranges(ids).map((b) => ({
                id: b.inicio,
                label: b.inicio + " · " + b.dependencia,
              }))}
              values={blocks}
              update={setBlocks}
            />
            <small>
              Sin selección se permiten todos los bloques de las sedes elegidas.
            </small>
            {role === "usuario" && (
              <label id="equipo">
                MAC del teléfono
                <input
                  id="asignado"
                  name="mac"
                  required
                  maxLength={17}
                  defaultValue={user?.mac || ""}
                />
              </label>
            )}
          </div>
        )}
        <label>
          <input
            type="checkbox"
            name="activo"
            id="activo"
            defaultChecked={user?.activo ?? true}
          />{" "}
          Cuenta activa
        </label>
        <p id="vinculo">
          {user?.oid
            ? "Cuenta vinculada a Microsoft."
            : "Para ingresar con Microsoft, guardá los permisos y vinculá el ID de objeto de Entra."}
        </p>
        <div className="acciones">
          <button
            type="button"
            id="cancelar"
            disabled={busy}
            onClick={() => finish("")}
          >
            Cancelar
          </button>
          <button disabled={busy}>Guardar permisos</button>
        </div>
      </form>
      {user && (
        <form id="enlazar" onSubmit={(e) => save(e, true)}>
          <label>
            ID de objeto del usuario en Microsoft Entra
            <input id="oid" name="oid" required defaultValue={user.oid || ""} />
          </label>
          <button disabled={busy}>Vincular cuenta</button>
        </form>
      )}
      <output role="alert">{failure}</output>
    </>
  );
}
