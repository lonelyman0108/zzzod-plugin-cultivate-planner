const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const script = readFileSync(resolve(__dirname, '../userscript/zzz-onedragon-cultivate-exporter.user.js'), 'utf8');

function setup(
  failureConfig = 0,
  {
    storage = new Map(),
    scriptInfo,
    uid = '12345678',
    region = 'test',
    acquired = false,
    extraLocked = [],
    detailById = {},
    extraDetailFailure = null,
    onExtraDetailRequest = null,
    omitDetailIds = new Set(),
  } = {}
) {
  const elements = new Map();
  function element() {
    return {
      value: '', dataset: {}, style: {},
      classList: { add() {}, remove() {}, toggle() {} },
      addEventListener(event, callback) { this[event] = callback; },
      children: [],
      appendChild(child) { this.children.push(child); },
      setAttribute() {}, querySelectorAll() { return []; },
      querySelector(selector) {
        if (!elements.has(selector)) elements.set(selector, element());
        return elements.get(selector);
      },
    };
  }
  const calls = [];
  const detailCalls = [];
  const requests = [];
  const role = { game_uid: uid, region };
  const list = [
    { avatar: { id: 102, name_mi18n: '卡芙卡' }, is_teaser: !acquired, unlocked: acquired },
    { avatar: { id: 101, name_mi18n: '已有' }, unlocked: true },
    { avatar: { id: 103, name_mi18n: '未拥有', rarity: 'S' } },
    { avatar: { id: 104, name_mi18n: '其他', rarity: 'A' } },
    ...extraLocked,
  ];
  const resolveFailure = payload => {
    if (typeof failureConfig === 'function') return failureConfig(payload);
    if (typeof failureConfig === 'number' && failureConfig !== 0 && payload.avatar_id === 102) {
      return { retcode: failureConfig, message: '预告尚未开放' };
    }
    return null;
  };
  const window = {
    XMLHttpRequest: class {},
    async fetch(url, init) {
      requests.push(url);
      let data;
      if (url.includes('avatar_basic_list')) data = { list };
      else if (url.includes('batch_avatar_detail_v2')) {
        const reqIds = JSON.parse(init.body).avatar_list.map(item => item.avatar_id);
        detailCalls.push(reqIds);
        const isExtraBatch = reqIds.some(id => {
          const entry = list.find(item => item.avatar.id === id);
          return entry && !entry.unlocked;
        });
        if (!isExtraBatch) {
          assert.deepEqual(reqIds, acquired ? [102, 101] : [101]);
        } else {
          if (typeof onExtraDetailRequest === 'function') onExtraDetailRequest(reqIds, role);
          if (extraDetailFailure) {
            return {
              ok: true,
              json: async () => ({
                retcode: extraDetailFailure.retcode,
                message: extraDetailFailure.message || '详情暂不可用',
              }),
            };
          }
        }
        data = {
          list: reqIds
            .filter(id => !omitDetailIds.has(id))
            .map(id => {
              const base = list.find(entry => entry.avatar.id === id);
              if (!base) return null;
              const extra = detailById[id] || {};
              return {
                ...base,
                ...extra,
                avatar: { ...base.avatar, ...(extra.avatar || {}) },
              };
            })
            .filter(Boolean),
        };
      } else if (url.includes('item_list')) data = { weapon: [] };
      else {
        assert.match(url, /avatar_calc/);
        const payload = JSON.parse(init.body);
        calls.push(payload);
        const fail = resolveFailure(payload);
        if (fail) {
          if (fail.httpStatus) {
            return { ok: false, status: fail.httpStatus, json: async () => ({}) };
          }
          return { ok: true, json: async () => ({ retcode: fail.retcode, message: fail.message || '接口异常' }) };
        }
        data = {
          user_owns_materials: { 10: 200, 20: 6 },
          skill_consume: [
            { id: 20, name: '高维数据：测试', cnt: 60 },
            { id: 30, name: '测试周本', cnt: 9 },
          ],
        };
      }
      return { ok: true, json: async () => ({ retcode: 0, data }) };
    },
  };
  const body = element();
  runInNewContext(script, {
    GM_info: scriptInfo,
    window, location: { hostname: 'act.mihoyo.com' }, AbortController,
    document: {
      cookie: '', head: element(), body, getElementById() { return null; },
      createElement: element, createDocumentFragment: element,
    },
    localStorage: {
      getItem: key => key.startsWith('@me/') ? JSON.stringify(role) : storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    setTimeout(callback, delay) { if (delay < 15000) callback(); }, clearTimeout() {},
  });
  const get = selector => elements.get(selector);
  const showLocked = () => get('#od-filter-pills').click({
    target: { closest: () => ({ dataset: { filter: 'locked' } }) },
  });
  const showUnlocked = () => get('#od-filter-pills').click({
    target: { closest: () => ({ dataset: { filter: 'unlocked' } }) },
  });
  const toggle = (id, checked) => get('#od-zzz-list').change({
    target: { dataset: { extraId: String(id) }, checked },
  });
  const clickMain = () => get('#od-collect-btn').click();
  const clickRoster = () => get('#od-roster-btn').click();
  async function readRoster() {
    const previousCalls = calls.length;
    await clickRoster();
    assert.equal(calls.length, previousCalls);
    assert.equal(get('#od-collect-label').textContent, '开始采集材料', get('#od-status-text').textContent);
    assert.equal(get('#od-pipeline-pct').textContent, '待确认范围');
    assert.equal(get('#od-copy-btn').disabled, true);
    assert.equal(get('#od-download-btn').disabled, true);
    assert.ok(!window.__odLastSnapshotJson);
  }
  async function collect() {
    if (!requests.length) await readRoster();
    await clickMain();
    const status = get('#od-status-text').textContent;
    assert.ok(window.__odLastSnapshotJson, status);
    const counter = get('#od-probe-counter').textContent;
    return { snapshot: JSON.parse(window.__odLastSnapshotJson), calls, status, counter };
  }
  return {
    get,
    panel: body.children.find(child => child.id === 'od-zzz-panel'),
    showLocked,
    showUnlocked,
    toggle,
    readRoster,
    clickMain,
    clickRoster,
    collect,
    requests,
    calls,
    detailCalls,
    role,
  };
}

test('顶栏展示的采集脚本版本与元数据一致', () => {
  const version = script.match(/@version\s+(\S+)/)[1];
  assert.ok(setup().panel.innerHTML.includes(`title="采集脚本版本">v${version}</span>`));
  const managed = setup(0, { scriptInfo: { script: { version: '9.8.7' } } });
  assert.ok(managed.panel.innerHTML.includes('title="采集脚本版本">v9.8.7</span>'));
});

test('三步独立操作，读取名单不会请求材料，确认采集后才能复制', async () => {
  const ui = setup();
  assert.equal(ui.get('#od-roster-label').textContent, '读取代理人名单');
  assert.equal(ui.get('#od-collect-btn').disabled, true);
  assert.equal(ui.get('#od-collect-num').textContent, '2');
  assert.equal(ui.get('#od-copy-num').textContent, '3');
  await ui.clickMain();
  assert.equal(ui.requests.length, 0);
  await ui.readRoster();
  assert.equal(ui.get('#od-collect-btn').disabled, false);
  const { snapshot, calls, counter } = await ui.collect();
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101]);
  assert.equal(snapshot.avatars.length, 4);
  assert.deepEqual(Object.keys(snapshot.avatar_materials), ['101']);
  assert.equal(counter, '已采 1 / 1');
  assert.equal(ui.get('#od-extra-tools').hidden, false);
  assert.equal(ui.get('#od-extra-count').textContent, '已选 1 / 1 位');
  assert.equal(ui.get('#od-copy-btn').disabled, false);
  assert.equal(ui.get('#od-collect-label').textContent, '材料采集完成');
  assert.equal(ui.get('#od-collect-btn').disabled, true);
});

