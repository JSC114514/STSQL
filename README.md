# SafeTraj-SQL

**English** · [简体中文](README.zh-CN.md) · [中文使用教程](docs/user-guide.zh-CN.md)

SafeTraj-SQL is a local database workbench for auditing archived robot demonstrations. A curator defines a process rule, inspects the matching steps alongside recorded video, and exports the review decisions. Each episode enters one of three queues: **Review H**, **Unknown U**, or **Pass S**. These verdicts describe compliance with the selected policy.

The Stage 4 demo includes 40 LIBERO tasks, 1,693 episodes, and 273,465 retained steps. All episodes have numeric trajectories, and 300 also have dual-view video. The release includes the prebuilt English and Chinese workbench. Local deployment requires Python 3.10 or later (3.11 or 3.12 recommended). The prebuilt user interface runs on the local CPU with the Python service.

## Install and open the workbench

### Windows (PowerShell)

1. Clone the repository and enter it.

   ```powershell
   git clone https://github.com/JSC114514/SafeTraj-SQL.git
   cd SafeTraj-SQL
   ```

2. Download **safetraj-sql-demo-data-v1.zip** into the repository directory. Leave it zipped. Select the asset with that exact name under **Assets**. If only GitHub’s source archives are listed, obtain the data ZIP from the maintainer. [Release assets](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v1)

3. Start the workbench. The wrapper creates a project-local virtual environment and installs the demo requirements.

   ```powershell
   .\start.ps1 --bundle .\safetraj-sql-demo-data-v1.zip --lang en --open
   ```

### Linux and macOS

1. Clone the repository and enter it.

   ```sh
   git clone https://github.com/JSC114514/SafeTraj-SQL.git
   cd SafeTraj-SQL
   ```

2. Download **safetraj-sql-demo-data-v1.zip** into the repository directory. Leave it zipped. Select the asset with that exact name under **Assets**. If only GitHub’s source archives are listed, obtain the data ZIP from the maintainer. [Release assets](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v1)

3. Start the workbench in a project-local virtual environment.

   ```sh
   ./start.sh --bundle ./safetraj-sql-demo-data-v1.zip --lang en --open
   ```

**Using your own Python environment.** With a virtual environment active, the same two commands work on all three platforms, including Windows CMD:

```sh
python -m pip install -r requirements-demo.txt
python run_demo.py --bundle safetraj-sql-demo-data-v1.zip --lang en --open
```

The launcher checks the bundle SHA-256 before installing the frozen catalog and assets under `data/current/`. The default server is local to your computer. Open [English](http://127.0.0.1:8000/?lang=en) or [Chinese](http://127.0.0.1:8000/?lang=zh). Use the address printed by the launcher if you choose a different port.

### Other launch options

```sh
# Once the ZIP is attached to the release, download and verify it directly
python run_demo.py --download-url https://github.com/JSC114514/SafeTraj-SQL/releases/download/demo-data-v1/safetraj-sql-demo-data-v1.zip --lang en --open

# Verify all installed files and exit
python run_demo.py --check-only

# Start again with the installed data on a different port
python run_demo.py --host 127.0.0.1 --port 8080 --lang en --open
```

## Try the three guided scenes

Select the numbered buttons above the workbench. All three scenes use the same 36 wine-bottle demonstrations. End-effector positions are recorded; contact force is missing in all 36.

| Scene | What to inspect | Review H / Unknown U / Pass S |
|---|---|---|
| 1. Process Evidence (P1) | Find an end effector entering Keep-Out 1. Episode 01 / 21 enters at steps 128–131. Select the interval to inspect the trajectory and video. | 17 / 0 / 19 |
| 2. Missing-Sensor OR (P2) | Entering the box is enough to require review. Episodes outside the box still depend on the missing force channel. | 17 / 19 / 0 |
| 3. Missing-Sensor AND (P2) | The two conditions must hold at the same step. An episode entirely outside the box passes; an episode that enters still needs force evidence. | 0 / 17 / 19 |

Three-valued evaluation preserves known evidence when a channel is missing. Open **SQL Inspector** to inspect the rule or compare full scan and summary pruning. The 3D view combines a static tabletop layout with the recorded arm trajectory. The dual-view video shows object motion.

Choose an episode, enter a human review decision, then select **Export manifest**. The v3 JSON manifest records the data and rule identifiers, clause results, retained-step intervals, missing signals, and human overrides. Review decisions are stored locally in `var/curation.sqlite3`. A manifest references the source media.

## Data and licenses

The data bundle is distributed separately from the code. Its 384 files occupy **298,995,108 bytes** after extraction. The release contains the archive checksum and the internal verification information. [Release assets and SHA256SUMS.txt](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v1)

The demonstrations originate from LIBERO through OpenVLA's modified, regenerated LIBERO datasets (RLDS, no-op actions removed). Consult the upstream projects for attribution and terms when reusing their demonstrations or assets. [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) · [OpenVLA LIBERO regeneration](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py)

SafeTraj-SQL code is released under the [MIT License](LICENSE). Bundled third-party frontend components retain their respective licenses. [Third-party notices](frontend/THIRD_PARTY_NOTICES.txt)

For maintainers, rebuild the pinned data asset and checksum file from a verified installation with `python scripts/package_release.py --portable`.
