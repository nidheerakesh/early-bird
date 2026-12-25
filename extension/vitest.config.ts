import { defineConfig } from "vitest/config";

export default defineConfig({
  define: { __ALLOW_LOCAL_SERVER__: "false" },
  test: { include: ["test/**/*.test.ts"], environment: "node" },
});
