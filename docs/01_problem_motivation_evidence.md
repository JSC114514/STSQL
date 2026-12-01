# SafeTraj-SQL 的问题立意与一手证据

供 DASFAA 2027 Demo 论文 Section 1 和团队评审使用。核查日期为 **2026-11-28**。文中的「命中」指记录满足查询条件，「排除」指审阅者对训练数据作出的决定。外部论文的实验和本项目的验收分别标明范围。

## 1. 面向 DASFAA 审稿人的三句话

1. 面对按轨迹归档的机器人示范，数据管理员如何按任务、三维区域和运动阈值，找到同时满足条件的采样步以及对应的摄像头画面？
2. SafeTraj-SQL 把任务、米制末端坐标和视频步号关联到同一组来源键，用轨迹摘要粗筛，再在 DuckDB 中逐步核验，返回可点击回放的连续区间。
3. 观众可以改框、改阈值、对照全扫描并审看双视角证据，最后带走一份记录规则、命中区间与整轨保留或排除决定的 JSON 清单。

## 2. 三大痛点与证据矩阵

| 数据管理员遇到的问题 | 一手原文说了什么，数字适用于哪里 | SafeTraj-SQL 的对应设计 |
|---|---|---|
| **① 一次按步查证据，要跨越数值表和视频的物理边界。** 想看某一时刻的两个视角，读到一条数值记录只是第一步。 | LeRobot 团队说明 v3 把多条示范写入共享的 Parquet 与 MP4，靠元数据中的偏移定位。招商局狮子山人工智能实验室在 LanceDB 官网报告，其折衣数据工作负载会发生列块读取、视频从关键帧起解码及跨流对齐。对 `xvla-soft-fold`，同样逐样本取数约 **81 ms 对 48 ms**（LeRobot 对其 Lance 布局，约 1.7×）。文中的 **6.0×** 属于另一个允许批量并行的配置。两者都是训练样本读取耗时或吞吐量。[LeRobot v3 发布说明][lerobot] · [Lance 案例，Part 01、03][lance] | 把数值条件留在 DuckDB 中执行，拿到 `(episode_id, step)` 后才按需跳转双视角 MP4。保留媒体与表之间的来源键及播放映射。当前实现没有改造 Parquet，也没有测得上述读取收益。 |
| **② 轨迹得分或成功标签无法回答「是哪几步、哪个条件」。** 编辑禁区后，需要重新找出空间条件与位移条件在同一步成立的区间。 | RobotData 的工具按清晰度、运动伪影、机器人状态、时间和任务完成质量五类信号评分，其文章把抖动和路径低效列入运动伪影。NVIDIA Cosmos Curator 的运动筛选作用于视频片段，公开参数允许仅打分或按阈值过滤。GR00T-Dreams 先用 Cosmos Reason 筛生成视频的质量与任务成功，再用逆动力学模型标注动作。这三个例子分别处理示范评分、片段筛选和合成数据筛选。项目 README 把加速度尖峰明确列为接触的代理量。[RobotData 原文][score] · [作者代码与指标定义][scorecode] · [NVIDIA 参数文档][cosmos] · [NVIDIA 工作流，第 3–4 步][dreams] | 将条件精确到同一采样步。整轨 AABB 与最大位移只负责排除不可能的轨迹。即使某条轨迹进过框、在另一处也动得很快，它仍可能在逐步精算后零命中。返回连续区间，使人能检验命中及其上下文。 |
| **③ 规则依赖任务，训练数据去留需要能复查的依据。** 一个终点成功标记，不能还原审阅者为什么保留或排除整条示范。 | ISO 的 2025 修订把协作应用置于工件、任务程序和周边设备的具体条件下。LIBERO-Safety 的作者对规划器生成的候选逐条进行人工筛选，核实任务有效性与约束满足情况。SafeVLA-Bench 还展示了任务都成功、但安全标签不同的轨迹能组成偏好对。它们分别支持按场景设规则、让人看证据、保留标签出处这三种需求。[ISO Part 2 前言与引言][i2v] · [LIBERO-Safety §3.4、附录 A.3][libsafe] · [SafeVLA-Bench §4.4][safe] | 查询绑定套件与可选的任务提示文本，按文本精确匹配。清单分开记录本次查询区间和全库累计的人工决定，保留规则版本、数据版本、清册指纹及未审项。可以复算规则命中，并独立检查人工决定。 |

**存储领域的另两条依据。** Berkeley 等团队的 Robo-DM 用 EBML 打包多模态示范，提供编解码和缓存。作者在 Open X-Embodiment 的 RLDS 对照中报告，有损和无损设置的空间缩减最高分别为 **70× 和 3.5×**；与使用有损视频的 LeRobot 比较，顺序解码最高 **50×**。三个数字的基线和测量对象不同。Lu 与 Tang 的综述把五类存储架构放在同一框架中讨论，将物理语义与数据表示间的脱节概括为 “Physical Grounding Gap”。前者提供实测，后者提供问题分类，两者都支持把时空证据访问当作数据库工作负载。[Robo-DM 原文][robo] · [综述 §I、挑战部分][survey]

### 标准怎么用到论文里

