# zzzod-plugin-cultivate-planner 全生命周期项目计划

> 项目目标：为 `ZenlessZoneZero-OneDragon` 开发第三方插件 **养成材料规划（`cultivate_planner`）** 与配套浏览器脚本猫采集器。用户在真实浏览器打开绝区零官方养成指南页一键采集当前代理人练度、音擎与真实背包库存 JSON 并复制，粘贴至 OneDragon 插件后**纯离线自由调整多角色目标等级与策略**，自动计算净缺口与副本刷取次数并一键无损写入一条龙「体力计划」与「恶名狩猎计划」（无端口监听、不保存任何账号 Cookie）。

- **工作目录**：`zzzod-plugin-cultivate-planner/`（仓库根目录）
- **插件 ID (`APP_ID`)**：`cultivate_planner`
- **插件显示名 (`APP_NAME`)**：`养成材料规划`
- **目标兼容**：OneDragon 源码版 + RuntimeLauncher EXE 打包版（零网络、零端口监听、零第三方额外依赖）

---

## 阶段总览

| 阶段 | 名称 | 当前状态 | 说明 |
|---|---|---|---|
| Phase 0 | 环境搭建与官方插件规范对齐 | ✅ 已完成 | Mac Python 3.11 venv、目录规范、API 与插件规范核验 |
| Phase 1 | 数据采集方案验证与路线拍板 | ✅ 已完成 | 真号 PoC 探明纯 Python 直连触发 `10035` 风控；拍板「浏览器脚本猫一键采集复制 JSON → 手动粘贴导入插件（无监听）」 |
| Phase 2 | 离线逐级消耗引擎 + 快照解析 + 核算引擎 | ✅ 已完成 | 核验游戏解包逐级消耗表、实现 `offline_cost.py`、`snapshot.py`、3 合 1 低阶余量抵扣、拆卡与恶名狩猎分流 |
| Phase 3 | OneDragon 计划桥接层（`bridge/`） | ✅ 已完成 | 同进程读写 `ChargePlanConfig` / `NotoriousHuntConfig`、`plan_id` 托管替换、本地快照持久化 |
| Phase 4 | 浏览器脚本猫采集器 + PySide6 离线规划界面 | ✅ 已完成 | `userscript/zzz-onedragon-cultivate-exporter.user.js` + `SnapshotImportDialog` + `CultivatePlannerInterface` + `preview_ui.py` |
| Phase 5 | 插件装配与商店契约校验 | ✅ 已完成 | `plugin.json` (`risk: ["clipboard"]`) / `const.py` / `factory.py` / `app.py` / `app_setting.py` + 24 项单测 & `ruff` & `node --check` 全绿 |
| Phase 6 | 真实浏览器采集实测、体验优化与 Windows 端验收 | 进行中（v0.5.0 执行进度追踪与采集脚本引导已验收，待 Win 终验） | 真号采集全通 + 脚本 v0.4.0 方案 C 左右双栏与采集/复制双主按钮接力、本地时区导出 + 插件双主题样式系统、本地时区显示、滚屏防跳顶、筛选/快捷勾选、结构化缺口表格、设置页对齐与大额数值防截断 + 双排程策略（合并总算 / 按代理人顺位）、可拖拽顺位工作台、通用资源沉底策略、深度追猎三态、周本共享配额修复与同步防呆 + 执行进度追踪与采集脚本配置引导；待同步 Windows 验收 |

---

## Phase 0~1：规范调研与采集路线验证

- [x] 完成 OneDragon 插件架构、计划 schema、数据源、跨平台环境四维调研
- [x] 真号 PoC 验证国服扫码登录、`getUserGameRolesByCookie`、`badge` 换 `e_nap_token`、`getFp` 消除 `10041`，实测探明 `avatar_basic_list` / `item_list` 触发 `10035` 风控门控
- [x] 确认采用 **方案 A（无监听）**：真实浏览器官方养成页 + 脚本猫采集复制 `cultivate_snapshot_v1` JSON → 粘贴至插件纯离线核算

**验证结果**：已避开纯 Python 直连风控与无 `QtWebEngine` 打包限制；插件本身不再保存 Cookie，也不监听任何本地端口。  
**阻塞项**：无

---

## Phase 2~3：核心离线计算引擎与 OneDragon 桥接层

