# SafeTraj-SQL 使用教程

第一次使用可以从“酒瓶上架”开始。完成下面的操作后，你会得到一份可下载的 JSON，能回答三个问题：哪条示范进过禁区、证据在哪几步、审核者最后决定怎么处理。

## 一、在自己的电脑上打开工作台

1. 准备 Git 和 Python 3.11 或 3.12。在终端执行下列两行，进入仓库根目录。这里应当能看到 `run_demo.py`。

   ```sh
   git clone https://github.com/JSC114514/SafeTraj-SQL.git
   cd SafeTraj-SQL
   ```

2. 把 `safetraj-sql-demo-data-v1.zip` 放到这个目录，保留 ZIP 原样。它有 **284,335,326 字节**。可以从维护者处复制，也可以在 Release 的 **Assets** 中按完整文件名下载。如果只看到 **Source code (zip)** 和 **Source code (tar.gz)**，页面提供的是代码，仍需另取数据 ZIP。[Release 页面](https://github.com/JSC114514/SafeTraj-SQL/releases/tag/demo-data-v1)
3. **Windows PowerShell** 执行 `.\start.ps1 --bundle .\safetraj-sql-demo-data-v1.zip --lang zh --open`。**macOS / Linux** 执行 `./start.sh --bundle ./safetraj-sql-demo-data-v1.zip --lang zh --open`。首次运行会创建虚拟环境、安装依赖、核验并解压数据，终端须保持打开。
4. 出现 `SafeTraj-SQL ready at` 后，打开该行的地址。默认中文地址是 `http://127.0.0.1:8000/?lang=zh`。页面顶部应出现三个场景按钮。右上角可切换中英文。若 Windows 限制运行 PowerShell 脚本，也可在 CMD 运行 `start_windows.bat --bundle safetraj-sql-demo-data-v1.zip --lang zh --open`。

## 二、找到可以复核的一段录像

点顶栏 **① 过程证据 (P1)**。先看横幅：送审 17、待定 0、通过 19，共 36 条。界面自动选中 **01 / 21**；它代表分片 01 内记录号 21。点曲线下面的 **禁区 1 · 128–131**，播放位置应跳到第 128 步。

上方 3D 区可以看夹爪和红框的位置，下方前视和腕部视频可以看酒瓶实际如何移动。用单步按钮前进几帧，再点播放。横幅显示的 **166** 是 17 条送审示范合计的去重命中步数；当前示范只命中第 128–131 步，共 4 步。

## 三、弄懂为什么同一批数据会有两种结论

| 点击 | 横幅 H / U / S | 看哪条证据 |
|---|---|---|
| **② 缺测 OR (P2)** | **17 / 19 / 0** | 保持在 01 / 21。推导条显示禁区为 T、接触力为 ?。只要任一项成立，这条就应送审。 |
| **③ 缺测 AND (P2)** | **0 / 17 / 19** | 界面选中通过示范 00 / 01。夹爪全程在框外，所以没有一步能同时满足“进框且接触力超限”。 |

36 条示范都缺接触力。OR 中的 17 条送审和 AND 中的 19 条通过，来自两条不同规则。点 **SQL 透视** 可以看到规则如何组合，重新点击顶栏场景按钮可以恢复预设。要试自己的条件，可在左侧添加禁区或限速区，用 3D 手柄调整范围，或在 **高级设置** 中输入边界，再观察横幅和命中区间怎样变化。

## 四、亲手导出第一份清单

1. 回到 **② 缺测 OR (P2)**，确认选中 **01 / 21**。先看第 128–131 步的录像。
2. 为体验覆判，在右下角人工裁定区点 **保留**。机器仍将该轨迹列为 **送审 H**，人工决定已单独记下。
3. 点右上角 **导出清单**。预览中核对 `rule_verdict = "H"`、`human_decision = "keep"`、`is_override = true`。条款记录还能看到 `contact_force` 缺测。
4. 点弹窗底部 **下载 JSON**。打开浏览器下载的文件，查找 `safetraj-reference-curation/v3` 和 `decisions`。酒瓶任务的清单含 36 条记录，媒体通过来源标识引用。

## 五、退出、重开与排错

| 遇到的情况 | 怎么做 |
|---|---|
| 今天结束，明天继续 | 在终端按 `Ctrl+C`。下次到同一目录运行 `.\start.ps1 --lang zh --open` 或 `./start.sh --lang zh --open`。本地账本在 `var/curation.sqlite3`。浏览器页签会话标识参与区分裁定集合，需带走本次结果时先下载 JSON。 |
| 提示找不到数据 | 确认文件名正确，或用 `--bundle "完整路径"` 指定 ZIP。校验失败时重新取得完整文件。 |
| 想验证现有安装 | 在仓库目录用 `.\start.ps1 --check-only` 或 `./start.sh --check-only`。预期输出 384 个文件、298,995,108 字节、SHA-256 全部通过，然后退出。 |
| 8000 端口已占用 | 启动命令追加 `--port 8080`，打开新打印的地址。 |
| 其他轨迹只有曲线，没有视频 | 1,693 条示范都有数值轨迹，其中 300 条配有双视角视频。勾选左栏 **仅含视频** 即可筛出可以回看录像的轨迹。 |

[中文 README](../README.zh-CN.md) · [English README](../README.md)