| 核查对象 | 原文可核实的边界 | 对我们的意义 |
|---|---|---|
| ISO 10218-1:2025 与 10218-2:2025 | 两份均于 **2025-02** 出版，Part 1 第三版针对工业机器人，Part 2 第二版针对集成后的应用和机器人单元。Part 2 前言把应用范围明确到工件、任务程序及配套设备，引言明确只有应用整体能作为协作应用开发、验证与确认。2011 版已讨论风险评估与协作操作，2025 年的重要变化是术语、适用对象及要求的整合。[Part 1 前言][i1v] · [Part 2 前言及引言][i2v] · [2011 版目录][oldiso] | 给禁区写明适用任务、坐标系和阈值。一个框的位置本身不能说明危险，给同一机器人更换任务也可能要更换规则。 |
| 空间限制、速度监控及 ISO/TS 15066 | Part 1 目录列出 §5.5.3 速度限值监控、§5.7 机器人运动限制。Part 2 目录列出 §5.4.6 受限空间、§5.5.6 速度限值监控及 §5.14.5 速度与间距监控（SSM）。2016-02 的 ISO/TS 15066 补充旧版体系；Part 2 的 2025 引言明确纳入了其中**大部分**要求。ISO 目录把 TS 列为待修订。只有标题和前言可核对的地方，不引申到具体限值。[Part 1 目录][i1v] · [Part 2 目录与引言][i2v] · [TS 官方状态][ts] | 空间与运动是有工业依据的规则维度。我们的字段是末端采样点和米/保留步。SSM 还涉及人与机器的分离距离及安全功能，不能用本地帧位移复现。0.010 米/步是演示查询参数。 |
| 风险评估、留档与 ABB 实践 | Part 2 目录列出第 4 章风险评估、第 6 章验证与确认。通用机械安全标准 ISO 12100:2010 的第 7 章专论风险评估与风险降低的文档化。ABB 的 ISO 10218:2025 电子册将系统集成方、应用风险评估、验证和文档联系起来。其 **2026-05-29** 函件还把 Part 1 的符合性说明限定在特定 OmniCore 控制器、RobotWare 版本和声明条件内。[Part 2 目录][i2v] · [ISO 12100 目录][risk] · [ABB 电子册][abbbook] · [ABB 正式函件][abbletter] | 借鉴可追溯做法，清单保存来源、规则与审阅结果。ISO 没有在这些公开材料中指定训练数据 JSON 格式。对外定位为**训练示范数据的离线筛查与合规辅助**，真机应用的风险评估、安全功能验证和认证仍由相应责任方完成。 |

### 两项安全基准究竟证明了什么

**SafeVLA-Bench。** 以下统一取 Fan 等人 **2026-10-02 的 v3**。两平台合计为 24 个不同策略、27 个策略与平台组合。LIBERO 四套件共测 18 个策略，每个策略每套件 200 次（10 个任务 × 20 次）。其中平均任务成功率超过 90% 的 15 个策略，按各自全部回合计算仍有 **18%–28%** 违反至少一条适用规则。RoboCasa-365 的 9 个策略各测 900 次（18 个任务族 × 50 次），这里的 **38.0%–55.8%** 是以各策略**成功回合**为分母。论文的 SBU 则以**全部回合**为分母，事件为成功且违反规则。两个指标不能互换。[§3.3、§4.1–4.2，表 3–4][safe]

| 同一 LIBERO-Spatial 测试协议 | 任务成功率 SR | 规则安全率 Safety | 成功且违规率 SBU |
|---|---:|---:|---:|
| 基线 π₀.₅ | 99.5%（199/200） | 85.0%（170/200） | 14.5%（29/200） |
| 以安全裕量排序的成功示范做 SFT，单训练种子 | 98.5% | 86.5% | 13.5% |
| 随机安全成功示范做 SFT，单训练种子 | 99.0% | 86.0% | 14.0% |
| 随机成功示范做 SFT，单训练种子 | 99.0% | 84.0% | 15.5% |
| 用安全偏好对做任务均衡 DPO，3 个训练种子的均值 | 98.7% | 90.8% | 8.2% |

每个模型或种子评估同样的 **200 个**测试回合（10 个任务 × 20 个独立于训练的初态）。作者用 π₀.₅ 生成的 **1,600** 个训练回合构造 **607** 个同初态且两边都成功的安全/不安全偏好对。DPO 的平均安全率较本协议基线提高 **5.8 个百分点**，任务成功率降低 **0.8 个百分点**。最佳种子的 94.5% 不能代替三种子均值。SFT 对照才与「按安全标签挑示范再训练」更接近，所测提升较小且为单种子。结论限于这一个策略、套件和评分器，未检验 SafeTraj-SQL 的框选规则或清洗清单。[表 5、附录 H 表 34][safe]

**LIBERO-Safety。** Cui 等人设计 5 套 × 3 个难度 × 5 个任务，共 **75 个**评测任务。桌面空间避障从熟悉的静态障碍（L0）到动态元素（L1）再到新几何外形的静态障碍（L2），另有自由空间中的手与物体避障。训练集只取 4 个物理类套件的 L0/L1，排除 L2 和整个语义套件。按作者的生成配额，4 × 2 × 5 × 500 = **20,000 条候选**。人工指定稀疏关键姿态，CuRobo 规划，人工筛查任务有效性与约束满足情况，最终保留 **19,664 条**。候选总数由配额算得，保留数是论文直接报告；文中没有把剩余 336 条都归为碰撞。这个实例直接支持「需要逐条验证数据」，也说明拥有规划器、障碍几何和接触状态的基准比我们的离线记录能回答更多问题。[§3.2–3.4、附录 A.3][libsafe]

## 3. “安全”的精确定义与观测边界

| 层次 | 当前能回答的问题 | 对外报告用词 |
|---|---|---|
| **可确定计算** | 对指定套件及可选任务，步 `s` 的末端世界坐标是否落在三维闭框内，且 `step_disp(s) = ‖p(s) − p(s−1)‖₂ > τ`？每条轨迹从零计步，首步没有前驱，位移为 NULL。两个条件必须在同一步成立。逐步结果可合并为闭区间。 | “rule-matching sampled steps / intervals” 或「命中规则的采样步/区间」。未命中只表示当前条件未命中。 |
| **可计算代理，需解释** | `state[0:3]` 是末端 XYZ（米），`state[3:6]` 是轴角，`state[6:8]` 为两指关节位置。两指之差给出开度代理。库内还保存位置向量三阶后向差分的范数 `jerk_step`（米/保留步³，前三步 NULL）。当前查询入口只开放空间和单步位移联合条件。 | “displacement per retained step”。大位移、开爪、差分尖峰均可描述为观测；抖动或高处释放若写入论文，应说明是解释还是已实现规则。 |
| **可回放、需人工审阅** | 操作者可在命中区间前后查看同步前视和腕视视频，结合任务判断是否值得保留。遮挡、视角模糊或上下文不足时，保留未审状态。 | 「视频中疑似碰触/物体移动」「审阅者决定排除」。V1.5 的三维模型源自**任务参考初态 #0**，用来解释世界坐标与禁区。单条示范实际摆放以本条视频为证。 |
| **本数据不能判定** | 无原示教逐帧时间戳、接触力/力矩传感器、逐帧物体姿态/碰撞真值、人与机器间距或可靠的持物/掉落标签。末端采样点也不能覆盖整臂、夹持物体的扫掠体积或两个采样点之间的运动。 | 不报告真实碰撞率、牛顿级受力、符合 SSM/PFL 的比例、连续路径无碰撞或真机认证结论。 |

