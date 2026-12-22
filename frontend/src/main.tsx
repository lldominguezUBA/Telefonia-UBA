import Metrics from "./Metrics";
import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  api,
  roles,
  views,
  useQuery,
  message,
  type User,
  type View,
  type Notify,
} from "./api";
import Inventory from "./Inventory";
import Access from "./Access";

type Session = {
  usuario: User | null;
  laboratorio: boolean;
  configurado: boolean;
};
function Login({ session, error }: { session?: Session; error?: string }) {
  const [failure, set] = useState("");
  return (
    <section id="ingreso">
      <div className="acceso">
        <h2>Iniciar sesión</h2>
        <p id="mensaje" role="status">
          {error ??
            (!session
              ? "Consultando el acceso…"
              : session.laboratorio
                ? "Usá tu cuenta local de Telefonía UBA."
                : location.search.includes("error=acceso")
                  ? "No pudimos iniciar sesión. Verificá con administración que tu cuenta esté vinculada y activa."
                  : session.configurado
                    ? "Acceso exclusivo para usuarios habilitados."
                    : "Falta configurar Microsoft Entra para habilitar el ingreso.")}
        </p>
        {session?.laboratorio && (
          <div id="lab">
            <form
              id="local"
              onSubmit={async (e) => {
                e.preventDefault();
                const form = new FormData(e.currentTarget);
                (
                  e.currentTarget.elements.namedItem(
                    "clave",
                  ) as HTMLInputElement
                ).value = "";
                try {
                  await api("/auth/laboratorio", "POST", {
                    nombre: String(form.get("login")).trim().toLowerCase(),
                    clave: form.get("clave"),
                  });
                  location.replace("/");
                } catch {
                  set("Revisá el usuario y la clave local.");
                }
              }}
            >
              <label>
                Usuario
                <input
                  name="login"
                  id="login"
                  autoComplete="username"
                  required
                />
              </label>
              <label>
                Clave local
                <input
                  name="clave"
                  id="clave"
                  type="password"
                  autoComplete="current-password"
                  required
                />
              </label>
              <small>
                La clave local es distinta de tu contraseña de Outlook.
              </small>{" "}
              <button>Ingresar</button>
              <output id="errorLocal">{failure}</output>
            </form>
          </div>
        )}
        {session?.laboratorio && <div className="separador">o</div>}
        <button
          id="microsoft"
          disabled={!session?.configurado}
          aria-describedby={!session?.configurado ? "estadoOutlook" : undefined}
          onClick={() => location.assign("/auth/microsoft")}
        >
          <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true">
            <path fill="#f25022" d="M0 0h9v9H0z" />
            <path fill="#7fba00" d="M11 0h9v9h-9z" />
            <path fill="#00a4ef" d="M0 11h9v9H0z" />
            <path fill="#ffb900" d="M11 11h9v9h-9z" />
          </svg>
          Iniciar sesión con Outlook
        </button>
        {session && !session.configurado && (
          <small id="estadoOutlook">Todavía no disponible</small>
        )}
      </div>
    </section>
  );
}
function Panel({ user, open }: { user: User; open: boolean }) {
  const [view, change] = useState<View>(
    /^#dispositivo\/[0-9a-f]{12}$/i.test(location.hash)
      ? "telefonos"
      : "metricas",
  );
  const [toast, set] = useState<string[]>();
  useEffect(() => {
    if (toast) {
      const id = setTimeout(() => set(undefined), 5500);
      return () => clearTimeout(id);
    }
  }, [toast]);
  const notify: Notify = (text, p) =>
    set([text, p.fabricante + " " + p.modelo + " · " + p.mac]);
  const admin = user.rol === "superadmin",
    limited = user.rol === "usuario";
  const link = (v: View) => (
    <button
      id={v}
      aria-pressed={view === v}
      onClick={() => {
        if (location.hash.startsWith("#dispositivo/")) location.hash = "";
        change(v);
      }}
    >
      {views[v]}
    </button>
  );
  return (
    <>
      <section id="panel" className={open ? "" : "cerrado"}>
        <aside id="lateral" hidden={!open}>
          <b id="nombre">{user.nombre}</b>
          <p id="rol">{roles[user.rol] || user.rol}</p>
          {!limited && (
            <nav id="menu">
              <small>CONSULTAS</small>
              {link("metricas")}
              {link("telefonos")}
              {link("internos")}
              {admin && (
                <>
                  <small id="gestion">ADMINISTRACIÓN</small>
                  {link("permisos")}
                </>
              )}
            </nav>
          )}
        </aside>
        <article>
          {view === "metricas" || limited ? (
            <Metrics user={user} />
          ) : view === "permisos" ? (
            <Access self={user.nombre} />
          ) : (
            <Inventory key={view} view={view} admin={admin} notify={notify} />
          )}
        </article>
      </section>
      {toast && (
        <div id="notificacion">
          <span aria-hidden="true">✓</span>
          <div role="status" aria-live="polite">
            <strong id="mensajeExito">{toast[0]}</strong>
            <small id="detalleExito">{toast[1]}</small>
          </div>
          <button
            id="cerrarExito"
            aria-label="Cerrar notificación"
            onClick={() => set(undefined)}
          >
            ×
          </button>
        </div>
      )}
    </>
  );
}
function App() {
  const { data, error } = useQuery(() => api<Session>("/auth/sesion"));
  const user = data?.usuario;
  const [open, toggle] = useState(true),
    [dark, theme] = useState(
      matchMedia("(prefers-color-scheme: dark)").matches,
    );
  useEffect(() => {
    document.documentElement.dataset.tema = dark ? "oscuro" : "claro";
  }, [dark]);
  return (
    <>
      <header className="barra">
        {user && (
          <button
            id="desplegar"
            aria-label="Menú principal"
            aria-expanded={open}
            aria-controls="lateral"
            onClick={() => toggle(!open)}
          >
            ☰
          </button>
        )}
        <div className="marca">
          <img
            className="marca-logo"
            src="/static/img/uba-logo-fondo-oscuro.png"
            alt="UBA"
          />
          <span className="titulo">
            Telefonía IP
            <span className="subtitulo">
              Subsecretaría de Transformación Digital y Modernización
            </span>
          </span>
        </div>
        <button
          id="tema"
          className="boton-tema"
          aria-label="Cambiar tema"
          onClick={() => theme(!dark)}
        >
          {dark ? "☀" : "☾"}
        </button>
        {user && (
          <button
            id="salir"
            onClick={async () => {
              try {
                await api("/auth/salir", "POST");
                location.replace("/");
              } catch (e) {
                alert(message(e));
              }
            }}
          >
            Salir
          </button>
        )}
      </header>
      <main>
        {user ? (
          <Panel user={user} open={open} />
        ) : (
          <Login session={data} error={error} />
        )}
      </main>
      <footer className="pie">
        Universidad de Buenos Aires · Dirección de Infraestructura y Operaciones
        · Uso interno
      </footer>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