- [x] 从 `zzz-nanoka-data-0delay` 核验绝区零精确逐级消耗表（代理人 S/A 1→60 900k EXP + 800k 丁尼、普通技 1→12 500k 丁尼、核心技 0→F 405k 丁尼 + 60 高维 + 9 周本、音擎 S/A/B 600k/480k/360k EXP）
- [x] 实现 `cultivate_planner/core/offline_cost.py`（含 7 特性 / 7 属性完整 3.x 映射与 10/20/30/40/50 突破边界判断）
- [x] 实现 `cultivate_planner/core/snapshot.py`（`cultivate_snapshot_v1` JSON 解析、序列化、`plan_from_snapshot` 0ms 离线核算入口）
- [x] 增强 `cultivate_planner/core/calculator.py` 与 `material_map.py`：支持按规范化中文名匹配库存、自动把同家族未消耗的绿/蓝余量纳入 3:1 向上合成抵扣、51 个副本坐标全部通过 OneDragon `CompendiumService` 校验
- [x] 实现 `cultivate_planner/bridge/plan_sync.py` 与 `state_store.py`（托管 `plan_id` 增量替换 + 本地快照持久化）

**验证结果**：`test_calculator.py`、`test_material_map.py`、`test_offline_snapshot.py`、`test_plan_sync.py` 全绿。  
**阻塞项**：无

---

## Phase 4~5：脚本猫采集器、PySide6 界面与插件装配

- [x] 编写 `userscript/zzz-onedragon-cultivate-exporter.user.js`：
  - `@run-at document-start` 只读嗅探官方页面 `fetch` / `XMLHttpRequest` 的 `uid`/`region`/`x-rpc-*` 请求头，复用真实浏览器登录态与设备指纹
  - 浮窗一键读取全量代理人与音擎，勾选目标角色后用 `1→60 / 1→12 / 1→7` 只读探针获取每角色专属高维数据/周本材料映射及全三阶真实背包库存
  - 一键复制脱敏 `cultivate_snapshot_v1` JSON 到剪贴板（支持下载 `.json` 文件兜底，不含任何 Cookie）
- [x] 改造 `cultivate_planner/ui/planner_interface.py` 与 `snapshot_import_dialog.py`：
  - 支持「从剪贴板一键导入」与「粘贴 / 导入 JSON 文件」
  - 导入后自动预填勾选角色并 0ms 离线核算；调整目标等级、技能、核心技、音擎或换算策略均即时重算
  - 一键写入同进程 `ChargePlanConfig` 与 `NotoriousHuntConfig`
- [x] 更新 `cultivate_planner/app.py`、`plugin.json`（`risk: ["clipboard"]`）、`scripts/preview_ui.py`、`README.md`

**验证结果**：
- `pytest -q tests`：**23 passed in 0.60s**（含无头 PySide6 导入快照 → 自动离线核算 → 写入真实 YAML 端到端测试）
- `ruff check cultivate_planner scripts tests`：**All checks passed!**
- `node --check userscript/zzz-onedragon-cultivate-exporter.user.js`：**JS syntax OK!**

**阻塞项**：无

---

## Phase 6：真实浏览器采集实测与 Windows 端集成验收

- [x] 在真实已登录 Chrome 官方养成指南页注入运行 `userscript/zzz-onedragon-cultivate-exporter.user.js`，全流程采集 64 位代理人（已拥有 33）、106 把音擎（已持有 63）、36 项真实库存与 5 位角色核心材料映射（零风控，输出 `cultivate_snapshot_v1` 30.4 KB）
- [x] 真号数据实锤核验全部 4 项边界点：
  1. 浏览器原生会话 + `act-api-takumi.mihoyo.com` 稳定无 `10035`；修复非聚焦标签页 `navigator.clipboard.writeText` 阻塞问题并增加同步「复制 JSON」按钮与 15s 请求超时
  2. 6 影画角色技能等级（妮可 `[14,11,11,11,11]`、露西 `[14,14,13,14,14]`、未升级 6 影角色 `[5,5,5,5,5]`）实锤包含 `+4` 影画追加，`strip_mindscape_bonus=True` 完全正确
  3. 音擎突破档实锤为 0-based（`0..5`，如 40 级未突破 `promotes=3`、已突破 `promotes=4`），与 `offline_cost.py` 100% 对齐；并补充由 `consume - need_get` 反推绿/蓝经验书紫等效库存
  4. 23 条生成的体力计划全部通过 OneDragon `ChargePlanConfig.validate_item()` 校验；3.4 极新 BOSS 材料（`高维数据：劣梦残纱`、`劫日凶刃`）因 OneDragon 主仓 `compendium_data.yml` 尚未收录，被安全拦截并清晰告警