OpenVLA 的 `no_noops` 生成程序在推进仿真前跳过无操作。回放按每秒 20 帧同步，不能由此还原原始操作者停顿时长或瞬时物理速度。数据库的清洗单位是整条轨迹，定位证据的单位是采样步。清册 SHA-256 对有序的 `(episode_id, num_frames)` 计算，只标识这份清册；它不对所有原始传感器字节作内容校验。此前在其他规则下作出的判断只保留累计结果，现版清单无法逐项还原当时的规则或判断理由。[公开 RLDS schema][schema] · [OpenVLA 生成代码][replay] · [本地入库实现](../safetraj/ingest.py) · [查询与清单实现](../safetraj/engine.py)

**可以写进系统论文的本地证据。** 四套件全源清点为 **1,693 条、273,465 个观测步**。已验收的是其中每套件取两条的 **8 条、1,304 步**。25 组查询均与逐帧对照一致。Spatial 首分片第 0 条原生示范有 110 步，在 x∈[−0.25, 0.05]、y∈[−0.15, 0.15]、z∈[0.85, 1.10] 米且位移严格大于 0.010 米/步时，落在第 **20–26 步，共 7/109 个可计算位移的步**。限定该任务后，有资格/粗筛候选/命中均为 **1 条**，两条路径的双向差集都为空。它支持精确定位和结果一致性。全库发生率、加速比和清洗后的模型收益仍缺相应实验。[既有自检记录](../logs/167222/selfcheck.json) · [浏览器验收](../logs/167222/browser/acceptance.json)

## 4. 相邻系统及论文表述边界

| 系统 | 作者已经做到什么 | 与本演示可核验的差异 |
|---|---|---|
| Rerun | 以时间轴对齐 component，流式输出 Arrow，也可把读取视图注册到 DataFusion，用 SQL 查帧或跨数据集关联。官方示例查询夹爪力列，SDK 0.32 同时提供数据集审阅界面。[Catalog 查询文档][rerun] · [SDK 发布说明][rerunblog] | SafeTraj-SQL 预先定义了适用于本地 RLDS 字段的联合谓词、两条等价路径和人工去留清单；通用 SQL 和可视化本身已有先例。 |
| Daft | LeRobot 读取器支持先用 `read_episodes` 筛轨迹元数据，再用 `load_episode_frames` 展开帧；可按时间戳选择解码的相机。官方还用连续 3 帧关节运动阈值识别活动区间，并给出逐轨裁剪窗口。[LeRobot v2/v3 读取器][daft] · [运动裁剪示例][dafttrim] | 「先轨迹后帧」也是已有能力。这里的候选依据是三维范围与运动极值的必要条件，精算给出同一步上的完整命中集，并把它送入审阅工作台。 |
| Lance / LanceDB | Lance 是底层数据格式，本案例由使用方在 LanceDB 官网发布。案例把短 GOP 和帧在 GOP 中的位置编入索引，服务跨模态随机读。[案例 Part 02–03][lance] | 我们复用 DuckDB 和外部 MP4，优化目标是让审阅者定位并核对规则证据。它与训练读取吞吐不是同一工作负载。 |
| Robo-DM | 以自包含 EBML 容器、编解码和内存映射缓存支持采集、共享和训练读取。[论文 §III–IV][robo] | 我们接收已有示范，保留逐步谓词与审阅出处；无需提出一种新的机器人存储格式。 |
| SketchQL | 通过拖拽绘制物体运动草图，用视频对象轨迹和学习的相似度检索视频片段。已有数据库 Demo 做到了「画轨迹、看片段」。[PVLDB Demo 原文][sketchd] · [PACMMOD 研究论文][sketchr] | 我们画的是米制世界坐标的**限制区**，匹配的是实测末端点的布尔条件；输出连续步区间与清洗决定。两者的查询对象、匹配语义和结果用途不同。 |
| **SafeTraj-SQL V1.5** | 任务作用域 → 轨迹 AABB 与最大位移 → DuckDB 逐步精算 → 区间、双视角回放、全库审阅清单。可切换全扫以复核精确结果。[执行及导出](../safetraj/engine.py) | 提交给数据库社区的是这条可操作、可核验的**数据审阅流程**。AABB、极值过滤、嵌入式 SQL、视频回放各自均为已有技术。 |

**容易写错的句子与可用替换。**

| 禁句 | 推荐表述（英文可直接改写入稿） |
|---|---|
| “Existing databases cannot query robot data with SQL.” | “We expose a task-scoped curation query that returns the exact sampled steps and their video evidence.” |
| “We introduce the first sketch-based trajectory query / a novel spatial index.” | “A conservative episode summary filters candidates for an exact frame predicate, with a full-scan path for comparison.” |
| “We detect collisions, unsafe speeds, or ISO violations.” | “We flag sampled end-effector positions inside a user-defined zone when displacement exceeds a per-step threshold.” |
| “Removing the flagged demonstrations improves policy safety by 5.8%.” | “Fan et al. report a 5.8-percentage-point gain in benchmark safety after preference-based post-training on LIBERO-Spatial.” |
| “All remaining episodes are safe; our manifest certifies compliance.” | “The manifest distinguishes explicitly kept, excluded, and unreviewed episodes and records the current rule and matching intervals.” |
| “We obtain the 1.7–6× speedup reported for Lance / the 50× reported for Robo-DM.” | “We compare exact query results against a full scan. Query latency and media-loading throughput require separate measurements.” |

