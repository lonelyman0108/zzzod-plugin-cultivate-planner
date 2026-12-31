const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { test } = require('node:test');
const { runInNewContext } = require('node:vm');

const script = readFileSync(resolve(__dirname, '../userscript/zzz-onedragon-cultivate-exporter.user.js'), 'utf8');

function setup(
  failureConfig = 0,
  { storage = new Map(), uid = '12345678', region = 'test', acquired = false, extraLocked = [] } = {}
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
        assert.deepEqual(JSON.parse(init.body).avatar_list.map(item => item.avatar_id), acquired ? [102, 101] : [101]);
        data = { list: list.filter(entry => entry.unlocked) };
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
  runInNewContext(script, {
    window, location: { hostname: 'act.mihoyo.com' }, AbortController,
    document: {
      cookie: '', head: element(), body: element(), getElementById() { return null; },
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
    await clickMain();
    const status = get('#od-status-text').textContent;
    assert.ok(window.__odLastSnapshotJson, status);
    const counter = get('#od-probe-counter').textContent;
    return { snapshot: JSON.parse(window.__odLastSnapshotJson), calls, status, counter };
  }
  return { get, showLocked, showUnlocked, toggle, readRoster, clickMain, clickRoster, collect, requests, calls, role };
}

test('默认单次点击直接串联读取名单并只采集已拥有角色，图鉴保留全部代理人', async () => {
  const ui = setup();
  assert.equal(ui.get('#od-collect-label').textContent, '采集快照数据');
  assert.equal(ui.get('#od-collect-num').textContent, '1');
  assert.equal(ui.get('#od-copy-num').textContent, '2');
  const { snapshot, calls, counter } = await ui.collect();
  assert.deepEqual(calls.map(payload => payload.avatar_id), [101]);
  assert.equal(snapshot.avatars.length, 4);
  assert.deepEqual(Object.keys(snapshot.avatar_materials), ['101']);
  assert.equal(counter, '已采 1 / 1');
  assert.equal(ui.get('#od-extra-tools').hidden, true);
  assert.equal(ui.get('#od-copy-btn').disabled, false);
  assert.equal(ui.get('#od-collect-label').textContent, '重新采集数据');
});

test('先读名单自动展示未拥有且确认前不查材料，完成后增删加选支持增量补采与零请求更新', async () => {
  const ui = setup();
  await ui.readRoster();
  assert.equal(ui.get('#od-extra-tools').hidden, false);
  assert.equal(ui.get('#od-collect-num').textContent, '1');
  assert.equal(ui.get('#od-copy-num').textContent, '2');
  assert.match(ui.requests[0], /avatar_basic_list/);

  ui.toggle(102, true);
  ui.toggle(103, true);
  ui.toggle(103, false);
  assert.equal(ui.calls.length, 0);
  assert.equal(ui.get('#od-stage2-detail').textContent, '已拥有 1 位 + 加选 1 位');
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
  for (const api of ['avatar_basic_list', 'batch_avatar_detail_v2', 'item_list']) {
    assert.equal(ui.requests.filter(url => url.includes(api)).length, 1);
  }
});

test('未拥有按编号倒序，切换方向不影响已拥有的等级排序或采集范围', async () => {
  const ui = setup();
  await ui.readRoster();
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

test('完成后点击重新读取名单停在待确认范围，点击重新采集数据清空缓存全量重采', async () => {
  const ui = setup();
  await ui.collect();
  assert.equal(ui.get('#od-collect-label').textContent, '重新采集数据');
  assert.equal(ui.get('#od-roster-label').textContent, '重新读取名单');

  await ui.readRoster();
  assert.equal(ui.requests.filter(url => url.includes('avatar_basic_list')).length, 2);
  assert.equal(ui.calls.length, 1);

  await ui.collect();
  assert.equal(ui.calls.length, 2);

  await ui.collect();
  assert.equal(ui.requests.filter(url => url.includes('avatar_basic_list')).length, 3);
  assert.equal(ui.calls.length, 3);
});

test('阶段之间切换账号时先更新名单，等待新账号确认', async () => {
  const ui = setup();
  await ui.readRoster();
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
  assert.equal(ui.get('#od-collect-label').textContent, '采集快照数据');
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
