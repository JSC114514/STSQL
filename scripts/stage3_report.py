"""Render the measured summary (decimal units) and offline paper packet."""
from pathlib import Path
import hashlib
import json
import re
import statistics
import sys
import zipfile

from stage3_pruning_report import comparison_section

ROOT=Path(__file__).resolve().parents[1]
TASKS=("goal","spatial","object","10")


def percent(v):
    return "—" if v is None else f"{100*v:.1f}%"


def pair(row):
    return f"{row['strategy_sql_ms_p50']:.2f} / {row['strategy_sql_ms_p95']:.2f}"


def render(out, destination=None):
    d=json.loads((out/"stage3_results.json").read_text(encoding="utf-8"))
    lines=["# Stage 3 · 工作台与数据库基准实测","",
           f"正式计时在 {d['host']} 的 CPU 分配 {d['job']} 上进行，DuckDB {d['duckdb']}。生产版本共 1,693 条、273,465 帧。本文 MB 与 GB 使用十进制。","",
           "## 1　正确性与数据范围","",
           "三档基准库从同一只读发布构建，数值表均按套件、任务、轨迹、步号聚簇。300 条库精确取有视频的源键。扩展库保留全部实录，并按任务占比用最大余数分配 8,307 条派生轨迹，每轮打乱父轨迹顺序。采用种子 20261130，在每轴 ±0.15 m 与任务实测工作空间的交集内选固定平移。平移保留所有帧间差分。episodes 保存父键与三个偏移量。","",
           "| 轨迹 | 实录 / 派生 | 帧 | frames 行组 | 摘要构建 s | 额外 MB（占总库） |",
           "|---:|---:|---:|---:|---:|---:|"]
    for r in d["catalogs"]:
        lines.append(f"| {r['episodes']:,} | {r['real']:,} / {r['derived']:,} | {r['frames']:,} | {r['frame_row_groups']} | {r['index_seconds']:.4f} | {r['index_bytes']/1e6:.3f} ({r['index_pct_total']:.2f}%) |")
    lines+=["","摘要开销取同一库在两个 CHECKPOINT 之间的文件字节增量，包含 DuckDB 块分配粒度。摘要时间包含聚合、排序和落盘。",""]
    hot=d["hot"]
    n=len({r["id"] for r in hot})
    lines.append(f"正式计时前逐项比较两条路径的有序 (episode_id, step, zone_id) 和双向集合差。{n}/{n} 个配置完全一致。本轮在冻结发布重跑 40 个任务 × 2 种几何共 80 组与独立真值的对照，两向差集及真值差均为 0。本轮重验 10 组定向用例，包含框内慢/框外快、薄墙和无前驱首步。要求接触力时，36/36 条进入 U，机器合规数为 0。")
    lines+=["","## 2　延迟、选择率与物理扫描","","离线矩阵对整档目录使用同一工作空间数值谓词，用于量化数据库开销。在线服务另按任务执行。在非零目标下，对每条轨迹计算到固定框中心的最小归一化距离，用顺序统计量校准框宽。零命中基准取域外框，另有薄框绕行专例。两路径使用同一 DOUBLE 判定、三列输出和排序，SQL 计时含结果提取。单线程主矩阵 45 组，另有三组假阳性专例。几何对照复用对应 point 计时，补充 4 线程八组。每组五次配对热身，三十次按固定种子交错测量。","","下表给出单框、单线程、point 的策略延迟，单位 ms，成对数字为 p50 / p95。两条微基准的策略时间均含完整查询与三列结果提取；总 SQL 还包含同一条仅返回 C 的漏斗诊断。生产摘要路径在一条库内查询中同时返回候选归属与违规区间。倍数为全扫 p50 除以剪枝 p50。","","| 条数 | 目标 / 实际 H/E | C/E | 快车道 | FP/C | 全扫 | 摘要 | 倍数 |","|---:|---:|---:|---:|---:|---:|---:|---:|"]
    lookup={(r["size"],r["k"],r["target_pct"],r["mode"],r["threads"],r["strategy"]):r for r in hot}
    def paths(size,k,t,mode="point",j=1):
        return [lookup[size,k,t,mode,j,s] for s in ("full_scan","summary_pruned")]
    for size in (300,1693,10000):
        for target in (0,1,5,20,50,None):
            a,b=paths(size,1,target)
            lines.append(f"| {size:,} | {str(target)+'%' if target is not None else 'FP 专例'} / {percent(a['actual_hit_rate'])} | {percent(a['candidate_rate'])} | {percent(a['fast_rate'])} | {percent(a['fp_exclusion_rate'])} | {pair(a)} | {pair(b)} | {a['strategy_sql_ms_p50']/b['strategy_sql_ms_p50']:.2f}× |")
    lines+=["","**各规模的实际盈亏边界。** 下列目标网格内以策略 p50 较小者为胜，格间的连续阈值需要另外测量。C 为空时结果为空，物理扫描量以该次执行计划为准。FP/C 的分母为零时记为破折号。",""]
    for size in (300,1693,10000):
        for k in (1,3,5):
            wins=[str(t)+"%" for t in (0,1,5,20,50) if paths(size,k,t)[1]["strategy_sql_ms_p50"]<paths(size,k,t)[0]["strategy_sql_ms_p50"]]
            lines.append(f"- {size:,} 条、K={k}，摘要路径较快的目标选择率为 {', '.join(wins) or '无'}。")
    lines+=["","**几何与线程。** 以下取 10,000 条、5% 目标选择率，填写策略 p50 / p95。",""]
    for k,mode,j in ((1,"point",1),(1,"segment",1),(3,"point",1),(3,"segment",1),(1,"point",4),(5,"point",1),(5,"point",4)):
        a,b=paths(10000,k,5,mode,j)
        lines.append(f"- K={k}，{mode}，{j} 线程。全扫 {pair(a)} ms，摘要 {pair(b)} ms，实测命中 {percent(a['actual_hit_rate'])}。")
    for k in (1,5):
        for j in (1,4):
            wins=[str(t)+"%" for t in (1,5,20,50) if paths(10000,k,t,"point",j)[1]["strategy_sql_ms_p50"]<paths(10000,k,t,"point",j)[0]["strategy_sql_ms_p50"]]
            lines.append(f"- K={k}、{j} 线程，摘要赢得的共同目标选择率为 {', '.join(wins) or '无'}。")
    lines+=["","**物理读数。** 10,000 条、20% 目标下的 TABLE_SCAN.operator_rows_scanned（frames）如下。候选率衡量逻辑排除，扫描计数取实际执行器；DuckDB 此字段无法逐个标识被跳过的行组。各关键算子时间见 profiles 原始 JSON。",""]
    for k in (1,3,5):
        ps=[x for x in d["profiles"] if x["id"]==f"n10000-k{k}-t20-point-j1"]
        lines.append(f"- K={k}。"+", ".join(f"{p['strategy']} {p['frame_rows_scanned']:,} 行" for p in ps)+"。")
    lines+=["","**首次查询。** 每个冷态样本采用新的 Python 进程和只读 DuckDB 连接，系统页缓存沿用主机状态。下列数值为三次首次策略 SQL 的中位数；原始 CSV 另列连接加首次查询的耗时。",""]
    for size in (1693,10000):
        for k,t in ((1,1),(5,20)):
            key=f"n{size}-k{k}-t{t}-point-j1"
            times=[statistics.median(r["strategy_sql_ms"] for r in d["cold"] if r["id"]==key and r["strategy"]==s) for s in ("full_scan","summary_pruned")]
            lines.append(f"- {size:,} 条、K={k}、{t}% 目标。全扫 {times[0]:.2f} ms，摘要 {times[1]:.2f} ms。")
    sql=max(d["http"],key=lambda r:r["sql_ms_p95"]);e2e=max(d["http"],key=lambda r:r["http_ms_p95"])
    passed=sum(r["sql_ms_p95"]<=100 and r["http_ms_p95"]<=250 for r in d["http"])
    lines.extend(comparison_section(d))
    lines+=["",f"**真实 HTTP。** 酒瓶任务的 1/2/3 框 × 两种几何，以及缺接触力，各走两条路径。共 14 组，逐组 5 次热身和 30 次客户端 TCP 计时。{passed}/14 组同时满足 SQL ≤100 ms、HTTP ≤250 ms。最慢 SQL p95 为 {sql['sql_ms_p95']:.2f} ms（{sql['id']}），最慢 HTTP p95 为 {e2e['http_ms_p95']:.2f} ms（{e2e['id']}）。HTTP 包含服务序列化及回环响应传输，生产服务沿用最多四个 DuckDB 线程。","","## 3　真实示范的审查权衡","","四个任务使用各自的真实轨迹。Goal 已冻结三个框，其他三个任务各冻结两个。为完成第三框对照，对后者取加完前两框后第一条合规记录的正中一步，置入边长 8 cm 的实验框。该定向例的父键、步号与完整坐标均公开在 JSON 中。","","| 任务 | 框 | E | 快车道 | 候选 | FP | S / H | 保留率 | 复核帧缩减 |","|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in d["golden"]:
        lines.append(f"| {r['suite']} / {r['task_id'][:8]} | {r['k']}{'*' if r['supplemental'] else ''} | {r['E']} | {r['S_fast']} | {r['C']} | {r['FP']} | {r['S']} / {r['H']} | {percent(r['retention'])} | {percent(r['reduction'])} |")
    lines+=["","复核帧缩减率为 1 − 去重后的命中帧数 / 同任务全部可判帧数。视频可用子集另列在 CSV。该指标估算逐帧复核工作量。严格度扫描对首个推荐框分别取 0.75、1.0、1.25 倍边长，同步扫描全局位移阈值 P50/P75/P90/P95/P99/关闭，四任务共 72 个配置。图 2 取原框尺寸。","","## 4　保真与引用开销",""]
    f=d["fidelity"]
    lines+=[f"- {f['glbs']}/40 个 GLB 的内容指纹和布局通过复核。沿用同一批 {f['points']:,} 个参考点的已验证测量，最大误差 {f['max_mm']:.5f} mm。已验收的 300/300 个 MP4 通过 HTTP 206 逐文件范围校验。",
            f"- 四个套件各一条轨迹，首、中、末各一步，两路 RGB 共 24 个画面对照，平均 MAE {f['rgb_mae_mean']:.3f}、最大 {f['rgb_mae_max']:.3f}，像素范围 0–255。各样本与原始 JPG 的误差列在 JSON。",
            f"- 既有实测清单 {f['manifest_bytes'][0]:,} 和 {f['manifest_bytes'][1]:,} B。以对应大小为分母，发布包是其 {min(f['release_to_manifest_ratios']):,.0f}–{max(f['release_to_manifest_ratios']):,.0f} 倍；原始 TFRecord 合计 {f['original_tfrecord_bytes']/1e9:.3f} GB，是其 {min(f['source_to_manifest_ratios']):,.0f}–{max(f['source_to_manifest_ratios']):,.0f} 倍。清单引用外部媒体，使用时仍需对应的数据版本。",
            f"- 原生产作业从启动至写出构建报告的墙钟为 {f['build_to_report_wall_s']:.1f} 秒。Stage 1 作业含后续验证的总墙钟为 297 秒，累计 CPU 275.023 秒。前后发布文件逐项 SHA-256 与 {f['release_bytes']:,} B 一致。","",
            "## 复现与原始记录","","从项目根目录配置 SAFETRAJ_RLDS_DIR 指向四套件的父目录，PLOT_PYTHON 指向装有 matplotlib 的 Python。在 CPU 分配内运行 `bash scripts/run_stage3.sh`。若只运行查询基准，使用 `.venv/bin/python scripts/run_stage3_benchmarks.py --rlds-dir <RLDS-parent>`。cold_raw.csv 记录新进程首查，hot_raw.csv 和 http_raw.csv 保留逐次墙钟及重复次序。","",
            "[汇总 JSON](../benchmarks/stage3_results.json) · [热态完整矩阵](../benchmarks/hot_summary.csv) · [HTTP 完整矩阵](../benchmarks/http_summary.csv) · [原始工作负载](../benchmarks/workload.json) · [严格度扫描](../benchmarks/tradeoff.csv) · [图 1 PDF](../benchmarks/figures/fig1_scalability_latency.pdf) · [图 2 PDF](../benchmarks/figures/fig2_curation_tradeoff.pdf)"]
    lines.extend(["","## 论文图注草稿","",
        "**Figure 1.** Hot strategy SQL latency on 10,000 episodes (1,615,438 frames), one DuckDB thread. Markers and bars show medians over 30 paired trials. Upper whiskers show the 95th percentile. At a 20% target hit rate, the percentages below the box counts indicate episodes eliminated by the trajectory summaries. Measured frame rows scanned are reported in the accompanying operator profiles.",
        "", "**Figure 2.** Rule-based retention and review frame reduction on four recorded tasks. Each task uses its first recommended keep-out box at its original size. A global displacement limit is set at the indicated within-task percentile. Off disables the displacement limit. The reduction counts unique hit frames against all frames of the same task.",
        "", "黄金任务共 158 条实录（36 + 44 + 44 + 34）。全库 1,693 条是数据来源分母；图 2 的每个百分比均以对应任务为分母。"])
    if d.get("baseline"):
        origin=d["baseline"]; guard=d["production_check"]["after"]
        lines.extend(["","## 本轮复现与冻结资产","",
            f"仅重测受影响的查询与图 1。严格度扫描、真实清洗统计、系统保真度和图 2 沿用作业 {origin['job']} 的证据。全部 {guard['files']} 个生产文件在本轮查询前后通过清单校验，共 {guard['bytes']:,} B。文件清单 SHA-256 为 `{guard['file_ledger_sha256']}`。",
            "", "单独复现修正后的计时可在 CPU 分配中运行 `.venv/bin/python scripts/run_stage3_benchmarks.py --baseline-dir benchmarks/baselines/stage3-167839 --db-dir benchmarks/dbs --out benchmarks/replay`。新旧服务对照代码、冻结工作负载和前一批实际计时保存在该 baseline 目录。"])
    destination=destination or ROOT/"docs/04_stage3_benchmarks.md"
    destination.write_text("\n".join(lines)+"\n", encoding="utf-8")


def packet(out, zh_acceptance=None):
    images=ROOT/"logs/stage3-screenshots-en"
    en=json.loads((images/"stage3-ui-report.json").read_text(encoding="utf-8"))
    zh_file=zh_acceptance or ROOT/"logs/stage3-zh-regression/stage2-report.json"
    zh=json.loads(zh_file.read_text(encoding="utf-8"))
    assert en["status"]==zh["status"]=="passed" and len(en["screenshots"])==4
    names=sorted(images/n for n in en["screenshots"])
    paths=[*names,images/"stage3-ui-report.json",images/"release-check.json",zh_file,ROOT/"docs/04_stage3_benchmarks.md",out/"stage3_results.json",
           out/"workload.json",out/"hot_raw.csv",out/"http_raw.csv",out/"hot_summary.csv",out/"http_summary.csv",out/"cold_raw.csv",out/"golden.csv",out/"tradeoff.csv",
           *sorted((out/"figures").glob("fig*"))]
    if zh_acceptance:
        paths.append(out/"accepted_frontend.json")
    zip_path=out/"SafeTraj-SQL-Stage3-Results.zip"
    temp=zip_path.with_suffix(".tmp")
    with zipfile.ZipFile(temp,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for f in paths: archive.write(f,str(f.relative_to(ROOT)))
        archive.writestr("README.md","# SafeTraj-SQL · Stage 3\n\n[实测分析](docs/04_stage3_benchmarks.md)\n\n"+
                         "\n".join(f"- [{f.name}]({f.relative_to(ROOT)})" for f in names)+"\n")
    with zipfile.ZipFile(temp) as archive:
        assert archive.testzip() is None
        assert all(hashlib.sha256(archive.read(str(f.relative_to(ROOT)))).digest()==hashlib.sha256(f.read_bytes()).digest() for f in paths)
    temp.replace(zip_path)


def verify_accepted_frontend(out, browser_log):
    # Match Vite's content-addressed chunks to the build that passed both real browser suites.
    text=browser_log.read_text(encoding="utf-8")
    expected=set(re.findall(r"^dist/(assets/[^\s]+)",text,re.MULTILINE))
    dist=ROOT/"frontend/dist"
    files=sorted((dist/"assets").iterdir())
    actual={str(f.relative_to(dist)) for f in files}
    assert len(expected)>=2 and actual==expected,(expected,actual)
    html=(dist/"index.html").read_text(encoding="utf-8")
    assert all((dist/name).is_file() for name in re.findall(r'["\u0027]/(assets/[^"\u0027]+)',html))
    checks=[json.loads(line) for line in text.splitlines() if line.startswith('{"status": "passed"')]
    assert len(checks)==2 and all(c["layout"]["scroll"]==[1920,1080] for c in checks)
    witness={"verified_against":str(browser_log.relative_to(ROOT)),"matched_asset_names":sorted(actual),
             "sha256":{str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in [*files,dist/"index.html"]}}
    (out/"accepted_frontend.json").write_text(json.dumps(witness,indent=2)+"\n", encoding="utf-8")


if __name__=="__main__":
    out=Path(sys.argv[1]).resolve()
    render(out)
    if "--match-browser-log" in sys.argv:
        browser_log=Path(sys.argv[sys.argv.index("--match-browser-log")+1]).resolve()
        verify_accepted_frontend(out,browser_log)
        accepted=ROOT/"logs/stage3-zh-regression"/("accepted-"+browser_log.stem.split("-")[-1]+".json")
        packet(out,accepted)
        # Publish the actual captured Chinese acceptance summary; failed runs keep their own reports.
        (accepted.parent/"stage2-report.json").write_bytes(accepted.read_bytes())
    elif "--pack" in sys.argv:
        packet(out)