## 5. Section 1 的段落级写作骨架

| 段落 | 可用英文主题句 | 接下来具体写什么 |
|---|---|---|
| **P1 · 数据库问题** | “Robot demonstrations are stored as episodes, but data curators need to retrieve short, task-scoped events across state tables and camera streams.” | 全段只讲数据组织与访问。用「给定任务、三维框、步位移阈值，返回哪些步及相应画面」定义查询。用 LeRobot 或 Robo-DM 说明按轨归档与按步取证的粒度差。不要以机器人控制或事故故事开头。[LeRobot][lerobot] · [Robo-DM][robo] |
| **P2 · 谁需要这个查询** | “An episode-level outcome tells the curator little about which part of a demonstration merits review.” | 用 LIBERO-Safety 的人工审核流程说明现实用户动作；需要数字时用 SafeVLA-Bench 的一个成功/安全差距并交代分母。ISO 的应用层视角可用一句带过。说明本地能观测末端位置与逐步位移。[LIBERO-Safety][libsafe] · [SafeVLA-Bench][safe] · [ISO Part 2][i2v] |
| **P3 · 前人能力和本文选择** | “Catalog SQL, episode-to-frame readers, and sketch-based video retrieval already provide building blocks for this workflow.” | 各用半句承认一项前人能力。随后写明同帧谓词如何贯穿候选筛选、精算区间、同步回看与决定留档。篇幅紧时选最接近的 Daft 与 SketchQL，勿堆品牌。[Rerun][rerun] · [Daft][daft] · [SketchQL Demo][sketchd] |
| **P4 · 观众做什么，获得什么** | “Visitors draw a 3D zone, inspect the exact matching steps in synchronized views, and export their episode-level decisions.” | 沿用同一个 Spatial 用例，让观众改框或阈值、观察候选和命中、跳到 20–26 步核对画面，再导出清单。用 8 条校准库的 25 组一致性检验支撑正确性。若后续取得多规模、不同选择率、同结果的延迟分布，再加入性能主张。[本地自检](../logs/167222/selfcheck.json) |

DASFAA 2027 的 Demo 征稿明确接受 database for AI，评审关注实用性、功能、观众参与、创新性和成功用例，**英文 LNCS 最多 4 页，含参考文献**。投稿时可从下列证据选用最贴近工作负载的几项，完整来源留作团队核查。[Demo Track 官方征稿][cfp]

## 6. 已核实的参考资料与 BibTeX 草稿

下表给出可回到原文的定位。论文的完整作者列在 BibTeX 中。网页首发日期、文档修订日期和本次访问日期分别记录。没有首发年月的持续更新页面保留该项空缺；不把网页版权年份、抓取时间或标准封面年份当成发布日期。

### 已核实论文全文、作者网页、厂商文档或源文件

