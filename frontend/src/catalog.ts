import official from "./sedes.json";
export function catalog(
  rows: { id: string; direccion: string; names: string[] }[],
  all = false,
) {
  const ids = new Set(rows.map((r) => r.id));
  const sites = official
    .map((o) => ({
      id: o.id,
      label: o.nombre + " · " + o.direccion,
      ids: o.ids.filter((id) => ids.has(id)),
      keywords: "",
    }))
    .filter((o) => o.ids.length || all);
  return sites;
}
export function locationName(id: string, fallback: string) {
  const o = official.find((s) => s.ids.includes(id));
  return o
    ? o.nombre +
        " · " +
        o.direccion +
        (o.ids.length > 1 ? " · Bloque " + id : "")
    : fallback;
}
