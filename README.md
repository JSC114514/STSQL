# SafeTraj-SQL

**English** | [中文](README_zh.md)

SafeTraj-SQL queries archived robot demonstrations by task, position and
sensor readings. Draw a region, set a force limit, and inspect the camera
frames where both conditions hold. A missing sensor reading can leave a
decision open even when the task succeeded.

![Interactive trajectory review with synchronized camera and sensor evidence](assets/workbench.png)

## Run locally

1. Clone the repository and enter the checkout.

   ```sh
   git clone https://github.com/JSC114514/SafeTraj-SQL.git
   cd SafeTraj-SQL
   ```

2. For an offline launch, place `safetraj-sql-demo-data-v3.zip` beside `run_demo.py`.
   Use the supplied archive, or get it from the repository's release assets
   when available. Leave the file zipped. [v3 release](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v3)

3. In a Python 3.10–3.12 environment, install the dependencies and launch.

   ```sh
   python -m pip install -r requirements-demo.txt
   python run_demo.py --bundle safetraj-sql-demo-data-v3.zip --lang en --open
   ```

   After installing the dependencies, you can also download the published v3 bundle and launch in one command.

   ```sh
   python run_demo.py --download-url https://github.com/JSC114514/SafeTraj-SQL/releases/download/demo-data-v3/safetraj-sql-demo-data-v3.zip --lang en --open
   ```

The first launch installs the archive into `data/current/`.
The server prints its local address, normally `http://127.0.0.1:8000`.
Later, run `python run_demo.py --lang en --open`. Use `Ctrl+C` to stop it.
For a second installation alongside older data, append `--data-dir data-v3`
to the installation command and to subsequent launches.
The server uses the bundled interface in `frontend/dist/`.
Python and a WebGL-capable browser are sufficient for playback.

## What is in the catalog?

The two archives cover 52 tasks, 3,497 recorded demonstrations, 611,653 steps
and 358 dual-view videos.

- **LIBERO** contains 1,693 demonstrations and 273,465 steps across 40 simulated tasks.
  All trajectories have numeric observations. The archive provides 322
  dual-view videos at 20 fps, including all 36 wine-bottle demonstrations.
  The 3D tabletop depicts the reference initial state. The camera views
  show object motion. This archive has no force channel.
- **FMB** contains 1,804 real Franka demonstrations and 338,188 steps across
  12 assembly tasks. The guided board 1, object 3 example has 36 side/wrist
  videos and 6,219 steps. Its other 114 demonstrations have a separate numeric
  selection. All recordings support 10 fps joint and force playback. The force
  trace is the norm of the recorded external-force estimate, in newtons.
  Joint angles animate the arm in its base frame. The marker follows
  the recorded end effector. The grid provides a metric reference.
- Source adapters in `safetraj/adapters/` map each dataset to task,
  episode and frame relations, declare available signals, and preserve
  the source episode identifiers and sampling rates in DuckDB.

## Four guided queries

The banner reports **Review H**, **Unknown U** and **Pass S**.
All four examples use sampled positions; AND requires clauses to hold at the same step.

1. **Process (LIBERO).** The keep-out region splits the wine task into
   17 review and 19 pass episodes. Select `01 / 21` and click the interval
   128–131 to inspect the original camera frames at the crossing.
2. **Real Force AND (FMB).** Apply the region and a strict 15 N threshold.
   Eleven episodes enter above the limit. Of the 25 passes, 23 enter
   below or at the limit and two stay outside. Episode `000034` reaches
   24.1 N in the region at step 170. Click `000025` to see a pass at 5.9 N.
3. **Missing OR (LIBERO).** The same spatial evidence establishes 17 hits.
   The remaining 19 episodes need a force reading to resolve the rule.
4. **Missing AND (LIBERO).** Staying outside establishes 19 passes.
   The 17 episodes that enter remain unknown because force was not recorded.

## Review and export

Select an interval or click the trace to move the cameras, arm and cursor
to the same sample. In the force view, shading marks samples inside the region
and red points mark simultaneous hits. Click the in-zone peak to inspect it.
Change the threshold and press Enter or leave the field to rerun the query.

Select **Keep** or **Exclude** to record a decision. **OVR** marks a human
override of the machine verdict. **Export manifest** downloads a JSON record
with the dataset, rule, step intervals and review decisions.
Media stay in the installed data directory.

## Source and license

The server is in `safetraj/`; the React workbench is in `frontend/src/`.
The MIT license applies to the workbench code. The original projects
document their data collection and distribution terms.
[License](LICENSE) · [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) · [OpenVLA data preparation](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py) · [FMB recordings](https://huggingface.co/datasets/robot-lev/fmb_multi)

## Citation

```bibtex
@misc{safetrajsql,
  title = {{SafeTraj-SQL}},
  url   = {https://github.com/JSC114514/SafeTraj-SQL}
}
```
