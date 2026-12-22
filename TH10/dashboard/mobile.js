'use strict';

const CLIENT_PLATFORM = 'mobile-pwa';
const el = id => document.getElementById(id);
const fmt1 = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 });
const timeFmt = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

let toastTimer;
function showToast(message, tone = 'success') {
  const toast = el('app-toast');
  if (!toast || !message) return;
  toast.textContent = message;
  toast.dataset.tone = tone;
  toast.hidden = false;
  window.clearTimeout(toastTimer);
  toastTimer = window.setTimeout(() => { toast.hidden = true; }, 3000);
}

function notifyMutation(path, method, body, data, status) {
  if (method === 'GET' || path === '/api/logout' || status === 401) return;
  const errors = {
    forbidden: 'Bạn không có quyền thực hiện thao tác này.',
    mode_conflict: 'Hệ thống đang ở chế độ tự động hoặc theo lịch.',
    fault_locked: 'Thiết bị đang khóa lỗi an toàn.',
    sensor_invalid: 'Số đo cảm biến hiện không hợp lệ.',
    broker_unavailable: 'Máy chủ chưa sẵn sàng kết nối MQTT.',
    publish_failed: 'Không gửi được lệnh qua MQTT.',
    username_taken: 'Tên đăng nhập đã được sử dụng.',
    account_not_found: 'Tài khoản không còn tồn tại.'
  };
  if (status === 0 || status < 200 || status >= 300) {
    const reason = data && (data.detail || errors[data.reason] || errors[data.error]);
    showToast(status === 0 ? 'Không kết nối được máy chủ. Thao tác chưa hoàn tất.' :
      (reason || (status === 403 ? errors.forbidden : `Thao tác thất bại (HTTP ${status}).`)), 'error');
  } else if (path === '/api/commands') {
    const labels = { START: 'bật bơm', STOP: 'dừng bơm', PUMP_ON: 'bật bơm', PUMP_OFF: 'dừng bơm', RESET: 'mở khóa lỗi', SET_LIMIT: 'cập nhật giới hạn chạy bơm', SET_DUTY: 'cập nhật công suất bơm', SET_REST: 'cập nhật thời gian nghỉ' };
    showToast(`Đã gửi lệnh ${labels[body && body.cmd] || 'điều khiển'}; đang chờ thiết bị xác nhận.`, 'info');
  } else if (path === '/api/mode') {
    const modes = { manual: 'Thủ công', auto: 'Tự động', schedule: 'Theo lịch' };
    showToast(`Đã chuyển sang chế độ ${modes[body && body.mode] || 'mới'}.`);
  } else if (path === '/api/thresholds') {
    showToast('Đã cập nhật ngưỡng tưới tự động.');
  } else if (path === '/api/schedules') {
    if (body && body.action === 'add') showToast(`Đã thêm lịch tưới lúc ${body.time}.`);
    else if (body && body.action === 'remove') showToast('Đã xóa lịch tưới.');
    else showToast('Đã cập nhật lịch tưới.');
  } else if (path === '/api/backup') {
    showToast(`Sao lưu thành công; kiểm tra toàn vẹn: ${data && data.integrity || 'hoàn tất'}.`);
  } else if (path === '/api/accounts') {
    showToast(`Đã tạo tài khoản ${body && body.username || 'mới'}.`);
  } else if (method === 'DELETE' && path.indexOf('/api/accounts/') === 0) {
    showToast('Đã xóa tài khoản.');
  } else if (path.indexOf('/api/accounts/') === 0) {
    showToast(`Đã cập nhật tài khoản ${body && body.username || ''}.`.trim());
  } else {
    showToast('Thao tác đã hoàn tất.');
  }
}

let role = null;
let permissions = new Set();
let device = 'node01';
let minutes = 30;
let latestSample = null;
let latestHistory = [];
let hubState = null;
let activeCmdId = null;
let activeCmdSentAt = 0;
let accounts = [];
let editingAccount = null;
let accountsRequest = 0;
let accountsSaving = false;
const rttSamples = [];
const pollTimers = [];

const can = permission => permissions.has(permission);
const canManage = () => ['mode.write', 'thresholds.write', 'backup.run', 'accounts.read'].some(can);

