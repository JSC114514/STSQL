"""Render the before/after evidence for the query-path repair without rerunning other experiments."""
def comparison_section(data):
    if not data.get("ablation"):
        return []
    lines=["", "### 字符串候选往返的对照", "",
           "原生产引擎先将候选 episode_id 提取为 Python 字符串列表，再作为一个 VARCHAR[] 绑定给 UNNEST。原整库基准有同样的往返。新实现以物化候选 CTE 和原生 SEMI JOIN 在 DuckDB 内完成精算。生产响应从同一个候选关系返回误报轨迹和证据区间。每次请求的绑定参数只随规则数及作用域变化。",
           "", "按相同数据库、框、输出和排序，在同一次作业随机交错比较归档实现与修正实现。下表为另行 3 次热身、10 次配对测量的中位数（ms）。独立的数组长度查询与 UNNEST 计数只接收候选字符串，不访问 frames。它们用于判断列表转换能否单独解释端到端差额；诊断不能将所有剩余时间归给 binder。",
           "", "| 条数 | 目标 | C | 旧候选提取 | 旧列表精算 | 旧总计 | 新库内策略 | 仅绑定并取长度 | 仅绑定并展开计数 |",
           "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in data["ablation"]:
        lines.append(f"| {r['size']:,} | {r['target_pct']}% | {r['C']:,} | {r['fetch_ids_ms']:.2f} | {r['legacy_exact_ms']:.2f} | {r['old_ms']:.2f} | {r['fixed_ms']:.2f} | {r['bound_length_ms']:.2f} | {r['bound_unnest_ms']:.2f} |")
    principal=next(r for r in data["ablation"] if (r["size"],r["target_pct"])==(1693,20))
    lines+=["",f"在 1,693 条、20% 目标下，把 {principal['C']:,} 个 ID 传给 DuckDB 求数组长度就占 {principal['bound_length_ms']:.2f} ms，平均约 {principal['bound_length_ms']/principal['C']:.3f} ms/ID；原先从摘要提取这些 ID 仅用 {principal['fetch_ids_ms']:.2f} ms。库内关联消除了这次绑定。"]
    lines+=["", "Stage 0 的 1,693 条、20% 工况用整数 eid 在库内半连接，还要求单步位移 > 0.010 m 并输出合并区间。它有 721 条候选、339 条命中，全扫 / 整轨策略 p50 为 7.66 / 8.58 ms。Stage 3 使用自己的冻结框、稳定字符串键、逐帧逐框三列输出。两轮的绝对时间各自对应其工作负载。",
            "", "### 10,000 条库上的任务作用域", "",
            "使用酒瓶上架同一组真实推荐框，分别在整库与 goal/37a511c6 内执行。任务过滤同时进入候选和帧扫描。单线程、每组各 30 次配对测量；整库只是性能对照。扫描数是 DuckDB 的 frames TABLE_SCAN.operator_rows_scanned，逻辑候选率不能代替这个计数。",
            "", "| 作用域 | 几何 / 框数 | E / C / H | 全扫 p50 / p95 ms | 摘要 p50 / p95 ms | 扫描帧行（全扫 / 摘要） |",
            "|---|---|---:|---:|---:|---:|"]
    for scope in ("catalogue","task"):
        for mode in ("point","segment"):
            for k in (1,2,3):
                rows={r["strategy"]:r for r in data["scoped"] if (r["scope"],r["k"],r["mode"])==(scope,k,mode)}
                a,b=rows["full_scan"],rows["summary_pruned"]
                fmt=lambda r:f"{r['strategy_sql_ms_p50']:.2f} / {r['strategy_sql_ms_p95']:.2f}"
                lines.append(f"| {'全目录' if scope=='catalogue' else '酒瓶任务'} | {mode} / {k} | {a['E']:,} / {a['C']:,} / {a['H']:,} | {fmt(a)} | {fmt(b)} | {a['frame_rows_scanned']:,} / {b['frame_rows_scanned']:,} |")
    lines+=["", "### 生产 HTTP 的同机配对复测", "",
            "旧、新两个 FastAPI 进程读取同一冻结发布，用独立临时账本。固定随机种子，在每个摘要路径条件中随机交换请求先后，逐次核对分区、漏斗、规则指纹和 Safety-SQL。归档列取上一批，同机两列来自本次同一作业。区间以 30 个请求对为单位重采样 2,000 次，报告逐配置 p95 差（新减旧）的 95% 百分位区间，单位 ms。实测中这个区间跨零时，样本不足以确认该配置的 p95 改善。缺通道查询在运行空间 SQL 前即返回 U，可作对照。",
            "", "| 摘要查询 | 归档 HTTP p95 | 同机旧 HTTP p95 | 同机新 HTTP p95 | 差值区间 | 同机旧 → 新 SQL p95 |",
            "|---|---:|---:|---:|---:|---:|"]
    historical={r["id"]:r for r in data["historical_http"]}
    for r in data["paired_http"]:
        lines.append(f"| {r['id']} | {historical[r['id']]['http_ms_p95']:.2f} | {r['old_http_p95']:.2f} | {r['fixed_http_p95']:.2f} | [{r['delta_ci_low']:.2f}, {r['delta_ci_high']:.2f}] | {r['old_sql_p95']:.2f} → {r['fixed_sql_p95']:.2f} |")
    geom=[r for r in data["paired_http"] if "unknown" not in r["id"]]
    lines+=["",f"六个空间规则中，{sum(r['delta_p95']<0 for r in geom)}/6 组摘要路径的 HTTP p95 点估计下降，{sum(r['delta_ci_high']<0 for r in geom)}/6 组的上述区间整体低于零。完整 14 组服务统计和逐请求记录见 CSV。",
            "", "[作用域原始结果](../benchmarks/scope_summary.csv) · [候选绑定诊断](../benchmarks/binding_ablation.csv) · [配对 HTTP 原始计时](../benchmarks/http_before_after_raw.csv) · [全任务复验](../benchmarks/production_correctness_80.json)"]
    return lines
