import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["tests/**/*.test.ts"],
    globals: false,
  },
  resolve: {
    // Strip .js extensions from imports so vitest resolves .ts files
    extensions: [".ts", ".js"],
  },
});