if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
  navigator.serviceWorker.register('/sw.js', { updateViaCache: 'none' }).catch(() => {});
}

function recordRtt(ms) {
  rttSamples.push(ms);
  if (rttSamples.length > 40) rttSamples.shift();
  const avg = Math.round(rttSamples.reduce((a, b) => a + b, 0) / rttSamples.length);
  const min = Math.round(Math.min(...rttSamples));
  const max = Math.round(Math.max(...rttSamples));
  el('m-rtt').textContent = `RTT: ${Math.round(ms)} ms`;
  el('m-net-stats').textContent = `Nền tảng: ${CLIENT_PLATFORM} · RTT hiện tại ${Math.round(ms)} ms (TB ${avg} ms, Min ${min} ms, Max ${max} ms / ${rttSamples.length} mẫu)`;
}

function redirectToLogin() {
  role = null;
  permissions.clear();
  pollTimers.forEach(clearInterval);
  el('m-main').hidden = true;
  el('m-navigation').hidden = true;
  el('m-logout').hidden = true;
  el('m-device').disabled = true;
  location.replace('/login.html?next=/mobile.html');
}

async function api(path, { method = 'GET', body = null } = {}) {
  const headers = { 'X-Client-Platform': CLIENT_PLATFORM };
  const opts = { method, headers, credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(5000) };
  if (body !== null) {
    headers['Content-Type'] = 'application/json';
    opts.body = JSON.stringify(body);
  }
  const t0 = performance.now();
  let resp;
  try {
    resp = await fetch(path, opts);
  } catch (error) {
    if (method !== 'GET') notifyMutation(path, method, body, null, 0);
    throw error;
  }
  const dt = performance.now() - t0;
  let data = {};
  try {
    data = await resp.json();
  } catch (error) {
    if (method !== 'GET' && resp.status !== 401) {
      showToast('Không đọc được phản hồi máy chủ; chưa xác minh được thao tác.', 'error');
      throw error;
    }
  }
  if (method !== 'GET') notifyMutation(path, method, body, data, resp.status);
  if (resp.status === 401) redirectToLogin();
  if (resp.status !== 503) recordRtt(dt);
  return { status: resp.status, ok: resp.ok, data, latencyMs: dt };
}

function setBanner(text, tone) {
  const b = el('m-banner');
  b.textContent = text;
  b.dataset.tone = tone;
}

function setPill(node, text, tone) {
  node.textContent = text;
  if (tone) node.dataset.tone = tone;
  else delete node.dataset.tone;
}

function switchTab(viewId) {
  if (!role || (viewId === 'view-admin' && !canManage())) return;
  for (const sec of document.querySelectorAll('.view-section')) {
    sec.hidden = sec.id !== viewId;
  }
  for (const btn of document.querySelectorAll('.nav-tab')) {
    btn.classList.toggle('active', btn.dataset.view === viewId);
    if (btn.dataset.view === viewId) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  }
  if (viewId === 'view-admin') refreshAccounts();
}

function applySession(account) {
  role = account.role;
  permissions = new Set(account.permissions || []);
  const roleLabel = role === 'admin' ? 'Quản trị' : 'Vận hành';
  setPill(el('m-role'), `${account.username || role} · ${roleLabel}`, role === 'admin' ? 'ok' : 'warn');
  for (const item of document.querySelectorAll('[data-permission]')) {
    item.hidden = !can(item.dataset.permission);
  }
  el('m-admin-nav').hidden = !canManage();
  el('m-navigation').classList.toggle('has-admin', canManage());
  el('m-sched-note').hidden = can('schedule.write');
  el('m-main').hidden = false;
  el('m-navigation').hidden = false;
  el('m-logout').hidden = false;
  el('m-device').disabled = false;
  switchTab('view-monitor');
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[char]);
}