test('手动配置时默认展示已拥有，取消采集只跳过材料，刷新和重新采集均记住选择', async () => {
  const storage = new Map();
  const ui = setup(0, { acquired: true, storage, detailById: { 101: { avatar: { level: 60 } } } });
  await ui.readRoster();
  const cards = ui.get('#od-zzz-list').children.at(-1).children;
  assert.equal(cards.length, 2);
  assert.ok(cards.every(card => card.innerHTML.includes('checked')));
  ui.toggle(101, false);
  assert.equal(ui.get('#od-extra-count').textContent, '已选 1 / 2 位');
  assert.equal(ui.get('#od-probe-counter').textContent, '待采集 1 位');
  const { snapshot, calls } = await ui.collect();
  assert.deepEqual(ui.detailCalls, [[102, 101]]);
  assert.deepEqual(calls.map(c => c.avatar_id), [102]);
  assert.deepEqual(snapshot.selected_avatar_ids, [102]);
  assert.deepEqual(Object.keys(snapshot.avatar_materials), ['102']);
  assert.equal(snapshot.avatars.length, 4);
  assert.equal(snapshot.avatars.find(av => av.avatar_id === 101).level, 60);
  await ui.readRoster();
  await ui.collect();
  assert.deepEqual(calls.map(c => c.avatar_id), [102, 102]);
  const refreshed = setup(0, { acquired: true, storage });
  await refreshed.readRoster();
  assert.equal(refreshed.get('#od-extra-count').textContent, '已选 1 / 2 位');
  const again = await refreshed.collect();
  assert.deepEqual(again.calls.map(c => c.avatar_id), [102]);
  refreshed.toggle(101, true);
  assert.equal(refreshed.get('#od-copy-btn').disabled, true);
  assert.equal(refreshed.get('#od-collect-label').textContent, '补采新增材料');
  const added = await refreshed.collect();
  assert.deepEqual(added.calls.map(c => c.avatar_id), [102, 101]);
  assert.equal(storage.size, 0);
  refreshed.toggle(102, false);
  const reduced = await refreshed.collect();
  assert.deepEqual(reduced.calls.map(c => c.avatar_id), [102, 101]);
  assert.deepEqual(Object.keys(reduced.snapshot.avatar_materials), ['101']);
});

