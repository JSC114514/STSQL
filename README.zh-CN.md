# SafeTraj-SQL

[English](README.md) · **简体中文** · [从安装到导出第一份清单](docs/user-guide.zh-CN.md)

SafeTraj-SQL 是一个在本机运行的机器人示范数据审核工作台。维护者可以在三维场景中画出禁区，查询夹爪在哪些采样步进入过禁区，结合视频决定一条示范要保留还是排除。数据库按当前规则给出三个队列：**送审 H、待定 U、通过 S**。人工决定单独保存。

Stage 4 包含 LIBERO 的 40 个任务、1,693 条示范和 273,465 个保留步。所有示范都有数值轨迹，其中 300 条带同步的前视与腕部视频。前端已编译好，本地运行需要 Git、Python 3.10 或更高版本（推荐 3.11 或 3.12）和浏览器，普通 CPU 即可。首次安装 Python 依赖需要网络或已备好的离线轮子。

## 首次安装

**1. 获取代码。** 在 Windows PowerShell、macOS 或 Linux 终端执行：

```sh
git clone https://github.com/JSC114514/SafeTraj-SQL.git
cd SafeTraj-SQL
```

**2. 准备数据 ZIP。** 打开 Release，在 **Assets** 中选 `safetraj-sql-demo-data-v1.zip`，把它放在 `run_demo.py` 旁边，保持压缩状态。如果页面只列出两个 Source code 文件，请向维护者获取上述同名数据包。[Release 附件](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v1)

**3. 启动工作台。** 快捷脚本会创建项目内的 `.venv`，安装演示依赖，校验数据并打开中文页面。

Windows PowerShell：

```powershell
.\start.ps1 --bundle .\safetraj-sql-demo-data-v1.zip --lang zh --open
```

macOS 或 Linux：

```sh
./start.sh --bundle ./safetraj-sql-demo-data-v1.zip --lang zh --open
```

如已自行激活 Python 虚拟环境，Windows CMD、PowerShell 和其他终端也可以共用这个入口：

```sh
python -m pip install -r requirements-demo.txt
python run_demo.py --bundle safetraj-sql-demo-data-v1.zip --lang zh --open
```

浏览器默认地址为 [中文工作台](http://127.0.0.1:8000/?lang=zh) 或 [英文工作台](http://127.0.0.1:8000/?lang=en)。使用其他端口时，打开终端实际打印的地址。再次启动可省略 `--bundle`。结束演示时，在启动终端按 `Ctrl+C`。

## 试用三个预设场景

三个按钮均使用“酒瓶上架”任务的 36 条示范。夹爪位置有记录，36 条均缺少接触力。

| 点击顶栏 | 观察什么 | 送审 H / 待定 U / 通过 S |
|---|---|---|
| ① 过程证据 (P1) | 点击轨迹 01 / 21 的命中区间，可看到夹爪在第 128–131 步进入禁区 1。 | 17 / 0 / 19 |
| ② 缺测 OR (P2) | 进框就足以送审。没有进框的轨迹仍需接触力证据。 | 17 / 19 / 0 |
| ③ 缺测 AND (P2) | 进框和接触力超限必须发生在同一步。全程在框外的 19 条通过。 | 0 / 17 / 19 |

点 **SQL 透视** 可以查看规则及比较全扫、摘要剪枝两条路径。3D 视口展示初态桌面和随时间移动的机械臂，物体实际运动请看双视角视频。点 **保留** 或 **排除** 做人工裁定，再点 **导出清单 → 下载 JSON**。v3 清单包含来源标识、规则、逐条款结果、命中区间、缺失信号与人工覆判。审核账本保存在 `var/curation.sqlite3`。

## 其他启动选项

以下命令在装有演示依赖的 Python 环境中执行：

```sh
# 单独校验本地已安装数据，完成后退出
python run_demo.py --check-only

# 使用已安装的数据，换端口进入英文界面
python run_demo.py --host 127.0.0.1 --port 8080 --lang en --open

# Release 挂载好数据附件后，也可直接下载并校验
python run_demo.py --download-url https://github.com/JSC114514/SafeTraj-SQL/releases/download/demo-data-v1/safetraj-sql-demo-data-v1.zip --lang zh --open
```

## 数据来源与许可

数据包解压后为 384 个文件，共 298,995,108 字节。安装器按仓库内固定的 SHA-256 验证 ZIP，再校验解压文件。示范来自 OpenVLA 再生成的 LIBERO RLDS 数据，已去除 no-op 动作。复用数据及场景资产时，请参阅上游项目的署名和条款。[LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) · [OpenVLA 数据生成脚本](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py)

SafeTraj-SQL 代码采用 MIT 许可。预构建界面包含的第三方组件保留各自许可。维护者可从已校验的本地数据运行 `python scripts/package_release.py --portable` 重建数据 ZIP 和校验文件。[MIT 许可](LICENSE) · [第三方组件说明](frontend/THIRD_PARTY_NOTICES.txt)