function drawChart(samples) {
  const canvas = el('m-chart');
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = '#e3ebe5';
  ctx.lineWidth = 1;
  for (let i = 1; i <= 3; i++) {
    const y = Math.round((h * i) / 4);
    ctx.beginPath();
    ctx.moveTo(8, y);
    ctx.lineTo(w - 8, y);
    ctx.stroke();
  }

  if (!samples || samples.length < 2) {
    ctx.fillStyle = '#687a71';
    ctx.font = '13px Segoe UI, sans-serif';
    ctx.fillText('Chưa đủ mẫu lịch sử để vẽ đồ thị.', 18, h / 2);
    return;
  }

  const tMin = samples[0].ts;
  const tMax = Math.max(tMin + 1000, samples[samples.length - 1].ts);
  const padX = 12;
  const padY = 14;
  const plotW = w - padX * 2;
  const plotH = h - padY * 2;
  const maxGapMs = 15000;

  function plotSeries(field, minVal, maxVal, color) {
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    ctx.beginPath();
    let penDown = false;
    let prevTs = 0;
    for (const s of samples) {
      const valid = (s[field + '_valid'] === true || s[field + '_valid'] === 1) && Number.isFinite(s[field]);
      if (!valid || (penDown && s.ts - prevTs > maxGapMs)) {
        penDown = false;
      }
      if (!valid) continue;
      const x = padX + ((s.ts - tMin) / (tMax - tMin)) * plotW;
      const norm = Math.min(1, Math.max(0, (s[field] - minVal) / (maxVal - minVal)));
      const y = padY + (1 - norm) * plotH;
      if (!penDown) {
        ctx.moveTo(x, y);
        penDown = true;
      } else {
        ctx.lineTo(x, y);
      }
      prevTs = s.ts;
    }
    ctx.stroke();
  }

  plotSeries('temp', 10, 45, '#c4451f');
  plotSeries('hum', 0, 100, '#0f6780');
}

function renderTelemetry(t, st) {
  latestSample = t;
  hubState = st;
  const modeMap = { manual: 'Thủ công', auto: 'Tự động', schedule: 'Theo lịch' };
  const pumpMap = { RUNNING: 'ĐANG BƠM', STOPPED: 'ĐÃ DỪNG', RESTING: 'ĐANG NGHỈ', FAULT: 'KHÓA LỖI!' };

  if (st) {
    setPill(el('m-broker'), st.broker_ready ? 'MQTT: Sẵn sàng' : 'MQTT: Mất kết nối', st.broker_ready ? 'ok' : 'bad');
    el('m-mode-status').textContent = modeMap[st.mode] || st.mode || '—';
    for (const b of document.querySelectorAll('[data-mode]')) {
      b.classList.toggle('active', b.dataset.mode === st.mode);
    }
    if (st.thresholds) {
      el('m-threshold-status').textContent = `Ngưỡng tưới tự động: bật ≥ ${fmt1.format(st.thresholds.start_temp)} °C · tắt ≤ ${fmt1.format(st.thresholds.stop_temp)} °C`;
      if (can('thresholds.write') && document.activeElement !== el('in-start-t') && document.activeElement !== el('in-stop-t')) {
        el('in-start-t').value = st.thresholds.start_temp;
        el('in-stop-t').value = st.thresholds.stop_temp;
      }
    }
    el('btn-start').disabled = !st.manual_start_allowed;
  }

  if (!t || t.availability === 'empty') {
    setPill(el('m-fresh'), 'Chưa có mẫu', 'warn');
    setBanner(`Trạm ${device} chưa có bản ghi nào trong SQLite.`, 'warn');
    return;
  }

  const ageSec = Math.round((t.age_ms || 0) / 1000);
  if (t.availability === 'fresh') {
    const source = {mqtt: 'MQTT nhà kính', sandbox: 'Mô phỏng'};
    setPill(el('m-fresh'), `${source[t.data_source] || 'Trực tiếp'} (${ageSec}s)`, 'ok');
    setBanner(`Đồng bộ trực tiếp trạm ${device} (seq #${t.seq}) · Quyền: ${role === 'admin' ? 'Quản trị' : 'Vận hành'}.`, 'ok');
  } else {
    setPill(el('m-fresh'), `Dữ liệu cũ (${ageSec}s)`, 'warn');
    setBanner(`Cảnh báo: Dữ liệu trạm ${device} đã quá hạn ${ageSec} giây (> 30s). Kiểm tra nguồn hoặc Wi-Fi node!`, 'warn');
  }

  el('m-updated').textContent = `${device} · Cập nhật ${timeFmt.format(new Date(t.ts))}`;
  el('m-temp').textContent = t.temp_valid && Number.isFinite(t.temp) ? `${fmt1.format(t.temp)} °C` : 'LỖI';
  el('m-temp-sub').textContent = t.temp_valid ? `Hợp lệ · seq ${t.seq}` : `Không hợp lệ (${t.quality_reason || 'sensor_error'})`;
  el('m-hum').textContent = t.hum_valid && Number.isFinite(t.hum) ? `${fmt1.format(t.hum)} %` : 'LỖI';
  el('m-hum-sub').textContent = t.hum_valid ? `boot ${t.boot_id || '—'}` : 'Mẫu độ ẩm lỗi';

  if (t.rain_valid) {
    el('m-rain').textContent = t.rain ? 'CÓ MƯA' : 'KHÔ RÁO';
    el('m-rain-sub').textContent = `ADC: ${t.rain_adc ?? '—'} ${t.rain_pct !== null ? '(' + t.rain_pct + '%)' : ''}`;
  } else {
    el('m-rain').textContent = 'Chưa rõ';
    el('m-rain-sub').textContent = 'Trạm không gửi cảm biến mưa';
  }

  const pState = t.state || '—';
  el('m-pump').textContent = pumpMap[pState] || pState;
  el('m-pump').style.color = pState === 'FAULT' ? '#b8233c' : (pState === 'RUNNING' ? '#146c4e' : '#13221b');
  el('m-pump-sub').textContent = `Chế độ: ${st ? (modeMap[st.mode] || st.mode) : '—'}`;
}

