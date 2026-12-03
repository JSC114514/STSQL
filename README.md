# SafeTraj-SQL

**English** | [中文](README_zh.md)

SafeTraj-SQL is a workbench for spatiotemporal queries and three-valued
compliance review over archived robot demonstrations.
Draw a region around an object, find the steps at which the gripper entered
it, and open the corresponding camera views.
When a sensor channel is missing, the system keeps the conclusions that
follow from the available observations.

![The wine-bottle task with a keep-out region, synchronized camera views, and a missing contact-force clause](assets/workbench.png)

## Quick Start

1. Clone the repository and enter the project directory.

   ```sh
   git clone https://github.com/JSC114514/SafeTraj-SQL.git
   cd SafeTraj-SQL
   ```

2. Download `safetraj-sql-demo-data-v1.zip` from the release assets.
   Save the ZIP beside `run_demo.py` and leave it zipped.
   [Demo data](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v1)

3. With Python 3.10 or newer, install the dependencies and start the server.

   ```sh
   python -m pip install -r requirements-demo.txt
   python run_demo.py --bundle safetraj-sql-demo-data-v1.zip --lang en --open
   ```

The same commands work on Windows, macOS, and Linux.
The prebuilt interface runs without Node.js or a simulator.
The terminal prints the local address. Keep the terminal open while you
use the workbench and press `Ctrl+C` to stop it.
On later runs you can omit `--bundle`.

## Demo Walkthrough

The three buttons in the top bar use the same 36 demonstrations of putting
a wine bottle on a rack. The banner shows Review H, Unknown U, and Pass S.
Each demonstration records the gripper position,
and none records contact force.

- **1. Process Evidence (P1).**
  Select the first scene. Episode `01 / 21` enters the keep-out region at
  steps 128–131. Click the interval below the motion plot to inspect the
  arm trajectory and both camera views at that step.
  The region query sends 17 episodes for review and passes 19.

- **2. Missing-Sensor OR (P2).**
  Add a contact-force clause with OR. Entering the region suffices to
  send the same 17 episodes for review. The other 19 are unknown because
  the demonstrations contain no force readings.

- **3. Missing-Sensor AND (P2).**
  Require both conditions at the same step. The 19 episodes that stay
  outside the region pass the rule. The 17 that enter remain unknown.
  To try a human override, return to the OR scene, mark `01 / 21` as
  **Keep**, then select **Export manifest** and **Download JSON**.
  The manifest preserves both the rule verdict and your decision.

## Data & License

The demonstrations come from OpenVLA’s modified LIBERO data, and the
SafeTraj-SQL code is available under the MIT License.
[OpenVLA data preparation](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py)
· [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO)
· [MIT License](LICENSE)

## Citation

The software entry below can be used pending the DASFAA 2027 demo
bibliography.

```bibtex
@misc{safetrajsql,
  title = {{SafeTraj-SQL}},
  url   = {https://github.com/JSC114514/SafeTraj-SQL}
}
```
