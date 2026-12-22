import { useEffect, useState } from "react";
export type User = {
  nombre: string;
  rol: string;
  sedes: string[];
  bloques: string[];
  activo: boolean;
  mac: string | null;
  oid: string | null;
};
export type Site = {
  id: string;
  direccion: string;
  bloques: { inicio: string; dependencia: string }[];
};
export type Phone = {
  modelo: string;
  fabricante: string;
  mac: string;
  interno: string | null;
  descripcion: string;
  pantalla: string;
};
export type Extension = {
  numero: string;
  extension: string;
  nombre: string;
  activo: boolean;
  sede: string;
};
export const roles: Record<string, string> = {
  admin_sede: "Administrador de sede",
  superadmin: "Administrador general",
  auditor: "Auditor",
  usuario: "Usuario",
  operador: "Operador",
};
export const views = {
  metricas: "Métricas por sede",
  telefonos: "Dispositivos",
  internos: "Internos",
  permisos: "Usuarios y permisos",
};
export type View = keyof typeof views;
export type Notify = (
  message: string,
  phone: Pick<Phone, "fabricante" | "modelo" | "mac">,
) => void;
export async function api<T = void>(
  url: string,
  method = "GET",
  data?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const res = await fetch(url, {
    method,
    signal,
    headers: { "X-UBA": "1", "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (res.status === 401 && !url.startsWith("/auth/")) location.replace("/");
  if (
    res.status === 204 ||
    (url === "/auth/laboratorio" && res.ok && res.redirected)
  )
    return undefined as T;
  const result = await res.json();
  if (!res.ok)
    throw Error(
      typeof result.detail === "string"
        ? result.detail
        : "Revisá los datos ingresados.",
    );
  return result;
}
export async function pages<T>(url: string, signal: AbortSignal) {
  const rows: T[] = [];
  for (let start = 0; ; start += 200) {
    const page = await api<T[]>(
      url + "?inicio=" + start + "&limite=200",
      "GET",
      undefined,
      signal,
    );
    rows.push(...page);
    if (page.length < 200) return rows;
  }
}
export function useQuery<T>(
  load: (signal: AbortSignal) => Promise<T>,
  key = "",
) {
  const [status, set] = useState<{ data?: T; error?: string }>({});
  const [revision, refresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    set({});
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) set({ data });
      },
      (e) => {
        if (!controller.signal.aborted) set({ error: e.message });
      },
    );
    return () => controller.abort();
  }, [key, revision]);
  return { ...status, reload: () => refresh((n) => n + 1) };
}
export const message = (e: unknown) =>
  e instanceof Error ? e.message : "No se pudo completar la operación.";

export function matches(text: string, query: string) {
  const normalize = (s: string) =>
    s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  return normalize(text).includes(normalize(query.trim()));
}
