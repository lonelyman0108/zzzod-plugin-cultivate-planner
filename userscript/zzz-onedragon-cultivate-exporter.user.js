// ==UserScript==
// @name         绝区零 OneDragon 养成材料快照采集器
// @namespace    https://github.com/lonelyman0108/zzzod-plugin-cultivate-planner
// @version      0.2.0
// @description  在绝区零官方养成指南页一键采集当前代理人练度、专属音擎（含仓库未装备）与真实背包库存，复制 cultivate_snapshot_v1 JSON 粘贴至 OneDragon「养成材料规划」插件（纯本地复制，无端口监听、不导出 Cookie）。
// @author       lonelyman0108
// @license      MIT
// @homepageURL  https://github.com/lonelyman0108/zzzod-plugin-cultivate-planner
// @supportURL   https://github.com/lonelyman0108/zzzod-plugin-cultivate-planner/issues
// @updateURL    https://raw.githubusercontent.com/lonelyman0108/zzzod-plugin-cultivate-planner/main/userscript/zzz-onedragon-cultivate-exporter.user.js
// @downloadURL  https://raw.githubusercontent.com/lonelyman0108/zzzod-plugin-cultivate-planner/main/userscript/zzz-onedragon-cultivate-exporter.user.js
// @match        https://act.mihoyo.com/zzz/gt/character-builder-h/*
// @match        https://act.hoyolab.com/zzz/gt/character-builder-h/*
// @run-at       document-start
// @grant        GM_setClipboard
// @grant        unsafeWindow
// ==/UserScript==