function renderCommands(commands) {
  const list = el('m-cmd-list');
  if (!commands || !commands.length) {
    list.innerHTML = '<li class="list-item">Chưa có lệnh điều khiển nào trên máy chủ.</li>';
    return;
  }
  const statusVi = { pending: 'Chờ ACK (202)', confirmed: 'Đã xác nhận', rejected: 'Từ chối', expired: 'Quá hạn 5s' };
  const reasonVi = {
    network_unavailable: 'Kết nối mạng trên thiết bị chưa sẵn sàng.',
    start_not_running: 'Thiết bị chưa chuyển sang trạng thái đang chạy.'
  };
  list.innerHTML = commands.slice(0, 12).map(c => {
    const t = c.issued_at_ms ? timeFmt.format(new Date(c.issued_at_ms)) : '—';
    const st = statusVi[c.status] || c.status;
    const reason = c.reason ? ` · ${escapeHtml(reasonVi[c.reason] || c.reason)}` : '';
    return `<li class="list-item">
      <div><strong>${escapeHtml(c.cmd)}</strong> <span class="mono">(${escapeHtml(c.source)})</span><br><span class="mono">${escapeHtml(c.cmd_id.slice(0, 8))}… · ${t}${reason}</span></div>
      <span class="pill" data-tone="${c.status === 'confirmed' ? 'ok' : (c.status === 'pending' ? 'warn' : 'bad')}">${escapeHtml(st)}</span>
    </li>`;
  }).join('');

  if (activeCmdId) {
    const tracked = commands.find(c => c.cmd_id === activeCmdId);
    if (tracked && tracked.status !== 'pending') {
      const ackMs = tracked.ack && tracked.ack.received_at_ms && tracked.issued_at_ms
        ? (tracked.ack.received_at_ms - tracked.issued_at_ms)
        : Math.round(performance.now() - activeCmdSentAt);
      el('m-ack-box').innerHTML = `<strong>Kết quả lệnh ${escapeHtml(tracked.cmd)}: ${escapeHtml((statusVi[tracked.status] || tracked.status).toUpperCase())}</strong>` +
        (tracked.status === 'confirmed' ? ` (Độ trễ lệnh–ACK: <strong>${ackMs} ms</strong>)` : '') +
        `<br><span class="mono">cmd_id: ${escapeHtml(tracked.cmd_id)} · lý do: ${escapeHtml(reasonVi[tracked.reason] || tracked.reason || 'ok')}</span>`;
      const commandName = tracked.cmd || 'điều khiển';
      const confirmed = tracked.status === 'confirmed';
      showToast(
        tracked.late_ack ? `Lệnh ${commandName} được xác nhận muộn.` : (confirmed ? `Thiết bị đã xác nhận lệnh ${commandName}.` : `Lệnh ${commandName}: ${statusVi[tracked.status] || tracked.status}.`),
        tracked.late_ack ? 'info' : (confirmed ? 'success' : 'error')
      );
      activeCmdId = null;
    }
  }
}