test('全部取消后不请求材料，仍可单独加选未拥有，换账号和区服不沿用取消记录', async () => {
  const storage = new Map();
  const ui = setup(0, { storage });
  await ui.readRoster();
  ui.get('#od-extra-clear').click();
  assert.equal(ui.get('#od-collect-btn').disabled, true);
  assert.equal(ui.get('#od-copy-btn').disabled, true);
  const next = setup(0, { storage });
  await next.clickRoster();
  assert.equal(next.get('#od-collect-btn').disabled, true);
  await next.clickMain();
  assert.equal(next.calls.length, 0);
  assert.match(next.get('#od-status-text').textContent, /至少勾选/);
  await next.showLocked();
  next.toggle(103, true);
  const onlyExtra = await next.collect();
  assert.deepEqual(onlyExtra.calls.map(c => c.avatar_id), [103]);
  assert.deepEqual(onlyExtra.snapshot.selected_avatar_ids, []);
  for (const other of [{ uid: '87654321' }, { region: 'other' }]) {
    const result = await setup(0, { storage, ...other }).collect();
    assert.deepEqual(result.calls.map(c => c.avatar_id), [101]);
  }
  const acquired = await setup(0, { storage, acquired: true }).collect();
  assert.deepEqual(acquired.calls.map(c => c.avatar_id), [102, 103]);
});

