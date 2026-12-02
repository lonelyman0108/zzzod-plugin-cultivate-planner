# 养成材料规划（`cultivate_planner`）

[ZenlessZoneZero-OneDragon](https://github.com/OneDragon-Anything/ZenlessZoneZero-OneDragon) 第三方插件 + 配套浏览器脚本猫（ScriptCat）采集器。

在浏览器官方养成指南页一键采集当前代理人练度、专属音擎与真实背包库存 JSON，复制粘贴至插件后即可**完全离线、0ms 实时核算**多角色净缺口与刷本排期，并一键无损写入 OneDragon 的 **「体力计划」** 与 **「恶名狩猎」**。

---

## 核心特性

- **纯离线、零端口监听、不存储 Cookie**
  - 插件本体不包含任何网络请求或账号登录代码（仅声明 `clipboard` 剪贴板读取权限）；
  - 数据采集完全在你的真实浏览器官方养成页内完成，导出内容仅含练度与材料数量快照，不含任何 Cookie 或敏感凭据。
- **0ms 离线自由调整目标**
  - 内置经游戏数据核验的绝区零精确逐级消耗引擎（代理人 S/A `1→60`、普通技 `1→12`、核心技 `0→F`、音擎 S/A/B `0→60`）；
  - 一次采集导入后，可在插件内随时增删角色、调整目标等级与技能、切换核算策略，即时重算，无需反复回浏览器采集。
- **专属音擎智能策略（含仓库未装备专武）**
  - 默认策略为 **「仅核算已持有专属音擎（含仓库未装备）」**，也可在插件内 0ms 切换其他口径：
    | 专武状态 | 默认策略处理方式 | 界面标注 |
    |---|---|---|
    | 已持有且已装备专武 | 按当前装备等级与仓库匹配改装档计至目标等级 | `专武·已装` |
    | 仓库已持有但未装备（空槽或装着其他过渡音擎） | 自动读取仓库该专武的最高 `(level, promotes)` 作为起点计至目标等级 | `专武·仓库未装` |
    | 未持有专武 | 默认跳过音擎消耗（避免误刷过渡音擎） | `未持有专武(不计)` |
    | 手动指定 / 切换策略 | 支持切换「优先专武，无则跟当前装备」「始终跟随当前装备」或在编辑弹窗手动指定音擎 | 0ms 实时重算 |
- **多角色联合精准核算与拆卡**
  - 全部已启用目标合并消耗后**统一扣除一次真实背包库存**；
  - 自动把低阶富余绿/蓝材料按 `3:1` 向上合成抵扣高阶需求（支持「保守单向 3 合 1」与「官方双向折算」切换）；
  - 实战模拟室按期望中值 / 保守下界换算所需卡数，并自动拆分为 `floor(C/5) + r`（不浪费多余电量）；
  - 恶名狩猎默认走每周 3 次免费周本，仅在勾选「深度追猎」时才将溢出缺口写入体力计划（60 电量/场）。
- **同进程无损写入一条龙**
  - 通过 `plan_id` 托管插件写入的条目，刷新时精准替换旧托管项，**完整保留手动配置的驱动盘/其他计划**；
  - 写入后切回「一条龙 → 体力计划 / 恶名狩猎」立即生效。

---

## 快速安装

### 第一步：安装浏览器配套采集脚本（支持远程一键安装与自动更新）

1. 在浏览器安装 **[ScriptCat（脚本猫）](https://docs.scriptcat.org/)** 或 **Tampermonkey** 扩展。
2. 点击以下链接一键安装脚本（脚本已内置 `@updateURL` / `@downloadURL`，后续仓库更新版本号时脚本猫会自动检测并更新）：
   - **GitHub Raw 直链（推荐，推代码即时生效）**：  
     [一键安装 zzz-onedragon-cultivate-exporter.user.js](https://raw.githubusercontent.com/lonelyman0108/zzzod-plugin-cultivate-planner/main/userscript/zzz-onedragon-cultivate-exporter.user.js)
   - **jsDelivr CDN 备用链（国内直连加速）**：  
     [备用安装链接（jsDelivr）](https://cdn.jsdelivr.net/gh/lonelyman0108/zzzod-plugin-cultivate-planner@main/userscript/zzz-onedragon-cultivate-exporter.user.js)

> 如果浏览器直接打开显示纯文本而未弹出脚本猫安装页，请确认已启用脚本猫扩展，或在脚本猫管理页选择「从链接导入」并粘贴上方任意一条 `.user.js` 链接即可。

---

### 第二步：安装 OneDragon 插件

插件零额外第三方依赖，兼容 OneDragon 源码版与 RuntimeLauncher EXE 打包版。任选以下一种方式：

#### 方式 A：下载 Release ZIP 通过界面导入（推荐）
1. 前往本仓库 [Releases](https://github.com/lonelyman0108/zzzod-plugin-cultivate-planner/releases) 下载最新 `cultivate_planner.zip`。
2. 打开 OneDragon → **「插件 → 插件管理 → 导入 ZIP」**，选择 `cultivate_planner.zip` 即可自动安装。

#### 方式 B：手动复制插件目录
下载源码后，将仓库内的 **`cultivate_planner/`** 单目录复制到 OneDragon 根目录下的 `plugins/` 中：
```text
<OneDragon根目录>/plugins/cultivate_planner/
├── plugin.json
├── __init__.py
├── const.py
├── factory.py
└── ...
```

#### 方式 C：开发模式 Git 克隆（方便随仓库 `git pull` 更新）
```powershell
cd <OneDragon根目录>\plugins\.dev
git clone https://github.com/lonelyman0108/zzzod-plugin-cultivate-planner.git
```
> 注意：OneDragon 插件扫描器出于安全会跳过符号链接（symlink），请勿使用 `mklink` 软链接挂载插件目录。

---

## 使用流程（3 步）

1. **在官方养成指南页一键采集快照**
   - 打开绝区零官方养成指南页并登录账号：
     - 国服：`https://act.mihoyo.com/zzz/gt/character-builder-h/index.html`
     - 国际服：`https://act.hoyolab.com/zzz/gt/character-builder-h/index.html`
   - 点击页面右下角 **「🐉 采集到 OneDragon」** 浮窗：
     1. 点 **「1. 读取代理人与音擎」**（查看所有角色等级/突破上限/核心技/基础技能与专武持有状态）；
     2. 用顶部快捷按钮一键勾选 **S 级 / A 级 / 全部 / 未满级** 或按需手动勾选（勾选角色用于拉取核心技高维数据与周本 BOSS 材料映射及背包库存，约 1 秒/人）；
     3. 点 **「2. 采集库存并复制 JSON」**（自动复制到剪贴板，也可点「下载 JSON」保存本地文件）。
2. **粘贴导入到 OneDragon 插件并调整目标**
   - 打开 OneDragon → **「应用运行 → 添加「养成材料规划」→ 点击齿轮」**（或「插件管理 → 养成材料规划 → 设置」）；
   - 点击右上角 **「从剪贴板导入」**（或「粘贴 / 导入文件」）；
   - 在 **「培养目标」** 分页中使用「快速批量导入 / 批量操作 / 编辑」自由调整目标等级、技能、核心技与音擎策略，在 **「刷本计划」** 与 **「材料缺口」** 分页核对缺口与电量预估。
3. **一键写入一条龙计划**
   - 点击右上角 **「一键写入计划」**，切回 **「一条龙 → 体力计划 / 恶名狩猎」** 即可看到更新后的任务卡片。

---

## 仓库结构

遵循 [OneDragon-Anyone/plugin-template](https://github.com/OneDragon-Anyone/plugin-template) 官方插件仓库规范：

```text
zzzod-plugin-cultivate-planner/
├── .github/workflows/
│   ├── validate.yml                 # PR / Push 自动执行官方插件规范与 ZIP 校验
│   └── release.yml                  # 推送 v* tag 自动打包 cultivate_planner.zip 并发布 Release
├── cultivate_planner/               # 插件本体（目录名 == APP_ID == plugin.json.id）
│   ├── plugin.json                  # 插件元数据与权限声明（risk: ["clipboard"]）
│   ├── __init__.py
│   ├── const.py                     # 插件身份与运行行为常量
│   ├── factory.py                   # ApplicationFactory 注册入口
│   ├── app.py                       # 离线重算与写入一条龙应用节点
│   ├── app_setting.py               # AppSettingProvider (SettingType.INTERFACE)
│   ├── config.py                    # 应用级策略配置持久化
│   ├── bridge/                      # OneDragon 计划同进程同步 & 本地快照存储
│   ├── core/                        # 离线逐级消耗引擎、快照解析、多角色核算与拆卡
│   ├── data/                        # 绝区零全材料 → OneDragon 副本坐标映射表
│   └── ui/                          # PySide6 Fluent 分页规划界面与对话框
├── userscript/
│   └── zzz-onedragon-cultivate-exporter.user.js  # 配套脚本猫采集脚本（支持远程安装/自动更新）
├── scripts/
│   └── preview_ui.py                # 独立 PySide6 界面预览与无头截图脚本
├── tests/                           # 离线消耗、专武策略、副本坐标、计划同步与无头 UI 单测
├── LICENSE                          # MIT License
└── README.md
```

---

## 常见问题（FAQ）

- **新版本刚出的 BOSS 材料提示「暂未映射副本」怎么办？**
  - 插件严格校验副本坐标与 OneDragon `compendium_data.yml` 对齐，避免写入非法关卡导致运行异常；未收录材料会清晰提示并自动跳过写入。
  - 若需提前自定义补充映射，可在 `<OneDragon根目录>/plugin_data/cultivate_planner/custom_material_map.json` 中覆盖添加。
- **为什么 3 影画 / 5 影画角色显示的技能等级比游戏面板低 2 / 4 级？**
  - 官方详情接口返回的技能等级包含影画 `+2/+4` 加成，而实际升级材料按基础技能等级 `1~12` 消耗，插件默认已自动剥离加成（可在「核算与写入设置」中随时开关）。
- **采集脚本为什么只对勾选的角色发 `avatar_calc` 探针？**
  - `batch_avatar_detail_v2` 和 `item_list` 会一次性拉全所有角色和仓库音擎；但每个角色核心技对应的高维数据/周本 BOSS 材料映射和真实背包库存需要通过 `avatar_calc` 获取，按勾选范围逐个低频请求（约 1 秒/人）可避免触发官方频率风控。

---

## 本地开发与发版

```bash
# 运行全部单元测试（需同级目录存在 ZenlessZoneZero-OneDragon 源码）
QT_QPA_PLATFORM=offscreen PYTHONPATH=.:../ZenlessZoneZero-OneDragon/src pytest -v tests

# 代码规范检查与脚本语法检查
ruff check cultivate_planner scripts tests
node --check userscript/zzz-onedragon-cultivate-exporter.user.js

# 启动独立 PySide6 界面预览（--demo 内置示例，--live 加载本地 .poc_cache/live_snapshot.json）
python scripts/preview_ui.py --demo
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
