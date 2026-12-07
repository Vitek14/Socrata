// Assemble the backend folder that goes into the desktop bundle.
//
// The bundle needs the backend's source and its requirements, but not the
// virtual environment, the storage folder or the caches.  This script copies
// what is needed into `.tauri-backend`, which the Tauri config picks up as
// a resource.

import { cp, mkdir, readdir, rm, stat, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const frontend = join(here, "..");
const repo = join(frontend, "..");
const backend = join(repo, "backend");
const target = join(frontend, ".tauri-backend");

/** The files and folders the backend needs at runtime. */
const INCLUDE = ["app", "alembic", "alembic.ini", "requirements.txt", "run.py"];

/** The compiled backend, if it was built. */
const SIDECAR = "socrata-backend";

/** The newest file in the backend source, which is what the binary has to be newer than. */
async function newestSource(root) {
  let newest = { path: "", time: 0 };

  const walk = async (directory) => {
    for (const entry of await readdir(directory, { withFileTypes: true })) {
      const path = join(directory, entry.name);
      if (entry.isDirectory()) {
        if (EXCLUDE.has(entry.name)) continue;
        await walk(path);
        continue;
      }
      if (!/\.(py|spec|txt|ini)$/.test(entry.name)) continue;
      const { mtimeMs } = await stat(path);
      if (mtimeMs > newest.time) newest = { path, time: mtimeMs };
    }
  };

  for (const name of ["app", "run.py", "requirements.txt", "socrata.spec", "alembic.ini"]) {
    const path = join(root, name);
    if (!existsSync(path)) continue;
    const info = await stat(path);
    if (info.isDirectory()) {
      await walk(path);
    } else if (info.mtimeMs > newest.time) {
      newest = { path, time: info.mtimeMs };
    }
  }

  return newest;
}

/** Everything that is generated and must not be bundled. */
const EXCLUDE = new Set([
  ".venv",
  "venv",
  "__pycache__",
  ".pytest_cache",
  ".ruff_cache",
  "storage",
  "tests",
  "socrata.db",
  "logs",
]);

/** Remove the caches from a copied tree. */
async function prune(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) {
      if (EXCLUDE.has(entry.name)) {
        await rm(path, { recursive: true, force: true });
        continue;
      }
      await prune(path);
    } else if (entry.name.endsWith(".pyc")) {
      await rm(path, { force: true });
    }
  }
}

/**
 * Refuse to bundle a backend older than the source it was built from.
 *
 * The frontend and the backend are built separately, and a stale binary
 * looks exactly like a working app until every new route answers "Not
 * Found".  Set SOCRATA_ALLOW_STALE_BACKEND=1 to bundle it anyway.
 */
async function checkFreshness(binary) {
  if (process.env.SOCRATA_ALLOW_STALE_BACKEND === "1") return;

  const { mtimeMs: builtAt } = await stat(binary);
  const newest = await newestSource(backend);

  if (newest.time <= builtAt) return;

  const minutes = Math.round((newest.time - builtAt) / 60000);
  console.error(
    [
      "",
      "The compiled backend is OLDER than the backend source.",
      `  binary:  ${binary}`,
      `  built:   ${new Date(builtAt).toISOString()}`,
      `  changed: ${newest.path}`,
      `  at:      ${new Date(newest.time).toISOString()}  (${minutes} min later)`,
      "",
      "An app built from this would run the old backend, which answers",
      "\"Not Found\" to routes the new screens use. Rebuild it first:",
      "",
      "    cd backend",
      "    python -m PyInstaller socrata.spec --noconfirm --clean",
      "",
      "or bundle it anyway with SOCRATA_ALLOW_STALE_BACKEND=1.",
      "",
    ].join("\n"),
  );
  process.exit(1);
}

async function main() {
  if (!existsSync(backend)) {
    throw new Error(`the backend folder is missing: ${backend}`);
  }

  await rm(target, { recursive: true, force: true });
  await mkdir(target, { recursive: true });

  for (const name of INCLUDE) {
    const source = join(backend, name);
    if (!existsSync(source)) continue;
    await cp(source, join(target, name), {
      recursive: true,
      filter: (path) => {
        const relative = path.slice(backend.length + 1).split(/[\\/]/)[0];
        return !EXCLUDE.has(relative);
      },
    });
  }

  await prune(target);

  // The compiled backend, if it was built.  It is what the desktop app
  // runs, so it takes priority over the Python source.
  //
  // The one-folder build is a folder with the executable inside it; the
  // one-file build is a single executable.  Both are handled.
  const sidecar = join(backend, "dist", SIDECAR);
  const suffix = process.platform === "win32" ? ".exe" : "";
  const onefile = `${sidecar}${suffix}`;

  if (existsSync(onefile)) {
    // A binary older than the source it was built from is a trap: the app
    // looks new and the backend answers "Not Found" to half of it.
    await checkFreshness(onefile);
    // The one-file build: a single executable.
    await cp(onefile, join(target, `${SIDECAR}${suffix}`));
    console.log(`the compiled backend was bundled from ${onefile}`);
  } else if (existsSync(sidecar)) {
    await checkFreshness(join(sidecar, `${SIDECAR}${suffix}`));
    // The one-folder build: a folder with the executable inside it.
    await cp(sidecar, join(target, SIDECAR), { recursive: true });
    console.log(`the compiled backend was bundled from ${sidecar}`);
  } else {
    console.log(
      `no compiled backend was found at ${sidecar}; the desktop app will ` +
        "need a Python with the backend's dependencies",
    );
  }

  // A note for anyone looking inside the bundle.
  await writeFile(
    join(target, "README.txt"),
    [
      "Socrata backend",
      "",
      "This folder holds the Socrata API. The desktop app starts it with a",
      "Python interpreter found on the PATH.",
      "",
      "Install the dependencies first:",
      "",
      "    python -m pip install -r requirements.txt",
      "",
      "The app then starts it on 127.0.0.1:8765.",
      "",
    ].join("\n"),
    "utf8",
  );

  console.log(`backend staged at ${target}`);
}

await main();