- [x] 脚本猫采集器 v0.2 优化（`userscript/zzz-onedragon-cultivate-exporter.user.js`）：
  - 宽屏卡片行展示每位代理人的稀有度（S/A）、影画、等级/突破上限（`Lv.50/50 待突破` vs `Lv.40/50` vs `Lv.60 满级`）、核心技、剥离影画后的基础技能与专属音擎状态（已装备 / 仓库已持有未装备 / 未持有）
  - 新增分组筛选（已拥有 / S 级 / A 级 / 未满级 / 未拥有）、等级升降序切换与一键勾选（全选 S 级 / 全选 A 级 / 全选全部 / 仅选未满级 / 清空）及采集进度条/中途停止
  - 默认勾选「仅核算专属音擎（含仓库未装备）」，探针优先拉取专属音擎改装组件库存并写入 `weapon_policy: "signature_only"`
- [x] 核心专武策略与未装备专武核算（`models.py` / `offline_cost.py` / `snapshot.py` / `config.py`）：
  - 新增 `WeaponPlanPolicy`（默认 `SIGNATURE_ONLY`、支持 `SIGNATURE_OR_EQUIPPED` / `EQUIPPED_ONLY` 0ms 切换）与统一解析函数 `resolve_effective_weapon()`
  - 持有但未装备的专属音擎自动按仓库最高 `(level, promotes)` 起点计入；未持有专武默认跳过；修复同款多把音擎时装备 Lv.0 错配 Lv.60 的边界问题
- [x] 插件界面与显示逻辑重构（`planner_interface.py` / `target_edit_dialog.py` / `preview_ui.py`）：
  - 顶部统一导入/一键写入操作栏 + 4 项核心 KPI 指标卡（预计电量/天数、目标进度、体力计划条数、恶名狩猎条数）+ 去重核算提示横幅
  - 改为 `SegmentedWidget` 4 分页工作区（`培养目标` / `刷本计划` / `材料缺口` / `核算与写入设置`），消除多层大表格纵向堆叠
  - 目标页新增快速批量导入（S/A/全部/未满级）、批量预设/清理已达标、音擎策略快捷切换、搜索与筛选，并清晰展示当前→目标等级/突破/基础技/专武状态
  - 材料页默认开启「仅显示有缺口材料」+ 分类筛选 + 数值右对齐与缺口高亮；完成 `--demo` 与 `--live` 无头渲染截图自检（修复表格重绘残留控件与 PySide6 对齐弃用告警）
- [x] 双端体验深度重构与专业化验收（脚本 v0.4.0 + 插件 UI v2.1）：
  - **浏览器采集脚本 v0.4.0（方案 C 宽版左右双栏浮窗）**（`userscript/zzz-onedragon-cultivate-exporter.user.js`）：
    - 左栏 276px 控制区（2×2 账号摘要卡 + 垂直两阶段进度追踪器 + 顺序接力双主按钮「1 采集快照数据」→「2 复制快照 JSON」+ 「下载 JSON 文件」与语义状态区），右栏全高独立滚动预览区（支持筛选/搜索/排序与实时 `采集中`/`已采` 卡片状态），窄屏自动回退上下结构；
    - 修复 `exported_at` 与下载文件名时区偏差，改为 `formatLocalIsoTimestamp()` 输出本地时区 ISO 8601；全量采用内联 SVG 图标（零 Emoji）。
  - **插件双主题样式系统、实机细节修复与交互升级**（`cultivate_planner/ui/styles.py` / `planner_interface.py` / `target_edit_dialog.py` / `snapshot_import_dialog.py` / `models.py` / `calculator.py`）：
    - 顶部卡片重塑为标题状态徽章（`format_sync_timestamp()` 自动将 UTC `Z` 及带偏移时间转为本机时区显示）+ 独立关键库存信息条 + 4 张语义色条 KPI 卡 + 琥珀提示横幅，InfoBar 移至右下角防遮挡，全面适配浅色与深色双主题；
    - 培养目标页移除添加/删除代理人按钮，全量同步快照代理人；新增 7 个互斥视图筛选胶囊与 5 个快捷勾选按钮，彻底修复勾选/取消勾选时滚动条跳回顶部问题；
    - 刷本计划页新增 `ShortfallBadgeItem` 结构化缺口数据，按副本关卡聚合渲染拆卡排期与绿/蓝/紫/高维/周本彩色品阶徽章并放宽「预计电量」列至 116px（防 5–6 位数截断），材料缺口页放宽数值与「净缺口」列至 124/148px（防千万级丁尼截断），同时保证写入 OneDragon 的原始拆卡条目完整无损；
    - 核算与写入设置页统一两张卡片 5 列网格（固定 112px 标签列）并用细水平分隔线将复选框清晰分组对齐；
  - **全局文案专业化审计与自动化测试补强**：全面清理 `0ms` / `一键` / 口语黑话 / UI 图标 Emoji 与旧版按钮名残留，补强滚屏防跳顶、筛选与快捷勾选、结构化缺口聚合写入、本地时区格式化、大额列宽防截断、全局文案卫生等回归测试并同步更新 `README.md`。