(function () {
  'use strict';

  const SCHEMA_VERSION = 'cultivate_snapshot_v1';
  const PAGE_WIN = typeof unsafeWindow !== 'undefined' ? unsafeWindow : window;
  const IS_GLOBAL = location.hostname.includes('hoyolab.com');
  const API_HOST_LIST = IS_GLOBAL ? 'sg-act-public-api.hoyolab.com' : 'act-api-takumi.mihoyo.com';
  const API_HOST_CALC = IS_GLOBAL ? 'sg-act-public-api.hoyolab.com' : 'act-api-takumi.mihoyo.com';
  const ROLE_API_URL = IS_GLOBAL
    ? 'https://api-account-os.hoyolab.com/binding/api/getUserGameRolesByCookieToken?game_biz=nap_global'
    : 'https://api-takumi.mihoyo.com/binding/api/getUserGameRolesByCookie?game_biz=nap_cn';

  const CORE_LABELS = { 1: '0', 2: 'A', 3: 'B', 4: 'C', 5: 'D', 6: 'E', 7: 'F' };
  const NORMAL_SKILL_TYPES = [0, 2, 6, 1, 3]; // 普/闪/支/特/连

  // 被动捕获官方页面自己发出的合法请求头与查询参数（只读观察，不干预原页面）
  const captured = {
    uid: '',
    region: '',
    headers: {},
    calcHeaders: {},
    basicList: null,
    itemList: null,
  };

  function captureFromUrlAndHeaders(rawUrl, headerObj) {
    try {
      const u = new URL(rawUrl, location.href);
      if (!u.pathname.includes('/event/nap_cultivate_tool/')) return;
      const uid = u.searchParams.get('uid');
      const region = u.searchParams.get('region');
      if (uid) captured.uid = uid;
      if (region) captured.region = region;

      const isCalc = u.pathname.includes('avatar_calc');
      const target = isCalc ? captured.calcHeaders : captured.headers;
      if (headerObj) {
        for (const [k, v] of Object.entries(headerObj)) {
          const lk = k.toLowerCase();
          if (lk.startsWith('x-rpc-') && v) {
            target[lk] = String(v);
            if (!captured.headers[lk]) captured.headers[lk] = String(v);
          }
        }
      }
    } catch (_) {
      // ignore invalid URL
    }
  }

  function extractHeadersMap(headersInit) {
    const out = {};
    if (!headersInit) return out;
    if (headersInit instanceof Headers) {
      headersInit.forEach((v, k) => { out[k] = v; });
    } else if (Array.isArray(headersInit)) {
      for (const [k, v] of headersInit) out[k] = v;
    } else if (typeof headersInit === 'object') {
      Object.assign(out, headersInit);
    }
    return out;
  }

  // Hook fetch（只读嗅探请求头和已拉取的列表，避免多余请求）
  const origFetch = PAGE_WIN.fetch;
  if (typeof origFetch === 'function') {
    PAGE_WIN.fetch = function (input, init) {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      const hdrs = extractHeadersMap((init && init.headers) || (input && input.headers));
      captureFromUrlAndHeaders(url, hdrs);
      const p = origFetch.apply(this, arguments);
      if (url.includes('/event/nap_cultivate_tool/user/avatar_basic_list') || url.includes('/event/nap_cultivate_tool/user/item_list')) {
        p.then((res) => {
          try {
            res.clone().json().then((body) => {
              if (body && body.retcode === 0 && body.data) {
                if (url.includes('avatar_basic_list')) captured.basicList = body.data;
                if (url.includes('item_list')) captured.itemList = body.data;
              }
            }).catch(() => {});
          } catch (_) {}
        }).catch(() => {});
      }
      return p;
    };
  }

  // Hook XMLHttpRequest（官方 H5 常用 axios/XHR）
  const origOpen = PAGE_WIN.XMLHttpRequest.prototype.open;
  const origSetHeader = PAGE_WIN.XMLHttpRequest.prototype.setRequestHeader;
  const origSend = PAGE_WIN.XMLHttpRequest.prototype.send;

  PAGE_WIN.XMLHttpRequest.prototype.open = function (_method, url) {
    this.__odUrl = typeof url === 'string' ? url : String(url || '');
    this.__odHeaders = {};
    return origOpen.apply(this, arguments);
  };
  PAGE_WIN.XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
    if (this.__odHeaders) this.__odHeaders[k] = v;
    return origSetHeader.apply(this, arguments);
  };
  PAGE_WIN.XMLHttpRequest.prototype.send = function () {
    if (this.__odUrl && this.__odUrl.includes('/event/nap_cultivate_tool/')) {
      captureFromUrlAndHeaders(this.__odUrl, this.__odHeaders);
      this.addEventListener('load', () => {
        try {
          const body = JSON.parse(this.responseText);
          if (body && body.retcode === 0 && body.data) {
            if (this.__odUrl.includes('avatar_basic_list')) captured.basicList = body.data;
            if (this.__odUrl.includes('item_list')) captured.itemList = body.data;
          }
        } catch (_) {}
      });
    }
    return origSend.apply(this, arguments);
  };

  // ─── 辅助工具 ──────────────────────────────────────────────

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function readCookie(name) {
    const m = document.cookie.match(new RegExp('(?:^|;\\s*)' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  }

  function stripMindscapeBonus(rawLv, rank) {
    const bonus = rank >= 5 ? 4 : (rank >= 3 ? 2 : 0);
    return Math.max(1, Math.min(12, Number(rawLv || 1) - bonus));
  }

  function requiredWeaponPromotes(level) {
    const lv = Math.max(0, Math.min(60, Number(level || 0)));
    return lv <= 10 ? 0 : Math.floor((lv - 1) / 10);
  }

  function weaponCapFromPromotes(promotes) {
    return Math.min(60, (Math.max(0, Number(promotes || 0)) + 1) * 10);
  }

  function avatarCapFromPromotes(promotes) {
    return Math.min(60, Math.max(1, Number(promotes || 1)) * 10);
  }

  function resolveSignatureStatus(av, weaponMap) {
    const sigId = Number(av.signature_weapon_id || 0);
    const sigInfo = sigId ? weaponMap.get(sigId) : null;
    const eq = av.equipped_weapon || null;
    const sigOwnedList = (sigInfo && Array.isArray(sigInfo.owned)) ? sigInfo.owned : [];
    const sigEquipped = Boolean(eq && sigId && Number(eq.weapon_id) === sigId);
    const sigOwned = sigEquipped || sigOwnedList.length > 0;
    const eqSummary = eq ? `${eq.name} Lv.${eq.level}` : '';

    if (sigEquipped) {
      const matches = sigOwnedList.filter((o) => Number(o.level) === Number(eq.level));
      const promotes = matches.length > 0
        ? Math.max(...matches.map((o) => Number(o.promotes || 0)))
        : requiredWeaponPromotes(eq.level);
      const cap = weaponCapFromPromotes(promotes);
      return {
        kind: 'equipped_sig',
        sigOwned: true,
        sigName: eq.name || (sigInfo && sigInfo.name) || '',
        level: Number(eq.level || 0),
        promotes,
        cap,
        maxed: Number(eq.level || 0) >= 60,
        eqSummary,
      };
    }

    if (sigOwned && sigOwnedList.length > 0) {
      const best = sigOwnedList.reduce((acc, cur) => {
        if (!acc) return cur;
        if (Number(cur.level) !== Number(acc.level)) {
          return Number(cur.level) > Number(acc.level) ? cur : acc;
        }
        return Number(cur.promotes) > Number(acc.promotes) ? cur : acc;
      }, null);
      const lv = Number((best && best.level) || 0);
      const promotes = Number((best && best.promotes) || 0);
      const cap = weaponCapFromPromotes(promotes);
      return {
        kind: 'owned_unequipped_sig',
        sigOwned: true,
        sigName: (sigInfo && sigInfo.name) || `#${sigId}`,
        level: lv,
        promotes,
        cap,
        maxed: lv >= 60,
        eqSummary,
      };
    }

    return {
      kind: 'missing_sig',
      sigOwned: false,
      sigName: (sigInfo && sigInfo.name) || '',
      level: eq ? Number(eq.level || 0) : 0,
      promotes: eq ? requiredWeaponPromotes(eq.level) : 0,
      cap: eq ? weaponCapFromPromotes(requiredWeaponPromotes(eq.level)) : 10,
      maxed: false,
      eqSummary,
    };
  }

  function isAgentUnmaxed(av, weaponMap, signatureOnly) {
    if (!av.unlocked) return false;
    if (av.level < 60) return true;
    if (((av.skills && av.skills[5]) || 1) < 7) return true;
    const sigSt = resolveSignatureStatus(av, weaponMap);
    if (signatureOnly) {
      return sigSt.sigOwned && !sigSt.maxed;
    }
    if (sigSt.sigOwned) return !sigSt.maxed;
    return Boolean(av.equipped_weapon && av.equipped_weapon.level < 60);
  }

  function buildHeaders(forCalc) {
    const pageVer = captured.headers['x-rpc-page'] || 'v2.6.14_apps-h_#';
    const base = {
      'Accept': 'application/json, text/plain, */*',
      'x-rpc-cultivate_source': 'pc',
      'x-rpc-is_teaser': '1',
      'x-rpc-platform': '4',
      'x-rpc-page': pageVer,
      'x-rpc-lang': IS_GLOBAL ? (readCookie('mi18nLang') || 'zh-cn') : 'zh-cn',
      'x-rpc-geetest_ext': JSON.stringify({
        gameId: 8,
        page: pageVer,
        viewSource: 1,
        actionSource: 132,
      }),
      ...captured.headers,
      ...(forCalc ? captured.calcHeaders : {}),
    };
    const fp = base['x-rpc-device_fp'] || readCookie('DEVICEFP') || localStorage.getItem('fp') || '';
    if (fp) base['x-rpc-device_fp'] = fp;
    const devId = base['x-rpc-device_id'] || readCookie('_MHYUUID') || '';
    if (devId) base['x-rpc-device_id'] = devId;
    const lrsag = base['x-rpc-lrsag'] || readCookie('e_lrsag') || '';
    if (lrsag !== undefined) base['x-rpc-lrsag'] = lrsag;
    if (forCalc) base['Content-Type'] = 'application/json;charset=UTF-8';
    return base;
  }

  async function apiRequest(url, method = 'GET', body = null, forCalc = false) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    const init = {
      method,
      credentials: 'include',
      headers: buildHeaders(forCalc),
      signal: controller.signal,
    };
    if (body !== null) {
      init.headers['Content-Type'] = 'application/json;charset=UTF-8';
      init.body = JSON.stringify(body);
    }
    try {
      const resp = await origFetch.call(PAGE_WIN, url, init);
      if (!resp.ok) throw new Error(`HTTP ${resp.status} (${url})`);
      const json = await resp.json();
      if (json.retcode !== 0) {
        if (json.retcode === 10035 || json.retcode === 10041) {
          throw new Error(`触发风控校验(retcode=${json.retcode})：请先在当前官方页面正常点开任意代理人完成加载后重试。`);
        }
        if (json.retcode === -100) {
          throw new Error('登录态已过期(-100)：请先在当前官方页面重新登录。');
        }
        throw new Error(`接口返回异常 retcode=${json.retcode}: ${json.message || ''}`);
      }
      return json.data;
    } finally {
      clearTimeout(timer);
    }
  }

  async function resolveRole() {
    const roleInfo = { uid: captured.uid, region: captured.region, nickname: '', level: 0 };
    try {
      const bizKey = IS_GLOBAL ? 'nap_global' : 'nap_cn';
      const lsRaw = localStorage.getItem(`@me/account-role-roleInfo-${bizKey}-production`);
      if (lsRaw) {
        const parsed = JSON.parse(lsRaw);
        const r = (parsed && (parsed.data || parsed.role || parsed)) || {};
        if (r.game_uid) roleInfo.uid = String(r.game_uid);
        if (r.region) roleInfo.region = String(r.region);
        if (r.nickname) roleInfo.nickname = String(r.nickname);
        if (r.level) roleInfo.level = Number(r.level);
      }
    } catch (_) {
      // fallback to API
    }
    if (!roleInfo.uid || !roleInfo.region) {
      try {
        const resp = await origFetch.call(PAGE_WIN, ROLE_API_URL, {
          method: 'GET',
          credentials: 'include',
          headers: { Accept: 'application/json' },
        });
        const json = await resp.json();
        if (json.retcode === 0 && json.data && Array.isArray(json.data.list) && json.data.list.length > 0) {
          const matched = json.data.list.find((r) => String(r.game_uid) === String(captured.uid)) || json.data.list[0];
          roleInfo.uid = String(matched.game_uid || roleInfo.uid);
          roleInfo.region = String(matched.region || roleInfo.region);
          roleInfo.nickname = String(matched.nickname || '');
          roleInfo.level = Number(matched.level || 0);
        }
      } catch (_) {
        // fallback to sniffed uid/region
      }
    }
    if (!roleInfo.uid || !roleInfo.region) {
      throw new Error('尚未识别到游戏 UID/区服：请确认当前网页已登录绝区零账号，并点击任意代理人后再试。');
    }
    return roleInfo;
  }

  function classifyCoreMaterials(skillConsume) {
    let expertName = '';
    let expertId = 0;
    let weeklyName = '';
    let weeklyId = 0;
    for (const item of skillConsume || []) {
      const name = String(item.name || '').trim().replace(/:/g, '：');
      const id = Number(item.id || 0);
      const cnt = Number(item.cnt || 0);
      if (!name || id === 10 || name.includes('丁尼') || name.includes('芯片') || name.includes('仓鼠笼')) {
        continue;
      }
      if (name.startsWith('高维数据：') || cnt === 60) {
        expertName = name;
        expertId = id;
      } else if (cnt === 9 || (id > 0 && !expertName && cnt > 0 && cnt <= 15)) {
        if (cnt === 9 || !weeklyName) {
          weeklyName = name;
          weeklyId = id;
        }
      }
    }
    return { expert_name: expertName, expert_id: expertId, weekly_name: weeklyName, weekly_id: weeklyId };
  }

  async function copyToClipboard(text) {
    if (typeof GM_setClipboard === 'function') {
      GM_setClipboard(text, 'text');
      return true;
    }
    if (navigator.clipboard && navigator.clipboard.writeText && document.hasFocus()) {
      try {
        await Promise.race([
          navigator.clipboard.writeText(text),
          new Promise((_, rej) => setTimeout(() => rej(new Error('clipboard timeout')), 1200)),
        ]);
        return true;
      } catch (_) {
        // fallback below
      }
    }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return Boolean(ok);
    } catch (_) {
      return false;
    }
  }

  function downloadJsonFile(text, filename) {
    const blob = new Blob([text], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  // ─── 浮窗状态与 UI ─────────────────────────────────────────

  const state = {
    role: null,
    avatars: [],
    weapons: [],
    weaponMap: new Map(),
    selectedIds: new Set(),
    filterMode: 'unlocked', // unlocked | S | A | unmaxed | locked
    sortAsc: false,         // false=等级降序, true=等级升序（低练优先）
    signatureOnly: true,    // 默认仅勾选专属音擎（含仓库已持有但未装备的专武）
    lastJson: '',
    busy: false,
    abortRequested: false,
  };

  function injectUI() {
    if (document.getElementById('od-zzz-fab')) return;

    const style = document.createElement('style');
    style.textContent = `
      #od-zzz-fab {
        position: fixed; right: 20px; bottom: 24px; z-index: 99999;
        background: linear-gradient(135deg, #212634, #171b24); color: #f6d55c;
        border: 1px solid #f6d55c88; border-radius: 999px; padding: 10px 16px;
        font-size: 13px; font-weight: 700; cursor: pointer;
        box-shadow: 0 8px 24px rgba(0,0,0,.42);
        font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
        transition: transform .15s ease, background .15s ease;
      }
      #od-zzz-fab:hover { background: #2a3142; transform: translateY(-1px); }
      #od-zzz-panel {
        position: fixed; right: 20px; bottom: 72px; width: min(560px, 94vw); max-height: 84vh;
        z-index: 99999; background: #141720; color: #e8ecf4;
        border: 1px solid #2e364a; border-radius: 14px; padding: 14px 16px;
        box-shadow: 0 16px 42px rgba(0,0,0,.62); display: none; flex-direction: column; gap: 10px;
        font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
        font-size: 12px;
      }
      #od-zzz-panel.open { display: flex; }
      .od-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
      .od-header { display: flex; align-items: center; gap: 8px; padding-bottom: 6px; border-bottom: 1px solid #252b3b; }
      .od-title { font-size: 14px; font-weight: 700; color: #f6d55c; }
      .od-role-pill { font-size: 11px; color: #b7c2da; background: #1f2533; border: 1px solid #2e364a; padding: 2px 8px; border-radius: 999px; }
      .od-spacer { flex: 1; }
      .od-btn {
        background: #232a3a; color: #e6ebf5; border: 1px solid #384259;
        border-radius: 7px; padding: 5px 10px; font-size: 12px; cursor: pointer;
        transition: background .12s ease, border-color .12s ease;
      }
      .od-btn:hover:not(:disabled) { background: #2f384e; border-color: #4d5b7a; }
      .od-btn:disabled { opacity: .45; cursor: not-allowed; }
      .od-btn-sm { padding: 3px 8px; font-size: 11px; }
      .od-btn-primary { background: #dfb235; color: #14171f; border-color: #f0c64f; font-weight: 700; }
      .od-btn-primary:hover:not(:disabled) { background: #edc247; }
      .od-btn-danger { background: #472429; color: #ffb3ba; border-color: #6e353d; }
      .od-btn-danger:hover:not(:disabled) { background: #5a2c33; }
      .od-pill-group { display: flex; gap: 4px; flex-wrap: wrap; }
      .od-pill {
        background: #1a1f2c; color: #9faac4; border: 1px solid #2b3346;
        border-radius: 999px; padding: 3px 9px; font-size: 11px; cursor: pointer;
      }
      .od-pill:hover { color: #e8ecf4; border-color: #465370; }
      .od-pill.active { background: #2f3a52; color: #f6d55c; border-color: #d4a72c88; font-weight: 600; }
      .od-input {
        flex: 1; min-width: 140px; background: #0e1118; color: #e8ecf4; border: 1px solid #2d3548;
        border-radius: 7px; padding: 5px 9px; font-size: 12px; outline: none;
      }
      .od-input:focus { border-color: #d4a72c; }
      .od-policy-bar {
        display: flex; align-items: center; gap: 8px; padding: 6px 10px;
        background: #1a1f2b; border: 1px solid #2a3245; border-radius: 8px; font-size: 11px; color: #c7d1e6;
      }
      .od-policy-bar label { display: flex; align-items: center; gap: 6px; cursor: pointer; user-select: none; }
      .od-select-summary { font-size: 11px; color: #9aa6c2; margin-left: auto; }
      #od-zzz-list {
        overflow-y: auto; max-height: 310px; min-height: 120px; border: 1px solid #252c3d;
        border-radius: 8px; padding: 6px; background: #0f121a;
        display: flex; flex-direction: column; gap: 4px;
      }
      .od-av-card {
        display: flex; align-items: flex-start; gap: 8px; padding: 7px 9px;
        border-radius: 7px; border: 1px solid transparent; background: #151924;
        cursor: pointer; user-select: none; transition: background .1s ease, border-color .1s ease;
      }
      .od-av-card:hover { background: #1c2231; border-color: #2f3950; }
      .od-av-card.selected { background: #1f2536; border-color: #d4a72c66; }
      .od-av-card input[type="checkbox"] { margin-top: 3px; accent-color: #dfb235; cursor: pointer; }
      .od-av-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 3px; }
      .od-av-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
      .od-av-name { font-weight: 700; font-size: 12.5px; color: #f0f3fa; }
      .od-badge {
        display: inline-block; padding: 1px 5px; border-radius: 4px; font-size: 10.5px;
        font-weight: 700; line-height: 1.4;
      }
      .od-b-s { background: #4d3b12; color: #ffd666; border: 1px solid #916d1c; }
      .od-b-a { background: #36224b; color: #d3a6ff; border: 1px solid #633d8c; }
      .od-b-rank { background: #232a3b; color: #a7b4cf; }
      .od-b-lv-max { background: #183629; color: #6fe3a8; }
      .od-b-lv-cap { background: #422e14; color: #ffbe5c; }
      .od-b-lv-mid { background: #1d2c44; color: #8cbcff; }
      .od-b-locked { background: #262933; color: #8c95ab; }
      .od-b-core-max { background: #183629; color: #6fe3a8; }
      .od-b-core-mid { background: #3d2c1b; color: #f6ba6f; }
      .od-av-sub { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 11px; color: #93a0ba; }
      .od-wp-eq { color: #96e0b8; }
      .od-wp-eq-low { color: #f7c56e; }
      .od-wp-bag { color: #66d9ff; font-weight: 600; }
      .od-wp-miss { color: #7e89a3; }
      .od-progress-wrap { height: 4px; background: #1d2230; border-radius: 999px; overflow: hidden; display: none; }
      .od-progress-wrap.show { display: block; }
      .od-progress-bar { height: 100%; width: 0%; background: linear-gradient(90deg, #dfb235, #74e0a3); transition: width .2s ease; }
      #od-zzz-log {
        background: #0b0e14; border: 1px solid #242b3c; border-radius: 7px;
        padding: 8px 10px; font-size: 11px; color: #a9b4cc; line-height: 1.5;
        max-height: 92px; overflow-y: auto; white-space: pre-wrap;
      }
    `;
    document.head.appendChild(style);

    const fab = document.createElement('button');
    fab.id = 'od-zzz-fab';
    fab.textContent = '🐉 采集到 OneDragon';
    document.body.appendChild(fab);

    const panel = document.createElement('div');
    panel.id = 'od-zzz-panel';
    panel.innerHTML = `
      <div class="od-header">
        <span class="od-title">OneDragon 养成快照采集器</span>
        <span class="od-role-pill" id="od-role-pill">未读取</span>
        <span class="od-spacer"></span>
        <button class="od-btn od-btn-sm" id="od-close-btn">收起</button>
      </div>

      <div class="od-row">
        <button class="od-btn od-btn-primary" id="od-load-btn">1. 读取代理人与音擎</button>
        <div class="od-pill-group" id="od-filter-pills">
          <button class="od-pill active" data-filter="unlocked">已拥有</button>
          <button class="od-pill" data-filter="S">S 级</button>
          <button class="od-pill" data-filter="A">A 级</button>
          <button class="od-pill" data-filter="unmaxed">未满级</button>
          <button class="od-pill" data-filter="locked">未拥有/预告</button>
        </div>
      </div>

      <div class="od-policy-bar">
        <label title="开启后：仅将已持有专属音擎纳入规划（仓库里持有但未装备的专武自动按最高等级/改装档计入；未持有专武的角色跳过音擎）">
          <input type="checkbox" id="od-sig-only-cb" checked />
          <span>当前仅勾选专属音擎（仓库已持有但未装备的专武自动按最高档计入）</span>
        </label>
      </div>

      <div class="od-row">
        <button class="od-btn od-btn-sm" id="od-pick-s">全选 S 级</button>
        <button class="od-btn od-btn-sm" id="od-pick-a">全选 A 级</button>
        <button class="od-btn od-btn-sm" id="od-pick-all">全选全部</button>
        <button class="od-btn od-btn-sm" id="od-pick-unmax">仅选未满级</button>
        <button class="od-btn od-btn-sm" id="od-pick-clear">清空</button>
        <span class="od-select-summary" id="od-select-summary">已选 0 位</span>
      </div>

      <div class="od-row">
        <input class="od-input" id="od-search" placeholder="搜索代理人名称 / 专属音擎名称..." />
        <button class="od-btn od-btn-sm" id="od-sort-btn">排序：等级降序</button>
      </div>

      <div id="od-zzz-list">
        <div style="color:#8892a8;padding:18px;text-align:center;">
          请先点击上方「1. 读取代理人与音擎」获取全部角色练度与仓库音擎。
        </div>
      </div>

      <div class="od-progress-wrap" id="od-progress-wrap"><div class="od-progress-bar" id="od-progress-bar"></div></div>

      <div class="od-row">
        <button class="od-btn od-btn-primary" id="od-export-btn" disabled>2. 采集库存并复制 JSON</button>
        <button class="od-btn od-btn-danger" id="od-stop-btn" style="display:none;">停止</button>
        <button class="od-btn" id="od-copy-btn" disabled>复制 JSON</button>
        <button class="od-btn" id="od-download-btn" disabled>下载 JSON</button>
      </div>

      <div id="od-zzz-log">就绪：直接复用当前官方页登录态，无本地监听端口，导出快照不含任何 Cookie。</div>
    `;
    document.body.appendChild(panel);

    const logEl = panel.querySelector('#od-zzz-log');
    const listEl = panel.querySelector('#od-zzz-list');
    const searchEl = panel.querySelector('#od-search');
    const rolePill = panel.querySelector('#od-role-pill');
    const selectSummaryEl = panel.querySelector('#od-select-summary');
    const loadBtn = panel.querySelector('#od-load-btn');
    const exportBtn = panel.querySelector('#od-export-btn');
    const stopBtn = panel.querySelector('#od-stop-btn');
    const copyBtn = panel.querySelector('#od-copy-btn');
    const downloadBtn = panel.querySelector('#od-download-btn');
    const sortBtn = panel.querySelector('#od-sort-btn');
    const sigOnlyCb = panel.querySelector('#od-sig-only-cb');
    const filterPillsEl = panel.querySelector('#od-filter-pills');
    const progressWrap = panel.querySelector('#od-progress-wrap');
    const progressBar = panel.querySelector('#od-progress-bar');

    function setLog(msg) {
      logEl.textContent = msg;
      logEl.scrollTop = logEl.scrollHeight;
    }

    function setProgress(current, total) {
      if (!total || current <= 0) {
        progressWrap.classList.remove('show');
        progressBar.style.width = '0%';
        return;
      }
      progressWrap.classList.add('show');
      const pct = Math.min(100, Math.round((current / total) * 100));
      progressBar.style.width = `${pct}%`;
    }

    function setBusy(b) {
      state.busy = b;
      loadBtn.disabled = b;
      exportBtn.disabled = b || state.avatars.length === 0;
      copyBtn.disabled = b || !state.lastJson;
      downloadBtn.disabled = b || !state.lastJson;
      stopBtn.style.display = b ? 'inline-block' : 'none';
      stopBtn.disabled = !b;
      for (const id of ['#od-pick-s', '#od-pick-a', '#od-pick-all', '#od-pick-unmax', '#od-pick-clear']) {
        panel.querySelector(id).disabled = b || state.avatars.length === 0;
      }
    }

    function updateFilterCounts() {
      const unlocked = state.avatars.filter((a) => a.unlocked);
      const sCnt = unlocked.filter((a) => a.rarity === 'S').length;
      const aCnt = unlocked.filter((a) => a.rarity === 'A').length;
      const unmaxCnt = unlocked.filter((a) => isAgentUnmaxed(a, state.weaponMap, state.signatureOnly)).length;
      const lockedCnt = state.avatars.length - unlocked.length;
      const labels = {
        unlocked: `已拥有 (${unlocked.length})`,
        S: `S 级 (${sCnt})`,
        A: `A 级 (${aCnt})`,
        unmaxed: `未满级 (${unmaxCnt})`,
        locked: `未拥有/预告 (${lockedCnt})`,
      };
      filterPillsEl.querySelectorAll('.od-pill').forEach((btn) => {
        const key = btn.dataset.filter;
        btn.textContent = labels[key] || btn.textContent;
        btn.classList.toggle('active', key === state.filterMode);
      });
    }

    function updateSelectionSummary() {
      let sSel = 0;
      let aSel = 0;
      for (const av of state.avatars) {
        if (!state.selectedIds.has(av.avatar_id)) continue;
        if (av.rarity === 'S') sSel += 1;
        else aSel += 1;
      }
      const total = state.selectedIds.size;
      const estSec = total > 0 ? Math.max(1, Math.round(total * 1.15)) : 0;
      selectSummaryEl.textContent = total > 0
        ? `已选 ${total} 位（S:${sSel} / A:${aSel}）· 约 ${estSec} 秒`
        : '已选 0 位';
      exportBtn.textContent = total > 0
        ? `2. 采集 ${total} 位角色库存并复制 JSON`
        : '2. 采集库存并复制 JSON';
    }

    function getVisibleAvatars() {
      const kw = (searchEl.value || '').trim().toLowerCase();
      const filtered = state.avatars.filter((av) => {
        if (state.filterMode === 'unlocked' && !av.unlocked) return false;
        if (state.filterMode === 'S' && (!av.unlocked || av.rarity !== 'S')) return false;
        if (state.filterMode === 'A' && (!av.unlocked || av.rarity !== 'A')) return false;
        if (state.filterMode === 'unmaxed' && !isAgentUnmaxed(av, state.weaponMap, state.signatureOnly)) return false;
        if (state.filterMode === 'locked' && av.unlocked) return false;
        if (kw) {
          const sigInfo = av.signature_weapon_id ? state.weaponMap.get(av.signature_weapon_id) : null;
          const hay = `${av.name} ${av.full_name || ''} ${(sigInfo && sigInfo.name) || ''} ${(av.equipped_weapon && av.equipped_weapon.name) || ''}`.toLowerCase();
          if (!hay.includes(kw)) return false;
        }
        return true;
      });
      filtered.sort((a, b) => {
        if (a.unlocked !== b.unlocked) return a.unlocked ? -1 : 1;
        if (a.level !== b.level) return state.sortAsc ? (a.level - b.level) : (b.level - a.level);
        if (a.rarity !== b.rarity) return a.rarity === 'S' ? -1 : 1;
        return a.avatar_id - b.avatar_id;
      });
      return filtered;
    }

    function renderAvatarList() {
      updateFilterCounts();
      const visible = getVisibleAvatars();
      listEl.innerHTML = '';

      if (state.avatars.length === 0) {
        listEl.innerHTML = '<div style="color:#8892a8;padding:18px;text-align:center;">请先点击上方「1. 读取代理人与音擎」</div>';
        updateSelectionSummary();
        return;
      }
      if (visible.length === 0) {
        listEl.innerHTML = '<div style="color:#8892a8;padding:14px;text-align:center;">当前筛选条件下无匹配代理人</div>';
        updateSelectionSummary();
        return;
      }

      for (const av of visible) {
        const checked = state.selectedIds.has(av.avatar_id);
        const card = document.createElement('label');
        card.className = `od-av-card${checked ? ' selected' : ''}`;

        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.checked = checked;
        cb.addEventListener('change', () => {
          if (cb.checked) state.selectedIds.add(av.avatar_id);
          else state.selectedIds.delete(av.avatar_id);
          card.classList.toggle('selected', cb.checked);
          updateSelectionSummary();
        });

        const rarityCls = av.rarity === 'S' ? 'od-b-s' : 'od-b-a';
        const cap = avatarCapFromPromotes(av.promotes);
        let lvHtml = '';
        let coreHtml = '';
        let skillSummary = '';

        if (av.unlocked) {
          if (av.level >= 60) {
            lvHtml = '<span class="od-badge od-b-lv-max">Lv.60 满级</span>';
          } else if (av.level === cap && cap < 60) {
            lvHtml = `<span class="od-badge od-b-lv-cap">Lv.${av.level}/${cap} 待突破</span>`;
          } else {
            lvHtml = `<span class="od-badge od-b-lv-mid">Lv.${av.level}/${cap}</span>`;
          }
          const coreNum = (av.skills && av.skills[5]) || 1;
          const coreChar = CORE_LABELS[coreNum] || '0';
          coreHtml = `<span class="od-badge ${coreNum >= 7 ? 'od-b-core-max' : 'od-b-core-mid'}">核心${coreChar}</span>`;
          const baseSkills = NORMAL_SKILL_TYPES.map((st) => stripMindscapeBonus((av.skills && av.skills[st]) || 1, av.rank));
          skillSummary = `<span>基础技 ${baseSkills.join('/')}</span>`;
        } else {
          lvHtml = `<span class="od-badge od-b-locked">${av.is_teaser ? '版本预告' : '未拥有'}</span>`;
        }

        const sigSt = resolveSignatureStatus(av, state.weaponMap);
        let wpHtml = '';
        if (sigSt.kind === 'equipped_sig') {
          const cls = sigSt.maxed ? 'od-wp-eq' : 'od-wp-eq-low';
          const lvStr = sigSt.maxed ? 'Lv.60' : `Lv.${sigSt.level}/${sigSt.cap}`;
          wpHtml = `<span class="${cls}">专武·已装 ${escapeHtml(sigSt.sigName)} ${lvStr}</span>`;
        } else if (sigSt.kind === 'owned_unequipped_sig') {
          const lvStr = sigSt.maxed ? 'Lv.60' : `Lv.${sigSt.level}/${sigSt.cap}`;
          const extra = sigSt.eqSummary ? `（当前装 ${escapeHtml(sigSt.eqSummary)}）` : '（当前未装备）';
          wpHtml = `<span class="od-wp-bag">专武·仓库持有 ${escapeHtml(sigSt.sigName)} ${lvStr}${extra}</span>`;
        } else {
          const sigLabel = sigSt.sigName ? `未持有专武「${escapeHtml(sigSt.sigName)}」` : '无专武信息';
          const tail = state.signatureOnly ? ' · 跳过音擎' : (sigSt.eqSummary ? ` · 跟随 ${escapeHtml(sigSt.eqSummary)}` : '');
          const curNote = (state.signatureOnly && sigSt.eqSummary) ? `（当前装 ${escapeHtml(sigSt.eqSummary)}）` : '';
          wpHtml = `<span class="od-wp-miss">${sigLabel}${tail}${curNote}</span>`;
        }

        const rankHtml = av.unlocked ? `<span class="od-badge od-b-rank">${av.rank}影</span>` : '';

        const body = document.createElement('div');
        body.className = 'od-av-body';
        body.innerHTML = `
          <div class="od-av-top">
            <span class="od-badge ${rarityCls}">${escapeHtml(av.rarity || '?')}</span>
            <span class="od-av-name">${escapeHtml(av.name)}</span>
            ${rankHtml}
            ${lvHtml}
            ${coreHtml}
          </div>
          <div class="od-av-sub">
            ${wpHtml}
            ${skillSummary}
          </div>
        `;

        card.appendChild(cb);
        card.appendChild(body);
        listEl.appendChild(card);
      }

      updateSelectionSummary();
    }

    // ─── 事件绑定 ──────────────────────────────────────────

    fab.addEventListener('click', () => panel.classList.toggle('open'));
    panel.querySelector('#od-close-btn').addEventListener('click', () => panel.classList.remove('open'));
    searchEl.addEventListener('input', renderAvatarList);

    filterPillsEl.addEventListener('click', (e) => {
      const btn = e.target.closest('.od-pill');
      if (!btn || !btn.dataset.filter) return;
      state.filterMode = btn.dataset.filter;
      renderAvatarList();
    });

    sortBtn.addEventListener('click', () => {
      state.sortAsc = !state.sortAsc;
      sortBtn.textContent = state.sortAsc ? '排序：等级升序' : '排序：等级降序';
      renderAvatarList();
    });

    sigOnlyCb.addEventListener('change', () => {
      state.signatureOnly = sigOnlyCb.checked;
      renderAvatarList();
    });

    function selectByPredicate(pred, desc) {
      state.selectedIds.clear();
      for (const av of state.avatars) {
        if (pred(av)) state.selectedIds.add(av.avatar_id);
      }
      renderAvatarList();
      setLog(`已勾选${desc}：共 ${state.selectedIds.size} 位代理人。`);
    }

    panel.querySelector('#od-pick-s').addEventListener('click', () => {
      selectByPredicate((av) => av.unlocked && av.rarity === 'S', '全部已拥有 S 级');
    });
    panel.querySelector('#od-pick-a').addEventListener('click', () => {
      selectByPredicate((av) => av.unlocked && av.rarity === 'A', '全部已拥有 A 级');
    });
    panel.querySelector('#od-pick-all').addEventListener('click', () => {
      selectByPredicate((av) => av.unlocked, '全部已拥有代理人');
    });
    panel.querySelector('#od-pick-unmax').addEventListener('click', () => {
      selectByPredicate((av) => isAgentUnmaxed(av, state.weaponMap, state.signatureOnly), '未满级代理人（含未满级专武）');
    });
    panel.querySelector('#od-pick-clear').addEventListener('click', () => {
      state.selectedIds.clear();
      renderAvatarList();
      setLog('已清空勾选。');
    });

    stopBtn.addEventListener('click', () => {
      if (!state.busy) return;
      state.abortRequested = true;
      stopBtn.disabled = true;
      setLog('正在停止采集，等待当前请求完成后输出已采集结果...');
    });

    // ─── 步骤 1：读取全量代理人与音擎仓库 ────────────────────

    loadBtn.addEventListener('click', async () => {
      if (state.busy) return;
      setBusy(true);
      setProgress(0, 0);
      try {
        setLog('正在识别绝区零账号并读取全量代理人列表...');
        const role = await resolveRole();
        state.role = role;

        const q = `uid=${encodeURIComponent(role.uid)}&region=${encodeURIComponent(role.region)}`;
        const basicData = captured.basicList || await apiRequest(
          `https://${API_HOST_LIST}/event/nap_cultivate_tool/user/avatar_basic_list?${q}`
        );
        const basicEntries = (basicData && basicData.list) || [];
        const unlockedIds = basicEntries
          .filter((e) => e.unlocked && e.avatar && e.avatar.id)
          .map((e) => Number(e.avatar.id));

        const detailMap = new Map();
        for (let i = 0; i < unlockedIds.length; i += 10) {
          const chunk = unlockedIds.slice(i, i + 10);
          setLog(`正在读取已拥有代理人详细练度 (${Math.min(i + chunk.length, unlockedIds.length)}/${unlockedIds.length})...`);
          const detData = await apiRequest(
            `https://${API_HOST_LIST}/event/nap_cultivate_tool/user/batch_avatar_detail_v2?${q}`,
            'POST',
            {
              avatar_list: chunk.map((id) => ({
                avatar_id: id,
                is_teaser: false,
                teaser_need_weapon: false,
                teaser_sp_skill: false,
              })),
            }
          );
          for (const item of (detData && detData.list) || []) {
            if (item && item.avatar && item.avatar.id) {
              detailMap.set(Number(item.avatar.id), item);
            }
          }
          if (i + 10 < unlockedIds.length) await sleep(350);
        }

        setLog('正在读取音擎目录与仓库持有/改装记录...');
        const itemData = captured.itemList || await apiRequest(
          `https://${API_HOST_LIST}/event/nap_cultivate_tool/user/item_list?avatar_id=1011&${q}`
        );

        const avatars = [];
        for (const entry of basicEntries) {
          const baseAv = entry.avatar || {};
          const aid = Number(baseAv.id || 0);
          if (!aid) continue;
          const det = detailMap.get(aid);
          const av = (det && det.avatar) || baseAv;
          const skills = {};
          for (const sk of av.skills || []) {
            if (sk.skill_type !== undefined && sk.level !== undefined) {
              skills[Number(sk.skill_type)] = Number(sk.level);
            }
          }
          const wp = det && det.weapon;
          avatars.push({
            avatar_id: aid,
            name: String(av.name_mi18n || baseAv.name_mi18n || `#${aid}`),
            full_name: String(av.full_name_mi18n || baseAv.full_name_mi18n || ''),
            rarity: String(av.rarity || baseAv.rarity || ''),
            element_type: Number(av.element_type || baseAv.element_type || 0),
            profession: Number(av.avatar_profession || baseAv.avatar_profession || 0),
            unlocked: Boolean(entry.unlocked),
            is_teaser: Boolean(entry.is_teaser),
            level: Number(av.level || 0),
            promotes: Number(av.promotes || 1),
            rank: Number(av.rank || 0),
            skills,
            signature_weapon_id: Number(av.signature_weapon_id || baseAv.signature_weapon_id || 0),
            equipped_weapon: wp && wp.id
              ? {
                  weapon_id: Number(wp.id),
                  name: String(wp.name || ''),
                  rarity: String(wp.rarity || ''),
                  profession: Number(wp.profession || 0),
                  level: Number(wp.level || 0),
                  star: Number(wp.star || 1),
                }
              : null,
          });
        }
        state.avatars = avatars;

        state.weapons = ((itemData && itemData.weapon) || []).map((w) => ({
          weapon_id: Number(w.id || 0),
          name: String(w.name || ''),
          rarity: String(w.rarity || ''),
          profession: Number(w.profession || 0),
          owned: (w.user_weapon_info || []).map((uw) => ({
            level: Number(uw.level || 0),
            promotes: Number(uw.promotes || 0),
          })),
        }));
        state.weaponMap = new Map(state.weapons.map((w) => [w.weapon_id, w]));

        const sCnt = avatars.filter((a) => a.unlocked && a.rarity === 'S').length;
        const aCnt = avatars.filter((a) => a.unlocked && a.rarity === 'A').length;
        const bagSigCnt = avatars.filter((a) => a.unlocked && resolveSignatureStatus(a, state.weaponMap).kind === 'owned_unequipped_sig').length;
        rolePill.textContent = `${role.nickname || '已登录'} · Lv.${role.level || '?'} · S:${sCnt} A:${aCnt}`;

        // 默认勾选前 5 个未满级已拥有角色（优先 S 级）
        state.selectedIds.clear();
        const unmaxed = avatars
          .filter((av) => isAgentUnmaxed(av, state.weaponMap, state.signatureOnly))
          .sort((a, b) => (a.rarity === b.rarity ? b.level - a.level : (a.rarity === 'S' ? -1 : 1)));
        for (const av of unmaxed.slice(0, 5)) {
          state.selectedIds.add(av.avatar_id);
        }

        renderAvatarList();
        const bagNote = bagSigCnt > 0 ? `（检测到 ${bagSigCnt} 位角色持有仓库未装备专武，已自动关联）` : '';
        setLog(
          `✅ 读取成功：已拥有 ${unlockedIds.length} 位（S:${sCnt} / A:${aCnt}），仓库音擎目录 ${state.weapons.length} 把${bagNote}。\n` +
          `可使用上方「全选 S 级 / A 级 / 全部 / 未满级」调整勾选范围，再点击「2. 采集库存并复制 JSON」。`
        );
      } catch (err) {
        setLog(`❌ 读取失败：${err.message || err}`);
      } finally {
        setBusy(false);
      }
    });

    // ─── 步骤 2：采集选中角色的核心 BOSS 映射与真实背包库存 ──

    exportBtn.addEventListener('click', async () => {
      if (state.busy || state.avatars.length === 0) return;
      const targets = state.avatars.filter((a) => state.selectedIds.has(a.avatar_id));
      if (targets.length === 0) {
        setLog('请至少勾选 1 位代理人（用于采集该角色核心技 BOSS 材料映射与对应背包库存）。');
        return;
      }

      state.abortRequested = false;
      setBusy(true);
      setProgress(0, targets.length);
      try {
        const role = state.role || await resolveRole();
        const q = `uid=${encodeURIComponent(role.uid)}&region=${encodeURIComponent(role.region)}`;
        const inventory = {};
        const itemNames = {};
        const inventoryByName = {};
        const avatarMaterials = {};
        const completedTargets = [];

        const builtinNames = {
          '10': '丁尼',
          '300001': '见习调查员记录',
          '300002': '正式调查员记录',
          '300003': '资深调查员记录',
          '301001': '音擎蓄电池',
          '301002': '变频音擎电源',
          '301003': '音擎能源模块',
          '100941': '「仓鼠笼」访问器',
        };

        for (let i = 0; i < targets.length; i++) {
          if (state.abortRequested) break;
          const av = targets[i];
          setProgress(i + 1, targets.length);
          setLog(`正在采集 [${i + 1}/${targets.length}] ${av.name}（${av.rarity} · Lv.${av.level}）的核心材料映射与真实背包库存...`);

          // 探针音擎优先选用专属音擎，确保三阶音擎组件库存与角色特性对齐
          const wpId = state.signatureOnly
            ? (av.signature_weapon_id
                || (av.equipped_weapon && av.equipped_weapon.weapon_id)
                || (state.weapons.find((w) => w.profession === av.profession) || {}).weapon_id
                || 0)
            : ((av.equipped_weapon && av.equipped_weapon.weapon_id)
                || av.signature_weapon_id
                || (state.weapons.find((w) => w.profession === av.profession) || {}).weapon_id
                || 0);

          const payload = {
            avatar_id: av.avatar_id,
            avatar_current_level: 1,
            avatar_current_promotes: 1,
            avatar_level: 60,
            skills: [0, 1, 2, 3, 6].map((st) => ({ skill_type: st, init_level: 1, level: 12 }))
              .concat([{ skill_type: 5, init_level: 1, level: 7 }]),
          };
          if (wpId) {
            payload.weapon_info = {
              weapon_id: wpId,
              weapon_init_level: 0,
              weapon_promotes: 0,
              weapon_level: 60,
            };
          }

          const calcData = await apiRequest(
            `https://${API_HOST_CALC}/event/nap_cultivate_tool/user/avatar_calc?${q}`,
            'POST',
            payload,
            true
          );

          const owns = (calcData && calcData.user_owns_materials) || {};
          for (const [k, v] of Object.entries(owns)) {
            inventory[String(k)] = Number(v || 0);
          }
          for (const listKey of ['avatar_consume', 'skill_consume', 'weapon_consume', 'need_get']) {
            for (const m of (calcData && calcData[listKey]) || []) {
              if (m && m.id && m.name) {
                const sid = String(m.id);
                const cleanName = String(m.name).trim().replace(/:/g, '：');
                itemNames[sid] = cleanName;
                if (sid in inventory) {
                  inventoryByName[cleanName] = inventory[sid];
                }
              }
            }
          }
          for (const [sid, bname] of Object.entries(builtinNames)) {
            if (!itemNames[sid]) itemNames[sid] = bname;
            if (sid in inventory) inventoryByName[bname] = inventory[sid];
          }

          // 官方 user_owns_materials 仅返回紫阶经验书，利用探针 consume - need_get 反推含绿/蓝经验书的紫等效真实库存
          const needGetMap = new Map(
            ((calcData && calcData.need_get) || []).map((m) => [String(m.id), Number(m.cnt || 0)])
          );
          for (const [expId, expName, listKey] of [
            ['300003', '资深调查员记录', 'avatar_consume'],
            ['301003', '音擎能源模块', 'weapon_consume'],
          ]) {
            const consumed = ((calcData && calcData[listKey]) || [])
              .filter((m) => String(m.id) === expId)
              .reduce((acc, m) => acc + Number(m.cnt || 0), 0);
            if (consumed > 0 && needGetMap.has(expId)) {
              const effectiveOwned = Math.max(0, consumed - needGetMap.get(expId));
              if (effectiveOwned > (inventory[expId] || 0)) {
                inventory[expId] = effectiveOwned;
                inventoryByName[expName] = effectiveOwned;
              }
            }
          }

          avatarMaterials[String(av.avatar_id)] = classifyCoreMaterials(calcData && calcData.skill_consume);
          completedTargets.push(av);

          if (i + 1 < targets.length && !state.abortRequested) {
            await sleep(850 + Math.floor(Math.random() * 350));
          }
        }

        if (completedTargets.length === 0) {
          setLog('已取消采集，未生成快照。');
          return;
        }

        const maskedUid = role.uid.length >= 4 ? `***${role.uid.slice(-4)}` : role.uid;
        const snapshot = {
          schema: SCHEMA_VERSION,
          exported_at: new Date().toISOString(),
          server: IS_GLOBAL ? 'global' : 'cn',
          weapon_policy: state.signatureOnly ? 'signature_only' : 'signature_or_equipped',
          role: {
            uid: maskedUid,
            region: role.region,
            nickname: role.nickname,
            level: role.level,
          },
          selected_avatar_ids: completedTargets.map((a) => a.avatar_id),
          avatars: state.avatars,
          weapons: state.weapons,
          inventory,
          inventory_by_name: inventoryByName,
          item_names: itemNames,
          avatar_materials: avatarMaterials,
        };

        const jsonText = JSON.stringify(snapshot);
        state.lastJson = jsonText;
        PAGE_WIN.__odLastSnapshotJson = jsonText;
        const copied = await copyToClipboard(jsonText);
        const stopPrefix = state.abortRequested ? '已提前停止并汇总已采集数据。' : '';
        const copyHint = copied
          ? '✅ 已自动复制到剪贴板！'
          : '✅ 采集完成！（页面未聚焦未能自动写入剪贴板，请点「复制 JSON」或「下载 JSON」）';
        const policyHint = state.signatureOnly ? '仅专属音擎（含仓库未装备）' : '优先专武 / 跟随装备';
        setLog(
          `${stopPrefix}${copyHint}（${(jsonText.length / 1024).toFixed(1)} KB）\n` +
          `包含 ${state.avatars.length} 位代理人、${Object.keys(inventory).length} 项背包库存、${completedTargets.length} 位核心材料映射，音擎策略：${policyHint}。\n` +
          `请打开 OneDragon →「养成材料规划」点击「从剪贴板导入」即可离线核算并一键写入计划。`
        );
      } catch (err) {
        setLog(`❌ 采集失败：${err.message || err}`);
      } finally {
        state.abortRequested = false;
        setBusy(false);
        setProgress(0, 0);
      }
    });

    copyBtn.addEventListener('click', async () => {
      if (!state.lastJson) return;
      const ok = await copyToClipboard(state.lastJson);
      setLog(ok ? '✅ 已复制到剪贴板！请切换至 OneDragon 插件点击「从剪贴板导入」。' : '❌ 浏览器限制剪贴板写入，请点击「下载 JSON」。');
    });

    downloadBtn.addEventListener('click', () => {
      if (!state.lastJson) return;
      const ts = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
      downloadJsonFile(state.lastJson, `zzz-cultivate-snapshot-${ts}.json`);
      setLog('已下载 JSON 快照文件，可在 OneDragon 插件点击「粘贴 / 导入文件」加载。');
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', injectUI, { once: true });
  } else {
    injectUI();
  }
})();
