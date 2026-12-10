# STSQL: Safety Auditing for an Embodied Trajectory Database

[English](README.md) · **简体中文**

![Python 3.10–3.12](https://img.shields.io/badge/Python-3.10%E2%80%933.12-3776AB)
![DuckDB 1.4.3](https://img.shields.io/badge/DuckDB-1.4.3-444444)
[![MIT License](https://img.shields.io/badge/License-MIT-26734D)](LICENSE)

**摘要。** 可靠的具身智能体需要经过清洗的示范数据，但机器人轨迹库大多只提供粗粒度的任务成功标签，记录的传感器通道也各不相同。缺少力读数时，SQL 的 WHERE 会滤掉结果为未知的记录。若把未标出的轨迹视为通过，未经验证的轨迹就会漏入训练集；若一律拒收，又会舍弃原本可以判定的轨迹。
我们展示 STSQL，一个基于 DuckDB 的轨迹审计与清洗系统，由格式适配器、传感器目录、强 Kleene 三值查询引擎和复核工作台组成。在真机 FMB 和仿真 LIBERO 上，STSQL 通过了全部 410 项校验，采用剪枝的全库批量审计 p95 耗时为 106.1 ms。在 FMB 上，要求进框与超力发生在同一采样步，消除了 874 条跨步误报。在缺少力读数的 LIBERO 归档中，三值审计拦下了原本会被默认放行的未知轨迹，同时仅凭三维运动记录即可判定约一半轨迹。参会者可以调节力阈值、切换 AND 与 OR、同步查看 3D 回放和视频证据、记录人工覆判，并导出清洗后的训练数据清单。代码、演示数据与视频见 [STSQL 仓库](https://github.com/JSC114514/STSQL)。

## 演示视频

[在 YouTube 上观看 STSQL 演示](https://youtu.be/LLEN3QJGlt0)

视频依次展示 FMB 真机装配的力阈值审核，以及 LIBERO 缺力时的三值判定。

## 系统架构

![STSQL 的存储与能力目录、三值查询引擎和交互工作台](assets/architecture.png)

| 模块 | 职责与源码 |
|---|---|
| 数据接入 | 将 RLDS 和 LeRobot 示范整理为轨迹与采样步。[适配器](safetraj/adapters/) |
| 存储与能力目录 | 解析任务范围，登记每套档案实际记录的传感器。[数据目录](safetraj/catalog.py) |
| 三值查询引擎 | 在同一步组合谓词，再将逐步证据汇总为轨迹判定。[规则引擎](safetraj/rule_engine.py) |
| 审核与导出 | 同步展示传感器和视频，记录覆判并导出绑定规则版本的清单。[工作台](frontend/src/) · [清洗清单](safetraj/curation.py) |

## 工作台预览

| FMB 真机力觉 | LIBERO 缺力审核 |
|:---:|:---:|
| [![七轴 Franka、双视角视频与力曲线](assets/workbench_fmb.png)](assets/workbench_fmb.png) | [![含基线对比和 KEEP、OVR 徽标的酒瓶上架轨迹](assets/workbench_libero.png)](assets/workbench_libero.png) |
| 轨迹 `000034` 在第 170 步的框内实测力为 24.1 N。 | 审核者选择保留 `01/21` 后，原机器判定仍为 H。 |

## 快速启动

使用 Python 3.10–3.12 和支持 WebGL 的浏览器。启动脚本会创建虚拟环境并安装 Python 依赖。仓库已内置编译好的 `frontend/dist/`。

```sh
git clone https://github.com/JSC114514/STSQL.git
cd STSQL
```

**Linux 或 macOS**，一行下载数据并打开工作台。

```sh
./start.sh --download-url https://github.com/JSC114514/STSQL/releases/latest/download/stsql-demo-data.zip --open
```

**Windows PowerShell**，在同一工程目录运行。

```powershell
.\start.ps1 --download-url https://github.com/JSC114514/STSQL/releases/latest/download/stsql-demo-data.zip --open
```

**离线 ZIP**，断网前安装好依赖，将未解压的数据包放在 `run_demo.py` 旁，然后使用已准备好的 Python 环境。

```sh
python -m pip install -r requirements-demo.txt
python run_demo.py --bundle stsql-demo-data.zip --open
```

默认地址是 [http://127.0.0.1:8000](http://127.0.0.1:8000)，界面默认使用英文。加 `--lang zh` 可切换中文，`--port 8010` 可修改端口。数据安装到 `data/current/` 后，在同一环境运行 `python run_demo.py --open` 即可再次打开。

## 演示路径与数据规模

**1. FMB 真机装配。** 选择 **Real Force AND (FMB)**，在装配板 1、物体 3 上查询同一步进框且受力超过 15 N 的轨迹。`000034` 在第 170 步达到 24.1 N，`000025` 的框内峰值为 5.9 N，因此通过。将阈值提高到 25 N，11 条命中降至 0，再恢复 15 N。打开 **SQL Inspector** 对照全扫与摘要剪枝得到的证据区间。

**2. LIBERO 缺力审核。** 在酒瓶上架任务选择 **Missing AND (LIBERO)**。`01/21` 在第 128–131 步进框，缺力使结果待定 U。`00/01` 全程框外，直接通过 S。只把 AND 切为 OR，已观测到的越界就使 `01/21` 成为 H。在这 36 条轨迹中，相对 Reject-All 挽回 17 条确认命中，相对 SQL WHERE 补集拦下 19 条待定轨迹。核对双摄后点击 **Keep**，**KEEP / OVR** 与原机器判定一并留存，可随清单导出。

全库共 **52 个任务、3,497 条轨迹、611,653 个采样步和 358 段双视角视频**。
LIBERO 包含 40 个任务、1,693 条轨迹、322 段视频。FMB 包含 12 个物理任务、1,804 条轨迹、36 段视频。

## 核心结果

各条规则都组合了任务指定的 3D 禁区与 15 N 力阈值。E 是该档案参与审计的轨迹总数，表中百分比均以该行 E 为分母。
H、U、S 分别表示在已记录采样步上命中规则、证据不足和通过规则的轨迹占比。“阻断漏放”统计把 WHERE 未选中者默认通过时会被放行的未知轨迹。“挽回判定”统计相比缺测时一律拒收，仍可确认命中或通过的轨迹。

| 档案与规则 | E | 命中 H | 未知 U | 通过 S | 阻断漏放 | 挽回判定 |
|---|---:|---:|---:|---:|---:|---:|
| FMB · Box AND Force | 1,804 | 15.2% | 0.0% | 84.8% | 0.0% | 0.0% |
| LIBERO · Box AND Force | 1,693 | 0.0% | 51.9% | 48.1% | 51.9% | 48.1% |
| LIBERO · Box OR Force | 1,693 | 51.9% | 48.1% | 0.0% | 48.1% | 51.9% |

在 FMB 上，分别检查是否曾进框、是否曾超力会标出 1,149 条轨迹。同一步判定确认 275 条命中，排除 874 条跨步误报。338,188 个采样步中有 1,393 步需要复核，占 0.4%，减少了 99.6%。
在 LIBERO 的 1,693 条轨迹中，814 条全程在框外，在 AND 规则下可以确认通过。切到 OR 后，其余 879 条仅凭进框记录即可确认命中。

- **精确性与对齐。** 全扫、摘要剪枝和独立标量核验在 410/410 组配置上双向差集为零。40 个 LIBERO 静态参考场景的最大对齐误差为 0.08 mm。
- **延迟与百万步扩展。** 全扫 SQL 执行与结果读取的 p95 在 LIBERO 酒瓶任务上为 39.2 ms，在 FMB 主装配任务上为 36.7 ms。两个查询范围各含 36 条轨迹。摘要剪枝批审全库 3,497 条轨迹的 p95 为 106.1 ms。在单独的万条轨迹、约 162 万步负载上（1,693 条原始轨迹、8,307 条派生轨迹），双框线段查询采用库内 SEMI JOIN，相对全扫的中位延迟降低 34.1%（136.0 → 89.7 ms）。单框点查询相对 Python 绑定候选 ID 降低 88.9%（675.9 → 75.3 ms）。
- **零拷贝清洗。** 导出的 JSON 清单占 28–131 kB，比复制 10.2 GB 原始分片节省超过 99.99%，同时保留规则哈希、机器判定和人工覆判。

完整方法、逐规则结果、扩展性实验及复现命令见 [docs/evaluation.md](docs/evaluation.md)。

## 仓库结构、许可与引用

| 路径 | 内容 |
|---|---|
| `safetraj/` | 数据适配器、嵌入式查询、API 与审核台账 |
| `frontend/src/`、`frontend/dist/` | React 工作台及预构建界面 |
| `scripts/evaluation/` | 全库复核、固定禁区坐标和 CPU 基准 |
| `assets/`、`docs/` | 架构图、工作台实拍与技术评估 |
| `start.sh`、`start.ps1`、`run_demo.py` | 启动器与离线数据包安装工具 |

代码采用 [MIT License](LICENSE)。数据来源项目说明了采集、整理方式及各自的使用条款。[LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) · [OpenVLA 的 LIBERO 数据整理](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py) · [FMB 数据](https://huggingface.co/datasets/robot-lev/fmb_multi)

```bibtex
@misc{stsql2026,
  author = {Cai, Jiasheng and Li, Xidong and Fan, Jiluan and Li, Bing and Lu, Zhigang and Pang, Shuchao},
  title  = {{STSQL}: Safety Auditing for an Embodied Trajectory Database},
  year   = {2026},
  url    = {https://github.com/JSC114514/STSQL}
}
```