- [x] 双排程策略、通用资源沉底、深度追猎三态与同步防护升级（`models.py` / `calculator.py` / `snapshot.py` / `config.py` / `state_store.py` / `app.py` / `styles.py` / `planner_interface.py` / `preview_ui.py`）：
  - **核心串行排程引擎与周本配额修复**：新增 `PlanScheduleMode`（`AGGREGATE` / `SEQUENTIAL_AGENT`）、`CommonResourcePriority`（默认 `DENNY_GLOBAL_LAST`，支持 `DENNY_AND_EXP_GLOBAL_LAST` / `FOLLOW_AGENT`）与 `DeepPursuitScope`（`DISABLED` / `FIRST_AGENT` / `ALL_AGENTS`，向后兼容旧 `allow_deep_pursuit`）；实现跨代理人串行库存池、`CONSERVATIVE_UP` 按需最小合成（保留 `mod 3` 余数给后序代理人）与全类别刷本余料结转（不污染真实背包显示，保证双模式总电量与总卡数数学守恒）；统一修复多 Boss 场景下 `weekly_free_hunt_quota` 重复扣减缺陷；
  - **独立顺位持久化与可拖拽顺位工作台**：在 `InstancePlannerState` 新增 `priority_avatar_ids` 与 `ordered_enabled_targets()`（UI 与 `app.py` 后台节点共享，取消勾选、切页与重导快照均完整保留顺位）；在「按代理人顺位」模式下展示培养顺位摘要条与行内 `#1/#2` 徽章，切入「已勾选」或点击「调整顺位」进入内嵌 `DraggableList` 拖拽工作台（支持拖拽、置顶/上移/下移、配置目标与重置默认顺位）；
  - **阶段分组计划预览与 OneDragon 写入防护**：「刷本计划」按 `stage_key` 分段聚合，插入轻量跨列分组头展示本段电量、累计毕业天数及各顺位预扣丁尼沉底状态（`库存丁尼可直接满足` / `另需 X 万丁尼（已沉底）`），并保证跨角色同名副本不误合并；体力计划超过 30 条时温和提示分批推进或切换经验沉底；新增 `last_written_snapshot_at` 校验（快照未更新且旧托管项已有 `run_times > 0` 时弹出二次确认防误清零）与 `daily_reset_plan_times` 只读检测提醒。
- [x] 3.4 新副本材料映射对齐与官方插件市场收录准备（`v0.3.1` / `versionCode: 4`）：
  - 拉取最新主程序仓库至同级目录 `../ZenlessZoneZero-OneDragon`（含 PR #3113 3.4 副本）；
  - 在 `material_dungeon_map.json` 补齐挽昼对应的 3.4 专业挑战室（`高维数据：劣梦残纱` → `复写体·僭越者`）与恶名狩猎（`劫日凶刃` → `新生之结·无名容盏`）映射并补充单测；
  - 对照 `OneDragon-Anyone/plugin-market` 审核规则在 `plugin.json` 补齐 `filesystem` 风险标签并升版至 `0.3.1`。