| 来源 | 题名、责任方、日期和核查位置 |
|---|---|
| **ABB 工程解读** | *New Safety Standards. ISO 10218:2025 Series is Coming. What You Need to Know for Collaborative Robot Applications*，ABB Robotics。12 页电子册，PDF 文件生成于 **2026-09-08**，未标明首发日。见 “What the Update Means …” 和 “ABB Robotics: Ready Today …”，后者明确把 Part 2 的符合性责任落实到集成方。[ABB 原版 PDF][abbbook] |
| **ABB 产品声明** | *Confirmation of compliance with the technical standard ISO-10218-1:2025*，Niclas Sjöstrand 代表 ABB Robotics 签署，**函件日期 2026-05-29**，文号 9AKK108472A8733。见第 1 页适用型号与升级条件、第 2 页附件。它是一封针对产品的声明。[ABB 文档库][abbletter] |
| **Lance 行业案例** | *Rebuilding the Data Foundation for Embodied AI with Lance: From Long Videos to Random-Access-Friendly Multimodal Samples*，**China Merchants Lion Rock AI Lab**，LanceDB 发布于 **2026-07-13**。Part 01 使用 “read-amplification and update-cost challenges”，Part 03 单列逐样本和批量对照。作者是客户实验室。[正文][lance] · [发布方日期与署名][lancedate] |
| **LeRobot 官方** | *LeRobotDataset:v3.0: Bringing large-scale datasets to lerobot*，Francesco Capuano 等 11 位署名者，Hugging Face，**2025-09-16**。见 v3 格式说明，表数据、共享视频和逻辑 episode 边界各有对应元数据。[作者发布说明][lerobot] |
| **NVIDIA Cosmos Curator** | *Curation Parameters*，NVIDIA Corporation，页面最后更新 **2026-04-29**，首发年月未标。见 `motion_filter` 的 `disable`、`score-only`、`enable` 三种取值及片段运动阈值。这里衡量画面运动。[NVIDIA 参数原文][cosmos] |
| **NVIDIA GR00T-Dreams** | *Enhance Robot Learning with Synthetic Trajectory Data Generated by World Foundation Models*，Oyindamola Omotuyi、Spencer Huang、Kalyan Meher Vadrevu、Dennis Lynch，NVIDIA Technical Blog，**2025-06-16**。第 3 步 “Reason and filter” 筛 dream，第 4 步从图像推断动作。[NVIDIA 作者原文][dreams] |
| **RobotData 工具** | *One-click Robot Data Curation for Higher Quality Datasets*，**RobotData**，**2025-10-17**。页面明标 “Community Article”。仓库 `RoboticsData/score_lerobot_episodes` 的 *LeRobot Episode Scoring Toolkit* README 将突发加速度异常称为 “proxy for contacts”。README 无首发年月，作者文章发表时已链接该工具。文中宜写「发布在 Hugging Face 的作者工具」。[文章][score] · [项目 README][scorecode] |
| **Robo-DM** | *Robo-DM: Data Management for Large Robot Datasets*，Kaiyuan Chen、Letian Fu 等 12 位作者，**IEEE ICRA 2025，2025-05**，页 83–89。DOI **10.1109/ICRA55743.2025.11128693**；arXiv:**2505.15558** 首投 **2025-05-21**。出版信息与 IEEE 登记一致，编解码数字以作者论文的评测设置为准。[作者终稿][robopdf] · [arXiv 全文][robo] · [出版 DOI][robodoi] |
| **存储检索综述** | *Multimodal Data Storage and Retrieval for Embodied AI: A Survey*，Yihao Lu、Hao Tang，arXiv:**2508.13901**，**2025-08-19**。作者综述超过 180 项相关研究，比较图、多模型、数据湖、向量、时序五类架构。本文只借用其分类与作者自己提出的问题。[作者全文][survey] |
| **SafeVLA-Bench** | *SafeVLA-Bench: A Benchmark for the Success-Safety Gap in Vision-Language-Action Models*，Jialiang Fan 等 6 位作者。arXiv:**2606.00773**，v1 实际提交于 **2026-05-30**，本报告采用 **2026-10-02 的 v3**。§3.3 给出分母，表 3–5、附录 H 表 34 给出模型、测试协议与消融。早期版本的策略数与比例不同。[版本记录][safemeta] · [v3 全文][safe] |
| **LIBERO-Safety** | *LIBERO-Safety: A Comprehensive Benchmark for Physical and Semantic Safety in Vision-Language-Action Models*，Rongxu Cui 等 14 位作者。arXiv:**2606.23686**，v1 **2026-06-22**，v2 **2026-06-26**；ECCV 2026 正式章节于 **2026-09-10** 在线出版，LNCS 17029，页 512–530，DOI **10.1007/978-3-032-37627-5_28**。v2 附录 A.3 说人工用于 “verify task validity and safety-constraint satisfaction”。[作者全文和附录][libsafe] · [Springer 章节信息][eccv] |
| **Rerun** | *Query data out of Rerun*，Rerun 官方 Catalog 文档，未标首发年月。见 “Querying with SQL” 的帧号、夹爪分量和跨数据集示例。另核对 Nikolaus West 于 **2026-05** 发表的 *A new data layer for robot learning*，该公告同时列出 SDK 0.32 的 catalog 查询与 dataset review UI。[官方查询文档][rerun] · [署名发布公告][rerunblog] |
| **Daft** | *LeRobot datasets with Daft* 与 *Motion Trimming for Physical AI*，Daft 官方稳定版指南。两页均未标首发年月，本次访问的 HTTP Last-Modified 均为 **2026-09-11 UTC**。前者展示 episode → frame，后者展示关节运动阈值、连续帧判定和输出窗口。[读取器][daft] · [运动裁剪][dafttrim] |
| **SketchQL 的两篇论文** | ① *SketchQL Demonstration: Zero-shot Video Moment Querying with Sketches*，Renzhi Wu 等 **8 人**，PVLDB 17(12), 4429–4432，卷期 **2024-08**（出版方另登记在线日期 **2024-11-08**），DOI **10.14778/3685800.3685892**。arXiv:**2405.18334** 是这篇 Demo 的预印本（v1 **2024-05-28**，v3 **2024-07-01**）；VLDB 2024 日程列为 Demo。② *SketchQL: Video Moment Querying with a Visual Query Interface*，Renzhi Wu 等 **6 人**，PACMMOD 2(4), Article 204，**2024-09**，DOI **10.1145/3677140**，列入 **2025-06** 柏林 SIGMOD 日程。不要把两篇并作一条引用。[Demo 出版原文][sketchd] · [Demo 预印本][sketcha] · [VLDB 日程][vldb] · [研究论文原文][sketchr] · [SIGMOD 日程][sigmod] |
| **数据与生成代码** | OpenVLA 的 *modified_libero_rlds* 数据在 **2024-09-05** 提交至作者数据仓库，已读 Spatial 1.0.0 的固定版本 `features.json`。作者账号 `moojink` 在 **2024-09-17** 提交 *Add script to regenerate LIBERO datasets*，已读 `is_noop`、保存观测及推进环境的代码。这两个日期分别为数据提交和代码提交日期。[固定 schema][schema] · [数据历史][dsdate] · [固定版本代码][replay] · [代码历史][replaydate] |
| **会议定位** | *Call for Demo Papers*，DASFAA 2027 Organizing Committee，页面未单列首发年月。核查 Evaluation Criteria、Topics、Submission Guidelines。英文 4 页包含参考文献，征稿明确涵盖 database for AI。[官方征稿][cfp] |

### 仅核实官方摘要/元数据，或另读到标准的公开预览

| ISO 原始文件 | 本次实际读到的范围 |
|---|---|
| ISO 10218-1:2025，*Robotics — Safety requirements — Part 1: Industrial robots*，ISO，**2025-02**，第 3 版 | ISO 官方条目 + ANSI 提供的 ISO 原版预览（前言、引言及目录）。§5.5.3、§5.7 均按目录核对。**未获取到完整规范正文。** [ISO 条目][i1] · [ISO 预览][i1v] |
| ISO 10218-2:2025，*Robotics — Safety requirements — Part 2: Industrial robot applications and robot cells*，ISO，**2025-02**，第 2 版 | 同样读到公开前言、引言和目录。引言原话为 “Only the application can be developed, verified, and validated as a collaborative application.” 可核对 §5.4.6、§5.5.6、§5.14.5 标题。**未获取到完整规范正文。** [ISO 条目][i2] · [ISO 预览][i2v] |
| ISO 10218-2:2011，*Robots and robotic devices — Safety requirements for industrial robots — Part 2: Robot systems and integration*，ISO，**2011-07** | 公开原版预览，目录 §4.3 已有风险评估、§5.11 已有协作操作。仅用于历史对照。**未获取到完整规范正文。** [2011 版预览][oldiso] |
| ISO 12100:2010，*Safety of machinery — General principles for design — Risk assessment and risk reduction*，ISO，**2010-11** | 官方条目及公开预览目录第 7 章核定「文档化」来源。未据此推断训练数据格式、留档年限或认证流程。**未获取到完整规范正文。** [ISO 条目][riskiso] · [ISO 预览][risk] |
| ISO/TS 15066:2016，*Robots and robotic devices — Collaborative robots*，ISO，**2016-02** | **仅核实到官方摘要/元数据及修订状态，未获取到规范全文。** “大部分要求被纳入”来自 2025 年 Part 2 的公开引言。本文不引用 TS 的人体部位力值表。[ISO 技术规格条目][ts] · [2025 版引言][i2v] |

