import { test, expect } from "@playwright/test";
test("Ingreso real y tema", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("#microsoft")).toBeVisible();
  await expect(page.locator("#mensaje")).not.toContainText("Consultando");
  const prev = await page.locator("html").getAttribute("data-tema");
  const cover = () =>
    page
      .locator(".acceso")
      .evaluate((el) => getComputedStyle(el).backgroundColor);
  const before = await cover();
  const layout = async () => {
    await expect(page.locator(".portada")).toHaveCount(0);
    for (const width of [1366, 390]) {
      await page.setViewportSize({ width, height: 844 });
      const area = await page.locator("#ingreso").boundingBox();
      const form = await page.locator(".acceso").boundingBox();
      expect(Math.abs(form.x + form.width / 2 - width / 2)).toBeLessThan(1);
      expect(
        Math.abs(form.y + form.height / 2 - area.y - area.height / 2),
      ).toBeLessThan(1);
    }
  };
  await layout();
  await page.click("#tema");
  await expect.poll(cover).not.toBe(before);
  await layout();
  await expect(page.locator("html")).not.toHaveAttribute("data-tema", prev);
});
const phone = {
  mac: "020000000003",
  modelo: "7821",
  fabricante: "Cisco",
  interno: "52850001",
  descripcion: "Recepción",
  pantalla: "UBA",
};
async function setup(page, rol) {
  const writes = [];
  const usuario = {
    nombre: "test@uba.ar",
    rol,
    sedes: [],
    bloques: [],
    activo: true,
  };
  const mocks = {
    "/auth/sesion": { usuario },
    "/monitoreo/sedes": {
      sedes: [
        {
          sede: "52850200",
          internos: 2,
          activos: 1,
          dependencias: ["UBA"],
          direccion: "Las Heras",
          telefonos: 1,
        },
      ],
    },
    "/modelos": { Cisco: { 7821: "Nota", 8851: "Otro" } },
    "/sedes": [
      { id: "sur", direccion: "Sur", bloques: [] },
      {
        id: "52850200",
        direccion: "Las Heras",
        bloques: [{ dependencia: "Ingeniería", inicio: "52850200" }],
      },
    ],
    "/sedes/52850200/internos": [
      {
        numero: "52850202",
        extension: "50202",
        activo: true,
        nombre: "Destino",
      },
      {
        numero: "52850203",
        extension: "50203",
        activo: false,
        nombre: "Inactivo",
      },
      {
        numero: phone.interno,
        extension: "50001",
        activo: true,
        nombre: "Prueba",
      },
    ],
    "/internos": [
      {
        numero: phone.interno,
        extension: "50001",
        sede: "52850200",
        activo: true,
      },
    ],
    "/dispositivos": [
      phone,
      { ...phone, mac: "020000000004", interno: "52850202" },
    ],
    "/dispositivos/020000000003": phone,
    "/internos/52850202": {
      numero: "52850202",
      activo: true,
      sede: "52850200",
    },
    "/estados": [{ ...phone, estado: "en_linea", ip: "192.0.2.7" }],
    "/telefonos/020000000003/estado": { estado: "en_linea", ip: "192.0.2.7" },
    "/telefonos/020000000003": phone,
    "/accesos": [usuario],
  };
  await page.route("**/*", (route) => {
    const req = route.request(),
      url = new URL(req.url()).pathname;
    if (url === "/" || url.startsWith("/static/")) return route.continue();
    if (req.method() !== "GET") {
      writes.push([url, req.method(), req.postDataJSON()]);
      return route.fulfill({ json: phone });
    }
    return route.fulfill({ json: mocks[url] ?? [] });
  });
  await page.goto("/");
  await expect(page.locator(".grafico")).toHaveCount(
    rol === "superadmin" ? 4 : 3,
  );
  return writes;
}
test("Alcance de sede", async ({ page }) => {
  await setup(page, "admin_sede");
  await page.click("#telefonos");
  await expect(page.locator("#filas")).toContainText("Cisco");
  await expect(page.locator(".eliminar,#permisos,#nuevo")).toHaveCount(0);
  await page.fill("#busqueda", "otro");
  await expect(page.locator("#total")).toHaveText("0 resultados");
  await page.fill("#busqueda", "");
  await page.click(".abrirFicha");
  await expect(page.locator("#cambiarAsignacion")).toHaveCount(0);
  await page.click("#internos");
  await expect(page.locator("#errorVista")).toBeEmpty();
});
test("Alta, edición, baja y permisos simulados", async ({ page }) => {
  const writes = await setup(page, "superadmin");
  await expect(
    page.getByText("Todas las sedes", { exact: true }),
  ).toBeVisible();
  await page.fill("#sedeMetricas", "Lugano");
  await expect(page.getByRole("option")).toHaveCount(2);
  await expect(page.getByRole("option", { name: /Escalada 4801/ })).toHaveCount(
    1,
  );
  await expect(page.getByRole("option", { name: /Cruz 5430/ })).toHaveCount(1);
  await page.fill("#sedeMetricas", "Las Heras");
  await page.getByRole("option", { name: /Las Heras/ }).click();
  await page.getByText("Ver todas", { exact: true }).click();
  await expect(page.locator("#menu #nuevo,#menu #editar")).toHaveCount(0);
  await page.click("#telefonos");
  await page.click("#nuevo");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator("#asistente")).toBeVisible();
  await page.fill("#catalogo input", "7");
  await expect(page.getByRole("option")).toHaveCount(0);
  await page.fill("#catalogo input", "782");
  await expect(page.locator("#modelo-lista [role=option]")).toHaveCount(1);
  await page.getByRole("option", { name: "Cisco 7821" }).click();
  await page.click("#guardar");
  await page.fill("#mac", phone.mac);
  await page.click("#guardar");
  await page
    .getByPlaceholder("Buscar sede, dependencia o dirección")
    .fill("ing");
  await page.getByRole("option", { name: /Las Heras/ }).click();
  await page.fill("#interno", "50");
  await page.getByRole("option", { name: /50001/ }).click();
  await page.click("#guardar");
  await page.fill("#pantalla", "UBA");
  await page.click("#guardar");
  await page.click(".eliminar");
  await page.click("#cancelarBaja");
  expect(writes).toHaveLength(1);
  await page.click(".eliminar");
  await page.click("#confirmarBaja");
  await expect(page.locator("#baja")).toHaveCount(0);
  await page.fill("#busqueda", "recepcion");
  await expect(page.locator("#filas")).toContainText("En línea");
  await page.click(".abrirFicha");
  await expect(page.locator("#fichaEquipo")).toContainText("192.0.2.7");
  await expect(page.getByRole("button", { name: "Actualizar" })).toHaveCount(0);
  await page.fill("#pantalla", "Texto");
  await page.click("#guardar");
  await expect(page.locator("#mensajeExito")).toContainText("Cambios");
  await page.click("#permisos");
  await page.click("#agregar");
  await page.fill("#correo", "prueba@uba.ar");
  await page.fill("#destinos", "heras");
  await page.getByRole("option", { name: "Las Heras" }).click();
  await page.fill("#rangos", "ing");
  await page.getByRole("option", { name: /52850200/ }).click();
  await page.getByText("Guardar permisos").click();
  await expect(page.locator("#resultado")).toContainText("guardados");
  expect(writes.map((w) => w[1])).toEqual(["POST", "DELETE", "PATCH", "POST"]);
  expect(writes[3][2].bloques).toEqual(["52850200"]);
});
test("Ingreso de laboratorio con redireccion HTML simulada", async ({
  page,
}) => {
  let logged = false;
  await page.route("**/monitoreo/sedes*", (r) =>
    r.fulfill({ json: { sedes: [] } }),
  );
  await page.route("**/auth/sesion", (route) =>
    route.fulfill({
      json: {
        laboratorio: true,
        usuario: logged ? { nombre: "prueba", rol: "usuario" } : null,
      },
    }),
  );
  await page.route("**/auth/laboratorio", (route) => {
    logged = true;
    return route.fulfill({ status: 303, headers: { location: "/" } });
  });
  await page.goto("/");

  await expect(page.locator("#microsoft")).toBeDisabled();
  await expect(page.locator("#estadoOutlook")).toBeVisible();
  await page.fill("#login", "prueba");
  await page.fill("#clave", "simulada");
  await page.click("#local button");
  await expect(page.locator("#metricasPanel")).toBeVisible();
});