- [x] 实战模拟室智能拆卡策略与快照自动恢复加固（`v0.4.0` / `versionCode: 5`）：
  - 新增 `CardSplitStrategy`（默认 `AUTO_DAILY` 按每日估算电量自动选取最大可整除卡数：240/320 → 4 卡、300 → 5 卡，支持固定 1~5 卡），解决每日定时一条龙固定 5 卡（100 电量）在 240/320 电量下余留溢出的问题；
  - 在「刷本计划」工具栏与「核算与写入设置」接入拆卡策略双向联动控件与实时余留状态徽章；
  - 加固快照持久化与重开自动恢复：补齐 `equipped_weapon.promotes` 序列化、Windows 原子替换 `PermissionError` 回退、UTF-8 BOM 兼容、`showEvent` 跨入口/切实例自动刷新、损坏/写入错误显式提示，以及导入弹窗「载入上次快照」功能。
- [x] 刷本计划执行进度追踪与官方养成页入口（`v0.5.0` / `versionCode: 6`）：
  - 新增 `cultivate_planner/bridge/plan_progress.py`：写入时通过 `PlanSyncResult` 与 `InstancePlannerState` 持久化 1:1 `written_charge_plan_ids` / `written_notorious_hunt_ids` 映射与方案指纹 `last_written_plan_hash`，按 `plan_id` 精确读取 OneDragon 实时 `run_times` 并二次核验副本目标未原地改配（老状态兜底多趟签名匹配）；自动联动折算深度追猎双队列重叠场次、明细行进度与剩余电量，区分未收录跳过项与手动移除项，按未截断 `raw_run_times` 精确核算降卡增次已耗电量；
  - `state_store.py` 新增线程锁、线程隔离临时文件与 `(mtime_ns, size, blake2b)` 状态指纹 `state_stamp()`，`showEvent`、`_refresh_live_progress()`、`_save_state()`、`_on_write_plans_clicked()` 与 `import_snapshot()` 同步校验并合并外部写入元数据，防止 `app.py` 后台写入或跨入口修改状态后内存态过期、反写覆盖或产生孤儿计划；
  - `styles.py` / `planner_interface.py` 对齐 `PrioritySummaryStrip` 规范新增 40px `PlanProgressStrip`（自适应百分比 + 无边框扁平进度条 + 自动省略明细 + 紧凑刷新图标按钮）、`PlanProgressCell`（`QProgressBar` 最小宽归零防超列，未写入/方案变更时自动隐藏该列并跳过构造控件）、`ShortfallCellWidget` 按实测像素宽度动态折行与精简 `InventoryStrip` 标签，确保默认 `1140×760` 宿主窗口下 6 字技能芯片、带单位条目与大额库存均零裁切；
  - `const.py` 新增 `OFFICIAL_GUIDE_CN_URL` / `OFFICIAL_GUIDE_GLOBAL_URL` 及 ScriptCat / Tampermonkey / jsDelivr / GitHub Raw 采集脚本安装常量，新增支持无边框滚动、主题热切换与外链失败反馈的 `userscript_guide_dialog.py` 三步引导弹窗（弹窗 `exec()` 后均释放 `deleteLater()`）；头部信息条右侧复用 `DropDownPushButton + RoundMenu` 提供「养成页与脚本」下拉入口，`SnapshotImportDialog` 同步提供「安装采集脚本」快捷按钮；
  - 补充 `tests/test_plan_progress.py`、`tests/test_plan_sync.py` 与 `tests/test_ui_and_plugin_contract.py` 回归测试，`scripts/preview_ui.py` 新增 `--simulate-progress`、`--width`、`--height` 预览参数。