### BibTeX 草稿

论文正文可优先选 Robo-DM、一个数据布局来源、一项安全基准、一篇 SketchQL，加上直接影响本设计的标准。下列完整清单供团队按所用论点取舍。对持续更新的页面，`urldate` 表示本次核查日。

```bibtex
@techreport{iso10218part1_2025,
  author = {{International Organization for Standardization}},
  title = {Robotics --- Safety requirements --- Part 1: Industrial robots},
  institution = {International Organization for Standardization},
  number = {ISO 10218-1:2025},
  year = {2025},
  month = feb,
  note = {Third edition. Catalogue and public ISO preview checked.},
  url = {https://committee.iso.org/standard/73933.html},
  urldate = {2026-11-28}
}

@techreport{iso10218part2_2025,
  author = {{International Organization for Standardization}},
  title = {Robotics --- Safety requirements --- Part 2: Industrial robot applications and robot cells},
  institution = {International Organization for Standardization},
  number = {ISO 10218-2:2025},
  year = {2025},
  month = feb,
  note = {Second edition. Catalogue and public ISO preview checked.},
  url = {https://committee.iso.org/standard/73934.html},
  urldate = {2026-11-28}
}

@techreport{iso10218part2_2011,
  author = {{International Organization for Standardization}},
  title = {Robots and robotic devices --- Safety requirements for industrial robots --- Part 2: Robot systems and integration},
  institution = {International Organization for Standardization},
  number = {ISO 10218-2:2011},
  year = {2011},
  month = jul,
  note = {First edition. Public preview checked for the historical comparison.},
  url = {https://webstore.ansi.org/preview-pages/ISO/preview_ISO%2B10218-2-2011.pdf},
  urldate = {2026-11-28}
}

@techreport{iso12100_2010,
  author = {{International Organization for Standardization}},
  title = {Safety of machinery --- General principles for design --- Risk assessment and risk reduction},
  institution = {International Organization for Standardization},
  number = {ISO 12100:2010},
  year = {2010},
  month = nov,
  note = {Public preview, contents of Clause 7.},
  url = {https://committee.iso.org/standard/51528.html},
  urldate = {2026-11-28}
}

@techreport{isots15066_2016,
  author = {{International Organization for Standardization}},
  title = {Robots and robotic devices --- Collaborative robots},
  institution = {International Organization for Standardization},
  type = {Technical Specification},
  number = {ISO/TS 15066:2016},
  year = {2016},
  month = feb,
  note = {ISO catalogue, abstract and status only.},
  url = {https://committee.iso.org/standard/62996.html},
  urldate = {2026-11-28}
}

@misc{abbCollaborativeGuide,
  author = {{ABB Robotics}},
  title = {New Safety Standards. {ISO} 10218:2025 Series is Coming. What You Need to Know for Collaborative Robot Applications},
  note = {Undated booklet. PDF file created September 2026.},
  url = {https://library.e.abb.com/public/cc3aba0cf25c4bd2954219f911b0cda8/cobots-abb-ebook-safety-standards-ISO%20FINAL.pdf},
  urldate = {2026-11-28}
}

@misc{abbCompliance2026,
  author = {Sjöstrand, Niclas},
  title = {Confirmation of compliance with the technical standard {ISO-10218-1:2025}},
  organization = {ABB Robotics},
  year = {2026},
  month = may,
  note = {Letter dated 29 May, document 9AKK108472A8733.},
  url = {https://search.abb.com/library/Download.aspx?DocumentID=9AKK108472A8733&LanguageCode=en&DocumentPartId=&Action=Launch},
  urldate = {2026-11-28}
}

@misc{lanceEmbodied2026,
  author = {{China Merchants Lion Rock AI Lab}},
  title = {Rebuilding the Data Foundation for Embodied {AI} with {Lance}: From Long Videos to Random-Access-Friendly Multimodal Samples},
  howpublished = {LanceDB customer case study},
  year = {2026},
  month = jul,
  note = {13 July. Experiments on xvla-soft-fold.},
  url = {https://www.lancedb.com/blog/china-merchants-lancedb-story},
  urldate = {2026-11-28}
}

@misc{lerobotDatasetV3,
  author = {Capuano, Francesco and Aractingi, Michel and Lhoest, Quentin and Pascal, Caroline and Kooijmans, Pepijn and Choghari, Jade and Cadene, Remi and Alibert, Simon and Zouitine, Adil and Russi, Martino and Palma, Steven},
  title = {{LeRobotDataset:v3.0}: Bringing large-scale datasets to {lerobot}},
  howpublished = {Hugging Face},
  year = {2025},
  month = sep,
  note = {16 September.},
  url = {https://huggingface.co/blog/lerobot-datasets-v3},
  urldate = {2026-11-28}
}

@misc{cosmosCuratorParams,
  author = {{NVIDIA Corporation}},
  title = {Curation Parameters},
  howpublished = {NVIDIA Cosmos Curator documentation},
  year = {2026},
  month = apr,
  note = {Documentation last updated 29 April; original publication date not supplied.},
  url = {https://docs.nvidia.com/cosmos-curator-lha/current/curation_parameters.html},
  urldate = {2026-11-28}
}

@misc{grootDreams2025,
  author = {Omotuyi, Oyindamola and Huang, Spencer and Vadrevu, Kalyan Meher and Lynch, Dennis},
  title = {Enhance Robot Learning with Synthetic Trajectory Data Generated by World Foundation Models},
  howpublished = {NVIDIA Technical Blog},
  year = {2025},
  month = jun,
  note = {16 June.},
  url = {https://developer.nvidia.com/blog/enhance-robot-learning-with-synthetic-trajectory-data-generated-by-world-foundation-models/},
  urldate = {2026-11-28}
}

@misc{robotdataCuration2025,
  author = {{RobotData}},
  title = {One-click Robot Data Curation for Higher Quality Datasets},
  howpublished = {Hugging Face Community Article},
  year = {2025},
  month = oct,
  note = {17 October. Author-contributed article.},
  url = {https://huggingface.co/blog/robotdata/score-lerobot-episodes},
  urldate = {2026-11-28}
}

@misc{robotdataScoreCode,
  author = {{RoboticsData}},
  title = {{LeRobot} Episode Scoring Toolkit},
  howpublished = {Project README, score\_lerobot\_episodes},
  note = {Undated README; the project is linked from the author's October 2025 article.},
  url = {https://github.com/RoboticsData/score_lerobot_episodes},
  urldate = {2026-11-28}
}

@inproceedings{chenRobodm2025,
  author = {Chen, Kaiyuan and Fu, Letian and Huang, David and Zhang, Yanxiang and Chen, Lawrence Yunliang and Huang, Huang and Hari, Kush and Balakrishna, Ashwin and Xiao, Ted and Sanketi, Pannag R. and Kubiatowicz, John and Goldberg, Ken},
  title = {{Robo-DM}: Data Management for Large Robot Datasets},
  booktitle = {2025 IEEE International Conference on Robotics and Automation (ICRA)},
  year = {2025},
  month = may,
  pages = {83--89},
  doi = {10.1109/ICRA55743.2025.11128693},
  eprint = {2505.15558},
  archivePrefix = {arXiv},
  url = {https://autolab.berkeley.edu/assets/publications/media/2025_ICRA_DataLoader_final_v3.pdf},
  urldate = {2026-11-28}
}

@misc{luTangSurvey2025,
  author = {Lu, Yihao and Tang, Hao},
  title = {Multimodal Data Storage and Retrieval for Embodied {AI}: A Survey},
  year = {2025},
  month = aug,
  eprint = {2508.13901},
  archivePrefix = {arXiv},
  doi = {10.48550/arXiv.2508.13901},
  url = {https://arxiv.org/html/2508.13901v1},
  urldate = {2026-11-28}
}

@misc{fanSafeVLABench2026,
  author = {Fan, Jialiang and Xu, Weizhe and Wang, Zijun and Sokolsky, Oleg and Lee, Insup and Kong, Fanxin},
  title = {{SafeVLA-Bench}: A Benchmark for the Success-Safety Gap in Vision-Language-Action Models},
  year = {2026},
  month = oct,
  eprint = {2606.00773},
  archivePrefix = {arXiv},
  doi = {10.48550/arXiv.2606.00773},
  note = {Version 3, 2 October 2026; first submitted 30 May 2026.},
  url = {https://arxiv.org/html/2606.00773v3},
  urldate = {2026-11-28}
}

@inproceedings{cuiLiberoSafety2026,
  author = {Cui, Rongxu and Zhang, Zongzheng and Pang, Jingrui and Chi, Haohan and Guo, Jinbang and Zhang, Saining and Xie, Shaoxuan and Jin, Xin and Mu, Yao and Yang, Jiaolong and Yao, Guocai and Zhan, Xianyuan and Zhang, Ya-Qin and Zhao, Hao},
  title = {{LIBERO-Safety}: A Comprehensive Benchmark for Physical and Semantic Safety in Vision-Language-Action Models},
  booktitle = {Computer Vision -- ECCV 2026},
  series = {Lecture Notes in Computer Science},
  volume = {17029},
  pages = {512--530},
  year = {2026},
  month = sep,
  doi = {10.1007/978-3-032-37627-5_28},
  eprint = {2606.23686},
  archivePrefix = {arXiv},
  note = {Springer online 10 September; arXiv v2 (26 June) used for appendix details.},
  url = {https://link.springer.com/chapter/10.1007/978-3-032-37627-5_28},
  urldate = {2026-11-28}
}

@misc{rerunCatalog,
  author = {{Rerun}},
  title = {Query data out of {Rerun}},
  howpublished = {Rerun Catalog documentation},
  note = {Living documentation; publication date not stated.},
  url = {https://rerun.io/docs/query-and-transform/catalog/get-data-out},
  urldate = {2026-11-28}
}

@misc{westRerun2026,
  author = {West, Nikolaus},
  title = {A new data layer for robot learning},
  howpublished = {Rerun},
  year = {2026},
  month = may,
  note = {SDK 0.32 release announcement.},
  url = {https://rerun.io/blog/data-layer-for-robot-learning},
  urldate = {2026-11-28}
}

@misc{daftLerobot,
  author = {{Daft}},
  title = {{LeRobot} datasets with {Daft}},
  howpublished = {Daft stable documentation},
  note = {Undated guide. HTTP Last-Modified: 11 September 2026.},
  url = {https://docs.daft.ai/en/stable/datasets/lerobot/},
  urldate = {2026-11-28}
}

@misc{daftMotionTrim,
  author = {{Daft}},
  title = {Motion Trimming for Physical {AI}},
  howpublished = {Daft stable documentation},
  note = {Undated example. HTTP Last-Modified: 11 September 2026.},
  url = {https://docs.daft.ai/en/stable/examples/motion-trimming-physical-ai/},
  urldate = {2026-11-28}
}

@article{wuSketchQLDemo2024,
  author = {Wu, Renzhi and Chunduri, Pramod and Shah, Dristi J and Aravind, Ashmitha Julius and Payani, Ali and Chu, Xu and Arulraj, Joy and Rong, Kexin},
  title = {{SketchQL} Demonstration: Zero-shot Video Moment Querying with Sketches},
  journal = {Proceedings of the VLDB Endowment},
  volume = {17},
  number = {12},
  pages = {4429--4432},
  year = {2024},
  month = aug,
  doi = {10.14778/3685800.3685892},
  eprint = {2405.18334},
  archivePrefix = {arXiv},
  url = {https://www.vldb.org/pvldb/vol17/p4429-wu.pdf},
  urldate = {2026-11-28}
}

@article{wuSketchQLResearch2024,
  author = {Wu, Renzhi and Chunduri, Pramod and Payani, Ali and Chu, Xu and Arulraj, Joy and Rong, Kexin},
  title = {{SketchQL}: Video Moment Querying with a Visual Query Interface},
  journal = {Proceedings of the ACM on Management of Data},
  volume = {2},
  number = {4},
  articleno = {204},
  numpages = {27},
  year = {2024},
  month = sep,
  doi = {10.1145/3677140},
  note = {Presented at SIGMOD 2025.},
  url = {https://kexinrong.github.io/papers/sketchql-sigmod25.pdf},
  urldate = {2026-11-28}
}

@misc{openvlaSchema2024,
  author = {{OpenVLA}},
  title = {Modified {LIBERO RLDS}: Spatial no-noops 1.0.0 feature schema},
  howpublished = {Hugging Face dataset, features.json},
  year = {2024},
  month = sep,
  note = {Dataset commit a7c9ae18499b6eea8a32f78a9302327b752b1b5f, 5 September.},
  url = {https://huggingface.co/datasets/openvla/modified_libero_rlds/resolve/a7c9ae18499b6eea8a32f78a9302327b752b1b5f/libero_spatial_no_noops/1.0.0/features.json},
  urldate = {2026-11-28}
}

@misc{openvlaReplay2024,
  author = {{OpenVLA project (moojink)}},
  title = {Add script to regenerate {LIBERO} datasets},
  howpublished = {OpenVLA source repository},
  year = {2024},
  month = sep,
  note = {Commit 0ebc5e333ee7a916813bf50db240f1af7ba1d295, 17 September.},
  url = {https://github.com/openvla/openvla/blob/0ebc5e333ee7a916813bf50db240f1af7ba1d295/experiments/robot/libero/regenerate_libero_dataset.py},
  urldate = {2026-11-28}
}

@misc{dasfaaDemoCfp,
  author = {{DASFAA 2027 Organizing Committee}},
  title = {Call for Demo Papers},
  howpublished = {32nd International Conference on Database Systems for Advanced Applications},
  note = {Call for the 2027 conference. Page publication date not stated.},
  url = {https://dasfaa2027.github.io/CallforDemos/list.htm},
  urldate = {2026-11-28}
}
```