test("Usuario con sede predeterminada", async ({ page }) => {
  await setup(page, "usuario");
  await expect(page.locator(".elegidas")).toContainText("Las Heras");
  await expect(page.locator("#menu")).toHaveCount(0);
});

test("Abrir desde internos, guardar y eliminar solo en el simulador", async ({
  page,
}) => {
  const writes = await setup(page, "superadmin");
  await page.click("#internos");
  await page.getByRole("link", { name: /Cisco 7821/ }).click();
  await expect(page.locator("#fichaEquipo")).toBeVisible();
  await page.fill("#descripcion", "Prueba de guardado");
  await page.click("#guardar");
  await expect(page.locator("#mensajeExito")).toContainText("Cambios");
  expect(writes[0][2].descripcion).toBe("Prueba de guardado");
  await page.click("#editarFicha .eliminar");
  await page.click("#cancelarBaja");
  expect(writes).toHaveLength(1);
  await page.click("#editarFicha .eliminar");
  await page.click("#confirmarBaja");
  await expect(page.locator("#encabezado")).toHaveText("Internos");
  expect(writes.map((w) => w[1])).toEqual(["PATCH", "DELETE"]);
});

test("Reasignación con confirmación, interno compartido y cancelación", async ({
  page,
}) => {
  const writes = await setup(page, "superadmin");
  await page.route("**/dispositivos/020000000003", async (r) => {
    if (r.request().method() !== "PUT") return r.fallback();
    const body = r.request().postDataJSON();
    writes.push(body);
    return r.fulfill({ json: { ...phone, ...body } });
  });
  await page.click("#telefonos");
  await page.click(".abrirFicha");
  await page.fill("#descripcion", "Borrador");
  await page.click("#cambiarAsignacion");
  await page.fill("#sedeDestino", "heras");
  await page.getByRole("option", { name: /Las Heras/ }).click();
  await page.fill("#internoDestino", "5020");
  await expect(page.getByRole("option")).toHaveCount(1);
  await page.getByRole("option", { name: /50202/ }).click();
  await expect(page.getByText(/Compartirán/)).toBeVisible();
  page.once("dialog", (d) => d.dismiss());
  await page.click("#confirmarAsignacion");
  expect(writes).toHaveLength(0);
  page.once("dialog", (d) => d.accept());
  await page.click("#confirmarAsignacion");
  await expect(page.locator("#fichaEquipo dl")).toContainText("50202");
  await expect(page.locator("#descripcion")).toHaveValue("Borrador");
  expect(writes).toEqual([
    { modelo: phone.modelo, fabricante: phone.fabricante, interno: "52850202" },
  ]);
});
