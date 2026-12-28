# Socrata

A local-first study companion. Upload a PDF, or choose **Learn a topic** and
describe what you want to understand. Socrata will:

1. **Prepare** the material — read a PDF with Docling, MinerU or built-in PDF text, or generate short lessons with examples from a topic.
2. **Plan** it — group chapters locally for free or ask a model to plan from
   headings and page ranges. The PDF planner never reads chapter bodies.
3. **Question** you — after each chapter a Socratic dialogue streams over SSE,
   probing your understanding instead of lecturing you.
4. **Remember** what you didn't get — every revealed gap lands in a per-project
   *knowledge gaps* space.

The LLM is reached through a provider-agnostic, OpenAI-compatible client, so the
same code runs against a local **llama.cpp** server or the **OpenRouter** cloud.

---

## Three ways to run Socrata

The same application ships in three shapes. Pick the one that fits.

| | [Desktop app](#the-desktop-app) | [Docker](#quick-start-docker) | [From source](#running-without-docker) |
| --- | --- | --- | --- |
| **What you get** | An installer. Nothing else to install. | A container stack. | The backend and the frontend, running locally. |
| **Best for** | Everyday use. | Servers, sharing a machine. | Working on the code. |
| **You need** | Nothing — the backend is inside the app. | Docker. | Python 3.12, Node 20. |
| **The GPU libraries** | Downloaded into the app's data folder, on request. | Not needed — the container is CPU-only. | Whatever your Python has. |
| **Your documents** | In the app's data folder. | In a Docker volume. | Wherever you point the storage settings. |

All three talk to the same API over HTTP, so the settings, the projects and
the gaps are the same wherever you run it.

### The desktop app

One installer, and the app carries its own backend. Download the `.exe` or
`.msi` for Windows, the `.AppImage` or `.deb` for Linux, and the backend
starts with the app.

For selectable text, choose **Built-in PDF text** to avoid downloading extraction
models. For layout-aware parsing, install **MinerU** from the upload panel or
choose a CPU or CUDA build for **Docling** in Settings. Nothing is installed
system-wide. See [document extraction](#document-extraction) for details.

On first launch the **Setup guide** walks through PDF tools and local or cloud
LLM settings. Reopen it from Settings. For new writable installations the
default is `SocrataData/` beside the desktop executable (beside the `.AppImage`
on Linux). It holds the database including any saved API key, projects, logs,
runtime and model caches. Keep this folder private and back it up before moving
or uninstalling the app. Models served by separate applications such as Ollama
and WebView preferences remain managed by those applications.

Existing per-user databases stay in place to avoid an empty library on upgrade.
If the installation directory is read-only, Socrata also uses per-user storage:

| Platform | Folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\app.socrata.study` |
| Linux | `~/.local/share/app.socrata.study` |
| macOS | `~/Library/Application Support/app.socrata.study` |

An absolute `SOCRATA_DATA_DIR` overrides automatic selection. Explicit library
and model locations still take precedence over defaults. The guide shows the
active desktop data directory.

### Docker

One command brings up the backend, the frontend and Postgres:

```bash
cp .env.example .env
docker compose up --build
```

Then open **http://localhost:3000**.

### From source

The backend and the frontend run separately, which is the fastest way to
work on them. See [running without Docker](#running-without-docker).

---

## Quick start (Docker)

```bash
git clone <this-repo> socrata
cd socrata
cp .env.example .env        # edit LLM settings if needed
docker compose up --build
```

Then open **http://localhost:3000** (the API is on http://localhost:8000, docs at
http://localhost:8000/docs).

> Windows reserves the TCP range 2970–3069, which includes port 3000. If the
> frontend will not start, set another host port in `.env`:
> `FRONTEND_PORT=5173`.

`.env.example` defaults point the backend at a llama.cpp server running on the
host at `http://host.docker.internal:8080/v1`, with `LLM_MODEL=qwen2.5:7b`.

### Check the stack

```bash
docker compose ps
curl http://localhost:8000/api/health
curl http://localhost:8000/api/llm/config   # what the backend is using
curl http://localhost:8000/api/llm/ping    # one-token round trip
```

`/api/llm/ping` is the fastest way to confirm the container can reach your
provider — it fails with a readable message if it cannot.

### Pointing at OpenRouter instead

```env
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=sk-or-...
LLM_MODEL=meta-llama/llama-3.1-8b-instruct
OPENROUTER_SITE_URL=https://your.site
OPENROUTER_SITE_NAME=Socrata
```

`HTTP-Referer` / `X-Title` headers are only sent when those two variables are set.
No provider-specific logic exists anywhere else in the codebase.

### Running a local llama.cpp server

Any llama.cpp build that speaks the OpenAI API works. Start it directly:

```bash
llama-server -m ./models/qwen2.5-7b-instruct-q4_k_m.gguf --port 8080 --host 0.0.0.0
```

Or use the router, which serves several models from one preset and loads
them on demand:

```bash
llama-server --models-preset preset.json --port 9931
```

Verify:

```bash
curl http://localhost:8080/v1/models
```

Inside Docker, `host.docker.internal` is wired to the host's gateway
(`extra_hosts: host.docker.internal:host-gateway`), so the default
`LLM_BASE_URL` reaches a host-run server with no extra configuration.

> `LLM_API_KEY` may be left empty for llama.cpp — the backend sends a
> placeholder. `LLM_MODEL` is only a label for local servers (llama-server
> serves one model regardless); set it to the real id for cloud providers.

**Check the wiring at any time:**

```bash
curl http://localhost:8000/api/llm/config   # what the backend is using
curl http://localhost:8000/api/llm/models  # models the provider exposes
curl http://localhost:8000/api/llm/ping    # one-token round trip
```

> The `ollama` service in `docker-compose.yml` is present but commented out.
> Uncomment it (or use `docker compose --profile ollama up -d`), pull a model
> with `docker compose exec ollama ollama pull qwen2.5:7b`, then set
> `LLM_BASE_URL=http://ollama:11434/v1` and `LLM_MODEL=qwen2.5:7b`.

---

## The MVP walkthrough

1. **Upload** — on the home page, pick a PDF and press *Upload and parse*. The
   response returns immediately with a project id; parsing continues in a
   background task and the card flips from *Parsing…* to *Ready*.
   Alternatively, **Learn a topic** takes a goal, starting level and 2–6 lessons.
   One model request creates a plan and short readings. Verify AI-generated facts.
2. **Plan** — choose a session size. Local planning uses **no model calls**.
   Uncheck local grouping for AI objectives and an optional pace hint (one request
   per 16 chapters). Invalid or incomplete batches are grouped locally.
3. **Read** — press *Start*. The reader shows every chapter and figure in that
   session, plus its objectives. Topic projects already have a plan.
4. **Dialogue** — press *Start dialogue*. The tutor's first question
   streams in. Answer in your own words; it asks one probing question at a time
   and closes on its own once the objectives are covered (or after the turn
   budget runs out).
5. **Gaps** — anything you admitted to not understanding is captured
   automatically in the *Gaps* space, grouped by chapter. You can also add gaps
   by hand.
6. **Practice** — where a chapter calls for it (a derivation, a calculation,
   applying the idea), the tutor sets a short exercise instead of a question,
   and checks the answer you give to it: *passed*, *partly there*, or *not
   passed*, with two sentences of feedback.
7. **Progress** — *Progress* on the library screen counts what has been
   covered: objectives demonstrated out of the total, chapters finished, gaps
   open and resolved, the last two weeks of activity and a study streak. Every
   number comes from what the app already recorded — no estimated minutes.
   Activity counts student answers by UTC date, not tutor messages. The streak
   can extend beyond 14 days. Objectives and finished chapters use current
   plans; session, gap and exercise counts include earlier attempts.
8. **Anki flashcards** — expand this on a project. Write cards yourself or
   select a reading and press *Draft with AI* (one request with at most 3,600
   characters). Review, edit and select cards before leaving the page. Drafts
   are temporary. *Send to Anki* uses AnkiConnect v6 (add-on `2055492159`)
   on `127.0.0.1:8765` on the **backend machine**, with Anki open and the
   `Basic` note type (`Front`, `Back`). Duplicates are skipped. With Docker,
   custom note types or no add-on, *Save text file* or *Copy* to a UTF-8
   `.txt` file, then use **Anki → File → Import** (tab separator, HTML off).

### Reading

The chapter text is rendered as Markdown — headings, lists, tables and code
blocks are formatted rather than shown raw.

**Zen mode** strips the interface down to the text: no navigation, no side
panel, a single centred column. Press *Zen mode* in the reading view, and
`Esc` to leave it.

---

## The desktop app

The same React frontend ships as a desktop application, built with
[Tauri](https://tauri.app). The installer carries a compiled backend, so
the app needs nothing else installed — no Python, no Docker, no database
server.

**Requirements for building it:** Rust (1.77 or newer), Node 20+, Python
3.12 (to compile the backend), and the platform build tools (on Ubuntu:
`libwebkit2gtk-4.1-dev`, `build-essential`, `curl`, `wget`, `file`,
`libxdo-dev`, `libssl-dev`, `libayatana-appindicator3-dev`, `librsvg2-dev`).

### The extraction libraries

The installer ships **without** torch. Docling needs it, and
the CUDA build is several gigabytes — too much to make everyone download
before they can read a paper.

Instead, the app checks on startup and tells you what is missing. The
**Extraction libraries** panel in Settings offers the builds you can
install:

| Build | For | Size |
| --- | --- | --- |
| **CPU only** | Everyone. The extraction runs slower. | ~465 MB |
| **CUDA 12.6** | NVIDIA drivers from 560 onwards. | ~3 GB |
| **CUDA 12.4** | NVIDIA drivers from 550 to 559. | ~3 GB |
| **CUDA 12.1** | NVIDIA drivers from 525 to 549. | ~3 GB |

The wheels are fetched and unpacked into the app's data folder, under
`runtime/` — see [the desktop app](#the-desktop-app) for where that is — so
nothing is installed system-wide. Restart the app afterwards and the
libraries are picked up.

**Each build gets a folder of its own** (`runtime/site-packages.cu126`,
`runtime/site-packages.cpu`, …) and a `.active` file says which one is in
use. That is not tidiness: on Windows a DLL of a loaded torch cannot be
replaced, so installing over the copy the running backend is using fails
with `Permission denied`. Keeping them apart also means **a build that is
already downloaded is switched to, not downloaded again**, and the folder
left behind by a half-finished install is removed at the next start.

**Where they go is up to you.** Several gigabytes on `C:` is not what
everyone wants, so **Extraction libraries → Where they are stored** takes
any folder, on any drive — the native folder dialog in the desktop app,
or a typed path in the browser. Changing it affects the next download;
builds already installed stay where they are and keep working until you
remove them with **Remove all builds**. `SOCRATA_LIBRARY_DIR` overrides
the setting, for a deployment that pins it. The same library folder holds
the private MinerU runtime. Model weights use separate per-extractor directories.

While a build downloads, the panel shows a bar with the bytes done, the
total and the current speed. Unpacking is not a download and has no total
to show, so the bar goes indeterminate for that part. The build that was
installed last is remembered, so the panel opens on it after a restart
instead of offering to "switch" to what is already in use.

> The CUDA version has to match your driver. `CUDA: no` under *This
> machine* says which of the two is missing: the CPU build of torch being
> installed, or a driver that is absent or too old (`nvidia-smi` tells
you the version).

### Development

The backend runs separately, so the shell reuses it:

```bash
cd backend && uvicorn app.main:app --port 18765   # terminal 1
cd frontend && npm run tauri:dev                 # terminal 2
```

### Building a release

**The easy way is CI.** Push a tag, and the workflow builds everything
and publishes it:

```bash
git tag v0.1.0
git push origin v0.1.0
```

`.github/workflows/desktop.yml` runs on both Windows and Linux, and puts
the installers up as artefacts on every push. A tag also publishes a
GitHub release with them attached.

| Platform | Files |
| --- | --- |
| Windows | `Socrata_0.1.0_x64-setup.exe`, `Socrata_0.1.0_x64_en-US.msi` |
| Linux | `socrata_0.1.0_amd64.deb`, `socrata_0.1.0_amd64.AppImage` |

To build it yourself, the backend is compiled first, then the frontend,
then the installer:

```bash
# 1. The backend, as a single binary
cd backend
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller socrata.spec --noconfirm --clean

# 2. The installer
cd ../frontend
npm ci
npm run tauri:build
```

The first step produces `backend/dist/socrata-backend/`, about 530 MB.
The second picks it up and puts it in the bundle. The bundles land in
`frontend/src-tauri/target/release/bundle/`.

> **The two halves are built separately, and only one of them is checked.**
> `npm run tauri:build` runs `prepare:backend` first, which refuses to
> bundle a backend binary older than the backend source (`socrata.spec`
> included): the resulting app looks new but answers "Not Found" to every
> route the new screens use. Rebuild the backend first, or set
> `SOCRATA_ALLOW_STALE_BACKEND=1` to bundle it anyway.
>
> The frontend knows which API it expects; *Settings → Backend → Backend
> version* shows what the running backend speaks, and the libraries panel
> says so plainly when the backend is too old for it.

To build for one platform only:

```bash
# Windows, NSIS only
npm run tauri:build -- --bundles nsis

# Linux, AppImage only
npm run tauri:build -- --bundles appimage
```

To build for another target, add `--target`:

```bash
npm run tauri:build -- --target aarch64-unknown-linux-gnu
```

### The AppImage

The AppImage has to be built on Linux — it cannot be cross-compiled from
Windows or macOS. On a Linux machine the command above is enough, and
the CI workflow does the same thing on a Linux runner.

> The Linux build uses the one-file backend, with
> `SOCRATA_ONEFILE=1`. The one-folder build leaves private copies of
> the system libraries behind, under hashed names that the AppImage
> tools cannot resolve — `libwebp-51b0b3f7.so.7.2.0`, for instance.
> The one-file build puts everything inside the executable, so the tools
> only see one binary linking against the ordinary system libraries.

**How the backend is bundled.** `frontend/scripts/prepare-backend.mjs`
stages the backend into `frontend/.tauri-backend`: the compiled binary
when it exists, and the Python source as a fallback for development
builds. At startup the shell runs the compiled binary on
`127.0.0.1:18765` and stops it when the app closes. Without a compiled
binary it looks for a Python on the `PATH` instead.

The shell starts the backend in the background and tells the frontend
where it keeps its data, so the app is never handed a read-only folder:
`SOCRATA_DATA_DIR` points into the writable data folder selected above. The
backend's own output goes to `backend.log` there — the Windows build has
no console, so that file is the only place a failure shows up. **Settings
→ Backend → Backend process** shows the same state, the last lines of the
log, and a button to start the backend again.

If the app reports that the backend did not answer, the log says why. A
one-file build unpacks a few hundred megabytes before it binds the port,
so the first start of an AppImage takes noticeably longer than the rest;
the app keeps waiting and shows how long it has been waiting and what the
backend is printing.

> The desktop build uses `127.0.0.1:18765` to leave port 8765 free for AnkiConnect.
> That is loopback-only and never leaves the machine.

---

## Appearance

Everything in the **Appearance** panel of the settings screen (`/settings`)
applies instantly and is remembered in the browser.

| Setting | Options |
| --- | --- |
| **Theme** | Light, Dark, or System (follows the OS) |
| **Reading font** | Sans serif, Serif, Monospace, Humanist, Scholar |
| **Font colour** | Default, Warm, Sepia, Olive, Green, Blue, Violet |
| **Font size** | S, M, L, XL |

The font and colour apply to the **reading surface** — the chapter text — not
to the interface, so the app stays out of the way of the material. Every font
is a stack of fonts already on the machine, so nothing is downloaded.

The header has a sun/moon button to flip between light and dark.

---

## Keyboard shortcuts

Press <kbd>?</kbd> anywhere to open the shortcut reference.

| Key | Action |
| --- | --- |
| <kbd>G</kbd> | Go to the library |
| <kbd>S</kbd> | Go to settings |
| <kbd>?</kbd> | Show the shortcut reference |
| <kbd>N</kbd> | Focus the file picker (new project) |
| <kbd>P</kbd> | Generate the learning plan |
| <kbd>R</kbd> | Start reading / continue |
| <kbd>F</kbd> | Open the Socratic dialogue |
| <kbd>G</kbd> <kbd>G</kbd> | Open the gaps space |
| <kbd>Z</kbd> | Toggle zen mode |
| <kbd>T</kbd> | Toggle dark mode |
| <kbd>+</kbd> / <kbd>-</kbd> | Increase / decrease the reading font size |
| <kbd>Esc</kbd> | Leave zen mode / close the shortcut panel |

Shortcuts are ignored while you are typing in a field, and while
<kbd>Ctrl</kbd>, <kbd>Alt</kbd> or <kbd>Cmd</kbd> is held — so browser and OS
shortcuts keep working.

---

## Running without Docker

Running the backend natively is the faster way to work on it: no image build,
no container overhead, and the extraction models get the GPU directly.

```bash
cd backend
python3.12 -m venv .venv
source .venv/Scripts/activate        # Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

For a quick start with no database server, set:

```env
DATABASE_URL=sqlite:///./socrata.db
```

Tables are created automatically at startup (SQLModel `create_all`), and any
column added since the last release is added by a small migration helper.
Alembic config is included for teams who prefer versioned migrations:

```bash
alembic revision --autogenerate -m "init"
alembic upgrade head
```

MinerU must be installed **where the backend runs**. A Docker backend cannot
use the host's Python environment. Mount a writable persistent library folder
(`SOCRATA_LIBRARY_DIR`) if installing inside the container.

### Frontend

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173, proxies /api and /media to :8000
```

`npm run build` produces `dist/`, which the Nginx image serves in Docker.

### Development script

```bash
# terminal 1 — the LLM
llama-server --models-preset preset.json

# terminal 2 — the backend
cd backend && uvicorn app.main:app --reload --port 8000

# terminal 3 — the frontend
cd frontend && npm run dev
```

---

## API overview

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Liveness + configured LLM target |
| `GET` | `/api/llm/config` | The LLM settings the backend is using (key masked) |
| `GET` | `/api/llm/models` | Models the configured provider exposes |
| `GET` | `/api/llm/ping` | One-token round trip to verify the provider answers |
| `GET` | `/api/settings` | The runtime configuration |
| `PUT` | `/api/settings` | Update the runtime configuration |
| `GET` | `/api/settings/models` | Model catalogue with download links |
| `GET` | `/api/settings/capabilities` | Which runners and extractors this machine offers |
| `POST` | `/api/settings/mineru/install` | Install or repair the private MinerU environment |
| `GET` | `/api/settings/mineru/progress` | Current installation phase and elapsed seconds |
| `POST` | `/api/settings/discover-models` | Ask the provider which models it has |
| `POST` | `/api/settings/test-connection` | Send a tiny completion to check the link |
| `GET` | `/api/settings/available-models` | Models the provider exposes |
| `GET` | `/api/settings/local-models` | Models the local server has loaded |
| `POST` | `/api/settings/unload` | Release the local model so the GPU is freed |
| `POST` | `/api/settings/apply-catalogue/{model_id}` | Select a catalogue entry |
| `POST` | `/api/projects` | Upload a PDF (multipart). Returns the project immediately; parsing runs in the background |
| `POST` | `/api/projects/topic` | Create a topic course from `topic`, `level` and `lessons` |
| `GET` | `/api/progress` | Recorded activity, project metrics and totals |
| `POST` | `/api/anki/draft/{chapter_id}` | Draft editable cards from one reading using the configured model |
| `POST` | `/api/anki/send` | Send `deck` and reviewed `cards` to local AnkiConnect |
| `GET` | `/api/projects` | List projects |
| `GET` | `/api/projects/{id}` | Full project detail (chapters, images, plan, sessions, gaps) |
| `DELETE` | `/api/projects/{id}` | Delete a project and its stored files |
| `POST` | `/api/projects/{id}/plan` | Group chapters locally by default. For AI planning: `{"chunk_size":"medium", "local":false, "pace":"30 minutes"}` |
| `POST` | `/api/projects/{id}/reindex` | Rebuild the vector index for a project |
| `GET` | `/api/projects/{id}/document` | The original PDF |
| `GET` | `/api/projects/{id}/text` | The extracted text, as Markdown |
| `GET` | `/api/projects/{id}/gaps` | List knowledge gaps |
| `POST` | `/api/projects/{id}/gaps` | Add a gap manually |
| `PATCH` | `/api/projects/{id}/gaps/{gap_id}` | Resolve / reopen / edit a gap |
| `DELETE` | `/api/projects/{id}/gaps/{gap_id}` | Delete a gap |
| `POST` | `/api/sessions/project/{project_id}` | Start a reading session for a plan item |
| `GET` | `/api/sessions/{session_id}` | Session with its chapter |
| `GET` | `/api/sessions/{session_id}/messages` | Dialogue transcript |
| `GET` | `/api/sessions/{session_id}/context` | Passages the tutor was given on the last turn |
| `POST` | `/api/sessions/{session_id}/socratic/start` | Open the dialogue — **SSE** stream |
| `POST` | `/api/sessions/{session_id}/socratic/reply` | Send an answer — **SSE** stream |
| `POST` | `/api/sessions/{session_id}/complete` | Close a session without a dialogue |

The SSE stream emits `meta`, `delta`, `turn`, `done` and `error` events. Each
`delta` carries a text fragment; `turn` carries the parsed turn result
(covered objectives, remaining objectives, newly detected gaps).

---

### Formulas

Docling can read equations with its formula model and hand them over as LaTeX;
turn **Read formulas** on in the *Document extraction* panel. It downloads one
more model (~200 MB) and slows parsing down, and it applies to documents parsed
from now on. Formulas arrive as `$…$` and `$$…$$` and are typeset by KaTeX in
the reading view.

Without it, display formulas come through as `<!-- formula-not-decoded -->`;
those become a small *formula not decoded* note rather than being deleted, so a
paragraph does not read as if a clause is missing.

## How the dialogue terminates

* **Objectives.** Each plan supplies the objectives. Local grouping uses one
  goal per chapter; AI plans and topic courses can supply more specific goals.
* **Coverage.** The tutor emits `[[COVERED:0,2]]` when the student demonstrates
  an objective. Every objective covered closes the dialogue.
* **Turn budget.** `SOCRATIC_MAX_TURNS` (default 6) is a floor, not the whole
  budget: the dialogue gets at least two turns per objective, up to 30. When
  the budget is exhausted the dialogue closes with a summary.
* **Explicit close.** The tutor may write `[[STATUS:close]]`, but the close is
  checked: while objectives remain and turns are left, the dialogue continues
  instead of ending, and the prompt is told which objectives are still open.
* **Exercises.** `[[TASK:{…}]]` sets an exercise instead of a question, and
  `[[CHECK:{"verdict":"pass|partial|fail","feedback":"…"}]]` grades the answer
  to it. Both are stored as messages (`kind = "task"` / `"check"`), so they
  survive a reload and are counted on the Progress screen.
* **Language.** *Settings → Dialogue → Language of the questions* sets the
  language the questions come back in. The default follows the document: the
  language is detected from the chapter text (Russian, Ukrainian, English,
  German, …) and named in the prompt, because leaving it to the model meant
  English every time.

---

## Document extraction

Choose a default in **Settings → Document extraction** or select an extractor
for a single upload. A per-upload override never changes saved settings.

| Extractor | Notes |
| --- | --- |
| **Docling** (default) | Fast, good with headings and tables. Runs in-process. |
| **MinerU** | Layout-aware parsing in a separate environment. Flash is the lightest tier. |
| **Built-in PDF text** | No extraction models required. For selectable text; not OCR. |

**Model directory** — Docling and MinerU keep separate paths. Select an extractor
before choosing its directory, or leave it empty for the default cache.
`EXTRACTOR_MODEL_PATH` initializes the selected extractor on a fresh install.

**Inference runner** — choose `Automatic`, `CPU`, or request `CUDA` (Docling)
or `GPU` (MinerU). Docling checks torch and falls back to CPU when CUDA isn't
available. MinerU uses its own ONNX runtime; the Docling CUDA status does not
indicate which accelerator MinerU can use.

**MinerU setup:** select MinerU in **Upload PDF → Read with** and press
**Install MinerU**, or use **Settings → Document extraction → Models** to
install or repair it. Choose your library drive first if needed. The installer
shows its current step and elapsed time. The bundled `uv` creates an isolated
Python 3.12 environment under `<library>/mineru`, installs `mineru==4.5.6`,
and checks that the parser and ONNX runtime import.
No system-wide package changes. Select **MinerU**, choose **Flash** to start,
and save. The first parse downloads weights; higher tiers can take several GB.
Scans and different devices can need additional weights. If you plan to work
offline, parse a representative scan with the chosen tier and device first.
An existing compatible environment can instead be used via `MINERU_PYTHON`
(the interpreter, not the `mineru` command) if no managed install is present.

The project reports the parser actually used, including warnings when a model
fails or substantial missing text is recovered from the PDF. Existing projects
are not overwritten: upload the original again to apply parsing changes.

**The model weights** are a separate download from the libraries. Docling
fetches its layout and table models from Hugging Face on first use, into
its own cache; **Model directory** in the settings sends them somewhere
else instead (any drive), and **Download models** fetches them now rather
than waiting for the first parse. That button saves the settings first, so
the weights land where the extractor will look for them. It is roughly
half a gigabyte.

> A CUDA build without an NVIDIA **driver** cannot use the card: the CUDA
> *toolkit* is compilers, not the driver, and `nvidia-smi` is installed
> with the driver. *Settings → This machine* lists the graphics adapter it
> can see and the driver version, so "no NVIDIA card" and "card, no
> driver" are told apart. A CUDA build still runs on the CPU when there is
> no GPU, so nothing has to be downloaded again either way.

### Per-document settings

Drop a PDF while holding **Shift** to open the advanced panel: the project
title, the extraction model, the inference runner and the model directory can
all be set for that one document.

---

## Models and providers

The model list is **not** built into Socrata. The provider is asked what it
has:

| Provider | Where the list comes from |
| --- | --- |
| **llama.cpp** | `GET /models` on a router started with `--models-preset` |
| **Ollama** | `GET /api/tags` on the local daemon |
| **Ollama Cloud** | `GET https://ollama.com/api/tags` |
| **OpenRouter** | Browse the catalogue and copy the model id |

Press **Retrieve models** in the settings screen and pick one. Typing a model
id by hand and ticking *Use this id as-is* overrides the retrieved list, so
nothing is locked out.

**Test connection** sends a tiny completion to the provider and reports what
came back and how long it took.

### llama.cpp

Start the router with the preset file, which lists the models and loads them
on demand:

```bat
llama-server --models-preset preset.json
```

It listens on **:9931** and serves the OpenAI-compatible API at
`http://127.0.0.1:9931/v1`. The preset file lists the models the router
offers and loads them on demand.

---

## Settings

Everything is configurable from the **Settings** screen (`/settings`) at runtime —
no restart, no editing `.env`:

| Setting | What it does |
| --- | --- |
| **Provider** | `llama.cpp` (local), `Ollama` (local), `Ollama Cloud`, `OpenRouter` (cloud) or a custom OpenAI-compatible endpoint. Choosing one fills in the base URL. |
| **Base URL** | Where the provider lives. `http://host.docker.internal:9931/v1` reaches a server running on the host from inside Docker. |
| **API key** | Optional for local servers, required for OpenRouter. Stored in the database, never returned to the browser. |
| **Model id** | Sent verbatim to the provider. **Retrieve models** fills it in from the provider; a hand-typed id wins. |
| **Document extraction** | The extractor, the model directory and the inference runner. |
| **Vector search** | Index every chapter with Chroma and retrieve the passages relevant to each answer, instead of truncating the chapter. |
| **Passages per turn** | Maximum number of passages to retrieve. |
| **Reading material per turn** | Character budget shared by the passages or local excerpts. |
| **Storage** | Where the project folders and the original documents are written. |
| **Backend address** | Where the frontend reaches the backend. A desktop build points this at `127.0.0.1`. |
| **Unload when idle** | Release the GPU after a dialogue finishes. Applies to local providers. |

### Storage

Every PDF project gets its own folder. Topic courses are stored in the database:

```
projects/
  <project-id>/
    document.pdf     the original, opened by the "Original" button
    text/document.md the extracted text
    media/           the extracted images
```

Changing **Project folder** affects new files. It does not move existing ones.

### Freeing the GPU

`llama.cpp` keeps its weights resident for the lifetime of the process. Two ways
to release the GPU:

1. **Let the server do it** — start it with `--sleep-idle-seconds 120` and it
   releases the GPU after two minutes of inactivity. The Settings screen shows
   the server as *Sleeping*.
2. **Ask Socrata** — the *Unload now* button. This works with the llama.cpp
   router (`--models-dir`) and with Ollama (`keep_alive: 0`). A single-model
   `llama-server` has no unload endpoint, so the button explains that and you
   stop the process instead.

## Vector search

Chroma runs **inside the backend**, persistent under `storage/chroma/`. There is
no extra service to start.

- After a document is parsed, every chapter is chunked on paragraph and
  sentence boundaries (≈1 200 characters with overlap) and embedded.
- Each turn, the passages most relevant to what the student just said are
  retrieved and put in front of the tutor instead of a truncated chapter.
- Retrieval covers all chapters in the session. For short sessions the text
  fits directly. Without an index, relevant blocks and the beginning and end
  are sampled locally. Previously retrieved passages are not replayed in chat.
- **Settings → Dialogue → Reading material per turn** bounds the excerpts.
  The default is 4,200 source characters (2,000 in Economy, 12,000 in Detailed).
  Chat history is separately limited to the last eight messages and 3,200
  characters. The instructions and current answer are additional; these are
  character budgets, not provider token or cost guarantees.

The embedding model is Chroma's built-in ONNX `all-MiniLM-L6-v2` (384
dimensions), downloaded once and cached — no API key and no GPU needed. Point
`embedding_model` at a local llama.cpp embedding server if you prefer.

Rebuild the index for an existing project with:

```bash
curl -X POST http://localhost:8000/api/projects/1/reindex
```

---

## Layout

```
socrata/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint, CORS, static media mount
│   │   ├── api/routes/          # projects.py, sessions.py, settings.py, llm.py
│   │   ├── core/                # config.py, db.py, migrations.py
│   │   ├── models/              # SQLModel tables (entities.py, settings.py)
│   │   ├── schemas/             # Pydantic request/response models
│   │   ├── services/            # parser, planner, socratic, llm_client,
│   │   │                       # ingest, vectorstore, settings, model_*
│   │   └── crud/                # DB queries
│   ├── alembic/                 # optional migrations
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── pages/               # Library, Project, Reading, Socratic, Gaps, Settings
│   │   ├── components/          # Layout, Markdown, AppearanceControls, shadcn/ui
│   │   ├── hooks/               # useShortcuts
│   │   ├── stores/              # Zustand stores (appearance, ui, backend)
│   │   ├── api/                 # typed client + SSE helper
│   ├── scripts/                 # icon and backend-staging scripts
│   ├── src-tauri/               # the desktop shell
│   ├── package.json
│   ├── vite.config.ts
│   └── Dockerfile
├── .github/workflows/build.yml  # CI: backend tests, frontend build, installers
├── docker-compose.yml
├── .env.example
└── README.md
```

---

## Tests

```bash
cd backend
.venv/Scripts/python.exe tests/test_app_boot.py          # app boots, all routes exist
.venv/Scripts/python.exe tests/test_socratic_markers.py  # marker protocol, no LLM needed
.venv/Scripts/python.exe tests/test_vectorstore.py        # chunking + retrieval, no LLM needed
.venv/Scripts/python.exe tests/test_sse_flow.py          # SSE stream + retrieval + auto-unload
.venv/Scripts/python.exe tests/test_api_flow.py           # full flow against a stub LLM
.venv/Scripts/python.exe tests/test_study_flow.py         # plans, topic courses, progress, Anki and installer checks
.venv/Scripts/python.exe tests/test_page_integrity.py     # 240-page regression; see test README for real OCR runs
.venv/Scripts/python.exe tests/test_api_flow_real_llm.py # full flow against a real LLM
```

See `backend/tests/README.md` for details.

---

## Known limitations (MVP)

* **Context window.** The tutor only sees excerpts of long readings. Vector
  search (on by default) retrieves relevant passages; without an index the app
  samples locally. Either approach can miss details.
* **Retrieval is plain vector search.** No re-ranking, no hybrid search, no
  query expansion. The passages are the top-k cosine matches.
* **Chapter detection is heuristic.** The parser prefers PDF bookmarks, then
  extracted headings, then page ranges. It preserves physical pages including
  front matter and blanks. Sections starting on the same page can be grouped.
* **Single user.** No authentication; the app assumes a single local user.
* **The desktop installer is large.** The backend is compiled in, so the
  installer is a few hundred megabytes. The extraction libraries are not
  included — they are downloaded on demand.
* **Reasoning models.** Models such as Nemotron or DeepSeek-R1 emit a chain of
  thought in a separate `reasoning_content` field. The client keeps that
  separate from the answer, so the tutor's reasoning never reaches the
  student.

## Environment variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./socrata.db` | SQLAlchemy URL (PostgreSQL in Docker) |
| `LLM_BASE_URL` | `http://localhost:9931/v1` | OpenAI-compatible base URL |
| `LLM_API_KEY` | *(empty)* | API key; optional for local servers |
| `LLM_MODEL` | *(empty)* | Model id sent to the provider — never hardcoded |
| `OPENROUTER_SITE_URL` | *(empty)* | Optional `HTTP-Referer` header |
| `OPENROUTER_SITE_NAME` | *(empty)* | Optional `X-Title` header |
| `SOCRATIC_MAX_TURNS` | `6` | Base turn budget, increased for longer objective lists |
| `SOCRATIC_CONTEXT_CHARS` | `4200` | Source excerpt budget per turn until changed in Settings |
| `CORS_ORIGINS` | `*` | Comma-separated allowed origins. The desktop shell sets a local allowlist. |
| `FRONTEND_PORT` | `3000` | Host port for the frontend (Nginx) |
| `DEBUG` | `false` | Verbose logging |
| `SOCRATA_PORT` | `8000` | The port the API listens on |
| `SOCRATA_HOST` | `127.0.0.1` | The address the API binds to |
| `SOCRATA_DATA_DIR` | `SocrataData` beside the app when writable, otherwise per-user | Where the desktop app keeps data |
| `SOCRATA_LIBRARY_DIR` | `<data>/runtime` | Where the extraction libraries and managed MinerU environment are installed |

The LLM settings in `.env` are the **defaults**. Once you save anything in the
Settings screen the database takes over, so the app keeps working without
touching `.env` again.
