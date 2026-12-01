# 具身智能数据管理中还有哪些问题没有解决

- **核验截至 2026-11-30。** 从可复查的失败、受控对照和公开的能力边界出发，保留 **13 项部分解决的问题**，淘汰 12 个过宽或过时的命题。最有区分度的发现是，修复采集软件不会自动修复已发布数据，验证画面不能代替验证对应动作，评测集和模拟器的版本也会改变一条失败记录的归属。 [出处 59][r-redobug] · [出处 14][r-rocur] · [出处 24][r-mull] · [出处 27][r-simguard]
- **取样方法。** 以上一轮的 [现有解法调查](02_existing_solutions_survey.md) 作反例库。本轮按采集、存档、再解释、训练消费和评测的实际故障追查。索引收录 84 项一手记录，包括论文/作者报告、工业工程材料、社区 Issue/PR、监管通报、规范及数据卡。同一事件的 Issue 和补丁分列，索引项数不代表独立实验数。重点看 2025 年至 2026 年 11 月，保留能判定旧问题已解决的早期首发记录。
- **检索与取舍。** 检索词包含 `GOP random frame / byte range / bag split`、`extrinsic calibration / real hardware timestamps / cross-embodiment negative transfer`、`intervention recovery / replay resume / priority`、`missing UDF / cross-modal join`、`consent withdrawal / demonstration unlearning`、`action-verified synthetic / simulator artifact / evaluation starts`。通过 arXiv 版本页、会议/期刊或作者全文核实验，回到上游 Issue、PR、版本发布和公开数据卡查现状。厂商宣称、用户复现、监管实查分别记账。
- **如何读证据。** 第 1 部分各档案的第三节记录原作者报告的事实，第五至七节是据此提出的研究判断和可测问题。相同标题的版本用日期区分。无独立发布日期的滚动文档在第 4 部分注明对应发布和本次核验月。单设备故障只证明该条件下可能发生。本轮未部署平台或重跑实验，未将检索不到产品功能当作全行业空白。

## 第一部分　核心未解决或未完全解决问题的证据档案

### 01　随机窗口取得到，代价仍取决于视频里真正需要解码多少帧

#### 1. 问题精准命名与一句话大白话解释

- 训练只要某个时刻的两张图，文件索引能找到它们。解码器有时还得把两段视频各自前面的一串帧算一遍。连续回放的快慢回答不了这个问题。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 范围限于同一存储面对打乱单帧、相邻训练窗口和顺序回放三种负载时的布局选择。

#### 3. 一手客观依据（2024–2026）

- **Kaiyuan Chen 等，2025-05，ICRA 2025。**《Robo-DM: Data Management For Large Robot Datasets》。已核全文，数据格式、压缩与解码实验。作者在三个 OXE 数据集用 200 批测整条轨迹并发读取，相对当时 LeRobot 分别为 33、20、5 倍。论文同时指出整轨占用内存大，若每条轨迹只取一帧，其缓存策略可能更慢。 [原文][r-robodm]
- **China Merchants Lion Rock AI Lab，发表于 LanceDB，2026-07 月报收录，2026-08-07 已公开可核，现行页结构化日期为 2026-11-20，原始首发日未确认。**《Rebuilding the Data Foundation for Embodied AI with Lance: From Long Videos to Random-Access-Friendly Multimodal Samples》。客户工程复盘，Part 03 自测，数据集为 xvla-soft-fold。同一 xvla-soft-fold 客户实验中，关键帧间隔 GOP 为 4、8、16、128 时，单帧随机吞吐分别是 683、453、258、37 帧/秒。GOP 8 相较逐帧 JPEG 省约 42% 字节。在单样本对单样本的另一对照中是 81 对 48 毫秒。批处理比不能代替单样本比。 官方月报说明该客户还联合读取 100 Hz 机械臂状态及多相机视频。 [原文][r-lance]
- **Hugging Face LeRobot 团队，2026-11-05。**《LeRobot v0.7.0: From Terabytes to Prompting Robots》。官方发布文，流式加载、按 epoch 覆盖与恢复。已支持从远程 MP4 按范围取数据、每轮遍历所有帧、训练加载器恢复及 Lance 后端。公告的四 worker 自测吞吐增益为 2.1–2.5 倍，比较对象是该公告中的加载器，不能拿去除上一项的延迟。 [原文][r-v7]

#### 4. 前人已经解决了哪些部分（时间线）

- 2022-02，MCAP 能用时间/主题定位压缩块与消息。2025-05，Robo-DM 进一步复用解码缓存。 [出处 45][r-mcap] · [出处 73][r-mcapsp] · [出处 06][r-robodm]
- 2025-09，LeRobot v3 共用大分片并保存每幕偏移。2026-05 至 11 月，Rerun 统一读数据接口，Lance 的客户公开 GOP 曲线，LeRobot 原生上线范围读取。 [出处 42][r-v3] · [出处 48][r-rerun] · [出处 44][r-lance] · [出处 83][r-lancemonth] · [出处 43][r-v7]

#### 5. 到底还有什么没有解决

- 尚难在未知采样器下预选一个布局。独立样本、同幕重叠窗口和跨相机不同步关键帧，能复用的字节与解码工作量不同。换取更短 GOP 还会增加存储。
- 真实选型需分别记录网络字节、有效帧、额外解码帧、缓存峰值与尾延迟。上述材料没有对同一份 1 kHz 触觉、点云、多路高清视频和边云网络做统一对比，不能据此给行业吞吐下限。

#### 6. 数据库视角拆解

- 面向实际采样分布的物理布局与代价估计。可固定视频内容、相同窗口 ID、输出像素和并发，把索引定位、对象存储请求、解码与复制分别计时。

#### 7. 研究体量评估

- 底层长文更合适。四页可以演示同一窗口的解码放大与缓存命中，但不能用一次工作负载选出通用最优 GOP。

### 02　录制跨过重试或分片边界时，哪些历史轨迹曾被静默写错

#### 1. 问题精准命名与一句话大白话解释

- 机器人重录了一次，动作表换成了新的一次，视频却还留着旧的一段。文件都能打开，训练拿到的图和动作已经对不上。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[其他领域（如自动驾驶/传统数据库）有成熟解法，但具身场景尚未迁移打通]。
- 传统数据库已能用事务、WAL 和恢复机制隔离不完整的写入。这里的断层特指一些机器人采集链中，数据库之外的暂存视频、分片和 episode 元数据不受同一提交协议管理。 [出处 84][r-ducktx]

#### 3. 一手客观依据（2024–2026）