test('已拥有批量操作只影响当前搜索结果，未拥有加选独立保存', async () => {
  const ui = setup(0, { acquired: true });
  await ui.showLocked();
  ui.toggle(104, true);
  await ui.showUnlocked();
  ui.get('#od-search').value = '已有';
  ui.get('#od-search').input();
  ui.get('#od-extra-clear').click();
  const filtered = await ui.collect();
  assert.deepEqual(filtered.calls.map(c => c.avatar_id), [102, 104]);
  ui.get('#od-extra-all').click();
  const restored = await ui.collect();
  assert.deepEqual(restored.calls.map(c => c.avatar_id), [102, 104, 101]);
});

test('先读名单后加选未拥有，确认前不查材料，完成后增删加选支持增量补采与零请求更新', async () => {
  const ui = setup();
  await ui.readRoster();
  await ui.showLocked();
  assert.equal(ui.get('#od-extra-tools').hidden, false);
  assert.equal(ui.get('#od-collect-num').textContent, '2');
  assert.equal(ui.get('#od-copy-num').textContent, '3');
  assert.match(ui.requests[0], /avatar_basic_list/);

  ui.toggle(102, true);
  ui.toggle(103, true);
  ui.toggle(103, false);
  assert.equal(ui.calls.length, 0);
  assert.equal(ui.get('#od-stage2-detail').textContent, '已选 1 位 + 加选 1 位');
  assert.match(ui.get('#od-collect-sub').textContent, /共 2 位/);

  const { snapshot, calls, counter } = await ui.collect();
  assert.equal(ui.requests.filter(url => url.includes('avatar_basic_list')).length, 1);
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 102]);
  assert.deepEqual(snapshot.selected_avatar_ids, [101]);
  assert.equal(counter, '已采 2 / 2');
  assert.equal(ui.get('#od-copy-btn').disabled, false);

  // 增选 103：旧快照失效，只增量补采 103（不重查 101/102，不重读名单）
  ui.toggle(103, true);
  assert.equal(ui.get('#od-copy-btn').disabled, true);
  assert.equal(ui.get('#od-download-btn').disabled, true);
  assert.equal(ui.get('#od-collect-label').textContent, '补采新增材料');
  assert.match(ui.get('#od-collect-sub').textContent, /补采 1 位 · 复用 2 位/);
  const added = await ui.collect();
  assert.deepEqual(added.calls.map(payload => payload.avatar_id), [101, 102, 103]);
  assert.deepEqual(Object.keys(added.snapshot.avatar_materials), ['101', '102', '103']);
  assert.equal(added.counter, '已采 3 / 3');

  // 取消 102 和 103：旧快照失效，复用缓存零网络请求更新快照
  ui.toggle(102, false);
  ui.toggle(103, false);
  assert.equal(ui.get('#od-copy-btn').disabled, true);
  assert.equal(ui.get('#od-collect-label').textContent, '更新快照数据');
  const trimmed = await ui.collect();
  assert.deepEqual(trimmed.calls.map(payload => payload.avatar_id), [101, 102, 103]);
  assert.deepEqual(Object.keys(trimmed.snapshot.avatar_materials), ['101']);
  assert.equal(trimmed.counter, '已采 1 / 1');
  for (const api of ['avatar_basic_list', 'item_list']) {
    assert.equal(ui.requests.filter(url => url.includes(api)).length, 1);
  }
  // 阶段 1 读已拥有 [101]，首次采加选补读 [102]，增量补采仅补读 [103]，取消加选零额外请求
  assert.deepEqual(ui.detailCalls, [[101], [102], [103]]);
});

test('未拥有按编号倒序，切换方向不影响已拥有的等级排序或采集范围', async () => {
  const ui = setup();
  await ui.readRoster();
  await ui.showLocked();
  const sort = ui.get('#od-sort-btn');
  const list = ui.get('#od-zzz-list');
  const visibleIds = () => list.children.at(-1).children.map(card => Number(card.dataset.avatarId));
  assert.match(sort.innerHTML, /编号降序/);
  assert.deepEqual(visibleIds(), [104, 103, 102]);
  ui.toggle(104, true);
  sort.click();
  assert.match(sort.innerHTML, /编号升序/);
  assert.deepEqual(visibleIds(), [102, 103, 104]);
  await ui.showUnlocked();
  assert.match(sort.innerHTML, /等级降序/);
  await ui.showLocked();
  assert.deepEqual(visibleIds(), [102, 103, 104]);
  sort.click();
  assert.deepEqual(visibleIds(), [104, 103, 102]);
  const { calls } = await ui.collect();
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 104]);
});