async function sendCmd(cmd, extra = {}) {
  if (!can('command.send')) return;
  activeCmdSentAt = performance.now();
  el('m-ack-box').innerHTML = `<strong>Đang gửi lệnh ${cmd}…</strong><br><span class="mono">Chờ máy chủ cấp cmd_id</span>`;
  try {
    const res = await api('/api/commands', { method: 'POST', body: { cmd, ...extra } });
    if (res.status === 202 || res.status === 409) {
      const rec = res.data;
      if (rec.status === 'pending') {
        activeCmdId = rec.cmd_id;
        el('m-ack-box').innerHTML = `<strong>HTTP 202 · Đang chờ ESP32 phản hồi ACK (tối đa 5s)…</strong><br><span class="mono">cmd_id: ${escapeHtml(rec.cmd_id)}</span>`;
      } else {
        activeCmdId = null;
        el('m-ack-box').innerHTML = `<strong>Bị từ chối (${res.status}):</strong> ${escapeHtml(rec.reason || 'rejected')}<br><span class="mono">cmd_id: ${escapeHtml(rec.cmd_id || '—')}</span>`;
      }
      await pollFast();
    } else {
      el('m-ack-box').innerHTML = `<strong>Lỗi HTTP ${res.status}:</strong> ${escapeHtml(res.data.detail || res.data.error || 'Không gửi được lệnh')}`;
    }
  } catch {
    el('m-ack-box').innerHTML = '<strong>Mất kết nối tới máy chủ Hub!</strong> Không thể gửi lệnh.';
  }
}

async function refreshSchedules() {
  if (!can('schedule.read')) return;
  const res = await api('/api/schedules');
  if (!res.ok) return;
  const list = el('m-sched-list');
  const items = res.data.schedules || [];
  if (!items.length) {
    list.innerHTML = '<li class="list-item">Chưa có lịch tưới nào được cấu hình.</li>';
    return;
  }
  list.innerHTML = items.map(s => `<li class="list-item">
    <div><strong>${escapeHtml(s.time)}</strong> · ${escapeHtml(s.duration_sec)}s (${s.enabled ? 'Đang bật' : 'Tạm tắt'})<br><span class="mono">Kế tiếp: ${escapeHtml(s.next_due)}</span></div>
    ${can('schedule.write') ? `<button type="button" class="seg-btn" data-del-sched="${escapeHtml(s.id)}" style="flex:none;min-height:32px;padding:0 .55rem;color:#b8233c">Xóa</button>` : ''}
  </li>`).join('');
  for (const btn of list.querySelectorAll('[data-del-sched]')) {
    btn.addEventListener('click', async () => {
      if (!can('schedule.write')) return;
      await api('/api/schedules', { method: 'POST', body: { action: 'remove', id: Number(btn.dataset.delSched) } });
      await refreshSchedules();
    });
  }
}

function accountFeedback(id, message, tone = 'quiet') {
  const node = el(id);
  node.textContent = message;
  node.dataset.tone = tone;
  node.hidden = !message;
}

function accountError(res) {
  const errors = {
    invalid_input: 'Thông tin tài khoản chưa hợp lệ.',
    username_taken: 'Tên đăng nhập đã được sử dụng.',
    account_not_found: 'Tài khoản không còn tồn tại.',
    protected_account: 'Không thể thay đổi tài khoản quản trị hệ thống.',
    forbidden: 'Bạn không có quyền quản lý tài khoản.'
  };
  return errors[res.data.error] || res.data.detail || 'Không thực hiện được yêu cầu.';
}

