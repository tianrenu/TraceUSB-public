import { readdir, stat } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontendRoot = join(dirname(fileURLToPath(import.meta.url)), "..");
const assetsDir = process.argv[2]
  ? resolve(process.cwd(), process.argv[2])
  : join(frontendRoot, "dist", "assets");
const maxChunkBytes = 500_000;
const requiredChunkPatterns = [
  ["app-investigation-console", /^app-investigation-console-.+\.js$/],
  ["vendor-antd", /^vendor-antd-(?!workbench-).+\.js$/],
  ["vendor-antd-workbench", /^vendor-antd-workbench-.+\.js$/],
  ["vendor-graph", /^vendor-graph-.+\.js$/],
  ["vendor-rc", /^vendor-rc-.+\.js$/],
  ["vendor-react", /^vendor-react-.+\.js$/]
];

const jsFiles = (await readdir(assetsDir))
  .filter((fileName) => fileName.endsWith(".js"))
  .sort();

if (jsFiles.length === 0) {
  throw new Error(`No production JavaScript chunks found under ${assetsDir}`);
}

const chunks = await Promise.all(
  jsFiles.map(async (fileName) => ({
    file_name: fileName,
    size_bytes: (await stat(join(assetsDir, fileName))).size
  }))
);

const oversized = chunks.filter((chunk) => chunk.size_bytes >= maxChunkBytes);
if (oversized.length > 0) {
  throw new Error(
    `Production chunks must stay below ${maxChunkBytes} bytes: ${JSON.stringify(oversized)}`
  );
}

const missingGroups = requiredChunkPatterns
  .filter(([, pattern]) => !chunks.some((chunk) => pattern.test(chunk.file_name)))
  .map(([label]) => label);
if (missingGroups.length > 0) {
  throw new Error(
    `Expected durable vendor chunk groups are missing: ${missingGroups.join(", ")}`
  );
}

const largestChunk = chunks.reduce((largest, chunk) =>
  chunk.size_bytes > largest.size_bytes ? chunk : largest
);

process.stdout.write(
  `${JSON.stringify(
    {
      status: "pass",
      assets_dir: assetsDir,
      chunk_count: chunks.length,
      max_chunk_bytes: maxChunkBytes,
      largest_chunk: largestChunk,
      chunks
    },
    null,
    2
  )}\n`
);
