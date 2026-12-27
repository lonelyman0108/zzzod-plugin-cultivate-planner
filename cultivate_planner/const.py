"""养成材料规划插件常量定义（严格对齐 OneDragon 插件规范）。"""

APP_ID = 'cultivate_planner'
APP_NAME = '养成材料规划'
DEFAULT_GROUP = False  # 独立应用（可在「应用运行」点击齿轮进入规划页，也可按需运行自动重算刷新）
NEED_NOTIFY = True
INTERNAL_APP = False

# 绝区零官方养成指南页（浏览器采集器运行页面）
OFFICIAL_GUIDE_CN_URL = 'https://act.mihoyo.com/zzz/gt/character-builder-h/index.html'
OFFICIAL_GUIDE_GLOBAL_URL = 'https://act.hoyolab.com/zzz/gt/character-builder-h/index.html'

# 配套浏览器脚本管理器与采集脚本安装链接（jsDelivr 国内优先，GitHub Raw 备用）
SCRIPTCAT_HOME_URL = 'https://docs.scriptcat.org/'
TAMPERMONKEY_HOME_URL = 'https://www.tampermonkey.net/'
USERSCRIPT_JSDELIVR_URL = (
    'https://cdn.jsdelivr.net/gh/lonelyman0108/zzzod-plugin-cultivate-planner@main/'
    'userscript/zzz-onedragon-cultivate-exporter.user.js'
)
USERSCRIPT_GITHUB_RAW_URL = (
    'https://raw.githubusercontent.com/lonelyman0108/zzzod-plugin-cultivate-planner/main/'
    'userscript/zzz-onedragon-cultivate-exporter.user.js'
)