function renderAccounts() {
  const list = el('m-account-list');
  list.replaceChildren();
  if (!accounts.length) {
    const empty = document.createElement('li');
    empty.className = 'list-item';
    empty.textContent = 'Chưa có tài khoản nào.';
    list.append(empty);
    return;
  }

  for (const account of accounts) {
    const item = document.createElement('li');
    item.className = 'list-item account-list-item';
    const identity = document.createElement('div');
    identity.className = 'account-identity';
    const username = document.createElement('strong');
    username.textContent = account.username;
    const details = document.createElement('p');
    details.className = 'kpi-sub';
    details.textContent = account.role === 'admin'
      ? 'Quản trị viên · Tài khoản hệ thống'
      : `Người vận hành · ${account.enabled ? 'Hoạt động' : 'Đã khóa'}`;
    identity.append(username, details);
    item.append(identity);

    if (account.role !== 'admin' && can('accounts.write')) {
      const actions = document.createElement('div');
      actions.className = 'account-actions';
      const edit = document.createElement('button');
      edit.type = 'button';
      edit.className = 'btn-touch';
      edit.textContent = 'Sửa';
      edit.setAttribute('aria-label', `Sửa tài khoản ${account.username}`);
      edit.disabled = accountsSaving;
      edit.addEventListener('click', () => openAccountEditor(account));
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'btn-touch danger';
      remove.textContent = 'Xóa';
      remove.setAttribute('aria-label', `Xóa tài khoản ${account.username}`);
      remove.disabled = accountsSaving;
      remove.addEventListener('click', () => deleteAccount(account));
      actions.append(edit, remove);
      item.append(actions);
    }
    list.append(item);
  }
}

async function refreshAccounts() {
  if (!can('accounts.read')) return;
  const request = ++accountsRequest;
  try {
    const res = await api('/api/accounts');
    if (request !== accountsRequest || !role || !can('accounts.read')) return;
    if (!res.ok || !Array.isArray(res.data.accounts)) {
      accountFeedback('m-accounts-feedback', accountError(res), 'bad');
      return;
    }
    accounts = res.data.accounts;
    renderAccounts();
    accountFeedback('m-accounts-feedback', '');
  } catch {
    if (request === accountsRequest) {
      accountFeedback('m-accounts-feedback', 'Không tải được tài khoản. Hãy thử lại.', 'bad');
    }
  }
}

function openAccountEditor(account = null) {
  if (!can('accounts.read') || !can('accounts.write') || accountsSaving || account?.role === 'admin') return;
  editingAccount = account;
  const existing = Boolean(account);
  el('m-account-form').reset();
  el('m-account-editor-title').textContent = existing ? 'Sửa tài khoản' : 'Thêm tài khoản';
  el('m-account-editor-desc').textContent = existing
    ? `Cập nhật quyền đăng nhập của ${account.username}.`
    : 'Tạo tài khoản người vận hành mới.';
  el('m-account-username').value = account?.username || '';
  el('m-account-password').required = !existing;
  el('m-account-enabled').checked = account?.enabled ?? true;
  el('m-account-status-field').hidden = !existing;
  el('m-account-password-help').textContent = existing
    ? 'Để trống nếu giữ mật khẩu hiện tại; mật khẩu mới ít nhất 10 ký tự.'
    : 'Ít nhất 10 ký tự.';
  accountFeedback('m-account-form-feedback', '');
  el('m-account-editor').hidden = false;
  el('m-account-username').focus();
}

function closeAccountEditor() {
  el('m-account-editor').hidden = true;
  el('m-account-form').reset();
  editingAccount = null;
  accountFeedback('m-account-form-feedback', '');
}

function setAccountsBusy(busy) {
  accountsSaving = busy;
  for (const node of document.querySelectorAll('#m-account-form input, #m-account-form button, #m-account-add, .account-actions button')) {
    node.disabled = busy;
  }
}

async function saveAccount(event) {
  event.preventDefault();
  if (!can('accounts.read') || !can('accounts.write') || accountsSaving) return;
  const username = el('m-account-username').value.trim();
  const password = el('m-account-password').value;
  if (!el('m-account-form').reportValidity()) return;
  if (!/^[A-Za-z0-9][A-Za-z0-9._-]{2,31}$/.test(username) ||
      ((!editingAccount || password) && (password.length < 10 || !password.trim()))) {
    accountFeedback('m-account-form-feedback', 'Kiểm tra tên đăng nhập và mật khẩu ít nhất 10 ký tự.', 'bad');
    showToast('Kiểm tra tên đăng nhập và mật khẩu ít nhất 10 ký tự.', 'error');
    return;
  }

  const editing = editingAccount;
  const body = editing
    ? { username, enabled: el('m-account-enabled').checked }
    : { username, role: 'operator' };
  if (password) body.password = password;
  const path = editing ? `/api/accounts/${encodeURIComponent(editing.id)}` : '/api/accounts';
  setAccountsBusy(true);
  accountFeedback('m-account-form-feedback', '');
  try {
    const res = await api(path, { method: editing ? 'PUT' : 'POST', body });
    if (!res.ok) {
      accountFeedback('m-account-form-feedback', accountError(res), 'bad');
      return;
    }
    closeAccountEditor();
    accountFeedback('m-accounts-feedback', editing ? 'Đã cập nhật tài khoản.' : 'Đã tạo tài khoản người vận hành.', 'ok');
    await refreshAccounts();
  } catch {
    accountFeedback('m-account-form-feedback', 'Không kết nối được đến máy chủ. Hãy thử lại.', 'bad');
  } finally {
    setAccountsBusy(false);
  }
}

