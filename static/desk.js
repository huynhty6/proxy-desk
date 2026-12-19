'use strict';
const el = id => document.getElementById(id);
const names = {new: 'Chưa kiểm', ok: 'Kết nối được', bad: 'Lỗi'};
let rows = [], job = {}, current = 1, selected = null, timer, refreshNumber = 0;
const size = 50;
const checked = row => row.checked ? new Date(row.checked * 1000).toLocaleString('vi-VN') : '—';

async function api(path, data) {
  const options = data === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Proxy-Desk': '1'},
    body: JSON.stringify(data)
  };
  const response = await fetch('/api/' + path, options);
  if (!response.ok) {
    const reason = await response.json().catch(() => ({}));
    throw new Error(reason.error || 'Yêu cầu thất bại (HTTP ' + response.status + ').');
  }
  return response.json();
}
function showError(error) { el('message').textContent = error.message; }
function node(tag, text, cls) {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function details(row) {
  const values = [
    ['Proxy',row.endpoint],['Giao thức',row.scheme === 'http' ? 'HTTP' : 'SOCKS5'],
    ['Kết quả',names[row.state]],['IP đầu ra',row.ip ?? '—'],
    ['Thời gian đo',row.ms != null ? row.ms + ' ms' : '—'],
    ['Đích kiểm tra','api64.ipify.org (HTTPS)'],['Lần kiểm',checked(row)],
    ['Chi tiết',row.detail || '—']
  ];
  el('details').replaceChildren(...values.flatMap(([key,value]) => [node('dt',key),node('dd',value)]));
  el('oneCheck').disabled = job.running;
}
function render() {
  const ips = new Map();
  for (const row of rows) if (row.ip) ips.set(row.ip, (ips.get(row.ip) || 0) + 1);
  el('total').textContent = rows.length;
  el('good').textContent = rows.filter(r => r.state === 'ok').length;
  el('bad').textContent = rows.filter(r => r.state === 'bad').length;
  el('groups').textContent = [...ips.values()].filter(n => n > 1).length;
  const query = el('search').value.trim().toLowerCase(), mode = el('filter').value;
  const filtered = rows.filter(r => (r.endpoint + ' ' + (r.ip || '')).toLowerCase().includes(query)
    && (mode === 'all' || mode === r.state || (mode === 'dup' && ips.get(r.ip) > 1)));
  const pages = Math.max(1, Math.ceil(filtered.length / size));
  current = Math.max(1, Math.min(current, pages));
  const fragment = document.createDocumentFragment();
  for (const row of filtered.slice((current-1)*size, current*size)) {
    const tr = document.createElement('tr'), first = document.createElement('td');
    const button = node('button', row.endpoint, 'link');
    button.onclick = () => { selected = row.id; details(row); el('detailBox').showModal(); };
    first.append(button);
    const repeats = ips.get(row.ip);
    tr.append(first, node('td',row.scheme === 'http' ? 'HTTP' : 'SOCKS5'),
      node('td',names[row.state],row.state),
      node('td',(row.ip || '—') + (repeats > 1 ? ' · trùng ×' + repeats : '')),
      node('td',row.ms == null ? '—' : row.ms + ' ms'),node('td',checked(row)));
    fragment.append(tr);
  }
  el('rows').replaceChildren(fragment);
  el('empty').hidden = filtered.length > 0;
  el('empty').textContent = rows.length ? 'Không có proxy phù hợp bộ lọc.' : 'Chưa có proxy. Chọn “Nhập proxy” để thêm danh sách.';
  el('page').textContent = current + ' / ' + pages;
  el('prev').disabled = current <= 1; el('next').disabled = current >= pages;
  el('count').textContent = filtered.length + ' / ' + rows.length + ' proxy';
  el('check').disabled = job.running || rows.length === 0;
  el('check').textContent = job.running ? 'Đang kiểm ' + job.done + '/' + job.total : 'Check tất cả';
  el('cancel').hidden = !job.running; el('cancel').disabled = job.cancel;
  if (el('detailBox').open) {
    const active = rows.find(r => r.id === selected);
    if (active) details(active);
  }
}
async function refresh() {
  const ticket = ++refreshNumber;
  clearTimeout(timer);
  try {
    const data = await api('proxies');
    if (ticket !== refreshNumber) return;
    const wasRunning = job.running;
    rows = data.rows; job = data.job; render();
    if (job.error) el('message').textContent = job.error;
    else if (wasRunning && !job.running) el('message').textContent = 'Đã kiểm ' + job.done + '/' + job.total + ' proxy.';
    if (job.running) timer = setTimeout(refresh, 800);
  } catch (error) {
    if (ticket === refreshNumber) { showError(error); timer = setTimeout(refresh, 4000); }
  }
}
async function start(data) {
  el('check').disabled = true; el('oneCheck').disabled = true;
  try { await api('check',data); el('message').textContent = 'Đã gửi yêu cầu kiểm tra.'; }
  catch (error) { showError(error); }
  await refresh();
}
el('add').onclick = () => { el('importMsg').textContent = ''; el('importBox').showModal(); el('lines').focus(); };
document.querySelectorAll('.close').forEach(b => b.onclick = () => b.closest('dialog').close());
el('importForm').onsubmit = async event => {
  event.preventDefault();
  const button = event.submitter;
  if (button) button.disabled = true;
  try {
    const result = await api('import',{lines:el('lines').value,scheme:el('scheme').value});
    const msg = 'Đã thêm ' + result.added + ' · đã có ' + result.existing + '.';
    if (result.invalid.length) el('importMsg').textContent = msg + ' Sai định dạng tại dòng ' + result.invalid.join(', ') + '.';
    else { el('importBox').close(); el('lines').value = ''; el('message').textContent = msg; }
    await refresh();
  } catch (error) { el('importMsg').textContent = error.message; }
  finally { if (button) button.disabled = false; }
};
el('search').oninput = el('filter').onchange = () => { current = 1; render(); };
el('prev').onclick = () => { current--; render(); };
el('next').onclick = () => { current++; render(); };
el('check').onclick = () => start({});
el('oneCheck').onclick = () => start({id:selected});
el('cancel').onclick = async () => {
  try { await api('cancel',{}); await refresh(); } catch (error) { showError(error); }
};
let clientBusy = false;
async function loadClient(action) {
  if (clientBusy) return;
  clientBusy = true;
  const buttons = [el('startClient'),el('stopClient'),el('refreshClient')];
  buttons.forEach(b => b.disabled = true);
  el('clientStatus').textContent = 'Đang chờ client…';
  try {
    const data = await api('client',action ? {action} : undefined);
    el('clientStatus').textContent = data.status;
    buttons.slice(0,2).forEach(b => b.disabled = !data.available);
  } catch (error) { el('clientStatus').textContent = error.message; }
  finally { clientBusy = false; el('refreshClient').disabled = false; }
}
function view(client) {
  el('clientPage').hidden = !client; el('proxyPage').hidden = client;
  const active = client ? 'navClient' : 'navProxy', other = client ? 'navProxy' : 'navClient';
  el(active).setAttribute('aria-current','page'); el(other).removeAttribute('aria-current');
  document.title = 'Trạm mạng · ' + (client ? 'Thiết bị EarnApp' : 'Proxies');
  if (client) loadClient();
}
el('navProxy').onclick = () => view(false);
el('navClient').onclick = () => view(true);
el('refreshClient').onclick = () => loadClient();
el('startClient').onclick = () => loadClient('start');
el('stopClient').onclick = () => loadClient('stop');
refresh();
