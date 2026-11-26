// Runs the migrations and the smoke test on PGlite (in-process PostgreSQL).
//   node server/supabase/tests/run_pglite.mjs   (needs: npm i @electric-sql/pglite)
import { PGlite } from "@electric-sql/pglite";
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const db = new PGlite();
const run = async (file) => {
  const name = file.split("/").slice(-2).join("/");
  try {
    await db.exec(readFileSync(file, "utf8"));
  } catch (e) {
    console.error(`FAIL ${name}: ${e.message}${e.where ? ` (${e.where.split("\n")[0]})` : ""}`);
    process.exit(1);
  }
  console.log(`ok   ${name}`);
};
await run(join(here, "supabase_stubs.sql"));
for (const f of readdirSync(join(here, "..", "migrations")).sort()) await run(join(here, "..", "migrations", f));
await run(join(here, "smoke.sql"));