test('每次重新读取名单都清空缓存并等待确认，重复点击采集不会自动重读', async () => {
  const ui = setup();
  await ui.collect();
  assert.equal(ui.get('#od-collect-label').textContent, '材料采集完成');
  assert.equal(ui.get('#od-collect-btn').disabled, true);
  assert.equal(ui.get('#od-roster-label').textContent, '重新读取名单');

  await ui.readRoster();
  assert.equal(ui.requests.filter(url => url.includes('avatar_basic_list')).length, 2);
  assert.equal(ui.calls.length, 1);

  await ui.collect();
  assert.equal(ui.calls.length, 2);

  await ui.clickMain();
  assert.equal(ui.calls.length, 2);
  await ui.readRoster();
  assert.equal(ui.requests.filter(url => url.includes('avatar_basic_list')).length, 3);
  assert.equal(ui.calls.length, 2);
  await ui.collect();
  assert.equal(ui.calls.length, 3);
});

test('阶段之间切换账号时先更新名单，等待新账号确认', async () => {
  const ui = setup();
  await ui.readRoster();
  await ui.showLocked();
  ui.toggle(102, true);
  ui.role.game_uid = '98765432';
  await ui.clickMain();
  assert.equal(ui.calls.length, 0);
  assert.match(ui.get('#od-status-text').textContent, /重新确认/);
  assert.equal(ui.get('#od-extra-count').textContent, '已加选 0 位');
  const { snapshot, calls } = await ui.collect();
  assert.equal(snapshot.role.uid, '***5432');
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101]);
});

test('停止读取后可以重试，连续点击不会越过确认步骤', async () => {
  const ui = setup();
  const pending = ui.clickRoster();
  ui.get('#od-stop-btn').click();
  await pending;
  assert.equal(ui.get('#od-roster-label').textContent, '读取代理人名单');
  assert.equal(ui.get('#od-collect-btn').disabled, true);
  assert.equal(ui.get('#od-copy-btn').disabled, true);
  await Promise.all([ui.readRoster(), ui.clickMain()]);
  assert.equal(ui.calls.length, 0);
});

test('刷新后读取名单或打开未拥有均恢复选择，取消、全选和清空会保存', async () => {
  const storage = new Map();
  const first = setup(0, { storage });
  await first.showLocked();
  first.toggle(102, true);
  first.toggle(103, true);
  first.toggle(103, false);
  assert.deepEqual([...storage.values()], ['[102]']);

  const direct = await setup(0, { storage }).collect();
  assert.deepEqual(direct.calls.map(payload => payload.avatar_id), [101, 102]);
  assert.deepEqual(direct.snapshot.selected_avatar_ids, [101]);
  const refreshed = setup(0, { storage });
  await refreshed.showLocked();
  assert.equal(refreshed.get('#od-extra-count').textContent, '已加选 1 位');
  assert.match(refreshed.get('#od-stage2-detail').textContent, /加选 1 位/);
  refreshed.get('#od-extra-all').click();

  const all = setup(0, { storage });
  await all.showLocked();
  assert.equal(all.get('#od-extra-count').textContent, '已加选 3 位');
  all.get('#od-extra-clear').click();
  assert.equal(storage.size, 0);
  const cleared = await setup(0, { storage }).collect();
  assert.deepEqual(cleared.calls.map(payload => payload.avatar_id), [101]);
});