- [x] 排程策略「按养成阶段（阶段与角色顺序可调）」（`v0.6.0` / `versionCode: 10`）：
  - **模型与配置**：`PlanScheduleMode.PHASE='agent_phase'`、`PhaseOrder`（三阶段全部 6 种排列，默认 `avatar_skill_weapon` 等级优先；含技能优先与音擎优先）、`PhaseDennyPriority`（`follow_phase` / `denny_global_last`）；`AgentPlanStage` 补充阶段字段（`stage_label` / `phase_key` / `agent_count` / `missing_agents` / `unplanned_note`），新增 `PlanCalculationSummary.phase_avatar_stages` 保存阶段内按角色顺位的各段摘要；新增结构化 `CostIssue` 挂在 `AvatarCalcResponse.cost_issues`；`CultivatePlannerConfig` 持久化 `phase_order` / `phase_denny_priority`（非法值回退默认并写回）；旧模式 `FIRST_AGENT` 在阶段模式下按 `DISABLED` 生效但保留偏好；
  - **排程引擎**：抽出 `_StagePoolScheduler` 统一顺位与阶段排程（阶段为主序、阶段内按「培养顺位」逐位代理人扣库存/3 合 1/取整/结转余料并共享周本免费额度；阶段间共享库存、余料不回写）；新增 `_run_phase_planning` / `_split_response_by_phase` / `_phase_demand_stats`；阶段 1 `phase:avatar`（等级与突破）、阶段 2 `phase:skill`（技能与核心）、阶段 3 `phase:weapon`（音擎），角色段键为 `phase:<key>:agent:<id>`；全局沉底为 `deferred_common`；深度追猎在阶段模式仅支持关闭 / 全部已勾选；
  - **写入与回读**：沿用上游 `written_charge_plan_ids / written_notorious_hunt_ids` 持久化映射并按 `plan_id` 精确直查；`_match_entries` 在映射长度与条目数不一致时全部判未匹配（不回退签名匹配），无映射时兼容旧签名匹配；换序导致指纹变化后旧映射不再加载；
  - **界面**：`STAGED_SCHEDULE_MODES` 分段展示，下拉显示「按养成阶段（阶段与角色顺序可调）」，新增 `PlanPhaseStrip` 阶段摘要条、`_build_phase_stage_header` 阶段分组头与 `_build_phase_avatar_stage_header` 阶段内角色段头（阶段兜底保留三个阶段头，按「阶段 → 角色顺位 #1/#2」两级分组）；新增 `PhaseOrderEditor` 阶段顺序卡片编辑器（点选任意两张卡片交换位置）；阶段模式复用「培养顺位」摘要条与拖拽工作台（与顺位模式共享顺位）；设置页与快捷行提供阶段丁尼下拉并双向同步；
  - **验收与测试**：A01 三人样例阶段汇总 2940/11100/1440、人数 2/3/1、阶段内角色段随顺位排序；A02 阶段内按角色顺位结转余料；A03 跟随阶段与全局沉底的丁尼结转；A04 阶段顺序（6 种排列、技能优先/音擎优先、音擎材料始终留在音擎阶段）与禁用音擎培养；A05 全局沉底与合并总算在全部策略组合下实际卡数与总电量守恒；A06 周本共享额度与深度追猎范围；A07 空/部分/免费周本/已齐/仅沉底丁尼状态；A08 核心映射缺失告警与补齐后消除；A09 配置默认值/校验/持久化/旧配置兼容；A10 同签名跨阶段写入回读按 `plan_id` 不串段且手动计划隔离；A11 换序后旧进度失效直至重新同步；A12 1140×760 / 1008×680 三模式四页无横向溢出；A13 阶段内共享库存分配随角色顺位变化；界面覆盖阶段模式顺位工作台调整、角色段头顺序与重启恢复。旧模式 5 组选项冻结基线 `tests/fixtures/legacy_schedule_baseline.json` 保持一致；
  - 单测共 **84 项**（含上游既有全部测试与阶段模式/A13 新增用例；本地 83 passed + 1 上游既有布局断言字体环境失败），`scripts/preview_ui.py --schedule` 新增 `phase`；阶段顺序由下拉改为点选两张卡片交换的 `PhaseOrderEditor`；「音擎经验提前」选项经评估收益有限已移除（音擎经验、改装组件、突破丁尼统一留在音擎阶段）。
- [ ] 将仓库同步至 Windows 端 OneDragon `plugins/.dev/zzzod-plugin-cultivate-planner/`
- [ ] 验收 Windows OneDragon 主窗口插件发现、设置页滑入/DPI 排版、写入计划后切回「体力计划 / 恶名狩猎」即时生效及热重载稳定性

**验证结果**：双端（插件浅/深双主题演示快照顺位/合并/养成阶段模式视觉验收）与全拆卡策略总电量守恒通过；`pytest -q tests`（83 passed + 1 failed：`test_host_default_window_populated_layout_zero_overflow` 为上游基线在本地字体环境既有的 123>108 断言失败，CI 通过）、`ruff check cultivate_planner tests`、`node --check` 全部通过。
**阻塞项**：待同步至 Windows 端 OneDragon 实机验收 GUI 集成与热重载
