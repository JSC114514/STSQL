# SafeTraj-SQL

[English](README.md) | **中文**

SafeTraj-SQL 是一个面向已归档机器人示范的时空查询与三值合规审核工作台。
你可以围绕物体画出禁区，查找夹爪进入禁区的采样步，并打开对应的双视角视频。
当数据缺少接触力等传感信号时，系统仍会保留仅凭已有观测就能确定的结论。

![酒瓶上架任务中的禁区、双视角视频和缺测的接触力条款](assets/workbench.png)

## 快速开始

1. 克隆仓库，进入项目目录。

   ```sh
   git clone https://github.com/JSC114514/SafeTraj-SQL.git
   cd SafeTraj-SQL
   ```

2. 在 Release 页面的 **Assets** 下下载
   `safetraj-sql-demo-data-v1.zip`。
   把 ZIP 放到 `run_demo.py` 旁边，保留压缩格式。
   [下载演示数据](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v1)

3. 使用 Python 3.10 或更高版本安装依赖，启动工作台。

   ```sh
   python -m pip install -r requirements-demo.txt
   python run_demo.py --bundle safetraj-sql-demo-data-v1.zip --lang zh --open
   ```

这些命令适用于 Windows、macOS 和 Linux。
仓库中已包含编译好的界面，在本机上无需安装 Node.js 或仿真器。
终端会打印本地访问地址。使用期间保持终端打开，结束时按 `Ctrl+C`。
再次启动时可以省略 `--bundle`。
右上角的语言开关可随时切换中文和英文。

## 演示流程

横幅中的 H 表示送审，U 表示待定，S 表示通过当前规则。
顶栏的三个按钮都使用“酒瓶上架”任务的同一批 36 条示范。
编号如 `01 / 21`，依次表示数据分片和片内记录号。
每条都有夹爪位置记录，整批都缺少接触力读数。

- **① 过程证据 (P1)**
  选择第一幕。轨迹 `01 / 21` 在第 128–131 步进入禁区。
  点击运动曲线下方的命中区间，机械臂轨迹与双视角视频会跳到对应采样步。
  上方三维画面中的桌面物体显示参考初态，物体的实际运动可在下方视频中复核。
  这一条禁区规则共送审 17 条、通过 19 条。

- **② 缺测 OR (P2)**
  将禁区与接触力超限用 OR 组合。只要进入禁区，就足以按这条规则送审。
  看视频上方的条款推导，可以读到禁区命中和接触力缺测这两项证据。
  已进框的 17 条仍然送审，其余 19 条还需要接触力证据，进入待定队列。

- **③ 缺测 AND (P2)**
  改成 AND 后，两项条件必须在同一采样步成立。
  点右上角的 **SQL 透视**，可以查看这个同帧条件。
  全程在框外的 19 条通过规则，进过框的 17 条待定。
  要体验人工覆判，可回到第二幕，把 `01 / 21` 标记为**保留**，
  然后点**导出清单**和**下载 JSON**。
  导出的引用清单会同时保存机器原判与人工决定。

## 数据与许可

感谢 OpenVLA 团队提供修改版 LIBERO 示范数据，SafeTraj-SQL 代码采用 MIT 许可。
[OpenVLA 数据准备脚本](https://github.com/openvla/openvla/blob/main/experiments/robot/libero/regenerate_libero_dataset.py)
· [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO)
· [MIT 许可](LICENSE)

## 引用

DASFAA 2027 Demo 的论文引用信息预留至此。目前可以使用以下软件条目。

```bibtex
@misc{safetrajsql,
  title = {{SafeTraj-SQL}},
  url   = {https://github.com/JSC114514/SafeTraj-SQL}
}
```