test('不同账号与区服不共享加选，抽到后自动清理且不重复请求', async () => {
  const storage = new Map();
  const first = setup(0, { storage });
  await first.showLocked();
  first.toggle(102, true);
  for (const other of [{ uid: '98765432' }, { region: 'other' }]) {
    const result = await setup(0, { storage, ...other }).collect();
    assert.deepEqual(result.calls.map(payload => payload.avatar_id), [101]);
  }
  assert.equal(storage.size, 1);
  const acquired = await setup(0, { storage, acquired: true }).collect();
  assert.deepEqual(acquired.calls.map(payload => payload.avatar_id), [102, 101]);
  assert.equal(storage.size, 0);
});

test('保存失败时提示并沿用本页的选择', async () => {
  const storage = new Map();
  storage.set = () => { throw new Error('禁止写入'); };
  const ui = setup(0, { storage });
  await ui.showLocked();
  ui.toggle(102, true);
  assert.match(ui.get('#od-status-text').textContent, /未能保存/);
  const { calls } = await ui.collect();
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 102]);
});

test('按搜索结果全选和清空不影响已拥有角色', async () => {
  const ui = setup();
  await ui.showLocked();
  ui.get('#od-extra-all').click();
  ui.get('#od-extra-clear').click();
  ui.get('#od-search').value = '其他';
  ui.get('#od-search').input();
  ui.get('#od-extra-all').click();
  ui.get('#od-search').value = '';
  ui.get('#od-search').input();
  const { calls } = await ui.collect();
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 104]);
});

async function collectAll(failureConfig, options = {}) {
  const ui = setup(failureConfig, options);
  await ui.showLocked();
  ui.get('#od-extra-all').click();
  return ui.collect();
}

test('手动全选后先采集已拥有角色，再采集全部未拥有和预告角色', async () => {
  const { snapshot, calls, counter } = await collectAll();
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 102, 103, 104]);
  assert.equal(calls[1].is_teaser, true);
  assert.equal(calls[2].is_teaser, undefined);
  assert.ok(calls.every(payload => payload.avatar_current_level === 1));
  assert.deepEqual(snapshot.avatars.map(avatar => avatar.unlocked), [false, true, false, false]);
  assert.deepEqual(snapshot.selected_avatar_ids, [101]);
  assert.deepEqual(Object.keys(snapshot.avatar_materials), ['101', '102', '103', '104']);
  assert.equal(snapshot.avatar_materials[102].weekly_name, '测试周本');
  assert.equal(snapshot.inventory_by_name['高维数据：测试'], 6);
  assert.equal(counter, '已采 4 / 4');
});

test('单个预告不可用时仍能采集后续角色并保留已有库存', async () => {
  const { snapshot, calls, status, counter } = await collectAll(42);
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 102, 103, 104]);
  assert.deepEqual(Object.keys(snapshot.avatar_materials), ['101', '103', '104']);
  assert.deepEqual(snapshot.selected_avatar_ids, [101]);
  assert.equal(snapshot.inventory_by_name['丁尼'], 200);
  assert.match(status, /卡芙卡/);
  assert.equal(counter, '已采 3 / 4');
});

test('登录失效、风控校验与 HTTP 429 立即中止后续请求并保留已完成部分', async () => {
  for (const [label, fail, expectedPattern] of [
    ['登录 -100', { retcode: -100 }, /登录状态已失效/],
    ['登录 10001', { retcode: 10001 }, /登录状态已失效/],
    ['登录 -10001', { retcode: -10001 }, /登录状态已失效/],
    ['风控 10035', { retcode: 10035 }, /触发风控校验/],
    ['风控 10041', { retcode: 10041 }, /触发风控校验/],
    ['风控 1034', { retcode: 1034 }, /触发风控校验/],
    ['限流 429', { httpStatus: 429 }, /HTTP 429/],
  ]) {
    const { snapshot, calls, status } = await collectAll(payload => (payload.avatar_id === 102 ? fail : null));
    assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 102], `${label} 不应继续请求后续角色`);
    assert.deepEqual(Object.keys(snapshot.avatar_materials), ['101'], `${label} 应保留已完成部分`);
    assert.match(status, expectedPattern, label);
  }
});

