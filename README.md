# 养成材料规划（`cultivate_planner`）

[ZenlessZoneZero-OneDragon](https://github.com/OneDragon-Anything/ZenlessZoneZero-OneDragon) 第三方插件及配套浏览器脚本猫（ScriptCat）采集器。

在浏览器官方养成指南页完成两步采集导出代理人练度、专属音擎与背包库存 JSON，导入插件后可**纯离线核算**多代理人材料净缺口与副本刷取排期，并无损写入 OneDragon 的 **「体力计划」** 与 **「恶名狩猎」**。

---

## 核心特性

- **纯离线架构、无本地端口监听、不保存 Cookie**
  - 插件本体不包含任何网络请求或账号登录逻辑（仅声明 `clipboard` 剪贴板读取与 `filesystem` 本地快照导入/计划配置写入权限）；
  - 数据采集在本地浏览器官方养成指南页完成，导出快照仅包含练度、音擎目录与材料数量，不含任何 Cookie 或敏感凭据。
- **左右双栏采集器与顺序接力交互（v0.4.0）**
  - 右下角宽版左右双栏浮窗（窄屏自动切换为上下结构）：左栏提供 2×2 账号摘要、两阶段实时进度追踪器与清晰顺序接力的双主按钮，右栏全高独立滚动展示「代理人练度一览」（属性、特性、影画、等级/突破上限、核心技、5 项基础普通技、专属音擎状态及采集进度标签）；
  - **步骤 1（采集快照数据）**：单次点击自动串联「读取账号/全量代理人练度/音擎仓库 → 全量采集全部已拥有代理人的核心材料映射与真实背包库存」，导出时间戳携带本地时区偏移；
  - **步骤 2（复制快照 JSON）**：采集完成后自动升格为首要主按钮，点击在有效用户手势内稳定写入剪贴板（亦提供「下载 JSON 文件」兜底）；无需在浏览器端逐个勾选，筛选与勾选规划全部交由插件端处理。
- **精确离线逐级消耗引擎与专属音擎策略**
  - 内置经游戏数据核验的绝区零逐级消耗表（代理人 S/A 级 `1→60`、普通技 `1→12`、核心技 `0→F`、音擎 S/A/B 级 `0→60`）；
  - 默认策略为 **「仅核算已持有专属音擎（含仓库未装备）」**，并支持在插件内随时切换其他策略：
    | 专属音擎状态 | 默认策略处理方式 | 界面状态标注 |
    |---|---|---|
    | 已持有且已装备专属音擎 | 按当前装备等级与仓库匹配改装阶段核算至目标等级 | `专武·已装` |
    | 仓库已持有但未装备（空槽或装备其他音擎） | 自动采用仓库中该专属音擎的最高 `(level, promotes)` 作为起点核算 | `专武·仓库` |
    | 未持有专属音擎 | 默认跳过音擎消耗，避免为过渡音擎安排体力 | `未持有专武` |
    | 手动指定 / 切换策略 | 支持切换「优先已持有专属音擎，未持有则采用当前装备」「始终采用当前装备音擎」或在配置弹窗指定音擎 | 切换后自动重算 |
- **勾选式目标管理、三排程策略与可拖拽顺位工作台**
  - 导入快照后自动全量同步全部代理人至 **「培养目标」**，无需手动添加或删除代理人；
  - 提供互斥视图筛选胶囊（`已拥有` / `S 级` / `A 级` / `待培养` / `已勾选` / `已达标` / `未拥有`）与快捷勾选（`只选 S 级` / `只选 A 级` / `仅选未满级` / `全选` / `取消全选`）；
  - 支持三种排程策略即时切换：
    - **合并总算（按副本优先级）**：汇总全部已勾选代理人需求后统一扣除一次背包库存，按副本优先级统一排程；
    - **按代理人顺位（逐位完成）**：按自定义培养顺位（如 `A → C → B`）串行扣减共享库存并分段输出，优先完成前序代理人目标；通过 **「培养顺位摘要条」** 与 **「已勾选」拖拽顺位工作台** 支持拖拽卡片、置顶/上移/下移与重置默认顺位（取消勾选、切页或重新导入快照均完整保留既有顺位）；
    - **按养成阶段（阶段与角色顺序可调）**：**阶段为主序、阶段内按「培养顺位」逐个完成**。阶段顺序用三张阶段卡片自由调整（点选任意两张卡片交换位置）：默认 `角色等级与突破 → 技能与核心 → 音擎`（全队等级优先），也可选 `技能与核心 → 角色等级与突破 → 音擎`（技能优先）、`音擎 → 技能与核心 → 角色等级与突破` 等全部 6 种排列；每个阶段内复用同一份「培养顺位」摘要条/工作台（与顺位模式共享顺位），逐位代理人扣共享库存、结转余料并共享周本免费额度；支持阶段丁尼策略（`跟随阶段` / `全局沉底`）。「刷本计划」按 **「阶段 → 阶段内角色顺位」两级分组** 展示阶段头（阶段人数 / 本段电量 / 状态 / 进度）与 `#1/#2` 角色段头，顶部「阶段摘要条」汇总三阶段人数、电量与状态；阶段模式不提供深度追猎 `仅首位待培养代理人`（按 `关闭` 生效，切回顺位模式保留原偏好）。写入回读按 `plan_id` 精确映射，同签名跨阶段/跨角色条目不串段；
  - **「刷本计划」** 在合并模式下按副本关卡聚合展示拆卡排期与绿/蓝/紫/高维/周本彩色品阶缺口徽章；在顺位与养成阶段模式下按阶段分组展示本段电量、累计毕业天数与丁尼沉底状态，写入时与预览 1:1 一致完整输出全部拆卡条目；全面适配浅色与深色双主题。
  - **执行进度追踪**：「刷本计划」页顶部新增紧凑执行进度总览条（进度条、百分比、已执行场次、完成项数、剩余电量与预计天数及刷新图标按钮），写入计划后自动展开表格 **「执行进度」** 列展示行内场次与进度条（未写入或方案变更时隐藏该列以保持界面简洁），顺位模式分组头同步展示本段执行进度；在打开/切回「刷本计划」页、写入计划后及点击刷新按钮时读取一次 OneDragon 实时 `run_times`（不做定时轮询），按写入时的 `plan_id` 精确匹配托管条目（注：若 OneDragon 计划开启「循环」，整轮全部完成后下一轮执行时宿主会自动清零 `run_times`）；修改方案但尚未重新写入时提示先写入，避免旧计划进度误对应新方案。
  - **官方养成页与采集脚本配置引导**：头部信息条右侧提供「养成页与脚本」下拉按钮（国服米游社 / 国际服 HoYoLAB 直达，以及三步式「安装 / 配置采集脚本」引导弹窗，支持浏览器打开 ScriptCat/Tampermonkey、jsDelivr 主链/GitHub Raw 备用链直装或复制安装链接），导入快照弹窗内亦提供快捷入口。
- **多代理人联合核算、通用资源沉底与安全无损写入**
  - 全部已勾选代理人统一扣除一次真实背包库存；顺位模式下采用低阶材料按需最小合成与刷本余料结转，确保双模式总电量与总卡数数学守恒；
  - **通用资源沉底策略（顺位模式生效）**：与「是否纳入丁尼/经验书」开关正交，默认 **「仅丁尼全局沉底」**（待全部顺位代理人硬材料完成后在队尾统一核算总丁尼，避免过早消耗体力刷取活动常赠丁尼），亦支持切换「丁尼与经验全局沉底」或「跟随代理人（角色内沉底）」；养成阶段模式下对应提供「阶段丁尼：跟随阶段 / 全局沉底」选项（全局沉底时与合并总算结果一致）；
  - 低阶富余材料按 `3:1` 自动向上合成抵扣高阶需求（支持「保守单向 3 合 1」与「官方双向折算」切换）；
  - 实战模拟室按期望中值或保守下界换算卡数，默认采用 **「自动匹配每日电量」** 拆卡策略（自然满体 240 与含汀曼特调 320 自动拆为 `4 卡/场` 80 电量，含浓缩咖啡 300 自动拆为 `5 卡/场` 100 电量），避免每日定时运行一条龙时因单场 100 电量余留 40 电量溢出；亦支持手动固定 `1~5 卡/场`；
  - 恶名狩猎全账号共享每周 3 次免费额度，并支持三态 **「深度追猎范围」**（`关闭（仅使用每周免费额度）` / `仅首位待培养代理人` / `全部已勾选代理人`）；
  - 通过 `plan_id` 托管插件写入的条目，更新计划时精准替换旧托管项，**完整保留手动配置的驱动盘或其他计划**；写入前自动检测未更新快照下的已执行进度（弹出确认防误清零）及 OneDragon「每日重置计划次数」设置冲突。

---

## 快速安装

### 第一步：安装浏览器配套采集脚本（支持远程安装与自动更新）

1. 在浏览器安装 **[ScriptCat（脚本猫）](https://docs.scriptcat.org/)** 或 **Tampermonkey** 扩展。
2. 打开以下链接安装脚本（脚本已内置 `@updateURL` 与 `@downloadURL`，后续版本更新时脚本管理器会自动检测）：
   - **jsDelivr CDN 镜像（国内推荐）**：  
     [安装 zzz-onedragon-cultivate-exporter.user.js（jsDelivr）](https://cdn.jsdelivr.net/gh/lonelyman0108/zzzod-plugin-cultivate-planner@main/userscript/zzz-onedragon-cultivate-exporter.user.js)
   - **GitHub Raw 直链（备用）**：  
     [备用安装链接（GitHub Raw）](https://raw.githubusercontent.com/lonelyman0108/zzzod-plugin-cultivate-planner/main/userscript/zzz-onedragon-cultivate-exporter.user.js)

> 若浏览器直接以纯文本方式打开链接而未唤起安装界面，请确认已启用脚本管理器扩展，或在扩展管理页选择「从链接导入」并粘贴上方任意一条 `.user.js` 链接。

---

### 第二步：安装 OneDragon 插件

插件不依赖任何额外第三方包，兼容 OneDragon 源码版与 RuntimeLauncher EXE 打包版。任选以下一种方式：

#### 方式 A：下载 Release ZIP 通过界面导入（推荐）
1. 前往本仓库 [Releases](https://github.com/lonelyman0108/zzzod-plugin-cultivate-planner/releases) 下载最新 `cultivate_planner.zip`。
2. 打开 OneDragon → **「插件 → 插件管理 → 导入 ZIP」**，选择 `cultivate_planner.zip` 完成安装。

#### 方式 B：手动复制插件目录
下载源码后，将仓库内的 **`cultivate_planner/`** 目录复制到 OneDragon 根目录下的 `plugins/` 中：
```text
<OneDragon根目录>/plugins/cultivate_planner/
├── plugin.json
├── __init__.py
├── const.py
├── factory.py
└── ...
```

#### 方式 C：开发模式 Git 克隆（便于通过 `git pull` 更新）
```powershell
cd <OneDragon根目录>\plugins\.dev
git clone https://github.com/lonelyman0108/zzzod-plugin-cultivate-planner.git
```
> 注意：OneDragon 插件扫描器出于安全会跳过符号链接（symlink），请勿使用 `mklink` 软链接挂载插件目录。

---

## 使用流程（3 步）

1. **在官方养成指南页完成两步采集**
   - 在浏览器打开绝区零官方养成指南页并登录账号：
     - 国服：`https://act.mihoyo.com/zzz/gt/character-builder-h/index.html`
     - 国际服：`https://act.hoyolab.com/zzz/gt/character-builder-h/index.html`
   - 点击页面右下角 **「采集至 OneDragon」** 悬浮按钮打开左右双栏采集面板：
     1. 点击左栏步骤 1 **「采集快照数据」**，脚本自动串联读取全部代理人练度与音擎仓库，并全量采集全部已拥有代理人的核心材料映射与真实背包库存（右栏实时更新每张代理人卡片与采集状态）；
     2. 采集完成后，点击左栏已激活的步骤 2 **「复制快照 JSON」** 写入剪贴板（也可点击 **「下载 JSON 文件」** 保存本地）。
2. **导入 OneDragon 插件并勾选培养目标**
   - 打开 OneDragon → **「应用运行 → 添加「养成材料规划」→ 点击齿轮」**（或「插件管理 → 养成材料规划 → 设置」）；
   - 点击右上角 **「从剪贴板导入」**（或 **「导入文件 / 粘贴」**），插件自动全量同步全部代理人；
   - 在 **「培养目标」** 分页中，使用快捷勾选（`只选 S 级` / `只选 A 级` / `仅选未满级` / `全选` / `取消全选`）、视图筛选胶囊、行内复选框与 **「配置目标」** 弹窗调整计划，在 **「刷本计划」** 与 **「材料缺口」** 分页核对关卡缺口与电量预估；写入后打开或切回 **「刷本计划」** 页（或点击总览条右侧刷新按钮）即可读取一条龙最新执行进度。
3. **写入一条龙计划**
   - 点击右上角 **「写入计划」**，切回 **「一条龙 → 体力计划 / 恶名狩猎」** 即可查看同步后的任务条目。

---

## 仓库结构

遵循 [OneDragon-Anyone/plugin-template](https://github.com/OneDragon-Anyone/plugin-template) 官方插件仓库规范：

```text
zzzod-plugin-cultivate-planner/
├── .github/workflows/
│   ├── validate.yml                 # PR / Push 自动执行官方插件规范与 ZIP 校验
│   └── release.yml                  # 推送 v* tag 自动打包 cultivate_planner.zip 并发布 Release
├── cultivate_planner/               # 插件本体（目录名 == APP_ID == plugin.json.id）
│   ├── plugin.json                  # 插件元数据与权限声明（risk: ["clipboard", "filesystem"]）
│   ├── __init__.py
│   ├── const.py                     # 插件身份与运行行为常量
│   ├── factory.py                   # ApplicationFactory 注册入口
│   ├── app.py                       # 离线重算与写入一条龙应用节点
│   ├── app_setting.py               # AppSettingProvider (SettingType.INTERFACE)
│   ├── config.py                    # 应用级策略配置持久化
│   ├── bridge/                      # OneDragon 计划同进程同步 & 本地快照存储
│   ├── core/                        # 离线逐级消耗引擎、快照解析、多代理人核算与拆卡
│   ├── data/                        # 绝区零全材料 → OneDragon 副本坐标映射表
│   └── ui/                          # PySide6 Fluent 双主题样式、分页规划界面与对话框
├── userscript/
│   └── zzz-onedragon-cultivate-exporter.user.js  # 配套两步式浏览器采集脚本（支持远程安装与自动更新）
├── scripts/
│   └── preview_ui.py                # 独立 PySide6 双主题界面预览与无头截图脚本
├── tests/                           # 离线消耗、专属音擎策略、副本坐标、计划同步、无头 UI 与文案回归单测
├── LICENSE                          # MIT License
└── README.md
```

---

## 常见问题（FAQ）

- **新版本刚上线的 BOSS 材料提示「暂未映射副本」如何处理？**
  - 插件严格校验副本坐标与 OneDragon `compendium_data.yml` 一致，防止写入未收录关卡导致运行异常；未收录材料会在顶部核算提示中列出并自动跳过写入。
  - 若需提前自定义补充映射，可在 `<OneDragon根目录>/plugin_data/cultivate_planner/custom_material_map.json` 中覆盖添加。
- **为什么 3 影画 / 5 影画代理人显示的技能等级比游戏内面板低 2 / 4 级？**
  - 官方详情接口返回的技能等级包含影画 `+2/+4` 加成，实际升级消耗依据基础技能等级 `1~12` 计算。插件默认自动剥离影画加成，可在「核算与写入设置」中按需开关。
- **为什么采集过程需要约 1 秒/位代理人的耗时？**
  - 采集阶段 1 通过批量接口快速同步全部代理人与仓库音擎；但阶段 2 获取每位代理人核心技对应的专业挑战室高维数据、恶名狩猎材料映射及实时背包库存需通过 `avatar_calc` 逐一查询。脚本采用低频串行请求（约 1 秒/位）以符合官方频率限制，避免触发风控校验。
- **「按养成阶段」模式下角色顺序怎么调整？为什么没有深度追猎的「仅首位待培养代理人」？**
  - 在「培养目标」页点击「调整顺位」，或在「已勾选」工作台拖拽角色卡片。两个排程模式共享同一份顺位。每个阶段只列出需要处理的角色，编号沿用全队顺位。例如第 1 位不需要培养音擎时，音擎阶段可以直接从 `#2` 开始。
  - 各阶段需要刷本的首位角色可能不同，因此阶段模式只提供「关闭」和「全部已勾选代理人」。从顺位模式带入的「仅首位」按关闭执行，切回顺位模式时恢复。
- **「恶名狩猎」和「深度追猎」的场次要相加吗？**
  - 不用。例如某个角色还需 4 场周本，安排 3 场免费和 1 场深度追猎后，阶段进度按 4 场算。筛选「体力计划」或「恶名狩猎」只改变可见明细，不改变阶段和角色的进度。若已写入的关卡被删除或改配，阶段会提示「进度未匹配」，核对后可重新写入。

---

## 本地开发与发版

```bash
# 运行全部单元测试（需同级目录存在 ZenlessZoneZero-OneDragon 源码）
QT_QPA_PLATFORM=offscreen PYTHONPATH=.:../ZenlessZoneZero-OneDragon/src pytest -v tests

# 代码规范检查与脚本语法检查
ruff check cultivate_planner scripts tests
node --check userscript/zzz-onedragon-cultivate-exporter.user.js

# 启动独立 PySide6 界面预览（--demo 内置示例，--live 加载 .poc_cache/live_snapshot.json，--schedule aggregate|sequential|phase，--theme light|dark）
python scripts/preview_ui.py --demo --schedule sequential --theme light
python scripts/preview_ui.py --demo --schedule phase --theme light
python scripts/preview_ui.py --demo --schedule sequential --theme dark
```

### 发布新版本（GitHub Actions 自动构建 `cultivate_planner.zip`）
1. 递增 [cultivate_planner/plugin.json](cultivate_planner/plugin.json) 中的 `version` 与 `versionCode`（`versionCode` 必须严格递增）；若更新了采集脚本，同步递增 `userscript/zzz-onedragon-cultivate-exporter.user.js` 中的 `@version`。
2. 提交代码并推送对应 tag：
   ```bash
   git tag v0.1.0
   git push origin main --tags
   ```
3. GitHub Actions 的 `Release Plugin` 工作流会自动执行官方校验、打包 `cultivate_planner.zip` 并创建 GitHub Release。

---

## 开源协议

基于 [MIT License](LICENSE) 开源。本项目为第三方社区插件，与米哈游（miHoYo / HoYoverse）无官方关联。
