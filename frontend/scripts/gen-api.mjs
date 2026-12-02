// Generates lib/api/schema.d.ts from both API snapshots (security plan, stage C): the public API
// (openapi.json) and the staff service (openapi.staff.json). Their paths don't overlap; shared
// schema names must be identical, or this stops. The browser client stays one typed client; the
// Next.js proxy routes each path to its service.
import { readFileSync, writeFileSync } from "node:fs";
import openapiTS, { astToString } from "openapi-typescript";

const pub = JSON.parse(readFileSync("openapi.json", "utf8"));
const staff = JSON.parse(readFileSync("openapi.staff.json", "utf8"));

const paths = { ...pub.paths };
for (const [path, item] of Object.entries(staff.paths)) {
  if (path === "/health") continue;
  if (paths[path]) throw new Error(`path ${path} is in both the public and the staff API`);
  paths[path] = item;
}
const schemas = { ...pub.components.schemas };
for (const [name, schema] of Object.entries(staff.components.schemas)) {
  if (schemas[name] && JSON.stringify(schemas[name]) !== JSON.stringify(schema)) {
    throw new Error(`schema ${name} differs between the public and the staff API`);
  }
  schemas[name] = schema;
}
const merged = { ...pub, paths, components: { ...pub.components, schemas } };
const ast = await openapiTS(merged);
writeFileSync("lib/api/schema.d.ts", astToString(ast));
console.log(`lib/api/schema.d.ts: ${Object.keys(paths).length} paths`);