test('连续 3 次未知数值 retcode 触发熔断，不再请求剩余代理人', async () => {
  const { snapshot, calls, status } = await collectAll(
    payload => (payload.avatar_id === 101 ? null : { retcode: 99999, message: '未知异常' }),
    {
      extraLocked: [
        { avatar: { id: 105, name_mi18n: '第五位', rarity: 'S' } },
      ],
    }
  );
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 102, 103, 104]);
  assert.deepEqual(Object.keys(snapshot.avatar_materials), ['101']);
  assert.match(status, /连续 3 次接口异常/);
});

test('已拥有角色零额外请求提取官网 plan.item.skill 与 skill_upgrade 回退推荐目标', async () => {
  const ui = setup(0, {
    detailById: {
      101: {
        plan: {
          name: '官方推荐方案',
          item: {
            skill: [
              { skill_type: 1, level: 12 },
              { skill_type: 3, level: 11 },
              { skill_type: 0, level: 9 },
              { skill_type: 2, level: 0 },
              { skill_type: 99, level: 12 },
            ],
          },
        },
      },
      102: {
        plan: { name: '空方案', item: { skill: [{ skill_type: 1, level: 0 }] } },
        avatar: {
          skill_upgrade: {
            first: [1, 3],
            second: [0],
            third: [2, 6],
          },
        },
      },
    },
  });

  // 1) 默认勾选仅已拥有角色，batch_avatar_detail_v2 仍只有 1 次（0 额外请求）
  const first = await ui.collect();
  assert.deepEqual(ui.detailCalls, [[101]]);
  const av101 = first.snapshot.avatars.find(a => a.avatar_id === 101);
  assert.equal(av101.recommended_plan_name, '官方推荐方案');
  assert.deepEqual(av101.recommended_skills, { 0: 9, 1: 12, 3: 11, 5: 7 });
  const av102Before = first.snapshot.avatars.find(a => a.avatar_id === 102);
  assert.equal(av102Before.recommended_skills, undefined);

  // 2) 增量加选未拥有 102：补读 1 次详情，按 skill_upgrade 回退生成推荐目标
  await ui.showLocked();
  ui.toggle(102, true);
  const second = await ui.collect();
  assert.deepEqual(ui.detailCalls, [[101], [102]]);
  const av102After = second.snapshot.avatars.find(a => a.avatar_id === 102);
  assert.equal(av102After.recommended_plan_name, '官方推荐加点');
  assert.deepEqual(av102After.recommended_skills, { 0: 9, 1: 12, 2: 7, 3: 12, 5: 7, 6: 7 });

  // 3) 取消再重新勾选 102：命中缓存，不再重复请求 batch_avatar_detail_v2 或 avatar_calc
  ui.toggle(102, false);
  ui.toggle(102, true);
  await ui.collect();
  assert.deepEqual(ui.detailCalls, [[101], [102]]);
});

test('未拥有角色补读官网推荐详情失败时不影响主材料采集且保留重试机会', async () => {
  const uiFail = setup(0, { extraDetailFailure: { retcode: 42, message: '预告方案暂未开放' } });
  await uiFail.readRoster();
  uiFail.toggle(102, true);
  const { snapshot, calls } = await uiFail.collect();
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101, 102]);
  assert.deepEqual(Object.keys(snapshot.avatar_materials), ['101', '102']);
  const av102 = snapshot.avatars.find(a => a.avatar_id === 102);
  assert.equal(av102.recommended_skills, undefined);
  // 取消后再勾选并更新快照：因上次详情失败未入缓存，允许重新尝试补读详情
  uiFail.toggle(102, false);
  uiFail.toggle(102, true);
  await uiFail.collect();
  assert.deepEqual(uiFail.detailCalls, [[101], [102], [102]]);
});

