import { defineConfig as defineConfiguration, globalIgnores } from "eslint/config";
import nextCoreWebVitalsConfiguration from "eslint-config-next/core-web-vitals";
import nextTypeScriptConfiguration from "eslint-config-next/typescript";

const eslintConfiguration = defineConfiguration([
  ...nextCoreWebVitalsConfiguration,
  ...nextTypeScriptConfiguration,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfiguration;