async function deleteAccount(account) {
  if (!can('accounts.read') || !can('accounts.write') || accountsSaving || account.role === 'admin') return;
  if (!window.confirm(`Xóa tài khoản "${account.username}"? Người này sẽ không thể đăng nhập.`)) return;
  setAccountsBusy(true);
  try {
    const res = await api(`/api/accounts/${encodeURIComponent(account.id)}`, { method: 'DELETE' });
    if (!res.ok) {
      accountFeedback('m-accounts-feedback', accountError(res), 'bad');
      return;
    }
    if (editingAccount?.id === account.id) closeAccountEditor();
    accountFeedback('m-accounts-feedback', `Đã xóa tài khoản ${account.username}.`, 'ok');
    await refreshAccounts();
  } catch {
    accountFeedback('m-accounts-feedback', 'Không kết nối được đến máy chủ. Hãy thử lại.', 'bad');
  } finally {
    setAccountsBusy(false);
  }
}

async function pollFast() {
  if (!role) return;
  try {
    const [tRes, sRes, cRes] = await Promise.all([
      api(`/api/telemetry?device=${encodeURIComponent(device)}`),
      api('/api/state'),
      api('/api/commands')
    ]);
    if (!role) return;
    if (tRes.status === 503 || sRes.status === 503) {
      setPill(el('m-fresh'), 'Ngoại tuyến', 'bad');
      setBanner('Mất kết nối mạng tới máy chủ Hub! Giao diện PWA giữ chế độ an toàn, ngừng điều khiển.', 'bad');
      return;
    }
    if (tRes.ok && sRes.ok) renderTelemetry(tRes.data, sRes.data);
    if (cRes.ok) renderCommands(cRes.data.commands || []);
  } catch {
    setPill(el('m-fresh'), 'Mất kết nối', 'bad');
    setBanner('Không liên lạc được với máy chủ Hub qua Wi-Fi.', 'bad');
  }
}

async function pollHistory() {
  if (!role) return;
  try {
    const hRes = await api(`/api/history?device=${encodeURIComponent(device)}&minutes=${minutes}`);
    if (hRes.ok) {
      latestHistory = hRes.data.samples || [];
      drawChart(latestHistory);
    }
  } catch {}
}