test('重复 skill_type 取最大值并拒绝布尔/对象等非数字类型，补读期间切号立即中断更新名单', async () => {
  const ui = setup(0, {
    detailById: {
      101: {
        plan: {
          name: '边界校验方案',
          item: {
            skill: [
              { skill_type: 1, level: 12 },
              { skill_type: 1, level: 2 },
              { skill_type: true, level: 11 },
              { skill_type: 0, level: true },
              { skill_type: 2, level: [9] },
              { skill_type: '3', level: '10' },
            ],
          },
        },
      },
    },
  });
  const first = await ui.collect();
  const av101 = first.snapshot.avatars.find(a => a.avatar_id === 101);
  assert.deepEqual(av101.recommended_skills, { 1: 12, 3: 10, 5: 7 });

  // 阶段 2 补读未拥有详情期间切换账号：不得混入旧账号数据，应重新读新账号名单并等待确认
  let switched = false;
  const uiSwitch = setup(0, {
    detailById: {
      102: {
        plan: { name: '异号方案', item: { skill: [{ skill_type: 1, level: 12 }] } },
      },
    },
    onExtraDetailRequest(_reqIds, role) {
      if (!switched) {
        switched = true;
        role.game_uid = '98765432';
      }
    },
  });
  await uiSwitch.readRoster();
  uiSwitch.toggle(102, true);
  await uiSwitch.clickMain();
  assert.equal(uiSwitch.calls.length, 0);
  assert.match(uiSwitch.get('#od-status-text').textContent, /账号或区服已变更/);
  assert.equal(uiSwitch.get('#od-collect-label').textContent, '开始采集材料');

  // 失败分支（非零 retcode）期间切换账号：同样必须立即中断并重读名单，不得继续用旧 q 调 avatar_calc
  let switchedOnFail = false;
  const uiSwitchFail = setup(0, {
    extraDetailFailure: { retcode: 42, message: '详情接口异常' },
    onExtraDetailRequest(_reqIds, role) {
      if (!switchedOnFail) {
        switchedOnFail = true;
        role.game_uid = '98765432';
      }
    },
  });
  await uiSwitchFail.readRoster();
  uiSwitchFail.toggle(102, true);
  await uiSwitchFail.clickMain();
  assert.equal(uiSwitchFail.calls.length, 0);
  assert.match(uiSwitchFail.get('#od-status-text').textContent, /账号或区服已变更/);
  assert.equal(uiSwitchFail.get('#od-collect-label').textContent, '开始采集材料');
});

test('同批未拥有详情仅返回部分角色时，只缓存已返回角色、缺失角色可重试', async () => {
  const omitDetailIds = new Set([103]);
  const ui = setup(0, {
    omitDetailIds,
    detailById: {
      102: { plan: { name: '方案A', item: { skill: [{ skill_type: 1, level: 12 }] } } },
      103: { plan: { name: '方案B', item: { skill: [{ skill_type: 3, level: 11 }] } } },
    },
  });
  await ui.readRoster();
  ui.toggle(102, true);
  ui.toggle(103, true);
  const first = await ui.collect();
  assert.deepEqual(ui.detailCalls, [[101], [102, 103]]);
  assert.deepEqual(first.snapshot.avatars.find(a => a.avatar_id === 102).recommended_skills, { 1: 12, 5: 7 });
  assert.equal(first.snapshot.avatars.find(a => a.avatar_id === 103).recommended_skills, undefined);

  // 下次请求恢复返回 103：仅重试缺失的 103，已缓存的 102 不再重复请求
  omitDetailIds.delete(103);
  ui.toggle(103, false);
  ui.toggle(103, true);
  const second = await ui.collect();
  assert.deepEqual(ui.detailCalls, [[101], [102, 103], [103]]);
  assert.deepEqual(second.snapshot.avatars.find(a => a.avatar_id === 103).recommended_skills, { 3: 11, 5: 7 });
});