- **nevertmr，Hugging Face LeRobot，2026-07-22 提交。**《clear_episode_buffer() does not delete video staging frames, so discarded takes get encoded into the re-recorded episode's video (#4109)》。GitHub Issue，现场样本、旧库计数及修后复测。报告人核对自己的 SO-101 旧库。16 个数据集的 664 条里，225 条混入作废重录片段，累计 1,633 秒。可查样本第 55 条记录 8.4 秒，对应视频窗口 253.3 秒，这是该用户旧库的比例。 [原文][r-redobug]
- **MihaiAnca13 等，Hugging Face LeRobot，2026-05-27 提案，07-27 合并。**《fix(datasets): clear video frame staging on episode reset (#3683)》。GitHub 已合并 PR，修复录制端。5 月先有修复提案，7 月 22 日用户发表现场证据，7 月 27 日合并清理暂存视频帧的改动。用户复测生产端通过。合并动作没有替已经发布的 664 条归档重新编码。 [原文][r-redofix]
- **RMichaelSwan，ros2/rosbag2，MichaelOrlov 回应，2025-07-31，核验时 Open。**《Bag recorder sometimes loses/skips data on bag split (#2108)》。GitHub Issue，现场使用者报告与维护者诊断意见。Jazzy 0.26.6 + MCAP + 外置盘，一名用户报告约 24 小时现场录制中，每次约 4.7 GB 分包会缺约一分钟，现场没有告警。维护者推测传输或消费跟不上，根因与发生率未经独立确认。 [原文][r-rosissue]
- **yanghua，Hugging Face LeRobot，2026-09-18 提交，核验时 Open。**《feat(datasets): add storage-format-aware writer routing and a native Lance write backend (#4665)》。GitHub 设计议题，基于提案指定版本的跨表一致性分析。提案对所检查提交指出，帧、视频、元数据的独立写入，以及删幕后对偏移、统计和划分的重建，都超出单表删除标记的能力。基线、议题状态与已合并的原生读路径须分开看。 [原文][r-writer]

#### 4. 前人已经解决了哪些部分（时间线）

- 2023-02，Foxglove 已能在边缘先存后传。2024-10，DuckDB 已公开说明其表内事务与恢复。2025-06，ROS 2 rolling 已合并丢消息统计回调，7 月的报告针对 Jazzy。2025-10，MCAP 单独修过 recover 的统计记录写错，同用户 11 月复测另报 attachment index 错误。 [出处 46][r-edge] · [出处 57][r-rosfix] · [出处 56][r-rosissue] · [出处 61][r-mcissue] · [出处 62][r-mcfix]
- 2026-07，LeRobot 修复重录时的视频暂存。8 月合并 Lance 读取，9 月社区仍在拆解写入协议。11 月 Foxlet 把自管云端慢网的单请求超时从 30 秒提高到 600 秒。 [出处 60][r-redofix] · [出处 63][r-reader] · [出处 64][r-writer] · [出处 47][r-foxlet]

#### 5. 到底还有什么没有解决

- 历史文件往往只剩动作行和已封装视频。时长异常可以确定，两个等长但内容不同的 take 则可能避开时长校验。需要原始计数器、尝试 ID、视觉/关节交叉证据，才能界定可靠片段或明确标未知。
- 对象上传成功只能证明已存字节到达云端。ROS 记录端已丢的采样和互联网中断后仍在本地的字节，要有不同状态与补救办法。上面的两次故障没有共同的已证实根因。

#### 6. 数据库视角拆解

- 一次录制尝试对应的多对象提交、发布版本与事后完整性审计。可测指标是已知坏段命中、正常段误报、最后可确认时间点，以及修复前后受影响的派生版本。

#### 7. 研究体量评估

- 全栈事务协议属长文。四页 Demo 可取旧、新两版有来源的录制，定位何时开始不同步、展示双模态证据、标明该旧文件能修复还是只能隔离。

### 03　同一个时间和空间条件，究竟对哪些传感器、哪些时段成立

#### 1. 问题精准命名与一句话大白话解释

- “夹爪过了这条线时力有多大”需要可靠的相机位置、采样时间和力信号。播放器里两路正好排在同一行，证据仍可能差两帧或一套旧标定。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 不同系统已能标定、保存时钟、估计偏移。空白落在对归档中每条条件给出适用时段、误差与缺失覆盖。

#### 3. 一手客观依据（2024–2026）

- **Alexander Khazatsky 等，2024-03 首发，2025-04-22 v2。**《DROID: A Large-Scale In-The-Wild Robot Manipulation Dataset》。已核全文附录 G 与作者发布的标定文件说明。初版部分外参有噪声，v2 附录 G 事后用机械臂重投影检查轨迹，抽五帧算平均 IoU。作者发布包按文件给出约 3.6 万条至少一台相机到基座的改进参数，约 2.4 万条双相机都有基座参数。集合重叠、分母不同，不相加。 [原文][r-droid]
- **Geonhyup Lee 等，2025-09。**《ManipForce: Force-Guided Policy Learning with Frequency-Aware Representation for Contact-Rich Manipulation》。已核全文，§III、§IV-D 图 8。Franka 齿轮装配每个设置 20 次，双 RGB/腕姿 30 Hz，六轴力矩传感器最高 200 Hz。对相同任务改力流采样频率，30→200 Hz 的成功由 8/20 到 19/20。六任务的有无力觉对照是另一项实验。 [原文][r-force]
- **HariKrishnan06082k，Hugging Face LeRobot，CarolinePascal 回应，2026-05-05 提交，06-22 关闭。**《IndexError in decode_video_frames_torchcodec when using real hardware timestamps (frame index out of bounds) (#3513)》。GitHub Issue，维护者解释同步快照约定后关闭。使用者把硬件时间直接写入 LeRobot 的同步快照字段导致越界。维护者说明该格式使用 frame_index/fps，6 月关闭。本例直接展示了设备采集时钟和训练步号的语义差异。 [原文][r-timing]
- **Amber Xie 等，2026-10-23。**《DexPort: A Hand-Held Skill Interface for Dexterous Hand Data Collection》。已核全文，附录 Recording and Synchronization。WuJi 手的固件以 1 kHz 插值，公开采集循环只有 30 Hz。作者因采集/部署使用相同循环而未测流间延迟，亦未事后对时。不能把 1 kHz 解释为公开逐毫秒观测。 [原文][r-dexport]

#### 4. 前人已经解决了哪些部分（时间线）

- 2023–2024，OXE 提供通用结构，动作字段仍可表示绝对位置、增量或速度。2024-02，UMI 显式测量装置延迟。其投掷实验中同一策略补偿前后，指定箱投中数从 69/120 到 105/120，分母是投掷物体。 [出处 02][r-oxe] · [出处 72][r-oxerepo] · [出处 03][r-umi]
- 2024-03 的 DROID 到 2025-04 主动补标定，2025-09 ManipForce 量化真实的降采样后果。2026 年的 LeRobot 讨论和 DexPort 采集协议说明跨栈仍有多种合法时基。 [出处 34][r-droid] · [出处 69][r-droidrelease] · [出处 10][r-force] · [出处 58][r-timing] · [出处 35][r-dexport]

#### 5. 到底还有什么没有解决

- 采集时刻、到达时刻、控制命令时刻及视频显示时间须分开。将上一次标定沿用到传感器移动以后、将插值当测量，都会改变结果，没有标定变更日志时无法从文件名恢复有效区间。
- 归档应能回答某段有哪些可用流、单位/参考系/标定版本和时钟误差范围。若两种合理对齐都能解释一次夹爪过冲，现有证据不足以把原因归到遥操作员。

#### 6. 数据库视角拆解

- 时间有效的坐标变换、异步区间连接、重采样与缺失语义。公平对照可固定原始记录和几何条件，只换标定表/同步容差，同时报告命中、不确定和失去资格的数目。

#### 7. 研究体量评估

- 跨硬件自动标定与不确定性传播适合长文。有明确源时钟和两版外参的数据，可切成同一条件为何改变命中的四页交互 Demo。

### 04　人手、机器人和不同本体之间，哪些动作成分确实可迁移

#### 1. 问题精准命名与一句话大白话解释

- 人把杯子放进篮筐，看得见动作目的。手腕轨迹、每根手指的动作、夹持力和机器人的可达姿态，各有不同的证据。

#### 2. 解决程度与空白定性

- **解决程度**　[仅解决浅层，核心仍卡脖子]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 已有成对采集与行为对齐。对任意单目人类视频推导目标机器人的唯一可执行动作，会遇到缺少深度、接触和本体约束的可辨识性限制。

#### 3. 一手客观依据（2024–2026）

- **Ryan Hoque 等，2025-05 首发，2026-03 v3。**《EgoDex: Learning Dexterous Manipulation from Large-Scale Egocentric Video》。已核全文，采集硬件与数据字段。829 小时第一视角视频配有采集当时从多校准相机和 SLAM 得到的三维手和手指跟踪。这条路线明确区分了有仪器标签的视频，与普通档案单目的事后估计。 [原文][r-egodex]
- **Ye Wang、Sipeng Zheng 等，2026-02-10。**《Rethinking Visual-Language-Action Model Scaling: Alignment, Mixture, and Regularization》。已核全文，§IV 和表 III/IV 的跨本体累积混入。在固定末端相对动作表示的累积配方中，从 OXE 加入其他真机的末端轨迹，冻结 VLM 的 LIBERO 平均成功率从 77.3% 到 73.8%，RoboCasa 从 54.7% 到 48.8%。新增来源与样本构成同时变，这是实采跨本体训练、仿真下游评测的负例。 [原文][r-mixrig]
- **Yi Yang 等，2026-06-04。**《World-Language-Action Model for Unified World Modeling, Language Reasoning, and Action Synthesis》。已核全文，附录 D 表 6。WLA-0 附录 D 表 6，在五个未见 RoboTwin 任务，每任务增加 100 条实拍人类视频，五任务 Clean/Rand 平均从 13.0%/11.6% 变成 7.8%/7.8%。有个别任务受益，该结果只描述这套训练配方。 [原文][r-wla]
- **Zeyi Liu、Shuran Song（Stanford），2026-11-06。**《BATCH: Behavior Alignment for Cross-Embodiment Learning from Humans》。已核全文，两项真机评测与局限节。作者显式对齐行为的阶段与时长。两项真实操作分别评 20 次（容器任务进度分）和 30 次（杯放托碟成功计数）。不同操作顺序仍是作者标出的限制。 [原文][r-batch]
- **Puzhen Yuan 等，2026-11-23。**《EgoStudy: How Does Scaling Egocentric Data Affect VLA and WAM Pretraining?》。已核全文，固定机器人期望曝光与训练预算对照。在固定机器人样本期望暴露量和优化预算下，将可选人类池由 1% 扩至 100%。RoboCasa-GR1 的 24 项任务各评 10 次，VLA 38.3%→43.8%，WAM 39.6%→45.4%。手腕平移改善，腕旋转和指姿未显示一致趋势。 [原文][r-egost]

#### 4. 前人已经解决了哪些部分（时间线）

- 2023 年 OXE 把多个机器人接入共同表示，2024 年 Re-Mix 开始按来源估计适合策略的数据配比。容器统一与如何混样是前后两步。 [出处 02][r-oxe] · [出处 04][r-remix]
- 2025 年有原生三维手标签。2026-02 的跨真机来源负例、6 月的人类视频负例，与 11 月 BATCH 及 EgoStudy 的正向结果并存。数据、任务、本体和预算不同，不可排成算法优劣榜。 [出处 07][r-egodex] · [出处 79][r-mixrig] · [出处 17][r-wla] · [出处 29][r-batch] · [出处 36][r-egost]

#### 5. 到底还有什么没有解决

- 片段的动作标签可能来自仪器、逆模型或人工推断，同一“平移可用”的片段，其接触力和手指朝向可能都不可用。跨本体迁移需知道执行空间、左右手映射、标定和能实现的操作阶段。
- 要识别跨机器人混训的负迁移，至少要对齐每本体源样本数、实际曝光、任务及目标评测初态。WLA 的负例是人类到机器人，不能当作任意两台真机混训都会退步的证据。

#### 6. 数据库视角拆解

- 分量级动作语义、观测来源及训练可用性标注，可按任务/本体/分量选数据。物理动作有多解时，数据库可保存候选映射与置信范围，无法补出没有观测的真值。

#### 7. 研究体量评估

- 一般化人机动作恢复和负迁移预测属于底层研究。只有已知真值与对齐样本时，才适合切一小段演示两种动作映射的覆盖差。

### 05　“这条示范值不值得学”随策略、评测方式和实际采样次数改变

#### 1. 问题精准命名与一句话大白话解释

- 同一条短轨迹可能示范得很熟练，也可能跳过了新策略最不会的过程。按条数删掉四分之一，还会顺带改变训练看见每一帧的次数。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 现有估计器可用于排序，有跨架构成功案例。剩余问题是分数的适用范围、因果解释以及比较时的预算。

#### 3. 一手客观依据（2024–2026）

- **Joey Hejna 等，2025-02 首发。**《Robot Data Curation with Mutual Information Estimators》。核对作者摘要与版本记录。DemInf 用状态与动作的互信息估计示范效用，并在策略与实际任务中检验。它提供了训练前可计算的指标，指标目标是模仿学习效用。 [原文][r-deminf]
- **Christopher Agia 等，2025-06 首发，2025-09 v2。**《CUPID: Curating Data your Robot Loves with Influence Functions》。已核全文，效用目标与跨架构实验。CUPID 以目标策略的闭环表现定义示范影响，还验证了筛选结果在两项任务上从 Diffusion Policy 迁移至 π₀。Franka TuckBox 中原始微调 9/25，按 CUPID 过滤后 16/25，替换为 CUPID-Quality 的组合为 5/25。 [原文][r-cupid]
- **Jiuyi Xu、Meida Chen、Yang Ye、Yangming Shi，2026-10-28，CoRL 2026 Workshop 论文。**《CuraEval: Evaluating Demonstration Curation on Mixed-Skill Robot Data》。已核全文，§4.5、§5，三个种子和三个评测条件的联合变化。robomimic square、Diffusion Policy、同一组三个训练种子，取较短的 75% 示范。第一套口径下均值为 86.7% 对全量 76.7%，同时改为末检查点、200 次 rollout 和共同评测种子后为 79.5% 对 80.5%，差值区间含零。这里无法把翻转单独归因于某一改动。 [原文][r-cura]

#### 4. 前人已经解决了哪些部分（时间线）

- 2024 年 Re-Mix 已按域学习数据混合权重。2025 年 DemInf 在训练前估值，CUPID 又把任务、策略和成功结果纳入打分。 [出处 04][r-remix] · [出处 08][r-deminf] · [出处 09][r-cupid]
- 2026-10，CuraEval 报告了评价协议变化后的排序变化，并指出同条数未必同转移数、同更新次数会让小池获得更多重复曝光。 [出处 25][r-cura]

#### 5. 到底还有什么没有解决

- 光滑、慢速或短时是可测性质。只有回放或控制对照才能区分熟练动作、过冲、特意绕障和必要的恢复。将一种运动特征直接当低质量会系统漏掉有用长尾。 CUPID 的 TuckBox 共有 120 条示范，80 条看起来更平滑的推入、40 条先搬后放，测试时不易从画面察觉的质量分布变化让推入策略失效。
- 跨策略能否复用质量分，应同时保存策略检查点、示范子集、实际转移数/曝光、评测种子、检查点选择及不确定度。若只留下一个 quality 列，就无法判断谁在什么目标上受益。

#### 6. 数据库视角拆解

- 把质量分视为带训练及评测条件的派生值，支持同一清单在固定转移预算、固定更新预算下的对照查询。数据库能复核条件，对新策略的真实性能仍需实验。

#### 7. 研究体量评估

- 可迁移效用的预测和公平基准适合长文。四页版可复用已公布的对照，显示为什么换一个合法的评测选项会改变“保留哪些”，并保留两套分母。

### 06　发生过的失败、谁介入以及哪一段可用于恢复，常被压成一个标签

#### 1. 问题精准命名与一句话大白话解释

- 一次失败有三段可能很有价值的内容：策略先走偏，人接管，最后把局面救回来。只保存整幕成功与否，会丢掉谁在控制和哪些数据应给哪种学习器。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 已经有失败库、分段算法和按帧控制来源的训练系统。还缺的是跨采集协议可解释的类比、未介入分母和每段的使用资格。

#### 3. 一手客观依据（2024–2026）

- **Jianlan Luo、Charles Xu、Jeffrey Wu、Sergey Levine，2024-10 首发，2025-08 Science Robotics。**《Precise and Dexterous Robotic Manipulation via Human-in-the-Loop Reinforcement Learning》。已核作者全文，图 2、双经验池和接管来源。HIL-SERL 先用 20–30 条示范初始化。接管帧进示范池和 RL 池，自主帧只进后者，训练两池等量抽样。报告的接管步占比与训练抽到人控帧的概率有不同分母。 [原文][r-hil]
- **Shaopeng Zhai 等，2026-07，v2 为 07-15。**《HELP: Human-Efficient Large-Scale Robot Post-Training with Rollout Segmentation》。已核全文，VLAC-CUT 与选择性人审。VLAC-CUT 已区分进展、停滞、诱发失败及恢复，人只复核部分片段。作者的系统实验包含两名监督者管理 12 台机器人，该配置未给出任意数据集所有恢复帧的召回保证。 [原文][r-help]
- **Lars Ankile 等，2026-10-05。**《Mulligan: Performance-Guided Data Collection for Efficient On-Robot Learning》。已核全文，附录 E 的帧来源、初态泄漏与更正。逐帧保留 human/policy 与接管标志，逐幕保留结局。actor 学成功幕的人控帧，critic 可消费自主失败。人工接管本身已经是可用于检索及分流的字段。 [原文][r-mull]
- **Praveen Selvaraj、Lorenzo Uttini、Ville Kuosmanen，2026-11-02 首发，2026-11-19 v2。**《Rollout then Recycle: 3,718 Labelled Real-Robot Episodes from Benchmarking 7 Policies on 12 Tasks》。已核全文，ArmnetBench v0.1 标签及分母。SO-101 的 12 项桌面任务、7 个策略共 3,718 条。600 条是遥操作示范，3,118 条策略 rollout 中，724 成功、106 次优、2,288 失败。73.4% 的分母是 rollout。这一数据集已可用于找失败。 [原文][r-roll]

#### 4. 前人已经解决了哪些部分（时间线）

- 2024-10 有 HIL-SERL 双池策略。2025-11，Physical Intelligence 的 RECAP 明确把人工纠正当作正优势的建模假设。 [出处 37][r-hil] · [出处 38][r-pi]
- 2026-04，智元公开说明此次商用/服务场景数据保留并标注错误恢复轨迹。7 月 HELP 做幕内切分，10 月 Mulligan 公开分角色消费，11 月 ArmnetBench 发布各策略按任务共用 50 条示范的成功/次优/失败集合。 [出处 82][r-agibot] · [出处 20][r-help] · [出处 24][r-mull] · [出处 28][r-roll]

#### 5. 到底还有什么没有解决

- “没有人接管”可能是动作没出错，也可能是当时没人看，“接管了”也不提供不接管的反事实结局。跨场站比较应提供可干预时长、操作者可用性、任务难度及自主暴露量，缺一项就注明分母不可比。
- 失败触发、开始接管、回到可操作状态、任务纠正可能是不同界点。窗口跨界时混有两种动作来源，去重不能消掉真实恢复，重复入两个池也不能被当成两次独立事件。

#### 6. 数据库视角拆解

- 带来源的区间索引与按用途的多对多关系，将一段的事件标签、控制者、可供 actor/critic 的帧、抽样次数分别建模。查询应能从“值得找”回到原始帧。

#### 7. 研究体量评估

- 四页 Demo 可用有控制源和结果标签的公开轨迹，交互比较只取成功、保留恢复、为价值网络保留失败三份清单。证明某套干预策略更优需另做长文级对照。

### 07　临时发现的新特征如何变成查询条件，同时保留精确时空条件的含义

#### 1. 问题精准命名与一句话大白话解释

- “看起来在滑、又在这个时间窗穿过区域”前半句需要模型判断，后半句有精确边界。先用便宜模型筛掉一批可以省时，也可能把真正穿过区域的片段漏掉。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 视频数据库已经支持生成谓词、近似跨模态连接和缓存证据，精确子轨迹搜索也有成熟算法。余项是联合查询在缺特征、缺覆盖时如何兑现具体的返回承诺。

#### 3. 一手客观依据（2024–2026）

- **Enhao Zhang 等，2024-08 首发，2025-02 技术报告 v2，SIGMOD 2025。**《Self-Enhancing Video Data Management System for Compositional Events with Large Language Models [Technical Report]》。已核全文，§6.1、§8。30 条查询各做三次，遮去 0–3 个 UDF。对 CLEVRER 初次物化新 UDF 需数分钟处理 14 小时视频，复用后开销降低。在简化 CLEVRER 的另一实验中，对真值 DSL 抽帧 8 倍，F1 已降到 0.51。 [原文][r-vocal]
- **Sultan Muratbek 等，2026-09-04。**《Concord: A Video Relational Algebra for Cross-Modal Query Optimization》。已核全文，§4–5，近似重写的召回与代价。在两段各五秒的公路视频中，18 辆人工裁决跨镜车辆，Detect–Track–Join 将 F1 从 0.364 提至 0.813，论文直接把这种重写定义为近似，并把候选召回与保留时长分别度量。 [原文][r-concord]
- **Jiangneng Li、Jie Wang、Ziqi Yin、Zheng Wang、Gao Cong，2026-11-25。**《EMMA: Efficient and Effective Cooperative Multi-Modal Analytics over Embodied AI Data》。已核预印本全文，§5 的驾驶工作负载、跟踪与共享缓存实验。直接面向具身数据，已实现跨源检索、追踪、算子组合和证据缓存。在模拟驾驶 DOMV 中，对每 100 帧，EMMA 用 62.11 秒、AMOTA 0.775，全传感基线 VoxelNet-All 用 140.37 秒、AMOTA 0.880。另一组 720 条检索中复用后 1.883 分钟/查询，相对无复用 3.87。范围是多车多传感数据。 [原文][r-emma]

#### 4. 前人已经解决了哪些部分（时间线）

- 2024-08 至 2025-02，VOCAL-UDF 把原先缺失的事件谓词变为可执行程序或模型，ICDE 2025 的 cSimSub 对给定距离和最短长度已有精确算法。 2025-07，PVLDB 的 LOTUS 已给语义过滤等算子提供带条件的统计准确性保证。概率性保证和单一几何谓词的全量确定性有不同承诺。 [出处 05][r-vocal] · [出处 40][r-csim] · [出处 81][r-lotus]
- 2026-08 Foxglove 已可搜建立语义索引的图像，9 月 Concord 给出跨模态重写，11 月 EMMA 给出带空间追踪的可运行计划。仅以“画条件＋查询”或“跨模态检索”命名，已覆盖不到新问题。 [出处 49][r-semfox] · [出处 23][r-concord] · [出处 30][r-emma]

#### 5. 到底还有什么没有解决

- 若廉价语义阶段只是 top-k，遗漏的片段不会出现在后面的精确几何复核中。要回答“所有片段”，需讲清全集、候选是否无漏检、何处容许近似，以及缺少特征的范围。
- 新相机、物体或模型版本会使旧特征的缓存覆盖不完整。即查即算、后台补列、只对精确几何候选推理，代价和可复用性不同，稀有且短的事件尤其易被抽帧漏掉。 VOCAL-UDF §8 还明确列出限制。一条 UDF 暂不能直接表达跨时间状态变化，“近”的定义变化也会妨碍复用旧物化结果。
- 同一步、时间容差内、线性插值后相交三种条件可能得到不同证据。费用、召回或置信水平须分别交代，不能将高 F1 改写为对单条物理结论的保证。

#### 6. 数据库视角拆解

- 带候选召回、误差和覆盖信息的查询优化，时空谓词下推、昂贵算子物化与缓存失效。可对同一真值工作负载分别报告精确差集、语义召回、冷/热时延和模型调用量。

#### 7. 研究体量评估

- 通用联合优化器与新谓词发现属数据库研究长文。切一个可验证的 Demo，可以固定一个可精确计算的条件和一个有人工真值的语义条件，并让用户看见近似路径省了多少、遗漏了什么。

### 08　旧日志能重审哪些物理规则，哪些只能给出“没有观测”

#### 1. 问题精准命名与一句话大白话解释

- 相机能看出物体是否被推走，没有力传感器时，往往回答不了“接触力有没有超过阈值”。换一条规则，可参与审计的轨迹数也会变。

#### 2. 解决程度与空白定性

- **解决程度**　[仅解决浅层，核心仍卡脖子]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 规范监视器与实机视觉复核都有直接先例。没有为新规则记录必要信号，是存量数据的硬边界。

#### 3. 一手客观依据（2024–2026）

- **Jialiang Fan 等，2026-05-30 首发，2026-10-02 v3。**《SafeVLA-Bench: A Benchmark for the Success–Safety Gap in Vision-Language-Action Models》。已核全文，主结果及附录 G 的实机适用性。在 LIBERO 的 15 个平均成功率高于 90% 的策略中，各策略仍有 18%–28% 的回合违反至少一条适用规范，RoboCasa-365 的 38%–56% 则以成功回合为分母。SO-101 实机小试无关节力矩或腕力传感器，排除相应条款，40 次执行、26 次任务成功，其中 4/26 在仍适用的可见规则上违规。 [原文][r-safe]
- **Yiyan Peng 等，2026-08-18。**《ManiGuard: A Benchmark and Data Suite for Specification-Grounded Safety Evaluation and Improvement of Robotic Manipulation》。已核全文，§4 及附录的谓词与信号。仿真把连续状态、物体姿态、全臂接触、关节及粒子状态转成时序逻辑原子命题。液体损失超过 15% 是一个有粒子状态支撑的 spilled 定义。系统已能输出具体违反了哪一项，亦有硬件实验。 [原文][r-maniguard]
- **Geonhyup Lee 等，2025-09。**《ManipForce: Force-Guided Policy Learning with Frequency-Aware Representation for Contact-Rich Manipulation》。已核全文，§III、§IV-D 图 8。齿轮装配的 30/200 Hz 对照说明同一传感类型的采样带宽也会影响信息价值。它测的是策略执行表现，不能据此估算任一历史档案的漏检率。 [原文][r-force]

#### 4. 前人已经解决了哪些部分（时间线）

- 2025 年接触丰富的操控已有高频实机力流，有规则所需的源信号时，可直接分析。2026-05，SafeVLA-Bench 发布，08 月 ManiGuard 公开有前提的精细监视。 [出处 10][r-force] · [出处 16][r-safe] · [出处 21][r-maniguard]
- 2026-10 的 SafeVLA-Bench v3 明列硬件哪些子句适用，并限定视频人工复核对象。即使硬件有合力估计，按接触物体对拆峰值仍需额外假设。 [出处 16][r-safe]

#### 5. 到底还有什么没有解决

- 为一条动态工站规则保存生效时段、物体角色和坐标系、所需信号、带宽及门槛。事后新画的区域可回答“该版规则若应用于旧轨迹会如何”，不足以声称当年的操作者违反当时规则。
- 把“已证实命中”“在已声明模型下可确定未命中”“信号不足/不适用”区分开。插值穿过薄墙是轨迹模型的结论，接触力和碰撞则要有独立信号，摄像头遮挡或采样间峰值会留下未知。

#### 6. 数据库视角拆解

- 规则版本与观测能力的连接、缺失值语义、历史时点查询及资格分母。应记录适用条款数、有资格回合数、已判定与未知数，区分按全部和按成功计算的比例。

#### 7. 研究体量评估

- 四页 Demo 可侧重“改规则后为什么这条从可判变未知”，并回到证据。恢复未测的力、真机安全认证与跨设备阈值标定，超出一个查询系统所能验证的范围。

### 09　遮掉源视频中的脸之后，用途授权和撤回怎样传到文字、声音及已交付副本

#### 1. 问题精准命名与一句话大白话解释

- 打码后的视频可能已经交付，原声、自动字幕、OCR 识出的姓名和旧训练清单还各留一份。每个持有人能做的处置不同。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 具身领域已有成熟的权限、遮蔽和人工审核实践。剩余风险可从监管实查、算法覆盖与服务方的公开边界分别定位。

#### 3. 一手客观依据（2024–2026）

- **韩国个人信息保护委员会（PIPC），2026-09-14 韩文原稿，09-23 英文发布。**《The PIPC Issues Recommendations on Robot Vacuum Makers》。监管机构调查通报及官方英文页面，五个在韩品牌、端/App/服务端。韩国监管方查在韩五个主要扫地机器人品牌当时的最新机型，覆盖终端、App、服务端、声音与户型图。发现部分用途选择、权限记录及说明仍需改进，同时报告所查收集和传输总体安全。五家是核查对象数，不能读成五家均有泄露。 [原文][r-pipc]
- **Kheri Hughes 等（Grounded Superintelligence、BitRobot），2026-11-20。**《RoboCap-10k: A Metrically Accurate Egocentric Dataset for Robot Learning》。已核全文，表 6 的检测器指标与视频后处理。职业场所人戴六相机、无录音。独立会话 1,336 个人脸标注，固定每帧 0.05 个误报、IoU 0.3，专用模型召回 77.3%、精确率 92.4%，24–32 像素小脸召回 51.1%，子组分母未给。后续还有双向跟踪和扩框，22.7% 不能当成最终公开视频残留率。 [原文][r-robocap]
- **Reka AI，2026-08-06 首发，2026-09-16 公布完整双层数据。**《RekaDaily-10k: Collecting 10,000+ Hours of Egocentric Household Manipulation Data》。团队自述，家庭片段的过滤、人审、导出字段。该团队的家务第一视角数据对镜中脸、处方姓名、信封等做人审，按局部遮蔽或弃片处置，发布字段包括 clip_id、OCR 文字、字幕和问答。10,200 小时处理后数据是规模，不是隐私处理成功率。 [原文][r-reka]
- **Tau Robotics, Inc.，2026-11-27 版。**《Service Privacy Policy》。发布方服务政策，§2–3、§8–10、§13，区别政策承诺与独立测试。真实上门清洁服务明确禁用麦克风，使用头/腕摄像、遥测与操作命令，标注商限查看。撤回可移除本方原始数据、阻止未来训练使用，已许可副本有单独边界，既有模型不承诺撤训。核验的是政策本身。 [原文][r-tau]

#### 4. 前人已经解决了哪些部分（时间线）

- 2024 年 PrivacyLens 已在办公室、家庭客厅和公园结合热感与图像做端侧遮蔽，独立只看处理图的人审在 3,261 组有人样本中仍判出 30 组泄漏。2025-11 的 EgoEMS 在模拟急救中已把人审、跨帧补框、录音静音/蜂鸣与转录改写做在一起。 [出处 33][r-privacy] · [出处 32][r-egoems]
- 2026-09 的家庭数据发布和监管核查已把处理扩展至文字和用途，11 月的 RoboCap 检测器及 Tau 服务政策又分别给出可测的漏检风险和可执行的撤回边界。 [出处 53][r-reka] · [出处 68][r-pipc] · [出处 39][r-robocap] · [出处 54][r-tau]

#### 5. 到底还有什么没有解决

- 按人、用途、有效时间和传播对象维护允许范围。源片处理后，OCR、字幕、语音及下游下载包需要各自标注处置及回执，仅删数据库行无法证明第三方已经删去物理副本。
- 质量验证要报检测阶段、后处理后视频、人审样本的分母，未录音、整轨去声、逐敏感词消音是三种发布约定。对镜中脸、人声和可读文字应分别说明覆盖。
- 按角色授权已有直接产品和监管证据。缺口是把一次具体授权变化与受影响的片段、派生物及实际处理状态对应，监管意见和个别公司的合同不能推为各地一律要求相同操作。

#### 6. 数据库视角拆解

- 用途和有效期驱动的访问控制、跨模态派生依赖、撤回传播与回执。系统可证明自己阻断了哪项访问，对未接回执的外部对象保留“待确认”。

#### 7. 研究体量评估

- 多机构执行及去标识效果验证属长文。四页 Demo 可用获准的素材展示一次撤回如何反查视频、转录和派生清单，逐项显示证据，不宜当作模型已经遗忘的证明。

### 10　在线经验何时可查、能学多久，以及恢复训练后哪一批真的被用过

#### 1. 问题精准命名与一句话大白话解释

- 采集端刚写入、回放池刚抽到、优化器刚完成更新，是三个时刻。系统中断一次，这三份清单就可能不同。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 在线采集、优先经验回放、队列淘汰和低延迟写后可查均有先例，难点在跨版本训练流中保持可解释的时效、采样与实际消费。

#### 3. 一手客观依据（2024–2026）

- **Mingjie Pan 等，2026-01。**《SOP: A Scalable Online Post-Training System for Vision-Language-Action Models》。已核作者摘要与系统范围。已将多真机异步采集、集中训练及权重回传接通。主要设置 10 台双臂机器人、3 个任务族，按幕上传、幕间换权。在已列范围内按近期损失动态调训练池比例。 [原文][r-sop]
- **Hongzhi Zang 等，2026-02 首发，2026-11 v6。**《USER: A Unified and Extensible System for Online Real-World Policy Learning in Embodied AI》。已核全文，§IV-B、§V、表 VI。USER 持久回放支持按策略版本、时间戳、episode ID 编目。π₀ 抓红鸭首日 19/20，次日加入另三物体后，不保留历史经验 6/10、保留时 10/10。图 16 另在插销任务测权重同步过频的代价。两者都没有给通用样本保质期。 [原文][r-user]
- **anHappyDog，RLinf/RLinf，2026-11-23 提交，核验时 Open。**《[Bug]: OpenPI SFT restarts the data stream on resume (#1923)》。GitHub Issue，两个 rank 的最小复现，未独立复现。同一提交 dcf00fd6 上，报告者让两个 rank 的索引加载器消费三批，恢复后两者都重读自己的第一批。模型和步数恢复正常。问题仍 Open，未独立复现，未报告真实策略性能损失。 [原文][r-resume]
- **Xuanyu Zhan、Jack Ye、Dan Rammer（LanceDB），2026-11-18。**《Introducing LanceDB Realtime Engine: Streaming Writes You Can Query in Milliseconds》。企业版官方工程文，测量边界为表中新行可检索。企业级流式写入及可检索的新数据已有专用引擎。该厂商测的是表中新行的检索能力，不能直接当作多相机整幕已齐、已算优先级且训练可用的时延。 [原文][r-lre]

#### 4. 前人已经解决了哪些部分（时间线）

- 2021 年 Reverb 已有按优先级抽样、FIFO 移除与读写速率控制，SampleInfo 已带 item key、抽中概率、池大小、优先级、累计抽样次数。2024 年 HIL-SERL 已在实机分流。 [出处 31][r-reverb] · [出处 74][r-reverbapi] · [出处 37][r-hil]
- 2026-01 到 02 月出现 SOP、USER 的在线闭环，11 月 USER 更新到 v6。11 月 18 日 LanceDB 发布实时引擎，23 日 RLinf 的 SFT 单独暴露了加载器恢复问题。该报告针对 SFT，不是对 USER 在线回放索引的缺陷报告。 [出处 12][r-sop] · [出处 13][r-user] · [出处 51][r-lre] · [出处 65][r-resume]

#### 5. 到底还有什么没有解决

- 策略更新改变一个失败样本的价值。过早淘汰会丢稀有恢复，全部留下又会提高抽到陈旧经验的机会，FIFO、按优先级和冷热分层是实现选项，公开实机结果还不足以给出跨任务自动淘汰阈值。
- 分别测传感写入、整幕封存、首个可查时间、优先级生效时间、模型版本及已提交优化步。断点恢复尤其要分清预取、抽样、消费完成和重复消费。
- 目前资料没有给出同一真实大规模机队、相同写入负载、同一训练质量门槛下的 HTAP/回放/冷热联动拐点，“湖仓均不能在线写”应淘汰。

#### 6. 数据库视角拆解

- 流式事务的可见性、优先级二级索引、策略版本/经验年龄、保留策略与可重放的消费记录。若要公平比较，应固定任务和收集预算，报告陈旧比例、稀有失败保留率、尾时延及真实消费。

#### 7. 研究体量评估

- 吞吐、稳定训练和保留价值互相影响，适合长文。四页只可切出某一次断点前后样本 ID 对账，不能用它证明通用在线学习提效。

### 11　生成视频看起来合理，其中的动作能否执行；不同来源又该怎样混用

#### 1. 问题精准命名与一句话大白话解释

- 视频里杯子已经举起来，配套的机械臂指令却可能举了空。即使动作能做，不同训练任务也未必需要同样多的仿真样本。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 生成、视频筛选、动作验证和配比学习都已有人做过。缺口是针对目标本体和任务，记录已验证到哪一级，再用可比较的预算选择来源。

#### 3. 一手客观依据（2024–2026）

- **Seungku Kim、Suhyeok Jang 等，2026-02 首发，2026-11-05 v2。**《RoboCurate: Harnessing Diversity with Action-Verified Synthetic Data for Robot Learning》。已核全文，表 6、附录 B.3 的空场回放。作者人审 400 条合成样本，其中 27 条画面正确而伪动作有误。只筛画面剔出 1/27，动作回放剔出 19/27。验证器在空场回放机器人本体，无法验证接触后物体如何移动。 [原文][r-rocur]
- **Rui Zhao 等，2026-06-03 v1。**《Dream.exe: Can Video Generation Models Dream Executable Robot Manipulation?》。已核全文，多模型/任务的可执行性对照。在 RoboCasa365 的 101 个仿真任务上比较 8 个生成/机器人模型。跨模型的视觉物理合理性评分与执行成功率 Pearson r = −0.03。深度估计、重定向及开环控制也可能引入失败。八个模型上的相关性不能外推到全部世界模型。 [原文][r-dreamx]
- **Yu Lei、Minghuan Liu 等，2026-04。**《A Mechanistic Analysis of Sim-and-Real Co-Training in Generative Robot Policies》。已核全文，§5.2 表 2 的实机混采消融。两项真机任务同取每任务 50 条真机及约 3,000 条仿真。真机抽样权重依次为 0.016、0.1、0.3，普通合训表 2 的 NutAssembly 成功为 17/30、11/30、16/30，MugHang 为 8/30、13/30、7/30。两项最优观测档不同。 [原文][r-ratio]
- **Ning Zhu 等，2026-10-04。**《TUCO: Curating Simulation Demonstrations for Sim-to-Real Robot Policy Co-Training》。已核全文，三项真机任务的同预算对照。三项任务各 10 条成功真机 rollout，用于反馈和示范，筛选方法均从每任务 1,200 条仿真选 600 条。各评 40 次。TUCO 共 103/120，等量随机 31/120，CUPID 88/120，全 1,200 条基线也是 31/120。只证实这些任务与兼容接口。 [原文][r-tuco]

#### 4. 前人已经解决了哪些部分（时间线）

- 2024 年 Re-Mix 开始按目标估混合权重。2025-06 NVIDIA GR00T-Dreams 已有视频过滤与逆动力学动作提取。 [出处 04][r-remix] · [出处 52][r-nvd]
- 2026-02 RoboCurate 首发，4 月有实机混采权重消融，6 月有跨模型可执行性对照，10 月 TUCO 实测用少量真机挑仿真，11 月 RoboCurate v2 进一步量化画面与动作筛选的差异。 [出处 14][r-rocur] · [出处 15][r-ratio] · [出处 19][r-dreamx] · [出处 26][r-tuco]

#### 5. 到底还有什么没有解决

- 同一母轨迹可产生多个相似梦境或渲染视角，标签可以是模拟器动作、逆模型伪标签或实机指令。应区分画面过关、空场运动学过关、物体交互过关、目标真机验证及未检查。
- 数据池占比、batch 抽样概率和已完成更新的实际曝光是三种量。要证明跨任务可调配比或长期退化，须保存生成器、控制器、资产/种子、真实锚点、抽样记录与跨代对照。这些论文没有证明真/合成混合普遍导致模型坍塌。

#### 6. 数据库视角拆解

- 带来源及验证强度的样本目录、父子依赖、多域采样和重复内容识别。质量列需要绑定验证器版本及其可看见的物理量。

#### 7. 研究体量评估

- 真实混合池的自动调度、长期效果和跨本体执行验证属长文。一个清晰的 Demo 是让人找到“视频过关、动作核验失败”的样本，检查不同筛选规则保留了什么。

### 12　版本清单能追到训练输入，却未必追到实际更新过的权重及其处置结果

#### 1. 问题精准命名与一句话大白话解释

- 厨房视频在训练集里，读取器抽到它，以及某次成功更新真的用了它，是三件事。再往后问“撤回后模型还记不记得”，还需要另一类实验。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 快照、模型 ID、显式血缘、按帧来源和训练清单都已实现。难点是不同工具能否给同一条因果链提供足够粒度的事实。

#### 3. 一手客观依据（2024–2026）

- **Mike Guida、Alex Issa（Foxglove），2026-11-17。**《Introducing Foxglove Datasets》。官方发布与研发案例，另核对 Manage datasets、Access and export datasets、Delete a recording 的现行语义。Foxglove 的不可变数据集版本固定当时的 episode 版本、提交人和时间，裁剪更新不会改写旧版本。临近训练可将版本关联检查点。文档明确，删去源录制后仍看得到历史和受影响 episode，但有关版本不能再训练/下载，已经下载的 MCAP 和清单是独立对象。 [原文][r-fox]
- **stark256-spec、dolfinus，OpenLineage，2026-06-01 提案，06-03 有维护者答复。**《Proposal: Streaming lineage extension — W3C trace context propagation for Kafka/Pinot real-time pipelines (#4588)》。GitHub RFC/讨论，系统粒度和逐消息开销。关于 Kafka/Pinot 单消息溯源的提案中，贡献者指出默认按系统与数据集建模，逐消息追踪昂贵，流任务也可以周期发 RUNNING 事件。它直接支持粒度与成本的区别。 [原文][r-olissue]
- **Maciej Obuchowski 等，OpenLineage，2026-08-14 合并。**《spec: add explicit lineage facet (#4804)》。GitHub 已合并 PR，另核对规范的 observed、declared 和实体层级。已合并的显式血缘增补可连 Dataset、Field 和 Job，规范区分运行时观测和作业层声明。它给跨栈联通提供现成语言，事件的实际发出仍取决于具体应用。 [原文][r-olpr]
- **Jiazhuo Li 等，2026-08-21。**《Rethinking Demonstration Unlearning in Imitation Learning for Robotics》。已核全文，ACT 硬件实验与成员判别审计。ACT 杯任务，130 条示教指定移除其中 30 条。编辑后真机成功 18/20、重训参照 20/20，但同一编辑权重的成员判别 AUC 仍为 1.000，与未编辑相同，重训参照 0.639。这里是特定模型、数据和审计方法的结果。 [原文][r-forget]

#### 4. 前人已经解决了哪些部分（时间线）

- 2025-06 MLflow 3 支持独立模型记录和检查点。官方 Dataset.source 特别说明，输入经过变换时来源引用未必精确重现最终数据。 [出处 55][r-mlflow] · [出处 78][r-mlapi]
- 2026-06，Kindly Robotics 已提出从撤回追到帧、训练分片、检查点、评测与重训工单，并明示尚无部署或首例撤回。6–8 月 OpenLineage 讨论逐消息溯源并合并显式血缘。10 月 Mulligan 公开逐帧与评测档案，11 月 Foxglove 接入版本化训练，另一个训练栈同时报告了加载器恢复问题。 [出处 80][r-kindly] · [出处 66][r-olissue] · [出处 67][r-olpr] · [出处 77][r-olsp] · [出处 24][r-mull] · [出处 50][r-fox] · [出处 65][r-resume] · [出处 75][r-foxmg] · [出处 76][r-foxex]

#### 5. 到底还有什么没有解决

- 把规则版本、审核动作、源帧区间、衍生视图、采样器抽取、预取取消、完成更新与模型制品连起来。只写一个 manifest 可证明准入，不能证明每个入选帧都到达优化器，记录全成员、批次摘要或可重放种子各有成本。
- 影响分析能圈出应复核/重训的版本。应用方已停用、合作方已确认删除、存在替代检查点、模型行为评测通过、能否观察到遗忘，要用不同事件和证据表示。

#### 6. 数据库视角拆解

- 跨系统实体标识、实体/活动/人之间的关系、最小可追溯粒度、物化依赖失效及恢复时幂等。可验证的问题是从一个撤销的帧找到应受影响且实际消费过它的运行，并标出无法追证处。

#### 7. 研究体量评估

- 跨对象存储、计算引擎和训练器的完整协议是长文。四页可切一次人为覆判，从源帧回查既有训练快照、实际记录的批次与证据缺口。单纯登记 SHA 或展示血缘图已有大量先例。

### 13　评测结果本身也要治理，初态暴露与模拟器故障会改变一条“失败”的归属

#### 1. 问题精准命名与一句话大白话解释

- 训练时见过考题，或模拟器把已放好的杯子弹飞，两次都能改变成绩。只保存一个成功率，后来的人无法区分模型表现、测量偏差和工程故障。

#### 2. 解决程度与空白定性

- **解决程度**　[仅单点/部分解决，存在明显断层]。**空白归属**　[各子环节有工具，但跨系统/端到端严重割裂]。
- 这是比训练集格式更下游的独立问题。已有基准审计、对照重放和修订数据卡，真正的余量是把这些事实跨评测器保存且可再比较。

#### 3. 一手客观依据（2024–2026）

- **Tianchong Jiang 等，2026-06-02。**《What Are We Actually Benchmarking in Robot Manipulation?》。已核全文，五个基准的审计与 §6 的数据来源对照。作者审计 LIBERO、CALVIN、SimplerEnv、RoboCasa、RoboTwin 2.0。在 SimplerEnv，使用紧邻测试环境的合成示范，为每个任务训练的 22M 策略合计 91/96，与论文中 0.9B X-VLA 的 92/96 接近。它说明来源接近程度能改变成绩解释，未证明二者用了同一测试样本。 [原文][r-bench]
- **Lars Ankile 等，2026-10-05。**《Mulligan: Performance-Guided Data Collection for Efficient On-Robot Learning》。已核全文，附录 E 的帧来源、初态泄漏与更正。Thread Nut 第 5 轮发现 critic 见过早一批评测初态，作者用新的共同初态重评。三个方法分别 31/50、35/50、36/50。原筛选批次的 200 条另存，最终三组共有 150 条评测，不能把两个发布包拼到同一分母。 [原文][r-mull]
- **Alex Zhou 等，2026-10-30 首发，2026-11-22 v2。**《When the Simulator Fails, Not the Policy: Auditing Contact Artifacts in Simulated Robot Benchmarks》。已核全文，RoboTwin 容器任务、物理步级重放与反事实。SimuGuard 在物理步级记录、重放并单独改 PhysX 接触求解参数。在 RoboTwin 五项容器任务，LingBot-VA 修正后新一批共 100 次执行中成功 98 次，对照 89/100。论文还区分脚本示范也触发的伪接触和真实策略失败。不能将修正后的 9 个百分点套到其他引擎或任务。 [原文][r-simguard]

#### 4. 前人已经解决了哪些部分（时间线）

- 2025-10 首发的 LIBERO-Plus 把七类扰动写成可复用测试变体，v3 给出筛选后的 10,030 项。2026-06 的五基准审计进一步显示，数据来源和初始状态选择会改变同一得分的含义。 [出处 11][r-libplus] · [出处 18][r-bench]
- 2026-10 Mulligan 给出换初态后的正式、筛选两份记录，同月首发、11 月修订的 SimuGuard 给出逐物理步和变更单一参数的因果对照。两类更正分别触及划分与执行环境。 [出处 70][r-mulleval] · [出处 71][r-mullscreen] · [出处 27][r-simguard]

#### 5. 到底还有什么没有解决

- “没见过”应说明按原始视频、派生片段、场景、物体、初态或采集时间哪一级隔离。训练可接近测试环境，但这和逐样本泄漏属于不同事实，不能只用文件哈希下结论。
- 跨版本比较需要保存准入/跳过的初态、配对键、控制器与物理引擎版本、评分器、检查点、失败归因及重评批次。原成绩和修订成绩都应可查，不能静默覆盖或把失败自动归给策略。

#### 6. 数据库视角拆解

- 可版本化的评测事实表、基于初态/资产的交集、分母沿革与同条件重放。可检验训练或筛选与正式评测有无交叠，也能从一次指标修订追到影响的幕。

#### 7. 研究体量评估

- 四页 Demo 有公开材料可复核。用作者已发布的 Thread Nut 两份数据卡展示为何 200 条旧记录移出正式分母。跨模拟器精确重放及泄漏检测是独立的大工程。

## 第二部分　已基本解决或应淘汰的旧问题与伪问题

- 以下逐项给出应从论文动机中删去的说法、能推翻它的一手材料，以及限定后仍可讨论的部分。

- **01　“把轨迹写成通用 episode/step、把多路流放到同一可检索容器”**

  - RLDS（2021-11）统一了基本交互序列，MCAP（2022-02）已有主题/时间索引，OXE（2023-10）和 LeRobot v3（2025-09）各自解决跨数据集结构与小文件问题。今天仍应核对动作单位、源时钟和标定覆盖，见档案 03–04。 [出处 01][r-rlds] · [出处 45][r-mcap] · [出处 73][r-mcapsp] · [出处 02][r-oxe] · [出处 42][r-v3]

- **02　“数据太大，所以必须先下载整套视频才能训练；索引到帧就必然快”**

  - 前半项已被 LeRobot v0.7.0 的远程字节范围读取和原生 Lance reader 淘汰。后半项已被同库 GOP 4 与 128 的 683 对 37 帧/秒反驳。现存问题是工作负载代价。 [出处 63][r-reader] · [出处 43][r-v7] · [出处 44][r-lance]

- **03　“现场断网就无法继续采集，或者系统从来不会报告丢消息”**

  - Foxglove 2023 年已有边缘暂存/回传，2026 年还调整了慢网上传策略。ROS 2 rolling 在 2025-06 已有丢消息统计。丢失报告、传输恢复和恢复此前未录入的内容是不同能力。 [出处 46][r-edge] · [出处 47][r-foxlet] · [出处 57][r-rosfix] · [出处 56][r-rosissue]

- **04　“仍需要发明视频暂存清理或 MCAP statistics 修复”**

  - LeRobot #3683 在 2026-07 合并，修复重录侧的已知原因。MCAP #1477 于 2025-10 修复具体记录写错，原报告人后续另一种 attachment 错误需另判。研究对象可选既有归档，不能拿已关闭缺陷冒充全行业现状。 [出处 59][r-redobug] · [出处 60][r-redofix] · [出处 61][r-mcissue] · [出处 62][r-mcfix]

- **05　“机器人数据没有失败库、幕内分段或人控标记”**

  - 2024 年 HIL-SERL 已用接管来源管理双池。2026 年 HELP 做幕内切分，Mulligan 给出按帧归属，Armnet 发布 2,288 条失败 rollout。可讨论的是未记录的介入机会和特定用途下的取样偏差。 [出处 37][r-hil] · [出处 20][r-help] · [出处 24][r-mull] · [出处 28][r-roll]

- **06　“训练前不能给示范打分，没有方法选择跨来源混合比例”**

  - Re-Mix、DemInf、CUPID 与 TUCO 已覆盖自动加权及筛选，并有部分跨架构和真机对照。应比较适用任务、监督成本、筛选预算和真实曝光。 [出处 04][r-remix] · [出处 08][r-deminf] · [出处 09][r-cupid] · [出处 26][r-tuco]

- **07　“现有数据库不支持临时谓词、语义视频检索、精确子轨迹或跨模态查询”**

  - VOCAL-UDF 已生成新谓词，ICDE 2025 cSimSub 对规定问题给精确搜索。2026 年 Foxglove、Concord、EMMA 分别覆盖机器人语义检索、近似跨模态重写和具身合作感知查询。DASFAA 2025 的海上轨迹恢复系统 STAR 已演示稀疏路径重建（章节 2026-01 上线）。应写明新的返回契约和比较对象。 [出处 05][r-vocal] · [出处 40][r-csim] · [出处 41][r-star] · [出处 49][r-semfox] · [出处 23][r-concord] · [出处 30][r-emma]

- **08　“机器人安全只有整幕成功标签，机器人隐私审阅几乎空白”**

  - SafeVLA-Bench 和 ManiGuard 已可按规则判违规并限定适用范围。对个人信息，PrivacyLens、EgoEMS、RekaDaily 及监管实查都已有直接证据，具体能力包括端侧遮蔽、视听同步、人审和权限管理。 [出处 16][r-safe] · [出处 21][r-maniguard] · [出处 33][r-privacy] · [出处 32][r-egoems] · [出处 53][r-reka] · [出处 68][r-pipc]

- **09　“优先回放、在线机群、历史经验复用或写后即时可查仍待发明”**

  - Reverb、SOP、USER、LanceDB Realtime Engine 已分别实现。单条样本抽取时的概率也已是接口字段。还可研究的是恢复/预取后实际消费，以及不同政策版本下的留存和效用。 [出处 31][r-reverb] · [出处 74][r-reverbapi] · [出处 12][r-sop] · [出处 13][r-user] · [出处 51][r-lre]

- **10　“只要合成画面足够逼真，就可直接作为可执行动作；混合合成数据必然导致模型坍塌”**

  - 第一项已有反例，第二项缺乏这里所需的跨代、同预算具身证据。GR00T-Dreams 有筛选，RoboCurate 有动作回放，TUCO 与实机配比实验都有成功条件也有失败条件。若要研究递归退化，需要另建历代来源与真实对照。 [出处 52][r-nvd] · [出处 14][r-rocur] · [出处 19][r-dreamx] · [出处 26][r-tuco] · [出处 15][r-ratio]

- **11　“数据快照无法追到模型，或没人提出过撤回到权重的链路”**

  - MLflow 3 已跟踪模型和检查点，OpenLineage 已支持显式边，Foxglove 能定位受已删录制影响的版本。Kindly Robotics 2026-06 的设计已点名撤回、评测与模型重训，实际完成一次撤回需要单独证据。 [出处 55][r-mlflow] · [出处 78][r-mlapi] · [出处 67][r-olpr] · [出处 77][r-olsp] · [出处 50][r-fox] · [出处 75][r-foxmg] · [出处 76][r-foxex] · [出处 80][r-kindly]

- **12　“评测数据出错只能重做所有实验，旧结果只能覆盖”**

  - Mulligan 已公开区分早期筛选与最终新初态两份包，更新标签保留历史，SimuGuard 已对受影响的物理步骤做定向重放。公开证据足以把“从来没有可复核评测”淘汰。 [出处 70][r-mulleval] · [出处 71][r-mullscreen] · [出处 27][r-simguard]

## 第三部分　全景判断与切入点地图

### 按主要研究体量归档

- **完全未解的底层硬骨头**

  - 符合“至今全行业无人碰过”的条目为 0。公开反例足以排除这种说法。两个更强的局部边界可以明确：若留档信号在两种不同接触力下完全相同，就不能从这份档案唯一恢复力峰值（08），单目轨迹也可能对应多种手指姿态和受力方式（04）。增加仪器、先验或人工证据可以缩小范围，所获得的是额外信息。 [出处 16][r-safe] · [出处 21][r-maniguard] · [出处 07][r-egodex] · [出处 35][r-dexport]

- **半解且适合数据库长文**

  - 01 视频布局随采样工作负载而变，04 跨本体来源和动作分量的可迁移性，05 带真实曝光预算的示范效用评估，07 临时谓词、近似候选与精确结果的联合查询，10 在线经验的可见性、时效及保留，11 生成数据的可执行性和混采。共同难点是需要多工作负载、独立真值或闭环真机评测。 [出处 44][r-lance] · [出处 79][r-mixrig] · [出处 25][r-cura] · [出处 30][r-emma] · [出处 13][r-user] · [出处 14][r-rocur]

- **半解且适合交互式数据库 Demo**

  - 02 旧档重录错位的证据与影响范围，03 标定/时钟改变后的查询资格，06 人工接管窗口按用途分集，08 缺传感信号时的规则覆盖，09 用途授权改变后的派生物处置，12 规则覆判到已消费批次的反查，13 已暴露初态与正式评测分母的更正。这里按最小可成立的贡献分组，跨组织治理和通用血缘仍然是大工程。 [出处 59][r-redobug] · [出处 34][r-droid] · [出处 24][r-mull] · [出处 16][r-safe] · [出处 68][r-pipc] · [出处 67][r-olpr] · [出处 70][r-mulleval]

### 哪些问题值得先讨论

- **先讨论旧数据的跨文件一致性（02）**

  - 有公开坏样本、受影响分母、合并修复和复测，可以把“今天的新录制”和“昨天已经发布的文件”放在一个可证伪的对照里。最小产物是指出一个片段错从哪一步开始，能否修，哪些版本仍受影响。 [出处 59][r-redobug] · [出处 60][r-redofix] · [出处 64][r-writer]

- **再讨论合成动作的验证层级（11）**

  - 在同一 27 条视频正确而动作有误的样本上，两种检查分别检出 1 条与 19 条。来源标签、验证器版本和失败条件都有可对照的对象。若没有合成动作、回放或接触真值，只能讨论文献，不能在纯末端轨迹上替它验收。 [出处 14][r-rocur] · [出处 19][r-dreamx] · [出处 15][r-ratio]

- **并行值得讨论评测数据的分母与版本（13）**

  - 真机受污染的旧初态及正式新批次已由作者分别公开，模拟器参数改变导致评分变化又有独立团队的反事实重放。两种证据分别回答“谁见过考题”和“谁造成失败”。即便不碰机器人控制器，也能设计可核查的数据管理问题。 [出处 70][r-mulleval] · [出处 71][r-mullscreen] · [出处 27][r-simguard]

- **若优先做四页交互且使用现有项目数据，可讨论规则的可判定覆盖（08）**

  - 前提是查询结果明确显示适用、可判和未知，并和已有规范监视器比清差异。该切口数据库边界清楚，单靠既有几何查询或并排回放，相关工作已经很近。 [出处 16][r-safe] · [出处 21][r-maniguard] · [出处 23][r-concord] · [出处 30][r-emma]

### 哪些结论目前还缺证据

- 尚未核到一份同机同预算的公开基准，能同时覆盖千赫级原始流、多路高清视频、点云、间歇回传、随机窗口和在线训练。文献已分别测到力觉带宽、GOP 解码额外成本和边缘丢样，只能分别论证。 [出处 10][r-force] · [出处 35][r-dexport] · [出处 44][r-lance] · [出处 56][r-rosissue] · [出处 47][r-foxlet]
- 尚未核到从“模型/日志平台已登记”直接推到“所有外部副本都已删除”或“权重已遗忘”的证据。行业已有撤回链设计、版本阻断和授权管理，证据较强的空白是跨持有人的执行回执与权重侧的独立验证。 [出处 80][r-kindly] · [出处 75][r-foxmg] · [出处 54][r-tau] · [出处 22][r-forget]
- 递归合成必然导致机器人模型坍塌、全行业通用的旧 rollout 过期年龄、适用于任意本体的单一示范分数，均没有从本轮对照成立。已有数据分别能检验局部不可执行、旧经验是否有用和评测口径改变时的排名。 [出处 19][r-dreamx] · [出处 13][r-user] · [出处 25][r-cura]

## 第四部分　完整一手参考链接索引

- 每条列出年月、作者或维护机构、原名、一手入口和实际核验深度。文献版本、数据卡、社区复现和产品承诺各按其证据性质使用。时间顺序以首次公开和本次使用的修订日期为准。

### 论文、研究报告与作者预印本（43 项）

- **01**　2021-11，Sabela Ramos 等。核验深度为作者预印本摘要。 [RLDS: an Ecosystem to Generate, Share and Use Datasets in Reinforcement Learning][r-rlds]
- **02**　2023-10 首发，ICRA 2024-05，Open X-Embodiment Collaboration。核验深度为作者摘要及官方仓库的动作定义。 [Open X-Embodiment: Robotic Learning Datasets and RT-X Models][r-oxe]
- **03**　2024-02 首发，2024-03 v3，Cheng Chi 等。核验深度为已核全文，传感与推理延迟标定。 [Universal Manipulation Interface: In-The-Wild Robot Teaching Without In-The-Wild Robots][r-umi]
- **04**　2024-08，Joey Hejna 等。核验深度为已核全文，跨数据集加权目标及实验范围。 [Re-Mix: Optimizing Data Mixtures for Large Scale Imitation Learning][r-remix]
- **05**　2024-08 首发，2025-02 技术报告 v2，SIGMOD 2025，Enhao Zhang 等。核验深度为已核全文，§6.1、§8。 [Self-Enhancing Video Data Management System for Compositional Events with Large Language Models \[Technical Report\]][r-vocal]
- **06**　2025-05，ICRA 2025，Kaiyuan Chen 等。核验深度为已核全文，数据格式、压缩与解码实验。 [Robo-DM: Data Management For Large Robot Datasets][r-robodm]
- **07**　2025-05 首发，2026-03 v3，Ryan Hoque 等。核验深度为已核全文，采集硬件与数据字段。 [EgoDex: Learning Dexterous Manipulation from Large-Scale Egocentric Video][r-egodex]
- **08**　2025-02 首发，Joey Hejna 等。核验深度为核对作者摘要与版本记录。 [Robot Data Curation with Mutual Information Estimators][r-deminf]
- **09**　2025-06 首发，2025-09 v2，Christopher Agia 等。核验深度为已核全文，效用目标与跨架构实验。 [CUPID: Curating Data your Robot Loves with Influence Functions][r-cupid]
- **10**　2025-09，Geonhyup Lee 等。核验深度为已核全文，§III、§IV-D 图 8。 [ManipForce: Force-Guided Policy Learning with Frequency-Aware Representation for Contact-Rich Manipulation][r-force]
- **11**　2025-10 首发，2025-12 v3，Senyu Fei 等。核验深度为已核预印本全文，沿用该版本题名，附录的测试集构造。 [LIBERO-Plus: In-depth Robustness Analysis of Vision-Language-Action Models][r-libplus]
- **12**　2026-01，Mingjie Pan 等。核验深度为已核作者摘要与系统范围。 [SOP: A Scalable Online Post-Training System for Vision-Language-Action Models][r-sop]
- **13**　2026-02 首发，2026-11 v6，Hongzhi Zang 等。核验深度为已核全文，§IV-B、§V、表 VI。 [USER: A Unified and Extensible System for Online Real-World Policy Learning in Embodied AI][r-user]
- **14**　2026-02 首发，2026-11-05 v2，Seungku Kim、Suhyeok Jang 等。核验深度为已核全文，表 6、附录 B.3 的空场回放。 [RoboCurate: Harnessing Diversity with Action-Verified Synthetic Data for Robot Learning][r-rocur]
- **15**　2026-04，Yu Lei、Minghuan Liu 等。核验深度为已核全文，§5.2 表 2 的实机混采消融。 [A Mechanistic Analysis of Sim-and-Real Co-Training in Generative Robot Policies][r-ratio]
- **16**　2026-05-30 首发，2026-10-02 v3，Jialiang Fan 等。核验深度为已核全文，主结果及附录 G 的实机适用性。 [SafeVLA-Bench: A Benchmark for the Success–Safety Gap in Vision-Language-Action Models][r-safe]
- **17**　2026-06-04，Yi Yang 等。核验深度为已核全文，附录 D 表 6。 [World-Language-Action Model for Unified World Modeling, Language Reasoning, and Action Synthesis][r-wla]
- **18**　2026-06-02，Tianchong Jiang 等。核验深度为已核全文，五个基准的审计与 §6 的数据来源对照。 [What Are We Actually Benchmarking in Robot Manipulation?][r-bench]
- **19**　2026-06-03 v1，Rui Zhao 等。核验深度为已核全文，多模型/任务的可执行性对照。 [Dream.exe: Can Video Generation Models Dream Executable Robot Manipulation?][r-dreamx]
- **20**　2026-07，v2 为 07-15，Shaopeng Zhai 等。核验深度为已核全文，VLAC-CUT 与选择性人审。 [HELP: Human-Efficient Large-Scale Robot Post-Training with Rollout Segmentation][r-help]
- **21**　2026-08-18，Yiyan Peng 等。核验深度为已核全文，§4 及附录的谓词与信号。 [ManiGuard: A Benchmark and Data Suite for Specification-Grounded Safety Evaluation and Improvement of Robotic Manipulation][r-maniguard]
- **22**　2026-08-21，Jiazhuo Li 等。核验深度为已核全文，ACT 硬件实验与成员判别审计。 [Rethinking Demonstration Unlearning in Imitation Learning for Robotics][r-forget]
- **23**　2026-09-04，Sultan Muratbek 等。核验深度为已核全文，§4–5，近似重写的召回与代价。 [Concord: A Video Relational Algebra for Cross-Modal Query Optimization][r-concord]
- **24**　2026-10-05，Lars Ankile 等。核验深度为已核全文，附录 E 的帧来源、初态泄漏与更正。 [Mulligan: Performance-Guided Data Collection for Efficient On-Robot Learning][r-mull]
- **25**　2026-10-28，CoRL 2026 Workshop 论文，Jiuyi Xu、Meida Chen、Yang Ye、Yangming Shi。核验深度为已核全文，§4.5、§5，三个种子和三个评测条件的联合变化。 [CuraEval: Evaluating Demonstration Curation on Mixed-Skill Robot Data][r-cura]
- **26**　2026-10-04，Ning Zhu 等。核验深度为已核全文，三项真机任务的同预算对照。 [TUCO: Curating Simulation Demonstrations for Sim-to-Real Robot Policy Co-Training][r-tuco]
- **27**　2026-10-30 首发，2026-11-22 v2，Alex Zhou 等。核验深度为已核全文，RoboTwin 容器任务、物理步级重放与反事实。 [When the Simulator Fails, Not the Policy: Auditing Contact Artifacts in Simulated Robot Benchmarks][r-simguard]
- **28**　2026-11-02 首发，2026-11-19 v2，Praveen Selvaraj、Lorenzo Uttini、Ville Kuosmanen。核验深度为已核全文，ArmnetBench v0.1 标签及分母。 [Rollout then Recycle: 3,718 Labelled Real-Robot Episodes from Benchmarking 7 Policies on 12 Tasks][r-roll]
- **29**　2026-11-06，Zeyi Liu、Shuran Song（Stanford）。核验深度为已核全文，两项真机评测与局限节。 [BATCH: Behavior Alignment for Cross-Embodiment Learning from Humans][r-batch]
- **30**　2026-11-25，Jiangneng Li、Jie Wang、Ziqi Yin、Zheng Wang、Gao Cong。核验深度为已核预印本全文，§5 的驾驶工作负载、跟踪与共享缓存实验。 [EMMA: Efficient and Effective Cooperative Multi-Modal Analytics over Embodied AI Data][r-emma]
- **31**　2021-02，Albin Cassirer 等（DeepMind）。核验深度为核对作者摘要，并对照官方 SampleInfo 和 README。 [Reverb: A Framework For Experience Replay][r-reverb]
- **32**　2025-11 扩展预印本，2026-03 AAAI 出版，Keshara Weerasinghe 等。核验深度为已核全文附录 B.2，第一视角模拟急救的脸与音频处理。 [EgoEMS: A High-Fidelity Multimodal Egocentric Dataset for Cognitive Assistance in Emergency Medical Services][r-egoems]
- **33**　2024年 PoPETs 第4期（2024-10 刊期），Yasha Iravantchi 等（University of Michigan）。核验深度为已核期刊全文，三处场地与两种人审口径。 [PrivacyLens: On-Device PII Removal from RGB Images using Thermally-Enhanced Sensing][r-privacy]
- **34**　2024-03 首发，2025-04-22 v2，Alexander Khazatsky 等。核验深度为已核全文附录 G 与作者发布的标定文件说明。 [DROID: A Large-Scale In-The-Wild Robot Manipulation Dataset][r-droid]
- **35**　2026-10-23，Amber Xie 等。核验深度为已核全文，附录 Recording and Synchronization。 [DexPort: A Hand-Held Skill Interface for Dexterous Hand Data Collection][r-dexport]
- **36**　2026-11-23，Puzhen Yuan 等。核验深度为已核全文，固定机器人期望曝光与训练预算对照。 [EgoStudy: How Does Scaling Egocentric Data Affect VLA and WAM Pretraining?][r-egost]
- **37**　2024-10 首发，2025-08 Science Robotics，Jianlan Luo、Charles Xu、Jeffrey Wu、Sergey Levine。核验深度为已核作者全文，图 2、双经验池和接管来源。 [Precise and Dexterous Robotic Manipulation via Human-in-the-Loop Reinforcement Learning][r-hil]
- **38**　2025-11，Physical Intelligence，Ali Amin 等。核验深度为已核全文，RECAP 纠正标签及离线更新。 [π*₀.₆: a VLA That Learns From Experience][r-pi]
- **39**　2026-11-20，Kheri Hughes 等（Grounded Superintelligence、BitRobot）。核验深度为已核全文，表 6 的检测器指标与视频后处理。 [RoboCap-10k: A Metrically Accurate Egocentric Dataset for Robot Learning][r-robocap]
- **40**　2025-05，ICDE，Liwei Deng、Fei Wang 等。核验深度为仅核作者单位发表记录及摘要，约束是最短子轨迹长度。 [Exact and Efficient Similar Subtrajectory Search: Integrating Constraints and Simplification][r-csim]
- **41**　DASFAA 2025，出版社 2026-01-02 首次上线，Xiaolin Han、Songliang Bai 等。核验深度为仅核出版社摘要与元数据，海上轨迹预测补全。 [STAR: Spatio-Temporal Trajectory Recovery for Sparse and Uncertain Marine Trajectories][r-star]
- **79**　2026-02-10，Ye Wang、Sipeng Zheng 等。核验深度为已核全文，§IV 和表 III/IV 的跨本体累积混入。 [Rethinking Visual-Language-Action Model Scaling: Alignment, Mixture, and Regularization][r-mixrig]
- **81**　2025-07，PVLDB 18(11)，Liana Patel、Siddharth Jha 等。核验深度为已核期刊全文，语义算子、带统计准确性保证的优化及相应假设。 [Semantic Operators and Their Optimization: Enabling LLM-Based Data Processing with Accuracy Guarantees in LOTUS][r-lotus]

### 工业团队的工程复盘、产品发布及服务政策（18 项）

- **42**　2025-09-16，Francesco Capuano 等（Hugging Face LeRobot）。核验深度为官方发布文，v3 分片与 episode 偏移。 [LeRobotDataset:v3.0: Bringing large-scale datasets to lerobot][r-v3]
- **43**　2026-11-05，Hugging Face LeRobot 团队。核验深度为官方发布文，流式加载、按 epoch 覆盖与恢复。 [LeRobot v0.7.0: From Terabytes to Prompting Robots][r-v7]
- **44**　2026-07 月报收录，2026-08-07 已公开可核，现行页结构化日期为 2026-11-20，原始首发日未确认，China Merchants Lion Rock AI Lab，发表于 LanceDB。核验深度为客户工程复盘，Part 03 自测，数据集为 xvla-soft-fold。 [Rebuilding the Data Foundation for Embodied AI with Lance: From Long Videos to Random-Access-Friendly Multimodal Samples][r-lance]
- **45**　2022-02-15，Esther Weon（Foxglove）。核验深度为官方发布文，另核对现行格式规范的 chunk/message index。 [Introducing the MCAP File Format][r-mcap]
- **46**　2023-02-16，Esther Weon（Foxglove）。核验深度为官方发布文，机器人本地暂存及回传。 [Announcing Foxglove Edge Sites][r-edge]
- **47**　2026-11-03，Foxglove。核验深度为官方变更记录，慢网超时与 multipart 并发。 [Foxlet v1.8.0][r-foxlet]
- **48**　2026-05，Nikolaus West（Rerun）。核验深度为官方架构复盘，采集、查看、训练共用数据层。 [A new data layer for robot learning][r-rerun]
- **49**　2026-08-18，Adrian Macneil（Foxglove）。核验深度为官方发布文，索引图像后进行语义搜索。 [Introducing Semantic Search][r-semfox]
- **50**　2026-11-17，Mike Guida、Alex Issa（Foxglove）。核验深度为官方发布与研发案例，另核对 Manage datasets、Access and export datasets、Delete a recording 的现行语义。 [Introducing Foxglove Datasets][r-fox]
- **51**　2026-11-18，Xuanyu Zhan、Jack Ye、Dan Rammer（LanceDB）。核验深度为企业版官方工程文，测量边界为表中新行可检索。 [Introducing LanceDB Realtime Engine: Streaming Writes You Can Query in Milliseconds][r-lre]
- **52**　2025-06-16，NVIDIA GR00T 团队。核验深度为官方工程文，GR00T-Dreams 的视频过滤与逆动力学。 [Enhance Robot Learning with Synthetic Trajectory Data Generated by World Foundation Models][r-nvd]
- **53**　2026-08-06 首发，2026-09-16 公布完整双层数据，Reka AI。核验深度为团队自述，家庭片段的过滤、人审、导出字段。 [RekaDaily-10k: Collecting 10,000+ Hours of Egocentric Household Manipulation Data][r-reka]
- **54**　2026-11-27 版，Tau Robotics, Inc.。核验深度为发布方服务政策，§2–3、§8–10、§13，区别政策承诺与独立测试。 [Service Privacy Policy][r-tau]
- **55**　2025-06-11，MLflow 项目团队。核验深度为官方发布和 API 定义，模型标识及输入数据引用。 [MLflow 3][r-mlflow]
- **80**　2026-06-08，Kindly Robotics Team。核验深度为官方设计说明，作者明示尚无临床部署、入组或 IRB 批准，未实际处理首例撤回。 [What HIPAA-Compliant Robot Training Data Actually Looks Like][r-kindly]
- **82**　2026-04-07，AGIBOT（智元）。核验深度为官方发布，明确保留且标注 error-recovery trajectories。 [AGIBOT Open-Sources ‘AGIBOT WORLD 2026’ Dataset to Accelerate Embodied AI Development][r-agibot]
- **83**　2026-08-07 发布的 7 月月报，ChanChan Mao（LanceDB）。核验深度为官方月报，原题、客户名称、100 Hz、GOP 与复盘直链均可核。 [⚡ Multi-Bit RaBitQ Without Refine, 🌋 Bytedance’s Lance-Based AI Stack, 🤖 Lance for Embodied AI Data][r-lancemonth]
- **84**　2024-10-30，Mark Raasveldt、Hannes Mühleisen（DuckDB）。核验深度为官方工程文，数据库管辖范围内的并发事务、WAL 与恢复。 [Analytics-Optimized Concurrent Transactions][r-ducktx]

### 开源社区的原始 Issue、RFC 与合并记录（12 项）

- **56**　2025-07-31，核验时 Open，RMichaelSwan，ros2/rosbag2，MichaelOrlov 回应。核验深度为GitHub Issue，现场使用者报告与维护者诊断意见。 [Bag recorder sometimes loses/skips data on bag split (#2108)][r-rosissue]
- **57**　2025-06-26 合并，MichaelOrlov 等，ros2/rosbag2。核验深度为GitHub 已合并 PR，rolling 分支。 [Add callbacks for messages loss statistics (#2039)][r-rosfix]
- **58**　2026-05-05 提交，06-22 关闭，HariKrishnan06082k，Hugging Face LeRobot，CarolinePascal 回应。核验深度为GitHub Issue，维护者解释同步快照约定后关闭。 [IndexError in decode_video_frames_torchcodec when using real hardware timestamps (frame index out of bounds) (#3513)][r-timing]
- **59**　2026-07-22 提交，nevertmr，Hugging Face LeRobot。核验深度为GitHub Issue，现场样本、旧库计数及修后复测。 [clear_episode_buffer() does not delete video staging frames, so discarded takes get encoded into the re-recorded episode's video (#4109)][r-redobug]
- **60**　2026-05-27 提案，07-27 合并，MihaiAnca13 等，Hugging Face LeRobot。核验深度为GitHub 已合并 PR，修复录制端。 [fix(datasets): clear video frame staging on episode reset (#3683)][r-redofix]
- **61**　2025-10-23 提交，10-29 关闭，11月有后续复测，ruslan-roboto，foxglove/mcap。核验深度为GitHub Issue，日志、回复与另一种错误的区别。 [mcap recover exits successfully, but the recovered file is not readable (#1474)][r-mcissue]
- **62**　2025-10-29 合并，bennetthardwick，foxglove/mcap。核验深度为GitHub 已合并 PR，修复 statistics 写入。 [go: fix statistics writing when channel for channel count doesn't exist (#1477)][r-mcfix]
- **63**　2026-08-28 合并，AyushExel 等，Hugging Face LeRobot。核验深度为GitHub 已合并 PR，读路径。 [feat(datasets): native support for LeRobot datasets stored as LanceDB datasets (#4363)][r-reader]
- **64**　2026-09-18 提交，核验时 Open，yanghua，Hugging Face LeRobot。核验深度为GitHub 设计议题，基于提案指定版本的跨表一致性分析。 [feat(datasets): add storage-format-aware writer routing and a native Lance write backend (#4665)][r-writer]
- **65**　2026-11-23 提交，核验时 Open，anHappyDog，RLinf/RLinf。核验深度为GitHub Issue，两个 rank 的最小复现，未独立复现。 [\[Bug\]: OpenPI SFT restarts the data stream on resume (#1923)][r-resume]
- **66**　2026-06-01 提案，06-03 有维护者答复，stark256-spec、dolfinus，OpenLineage。核验深度为GitHub RFC/讨论，系统粒度和逐消息开销。 [Proposal: Streaming lineage extension — W3C trace context propagation for Kafka/Pinot real-time pipelines (#4588)][r-olissue]
- **67**　2026-08-14 合并，Maciej Obuchowski 等，OpenLineage。核验深度为GitHub 已合并 PR，另核对规范的 observed、declared 和实体层级。 [spec: add explicit lineage facet (#4804)][r-olpr]

### 监管部门的原始核查（1 项）

- **68**　2026-09-14 韩文原稿，09-23 英文发布，韩国个人信息保护委员会（PIPC）。核验深度为监管机构调查通报及官方英文页面，五个在韩品牌、端/App/服务端。 [The PIPC Issues Recommendations on Robot Vacuum Makers][r-pipc]

### 项目规范、接口和可实际查看的配套数据卡（10 项）

- **69**　2025-04 修订论文附录 G 对应补充包，页面未单列首次上传月，2026-11 核验，Karl Pertsch / DROID 合作组。核验深度为作者数据卡，逐文件核对覆盖数。 [DROID Annotations][r-droidrelease]
- **70**　2026-10 论文配套 release-1，2026-11 核验数据卡，Lars Ankile 等，Mulligan 团队。核验深度为作者数据卡，校正后初态、三组最终分子与分母。 [mulligan/real-square-d2-r05-eval][r-mulleval]
- **71**　2026-10 论文配套 release-1，2026-11 核验数据卡，Lars Ankile 等，Mulligan 团队。核验深度为作者数据卡，前序筛选批次的单独归档。 [mulligan/real-square-d2-r05-screen][r-mullscreen]
- **72**　2023-10 论文配套仓库，2026-11 核验当前文档，Open X-Embodiment Collaboration。核验深度为作者仓库，动作坐标和位置/增量/速度的说明。 [open_x_embodiment][r-oxerepo]
- **73**　2022-02 首发，2026-11 核验现行版，规范页未标初次发布日期，Foxglove / MCAP 项目。核验深度为官方二进制规范，Chunk Index 与 Message Index。 [MCAP Format Specification][r-mcapsp]
- **74**　2021-02 论文配套项目，2026-11 核验当前源文件，文件日期不作首发日期，DeepMind Reverb 项目。核验深度为官方接口源文件，SampleInfo 的字段。 [reverb/replay_sample.py][r-reverbapi]
- **75**　2026-11 Datasets 首发，2026-11 核验现行文档，Foxglove。核验深度为官方文档，缺失源录制的版本和受影响 episode。 [Manage datasets][r-foxmg]
- **76**　2026-11 Datasets 首发，2026-11 核验现行文档，Foxglove。核验深度为官方文档，流式读取、下载和 manifest。 [Access and export datasets][r-foxex]
- **77**　2026-08 规范增补合并，2026-11 核验现行文档，OpenLineage 项目。核验深度为官方规范，Dataset、Field、Job 以及运行时归属。 [Lineage Job Facet][r-olsp]
- **78**　2025-06 MLflow 3 发布，2026-11 核验现行 API，接口页未列独立首发月，MLflow 项目。核验深度为官方 API，Dataset.source 对变换后输入的可重建性说明。 [MLflow REST API — Dataset][r-mlapi]

[r-rlds]: https://arxiv.org/abs/2111.02767
[r-oxe]: https://arxiv.org/abs/2310.08864
[r-umi]: https://arxiv.org/html/2402.10329v3
[r-remix]: https://arxiv.org/html/2408.14037v1
[r-vocal]: https://arxiv.org/html/2408.02243v2
[r-robodm]: https://arxiv.org/html/2505.15558v1
[r-egodex]: https://arxiv.org/html/2505.11709v3
[r-deminf]: https://arxiv.org/abs/2502.08623
[r-cupid]: https://arxiv.org/html/2506.19121v2
[r-force]: https://arxiv.org/html/2509.19047v1
[r-libplus]: https://arxiv.org/html/2510.13626v3
[r-sop]: https://arxiv.org/abs/2601.03044
[r-user]: https://arxiv.org/html/2602.07837v6
[r-rocur]: https://arxiv.org/html/2602.18742v2
[r-ratio]: https://arxiv.org/html/2604.13645v1
[r-safe]: https://arxiv.org/html/2606.00773v3
[r-wla]: https://arxiv.org/html/2606.05979v1
[r-bench]: https://arxiv.org/html/2606.04233v1
[r-dreamx]: https://arxiv.org/html/2606.04811v1
[r-help]: https://arxiv.org/html/2607.09776v2
[r-maniguard]: https://arxiv.org/html/2608.17386v1
[r-forget]: https://arxiv.org/html/2608.20784v1
[r-concord]: https://arxiv.org/html/2609.05756v1
[r-mull]: https://arxiv.org/html/2610.05882v1
[r-cura]: https://arxiv.org/html/2610.38221v1
[r-tuco]: https://arxiv.org/html/2610.05407v1
[r-simguard]: https://arxiv.org/html/2610.41857v2
[r-roll]: https://arxiv.org/html/2611.03168v2
[r-batch]: https://arxiv.org/html/2611.10148v1
[r-emma]: https://arxiv.org/html/2611.33765v1
[r-reverb]: https://arxiv.org/abs/2102.04736
[r-egoems]: https://arxiv.org/html/2511.09894v1
[r-privacy]: https://petsymposium.org/popets/2024/popets-2024-0146.pdf
[r-droid]: https://arxiv.org/html/2403.12945v2
[r-dexport]: https://arxiv.org/html/2610.32969v1
[r-egost]: https://arxiv.org/html/2611.30490v1
[r-hil]: https://hil-serl.github.io/static/hil-serl-paper.pdf
[r-pi]: https://arxiv.org/html/2511.14759v1
[r-robocap]: https://arxiv.org/html/2611.26916v1
[r-csim]: https://vbn.aau.dk/en/publications/exact-and-efficient-similar-subtrajectory-search-integrating-cons/
[r-star]: https://link.springer.com/chapter/10.1007/978-981-95-4158-4_36
[r-v3]: https://huggingface.co/blog/lerobot-datasets-v3
[r-v7]: https://huggingface.co/blog/lerobot/lerobot-release-v070
[r-lance]: https://www.lancedb.com/blog/china-merchants-lancedb-story
[r-mcap]: https://foxglove.dev/blog/introducing-the-mcap-file-format
[r-edge]: https://foxglove.dev/blog/announcing-foxglove-edge-sites
[r-foxlet]: https://docs.foxglove.dev/changelog/foxlet/v1.8.0
[r-rerun]: https://rerun.io/blog/data-layer-for-robot-learning
[r-semfox]: https://foxglove.dev/blog/introducing-semantic-search
[r-fox]: https://foxglove.dev/blog/introducing-foxglove-datasets
[r-lre]: https://www.lancedb.com/blog/lancedb-real-time-engine
[r-nvd]: https://developer.nvidia.com/blog/enhance-robot-learning-with-synthetic-trajectory-data-generated-by-world-foundation-models/
[r-reka]: https://reka.ai/labs/research/rekadaily-10k-egocentric-household-manipulation-data
[r-tau]: https://www.tau-robotics.com/service-privacy
[r-mlflow]: https://mlflow.org/releases/3/
[r-rosissue]: https://github.com/ros2/rosbag2/issues/2108
[r-rosfix]: https://github.com/ros2/rosbag2/pull/2039
[r-timing]: https://github.com/huggingface/lerobot/issues/3513
[r-redobug]: https://github.com/huggingface/lerobot/issues/4109
[r-redofix]: https://github.com/huggingface/lerobot/pull/3683
[r-mcissue]: https://github.com/foxglove/mcap/issues/1474
[r-mcfix]: https://github.com/foxglove/mcap/pull/1477
[r-reader]: https://github.com/huggingface/lerobot/pull/4363
[r-writer]: https://github.com/huggingface/lerobot/issues/4665
[r-resume]: https://github.com/RLinf/RLinf/issues/1923
[r-olissue]: https://github.com/OpenLineage/OpenLineage/issues/4588
[r-olpr]: https://github.com/OpenLineage/OpenLineage/pull/4804
[r-pipc]: https://pipc.go.kr/eng/user/ltn/new/noticeDetail.do?bbsId=BBSMSTR_000000000001&nttId=3185
[r-droidrelease]: https://huggingface.co/KarlP/droid
[r-mulleval]: https://huggingface.co/datasets/mulligan/real-square-d2-r05-eval
[r-mullscreen]: https://huggingface.co/datasets/mulligan/real-square-d2-r05-screen
[r-oxerepo]: https://github.com/google-deepmind/open_x_embodiment
[r-mcapsp]: https://mcap.dev/spec
[r-reverbapi]: https://github.com/google-deepmind/reverb/blob/master/reverb/replay_sample.py
[r-foxmg]: https://docs.foxglove.dev/docs/data/datasets/manage-datasets
[r-foxex]: https://docs.foxglove.dev/docs/data/datasets/read
[r-olsp]: https://openlineage.io/docs/spec/facets/job-facets/lineage/
[r-mlapi]: https://mlflow.org/docs/latest/api_reference/rest-api.html#mlflowdataset
[r-mixrig]: https://arxiv.org/html/2602.09722v1
[r-kindly]: https://www.kindlyrobotics.com/blog/2026-06-08-hipaa-compliant-robot-training-data
[r-lotus]: https://www.vldb.org/pvldb/vol18/p4171-patel.pdf
[r-agibot]: https://www.agibot.com/news/newsroom/agibot-open-sources-agibot-world-2026-da-54
[r-lancemonth]: https://www.lancedb.com/blog/newsletter-july-2026
[r-ducktx]: https://duckdb.org/2024/10/30/analytics-optimized-concurrent-transactions.html
