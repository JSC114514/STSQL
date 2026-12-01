# SafeTraj-SQL

SafeTraj-SQL is an interactive database demo for reviewing robot demonstrations. Draw a 3D keep-out or speed zone, inspect the retained steps that hit it, and export a reference manifest of review decisions. The same DuckDB query can run as a full scan or use a database-local candidate semi-join.

The demo includes 1,693 LIBERO episodes and 273,465 retained steps across 40 tasks. All episodes have numerical traces; 300 have a synchronized front/wrist video. A shared articulated Franka Panda follows the seven recorded joint angles and both finger readings. Objects in the 3D background use the task's reference initial state. Use the recorded video to inspect object motion. A hit denotes a rule match on the end-effector point or its interpolated segment. A rule that requires an unavailable sensor returns Unknown.

## Run locally

Install Python 3.10 or later and clone this repository. The repository includes the built interface. The first start installs the runtime in `.venv` and downloads the matching data asset from GitHub Releases. Later starts check the local release descriptor. Data, the pip cache and human review decisions live inside the checkout under `data/`, `.cache/` and `var/`.

```sh
git clone https://github.com/JSC114514/SafeTraj-SQL.git
cd SafeTraj-SQL
```

**Windows.** Double-click `start_windows.bat`. The browser opens when the API is ready. Run `start_windows.bat en` in a terminal for English. Double-click `update_windows.bat` to fast-forward the checkout, install any new requirements, fetch the matching dataset and start the app. Git must be on PATH for updates.

**Linux or macOS.** Run `./start.sh en` and open the URL printed in the terminal. Add `--open` to open your default browser. The default bind address is `127.0.0.1:8000`; if it is occupied, the launcher binds the next available port and prints the actual address. Set `PORT` or pass `--port 8010` to choose the starting port. Use Ctrl+C in the serving terminal to stop.

**Offline data.** Download the ZIP named in [the release descriptor](data_release.json), or copy it from a colleague. Import it before starting the app. An offline workstation also needs the Python dependencies preinstalled or supplied as wheels for its platform.

```sh
python scripts/fetch_data.py --local-zip "/path/to/safetraj-data-<release_id>.zip"
```

The downloader accepts `SAFETRAJ_DATA_URL` for a direct mirror URL and uses standard system/environment HTTP proxies. It validates the archive SHA-256, stages and verifies its files, then switches the local release. To retain review decisions when moving a checkout, copy `var/curation.sqlite3` with the service stopped.

**Docker.** From this repository, build the image and start the service. Open `http://127.0.0.1:8000/?lang=en`.

```sh
docker build -t safetraj-sql .
docker run --rm -p 127.0.0.1:8000:8000 -v safetraj-data:/app/data -v safetraj-reviews:/app/var safetraj-sql
```

For a preloaded image, build with `--build-arg FETCH_DATA=1`, then use `docker run --rm -p 127.0.0.1:8000:8000 safetraj-sql`. You can also mount an existing unpacked release with `-v "/absolute/path/to/current:/app/data/current:ro"`. Use a matching `data_release.json` for a mounted release.

## Four-minute walkthrough

1. **0:00–1:00.** Open the default *Wine Bottle on Rack* task. The first keep-out zone partitions 36 episodes into 19 compliant and 17 violating. Compare Full scan and Summary pruning in the SQL inspector.
2. **1:00–2:00.** Enable zones two and three. The same task now has 6 compliant and 30 violating episodes. Select a recorded hit interval to seek to its first step. Watch the Panda, gripper, completed path, highlighted zone, video and motion chart at the same retained step.
3. **2:00–3:00.** Turn Robot off and on, orbit the reference scene, and pick an episode without video. Numerical playback uses a 20 fps clock. Enable the contact-force requirement to see all 36 episodes become Unknown.
4. **3:00–4:00.** Disable that requirement, adopt the current verdicts and override one decision. Export the JSON manifest and inspect its source fingerprint, rule version, evidence intervals and human decision.

## Project layout

- `safetraj/` contains the HTTP API, query engine, curation ledger and offline release builders.
- `frontend/src/` and `frontend/dist/` contain the React/Three.js sources and the prebuilt runtime.
- `scripts/fetch_data.py`, `scripts/package_release.py` and `scripts/start_local.py` install, package and serve a pinned release.
- `data_release.json` pins the dataset version, archive checksum and release asset URL. The installed files sit directly under `data/current/`.
- `scripts/verify_panda_fk.py` independently evaluates forward kinematics against every recorded XYZ sample. `scripts/run_stage35_acceptance.sh` exercises both installers, 80 query comparisons and software-rendered browser playback on a CPU worker.
- `docs/` contains the project's background research. Development or offline reconstruction uses additional dependencies in `requirements-dev.txt`, the LIBERO simulator and, for rebuilding the frontend, its npm lockfile.

The Stage 3.5 data builder starts with the preceding immutable release and the original RLDS inputs. Set `SAFETRAJ_RLDS_DIR`, `LIBERO_PYTHON` and optionally `LIBERO_SOURCE_ROOT`, then run `bash scripts/prepare_stage35.sh`. The seven angles are rounded to 0.0001 rad, with sparse exact integer exceptions for signed 16-bit overflow. Recorded scene assets and videos are reused byte for byte. To package a validated release, run `python scripts/package_release.py`; upload the resulting ZIP and checksum file under the exact tag recorded in `data_release.json`.

The repository license covers the demo code. The data and robot meshes originate with LIBERO and robosuite and retain their upstream provenance. [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) · [robosuite](https://github.com/ARISE-Initiative/robosuite)

## 中文部署

Windows 用户安装 Python 3.10 以上版本，克隆项目后双击 `start_windows.bat`，等待浏览器打开。双击 `update_windows.bat` 即可更新并启动。Linux/macOS 用户运行 `./start.sh zh`，打开终端显示的地址。首次启动需要下载数据；已有 ZIP 时可先运行 `python scripts/fetch_data.py --local-zip 文件路径`。审阅决定保存在项目的 `var/` 目录。
