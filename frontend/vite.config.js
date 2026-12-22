import { defineConfig } from "vite";
export default defineConfig({
  base: "/static/",
  build: {
    outDir: "../backend/app/web",
    emptyOutDir: false,
    assetsDir: "react",
    modulePreload: false,
  },
  plugins: [
    {
      name: "estilos-uba",
      transformIndexHtml(html) {
        return html.replace(
          "</head>",
          ["css/fuentes.css", "css/marca.css", "css/app.css", "telefonia.css"]
            .map(
              (path) => '<link rel="stylesheet" href="/static/' + path + '">',
            )
            .join("\n") + "</head>",
        );
      },
    },
  ],
});