[i1]: https://committee.iso.org/standard/73933.html
[i1v]: https://webstore.ansi.org/preview-pages/ISO/preview_ISO%2B10218-1-2025.pdf
[i2]: https://committee.iso.org/standard/73934.html
[i2v]: https://webstore.ansi.org/preview-pages/ISO/preview_ISO%2B10218-2-2025.pdf
[oldiso]: https://webstore.ansi.org/preview-pages/ISO/preview_ISO%2B10218-2-2011.pdf
[risk]: https://webstore.ansi.org/preview-pages/ISO/preview_ISO%2B12100-2010.pdf
[riskiso]: https://committee.iso.org/standard/51528.html
[ts]: https://committee.iso.org/standard/62996.html
[abbbook]: https://library.e.abb.com/public/cc3aba0cf25c4bd2954219f911b0cda8/cobots-abb-ebook-safety-standards-ISO%20FINAL.pdf
[abbletter]: https://search.abb.com/library/Download.aspx?DocumentID=9AKK108472A8733&LanguageCode=en&DocumentPartId=&Action=Launch
[lance]: https://www.lancedb.com/blog/china-merchants-lancedb-story
[lancedate]: https://www.lancedb.com/blog?04617ae7_page=2
[lerobot]: https://huggingface.co/blog/lerobot-datasets-v3
[cosmos]: https://docs.nvidia.com/cosmos-curator-lha/current/curation_parameters.html
[dreams]: https://developer.nvidia.com/blog/enhance-robot-learning-with-synthetic-trajectory-data-generated-by-world-foundation-models/
[score]: https://huggingface.co/blog/robotdata/score-lerobot-episodes
[scorecode]: https://github.com/RoboticsData/score_lerobot_episodes
[robo]: https://arxiv.org/html/2505.15558v1
[robopdf]: https://autolab.berkeley.edu/assets/publications/media/2025_ICRA_DataLoader_final_v3.pdf
[robodoi]: https://doi.org/10.1109/ICRA55743.2025.11128693
[survey]: https://arxiv.org/html/2508.13901v1
[safe]: https://arxiv.org/html/2606.00773v3
[safemeta]: https://arxiv.org/abs/2606.00773v3
[libsafe]: https://arxiv.org/html/2606.23686v2
[eccv]: https://link.springer.com/chapter/10.1007/978-3-032-37627-5_28
[rerun]: https://rerun.io/docs/query-and-transform/catalog/get-data-out
[rerunblog]: https://rerun.io/blog/data-layer-for-robot-learning
[daft]: https://docs.daft.ai/en/stable/datasets/lerobot/
[dafttrim]: https://docs.daft.ai/en/stable/examples/motion-trimming-physical-ai/
[sketchd]: https://www.vldb.org/pvldb/vol17/p4429-wu.pdf
[sketcha]: https://arxiv.org/abs/2405.18334v3
[sketchr]: https://kexinrong.github.io/papers/sketchql-sigmod25.pdf
[sigmod]: https://sigmodconf.hosting.acm.org/2025/program_full_detail.shtml
[vldb]: https://www.vldb.org/2024/?program-schedule
[schema]: https://huggingface.co/datasets/openvla/modified_libero_rlds/resolve/a7c9ae18499b6eea8a32f78a9302327b752b1b5f/libero_spatial_no_noops/1.0.0/features.json
[dsdate]: https://huggingface.co/datasets/openvla/modified_libero_rlds/commits/main
[replay]: https://github.com/openvla/openvla/blob/0ebc5e333ee7a916813bf50db240f1af7ba1d295/experiments/robot/libero/regenerate_libero_dataset.py
[replaydate]: https://github.com/openvla/openvla/commits/main/experiments/robot/libero/regenerate_libero_dataset.py
[cfp]: https://dasfaa2027.github.io/CallforDemos/list.htm
