const fs = require("fs");
const path = require("path");

const apiBase = (
  process.env.API_BASE_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  process.env.VITE_API_URL ||
  ""
)
  .trim()
  .replace(/\/+$/, "");

const target = path.join(__dirname, "env.js");
const content =
  "// Auto-generated during build from environment variables\n" +
  `window.AAROGYA_API_BASE = ${JSON.stringify(apiBase)};\n`;

fs.writeFileSync(target, content, "utf8");
console.log(`Generated env.js (API_BASE configured: ${Boolean(apiBase)})`);