function exportCsv() {
  if (!latestHistory.length) return;
  const header = 'ts,device_id,boot_id,seq,temp,temp_valid,hum,hum_valid,rain,rain_valid\n';
  const rows = latestHistory.map(r =>
    [r.ts, device, r.boot_id || '', r.seq, r.temp ?? '', r.temp_valid, r.hum ?? '', r.hum_valid, r.rain ?? '', r.rain_valid].join(',')
  ).join('\n');
  const blob = new Blob([header + rows], { type: 'text/csv;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `telemetry_${device}_${minutes}m_mobile.csv`;
  a.click();
}

async function init() {
  for (const btn of document.querySelectorAll('.nav-tab')) {
    btn.addEventListener('click', () => switchTab(btn.dataset.view));
  }
  el('m-logout').addEventListener('click', async () => {
    const button = el('m-logout');
    button.disabled = true;
    try {
      const res = await api('/api/logout', { method: 'POST', body: {} });
      if (res.ok) redirectToLogin();
      else if (res.status !== 401) setBanner('Không thể đăng xuất. Vui lòng thử lại khi có kết nối.', 'bad');
    } catch {
      setBanner('Mất kết nối. Không thể đăng xuất khỏi máy chủ.', 'bad');
    } finally {
      button.disabled = false;
    }
  });
  el('m-device').addEventListener('change', async e => {
    device = e.target.value;
    await Promise.all([pollFast(), pollHistory()]);
  });
  for (const b of document.querySelectorAll('[data-min]')) {
    b.addEventListener('click', async () => {
      minutes = Number(b.dataset.min);
      for (const x of document.querySelectorAll('[data-min]')) x.classList.toggle('active', x === b);
      await pollHistory();
    });
  }
  el('m-export-csv').addEventListener('click', exportCsv);
  el('btn-start').addEventListener('click', () => sendCmd('START'));
  el('btn-stop').addEventListener('click', () => sendCmd('STOP'));
  el('btn-reset').addEventListener('click', () => sendCmd('RESET'));
  el('btn-apply-pump').addEventListener('click', async () => {
    await sendCmd('SET_LIMIT', { run_limit_sec: Number(el('in-limit').value) });
    await sendCmd('SET_DUTY', { duty_pct: Number(el('in-duty').value) });
  });
  for (const b of document.querySelectorAll('[data-cmd]')) {
    b.addEventListener('click', () => sendCmd(b.dataset.cmd));
  }
  for (const b of document.querySelectorAll('[data-mode]')) {
    b.addEventListener('click', async () => {
      if (!can('mode.write')) return;
      const res = await api('/api/mode', { method: 'PUT', body: { mode: b.dataset.mode } });
      if (res.status === 403) setBanner('Từ chối HTTP 403: Tài khoản Vận hành (Operator) không có quyền đổi chế độ!', 'bad');
      await pollFast();
    });
  }
  el('btn-save-thresh').addEventListener('click', async () => {
    if (!can('thresholds.write')) return;
    const res = await api('/api/thresholds', {
      method: 'POST',
      body: { start_temp: Number(el('in-start-t').value), stop_temp: Number(el('in-stop-t').value) }
    });
    if (res.status === 403) setBanner('Từ chối HTTP 403: Chỉ Admin mới được đổi ngưỡng nhiệt độ!', 'bad');
    else if (res.ok) setBanner('Đã cập nhật ngưỡng Hysteresis thành công.', 'ok');
    await pollFast();
  });
  el('btn-add-sched').addEventListener('click', async () => {
    if (!can('schedule.write')) return;
    const res = await api('/api/schedules', {
      method: 'POST',
      body: { action: 'add', time: el('in-sched-time').value, duration_sec: Number(el('in-sched-dur').value) }
    });
    if (res.status === 403) setBanner('Từ chối HTTP 403: Chỉ Admin mới được thêm lịch tưới!', 'bad');
    else if (!res.ok) setBanner(res.data.detail || 'Không thể thêm lịch tưới.', 'warn');
    await refreshSchedules();
  });
  el('btn-backup').addEventListener('click', async () => {
    if (!can('backup.run')) return;
    const res = await api('/api/backup', { method: 'POST', body: {} });
    if (res.status === 403) {
      el('m-backup-info').textContent = 'HTTP 403 Forbidden: Cần quyền Admin để sao lưu.';
      return;
    }
    if (res.ok) {
      el('m-backup-info').textContent = `Tệp: ${res.data.file} (${res.data.rows} dòng, integrity=${res.data.integrity}) · SHA-256: ${res.data.sha256}`;
    }
  });
  el('m-account-add').addEventListener('click', () => openAccountEditor());
  el('m-account-cancel').addEventListener('click', closeAccountEditor);
  el('m-account-form').addEventListener('submit', saveAccount);

  try {
    const who = await api('/api/whoami');
    if (who.status === 401) return;
    if (!who.ok || !['admin', 'operator'].includes(who.data.role)) {
      setBanner('Không thể xác thực phiên đăng nhập. Hãy tải lại trang khi máy chủ sẵn sàng.', 'bad');
      return;
    }
    applySession(who.data);
    await Promise.all([pollFast(), pollHistory(), refreshSchedules()]);
    if (role) {
      pollTimers.push(setInterval(pollFast, 2000), setInterval(pollHistory, 4000), setInterval(refreshSchedules, 5000));
    }
  } catch {
    setBanner('Không thể kết nối tới máy chủ Hub khi khởi tạo ứng dụng.', 'bad');
  }
}

init();
