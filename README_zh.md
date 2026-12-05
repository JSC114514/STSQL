# SafeTraj-SQL

[English](README.md) | **中文**

SafeTraj-SQL 用任务、位置和传感器读数查询已归档的机器人示范。
例如，在装配区域画一个框，设置合外力阈值，就能回看两项条件同时成立的视频帧。
任务完成后，记录中仍可能缺少判断一个条款所需的信号，工作台会标出这些待定轨迹。

![末端轨迹、双视角实录与采样步证据联动的工作台](assets/workbench.png)

## 本地启动

1. 克隆仓库并进入项目目录。

   ```sh
   git clone https://github.com/JSC114514/SafeTraj-SQL.git
   cd SafeTraj-SQL
   ```

2. 离线启动时，将配套数据包 `safetraj-sql-demo-data-v3.zip` 放在 `run_demo.py` 旁边。
   已收到压缩包可以直接使用，公开发布后也可以从仓库的 Releases 页面下载。
   启动程序会自动解压。[v3 发布页面](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v3)

3. 在 Python 3.10–3.12 环境中安装依赖并启动。

   ```sh
   python -m pip install -r requirements-demo.txt
   python run_demo.py --bundle safetraj-sql-demo-data-v3.zip --lang zh --open
   ```

   安装依赖后，也可以用下列命令下载已发布的 v3 数据包并直接启动。

   ```sh
   python run_demo.py --download-url https://github.com/JSC114514/SafeTraj-SQL/releases/download/demo-data-v3/safetraj-sql-demo-data-v3.zip --lang zh --open
   ```

首次运行会把数据安装到 `data/current/`，终端打印浏览器访问地址。
默认地址是 `http://127.0.0.1:8000`，端口被占用时可加 `--port 8010`。
以后执行 `python run_demo.py --lang zh --open` 即可。按 `Ctrl+C` 关闭服务。
要与旧数据并存，可在安装和以后启动时都加 `--data-dir data-v3`。
仓库的 `frontend/dist/` 自带编译好的界面，本地回放只需 Python 和支持 WebGL 的浏览器。

## 两套数据各能看到什么

两套归档覆盖 52 个任务、3,497 条实录示范、611,653 个采样步，配有 358 段双视角视频。

- **LIBERO 仿真示范**有 40 个任务、1,693 条轨迹、273,465 个采样步。
  所有轨迹都可查询数值，322 条带有 20 fps 的前视与腕部视频。
  酒瓶上架任务的 36 条均有视频。三维桌面显示参考初态，
  物体的实际运动以录像为依据。这批归档缺少接触力通道。
- **FMB 真机装配**收录 12 个任务、1,804 条 Franka 示范、338,188 个采样步。
  板 1／物体 3 的主演示包含 36 段侧视与腕部录像，共 6,219 步。
  同一任务其余 114 条可在独立的数值查询范围中查看。全部记录支持 10 fps 关节与力觉回放。
  曲线以牛顿为单位，显示归档中末端外力估计向量的模长。
  七个实录关节角驱动机械臂模型，光点显示实测末端位置。
  网格以机械臂基座为基准，桌面实高未标定。
- 两种来源通过 `safetraj/adapters/` 映射到 DuckDB 的任务、轨迹与采样步。
  适配器保留来源编号、帧率、坐标单位，同时登记每种数据具备的观测通道。

## 顶栏四幕演示

横幅按机器规则显示送审 H、待定 U 和通过 S。
四幕均使用采样点判定。AND 要求各条款在同一个采样步成立。

1. **过程证据 (LIBERO)**。酒瓶任务有 17 条进入禁区，另 19 条通过。
   编号 `01 / 21` 表示第 1 个分片的第 21 条记录。
   点击 128–131 步区间，可同时观察轨迹与原始视频画面。
2. **真机力觉 AND (FMB)**。区域内合外力严格大于 15 N 才送审。
   11 条在框内超限，23 条进框但在框内未超限，另 2 条全程绕开。
   `000034` 的框内峰值为 24.1 N，出现在第 170 步。
   点击 `000025` 可查看框内峰值为 5.9 N 的通过样本。
3. **缺测 OR (LIBERO)**。进框足以确定 17 条送审。
   其余 19 条仍需力觉才能定论，进入待定队列。
4. **缺测 AND (LIBERO)**。全程绕开足以确定 19 条通过。
   其余 17 条进入禁区的轨迹缺少力觉，保留为待定。

## 人工复核与导出

点击命中区间或运动曲线，视频、机械臂与曲线游标会一起跳到对应步号。
力觉视图用淡色背景标出框内采样步，红点表示同帧命中。
点击「框内峰值」可直接定位，再逐帧前后查看接近阈值的过程。
修改阈值后，按回车或移开焦点即可重算。

点击「保留」或「排除」会记录人工决策。
人工更改机器判定时，列表在决定旁加上「覆判」标记。
「导出清单」生成 JSON，逐条保留数据来源、规则、证据区间与人工决定。
视频仍位于本机的数据目录中。

## 代码与数据来源

后端在 `safetraj/`，前端源代码在 `frontend/src/`。
工作台代码采用 MIT 许可证。采集方法和数据分发条款见各数据项目的说明。
[许可证](LICENSE) · [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) · [OpenVLA 数据准备](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py) · [FMB 数据](https://huggingface.co/datasets/robot-lev/fmb_multi)

## 引用

```bibtex
@misc{safetrajsql,
  title = {{SafeTraj-SQL}},
  url   = {https://github.com/JSC114514/SafeTraj-SQL}
}
```
