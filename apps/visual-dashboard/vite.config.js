import fs from "node:fs";
import path from "node:path";
import { defineConfig } from "vite";

const repoRoot = path.resolve(__dirname, "../..");

function harnessArtifactsPlugin() {
  return {
    name: "harness-artifacts",
    configureServer(server) {
      server.middlewares.use("/harness", (req, res) => {
        const reqPath = (req.url || "/").replace(/^\//, "");
        const fullPath = path.resolve(repoRoot, "harness", reqPath);

        if (!fullPath.startsWith(path.resolve(repoRoot, "harness"))) {
          res.statusCode = 403;
          res.end("Forbidden");
          return;
        }

        if (!fs.existsSync(fullPath) || fs.statSync(fullPath).isDirectory()) {
          res.statusCode = 404;
          res.end("Not found");
          return;
        }

        res.setHeader("Content-Type", "application/json; charset=utf-8");
        res.end(fs.readFileSync(fullPath));
      });
    },
  };
}

export default defineConfig({
  plugins: [harnessArtifactsPlugin()],
});
