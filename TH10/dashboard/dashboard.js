'use strict';

const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 });
const clock = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
const axisClock = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit' });
const dates = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'medium' });

const availability = {
  fresh: ['Dữ liệu trực tiếp', 'ok'],
  stale: ['Dữ liệu đã cũ', 'warn'],
  empty: ['Chưa có dữ liệu', 'quiet'],
  unavailable: ['Mất kết nối đọc', 'bad']
};
const nodeStates = {
  RUNNING: ['Đang bơm', 'Bơm đang chạy', 'ok'],
  STOPPED: ['Bơm đã dừng', 'Bơm đang tắt', 'quiet'],
  RESTING: ['Đang nghỉ', 'FSM đang nghỉ giữa hai lần chạy', 'warn'],
  FAULT: ['Khóa an toàn', 'Khóa lỗi', 'bad']
};
const commandStates = {
  sending: ['Đang gửi', 'quiet'],
  pending: ['Chờ xác nhận', 'warn'],
  confirmed: ['Đã xác nhận', 'ok'],
  expired: ['Quá hạn chờ', 'warn'],
  rejected: ['Bị từ chối', 'bad'],
  uncertain: ['Chưa xác minh', 'bad']
};
const modeLabels = { manual: 'Thủ công', auto: 'Tự động', schedule: 'Theo lịch' };
const scheduleStates = {
  claimed: ['Chờ gửi', 'warn'], pending: ['Chờ xác nhận', 'warn'],
  running: ['Đang tưới', 'ok'], completed: ['Hoàn tất', 'ok'],
  skipped: ['Bỏ qua', 'quiet'], failed: ['Lỗi thực hiện', 'bad'],
  interrupted: ['Gián đoạn', 'warn'], stopped: ['Đã dừng', 'warn']
};
const scheduleReasons = {
  hub_restart: 'Máy chủ khởi động lại', mode_changed: 'Đã chuyển chế độ',
  manual_stop_requested: 'Người dùng yêu cầu dừng', rain_invalid: 'Dữ liệu mưa không hợp lệ',
  rain_detected: 'Phát hiện mưa', node_restarted: 'Thiết bị khởi động lại',
  start_ack_timeout: 'Quá hạn xác nhận bật bơm', start_not_running: 'Thiết bị chưa xác nhận chạy',
  duration_elapsed: 'Đã hết thời gian tưới', missed_window: 'Đã quá thời điểm thực hiện',
  mode_inactive: 'Chưa bật chế độ Theo lịch', schedule_busy: 'Đang thực hiện lịch khác',
  pump_not_stopped: 'Máy bơm chưa dừng', min_gap_hold: 'Chưa hết thời gian nghỉ giữa hai lần tưới',
  stale: 'Dữ liệu cảm biến đã cũ', empty: 'Chưa có dữ liệu cảm biến', unavailable: 'Không đọc được dữ liệu',
  invalid_reading: 'Số đo không hợp lệ', invalid_temperature: 'Nhiệt độ không hợp lệ',
  invalid_humidity: 'Độ ẩm không hợp lệ', stop_unconfirmed: 'Chưa xác nhận lệnh dừng'
};
const scheduleClock = new Intl.DateTimeFormat('vi-VN', {
  dateStyle: 'short', timeStyle: 'medium', timeZone: 'Asia/Ho_Chi_Minh'
});
const reasons = {
  invalid_token: 'Mã truy cập không hợp lệ hoặc chưa đăng nhập (HTTP 401).',
  forbidden: 'Tài khoản hiện tại không có quyền quản trị cho thao tác này (HTTP 403).',
  broker_unavailable: 'Máy chủ chưa sẵn sàng kết nối tới kênh truyền MQTT.',
  publish_failed: 'Không gửi được bản tin lệnh qua kênh truyền.',
  mode_conflict: 'Hệ thống đang điều khiển tự động hoặc theo lịch nên từ chối lệnh bật thủ công.',
  fault_locked: 'Thiết bị đang ở trạng thái khóa lỗi an toàn.',
  sensor_invalid: 'Số đo cảm biến hiện không hợp lệ.',
  command_expired: 'Lệnh đã quá thời hạn hiệu lực.',
  already_running: 'Cơ cấu hiện đang trong chu kỳ chạy.',
  stop_priority: 'Thiết bị đang giữ ưu tiên dừng khẩn cấp.',
  stop_button_held: 'Nút dừng cứng trên mạch đang được nhấn giữ.',
  clock_unsynced: 'Thiết bị chưa đồng bộ xong thời gian thực.',
  queue_full: 'Hàng đợi lệnh trên thiết bị đang đầy.',
  restart_fence: 'Lệnh cũ phát trước thời điểm khởi động lại đã bị loại bỏ.',
  ack_timeout: 'Không nhận được phản hồi từ thiết bị trong 5 giây.',
  not_in_fault: 'Thiết bị hiện không ở trạng thái khóa lỗi.',
  strip_on: 'Đã bật sáng đèn chiếu sáng nhà kính.',
  strip_blink: 'Đang bật chế độ nhấp nháy đèn chiếu sáng.',
  strip_off: 'Đã tắt đèn chiếu sáng nhà kính.',
  buzzer_beep: 'Đã phát âm báo kiểm tra trên còi.',
  buzzer_melody: 'Đang phát giai điệu âm nhạc.',
  buzzer_off: 'Đã tắt âm thanh còi báo.',
  limit_updated: 'Đã cập nhật giới hạn thời gian chạy bảo vệ cho máy bơm.',
  invalid_limit: 'Giới hạn thời gian chạy phải nằm trong khoảng 3–300 giây.',
  duty_updated: 'Đã cập nhật công suất điều khiển máy bơm.',
  invalid_duty: 'Công suất máy bơm phải nằm trong khoảng 10%–100%.',
  rest_updated: 'Đã cập nhật thời gian nghỉ của máy bơm theo FSM.',
  invalid_rest: 'Thời gian nghỉ phải nằm trong khoảng 0–300 giây.',
  invalid_request: 'Yêu cầu gửi lên không đúng định dạng.',
  api_no_response: 'Không nhận được phản hồi từ máy chủ.'
};
const actionLabels = {
  START: 'Bật máy bơm',
  STOP: 'Tắt máy bơm',
  PUMP_ON: 'Bật máy bơm',
  PUMP_OFF: 'Tắt máy bơm',
  RESET: 'Mở khóa lỗi',
  SET_LIMIT: 'Đặt hạn chạy bơm',
  SET_DUTY: 'Chỉnh độ mạnh bơm',
  SET_REST: 'Đặt thời gian nghỉ bơm',
  STRIP_ON: 'Đèn: Bật sáng',
  STRIP_BLINK: 'Đèn: Nhấp nháy',
  STRIP_OFF: 'Đèn: Tắt',
  BUZZER: 'Còi: Tiếng bíp',
  MELODY: 'Còi: Phát nhạc',
  BUZZER_OFF: 'Còi: Tắt âm'
};

const canvas = byId('chart');
const context = canvas.getContext('2d');
const jobs = [];
const activityEvents = [];
const apiAvailable = ['http:', 'https:'].includes(location.protocol);

let activeToken = sessionStorage.getItem('greenhouse_token') || '';
let currentRole = null;
let selectedDevice = 'node01';
let service = null;
let sample = null;
let history = null;
let chartBounds = null;
let minutes = 30;
let historyRequest = 0;
let modeVersion = 0;
let modeBusy = false;
let submission = Promise.resolve();
let pollTimer = null;
let historyTimer = null;
let scheduleTimer = null;
let scheduleVersion = 0;
let scheduleBusy = false;
let scheduleRefreshing = false;
let scheduleReady = false;
let scheduleSignature = null;
let activeLogTab = 'commands';
let lastNodeState = null;
let lastRainState = null;
let lastAvailability = null;
let lastBrokerReady = null;

function setText(el, val) {
  if (el && el.textContent !== val) el.textContent = val;
}

function setBadge(el, label, tone) {
  if (!el) return;
  setText(el, label);
  el.dataset.tone = tone;
}

function logEvent(tag, message, level = 'info') {
  activityEvents.unshift({ time: Date.now(), tag, message, level });
  if (activityEvents.length > 120) activityEvents.pop();
  renderActivityLog();
}

function renderActivityLog() {
  const list = byId('panel-events');
  const hasEvents = activityEvents.length > 0;
  if (byId('export-events')) byId('export-events').disabled = !hasEvents;
  updateJournalCount();
  if (!list) return;
  if (!hasEvents) {
    list.innerHTML = '<li class="activity-empty">Chưa có sự kiện nào được ghi nhận trong phiên này.</li>';
    return;
  }
  const frag = document.createDocumentFragment();
  for (const item of activityEvents) {
    const li = document.createElement('li');
    li.className = 'activity-item';
    const timeEl = document.createElement('span');
    timeEl.className = 'activity-time';
    timeEl.textContent = clock.format(item.time);
    const tagEl = document.createElement('span');
    tagEl.className = 'activity-tag';
    tagEl.dataset.level = item.level;
    tagEl.textContent = item.tag;
    const msgEl = document.createElement('span');
    msgEl.className = 'activity-msg';
    msgEl.textContent = item.message;
    li.append(timeEl, tagEl, msgEl);
    frag.append(li);
  }
  list.replaceChildren(frag);
}

function updateJournalCount() {
  const el = byId('journal-count');
  if (!el) return;
  setText(el, activeLogTab === 'events'
    ? number.format(activityEvents.length) + ' sự kiện'
    : number.format(jobs.length) + ' lệnh');
}

function updateRelativeAge() {
  const ageEl = byId('sample-age');
  if (!ageEl) return;
  if (!sample || !Number.isFinite(sample.ts) || sample.ts <= 0) {
    setText(ageEl, currentRole ? 'Chưa có mẫu' : 'Chưa đăng nhập');
    return;
  }
  const sec = Math.max(0, Math.round((Date.now() - sample.ts) / 1000));
  setText(ageEl, sec < 60 ? `${sec} giây trước` : `${Math.floor(sec / 60)} phút ${sec % 60} giây trước`);
}

async function apiRequest(path, { method = 'GET', body = null, token = activeToken } = {}) {
  const headers = {};
  if (token) headers.Authorization = 'Bearer ' + token;
  const options = { method, cache: 'no-store', headers, signal: AbortSignal.timeout(5000) };
  if (body !== null) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const data = await response.json();
  return { status: response.status, ok: response.ok, data };
}

function validValue(row, field) {
  return (row[field + '_valid'] === true || row[field + '_valid'] === 1) && Number.isFinite(row[field]);
}

function setSessionControlsEnabled(enabled) {
  const selector = '#stop, #reset-fault, #pump-duty-number, #apply-pump-duty, #pump-limit-sec, #apply-pump-limit, #pump-rest-sec, #apply-pump-rest, #strip-on, #strip-blink, #strip-off, #buzzer-beep, #buzzer-melody, #buzzer-off, #json-command, #send-json, [data-minutes], [data-mode], #apply-thresholds, #run-backup';
  for (const el of document.querySelectorAll(selector)) {
    el.disabled = !enabled;
  }
}

async function restoreSession() {
  if (!apiAvailable || !activeToken) {
    location.replace('/login.html');
    return;
  }
  try {
    const res = await apiRequest('/api/whoami');
    if (res.status === 401) {
      sessionStorage.removeItem('greenhouse_token');
      location.replace('/login.html');
      return;
    }
    if (!res.ok) throw new Error('http_' + res.status);
    currentRole = res.data.role;
    const roleLabel = currentRole === 'admin' ? 'Quản trị viên' : 'Vận hành viên';
    setBadge(byId('role-badge'), roleLabel, currentRole === 'admin' ? 'ok' : 'warn');
    setSessionControlsEnabled(true);
    byId('logout').disabled = false;
    setText(byId('live-headline'), `Phiên ${roleLabel} đang hoạt động`);
    setText(byId('live-sub'), 'Đã xác thực. Dữ liệu trực tiếp và điều khiển thiết bị đã được mở khóa.');
    byId('live-strip').dataset.tone = 'ok';
    setText(byId('command-feedback'), `Đã mở khóa điều khiển với quyền ${roleLabel}.`);
    logEvent('XÁC THỰC', `Phiên đăng nhập ${roleLabel} đã được khôi phục.`, 'ok');
    await refreshDashboard();
    await Promise.all([refreshHistory(true), refreshSchedules()]);
    historyTimer = setInterval(() => refreshHistory(false), 3_000);
    scheduleTimer = setInterval(refreshSchedules, 3_000);
  } catch {
    setText(byId('live-headline'), 'Không thể xác thực phiên');
    setText(byId('live-sub'), reasons.api_no_response);
    byId('live-strip').dataset.tone = 'bad';
  }
}

function logoutSession() {
  if (pollTimer) clearTimeout(pollTimer);
  if (historyTimer) clearInterval(historyTimer);
  if (scheduleTimer) clearInterval(scheduleTimer);
  scheduleVersion++;
  sessionStorage.removeItem('greenhouse_token');
  activeToken = '';
  currentRole = null;
  location.replace('/login.html');
}

function showSample(data) {
  sample = data;
  const timestamp = Number.isFinite(data.ts) && data.ts > 0 ? new Date(data.ts) : null;
  const node = nodeStates[data.state];
  const availKey = availability[data.availability] ? data.availability : 'unavailable';
  setBadge(byId('availability'), ...availability[availKey]);
  setText(byId('device'), data.device_id || selectedDevice);
  const updated = byId('updated');
  setText(updated, timestamp ? dates.format(timestamp) : '—');
  if (timestamp) updated.dateTime = timestamp.toISOString();
  else updated.removeAttribute('datetime');

  for (const [id, field] of [['temperature', 'temp'], ['humidity', 'hum']]) {
    const valid = validValue(data, field);
    setText(byId(id), valid ? number.format(data[field]) : '—');
    setText(byId(id + '-quality'), valid
      ? (data.availability === 'stale' ? 'Số đo hợp lệ nhưng đã cũ' : 'Đã nhận số đo hợp lệ')
      : (timestamp ? 'Số đo không hợp lệ' : 'Đang chờ mẫu đo'));
  }

  const rainValid = validValue(data, 'rain');
  const rainEl = byId('rain-state');
  const rainDetail = byId('rain-detail');
  if (rainEl) {
    if (rainValid) {
      const isRaining = Number(data.rain) === 1;
      rainEl.dataset.rain = isRaining ? '1' : '0';
      setText(rainEl, isRaining ? 'Đang mưa' : 'Khô ráo');
      const pctText = Number.isFinite(data.rain_pct) ? `Độ ướt bề mặt: ${number.format(data.rain_pct)}%` : '';
      setText(rainDetail, isRaining
        ? [pctText, 'Tạm ngưng bơm tự động'].filter(Boolean).join(' · ')
        : [pctText || 'Bề mặt khô', 'Cho phép tưới bình thường'].join(' · '));
      if (selectedDevice === 'node01' && lastRainState !== null && lastRainState !== isRaining) {
        logEvent('LƯỢNG MƯA', isRaining
          ? 'Phát hiện trời mưa trên mái nhà kính — khóa tạm thời chu kỳ tưới tự động.'
          : 'Bề mặt cảm biến đã khô ráo trở lại.', isRaining ? 'warn' : 'ok');
      }
      if (selectedDevice === 'node01') lastRainState = isRaining;
    } else {
      rainEl.dataset.rain = '';
      setText(rainEl, '—');
      setText(rainDetail, timestamp ? 'Chưa nhận tín hiệu cảm biến mưa' : 'Chờ số đo');
    }
  }

  const telemetry = data.mqtt_payload;
  const nodeState = byId('node-state');
  nodeState.dataset.state = data.state || '';
  if (selectedDevice === 'node02' && !node) {
    setText(nodeState, timestamp ? 'Đang thu thập' : 'Chưa rõ');
    setText(byId('node-detail'), 'Trạm cảm biến phụ có bộ đệm chống mất mạng');
  } else {
    setText(nodeState, node ? node[0] : 'Chưa rõ');
    const liveDuty = Number.isFinite(telemetry?.pump_duty) && data.state === 'RUNNING'
      ? telemetry.pump_duty
      : (Number.isFinite(telemetry?.pump_target_duty) ? telemetry.pump_target_duty : null);
    setText(byId('node-detail'), timestamp
      ? (liveDuty !== null
          ? (data.state === 'RUNNING' ? `Đang chạy ở công suất ${liveDuty}%` : `Công suất đặt sẵn: ${liveDuty}%`)
          : 'Cập nhật từ phản hồi thiết bị')
      : 'Đang chờ thiết bị gửi tin');
    setBadge(byId('output-state'), node ? node[1] : 'Chưa rõ', node ? node[2] : 'quiet');
  }
  const rssiText = Number.isFinite(telemetry?.rssi) ? number.format(telemetry.rssi) : '—';
  const uptimeVal = Number.isFinite(telemetry?.uptime) ? telemetry.uptime : data.uptime;
  const uptimeText = Number.isFinite(uptimeVal) ? number.format(uptimeVal) + ' giây' : '—';
  setText(byId('signal'), rssiText);
  setText(byId('uptime'), uptimeText);

  const strip = byId('live-strip');
  if (strip) strip.dataset.tone = availability[availKey][1];
  if (availKey === 'fresh') {
    setText(byId('live-headline'), `Đang nhận dữ liệu trực tiếp (${selectedDevice})`);
    setText(byId('live-sub'), 'Đường truyền mã hóa hoạt động ổn định · Dữ liệu đang lưu trữ liên tục.');
  } else if (availKey === 'stale') {
    setText(byId('live-headline'), `Dữ liệu của ${selectedDevice} đã quá 30 giây chưa cập nhật`);
    setText(byId('live-sub'), 'Đang hiển thị mẫu gần nhất trong cơ sở dữ liệu; hãy kiểm tra nguồn hoặc kết nối trạm.');
  } else if (availKey === 'empty') {
    setText(byId('live-headline'), `Chưa có dữ liệu cho trạm ${selectedDevice}`);
    setText(byId('live-sub'), 'Đang chờ trạm cảm biến gửi bản tin đầu tiên lên hệ thống.');
  } else {
    setText(byId('live-headline'), 'Không đọc được dữ liệu từ máy chủ');
    setText(byId('live-sub'), 'Kiểm tra lại kết nối máy chủ hoặc đăng nhập lại phiên làm việc.');
  }

  const seqText = Number.isFinite(data.seq) ? 'seq #' + data.seq : 'seq —';
  const bootShort = typeof data.boot_id === 'string' && data.boot_id ? ' · phiên ' + data.boot_id.slice(0, 6) : '';
  setText(byId('sample-meta'), seqText);
  setText(byId('chart-meta'), [
    timestamp ? 'Lúc ' + clock.format(timestamp) : 'Chưa có mẫu',
    'Wi-Fi ' + rssiText + ' dBm',
    seqText + bootShort
  ].join(' · '));
  updateRelativeAge();

  if (lastAvailability !== null && lastAvailability !== availKey) {
    logEvent('DỮ LIỆU', `${selectedDevice}: ${availability[availKey][0]}.`, availKey === 'fresh' ? 'ok' : (availKey === 'stale' ? 'warn' : 'bad'));
  }
  lastAvailability = availKey;

  if (selectedDevice === 'node01' && data.state && data.state !== lastNodeState) {
    if (lastNodeState !== null) {
      const prevName = nodeStates[lastNodeState]?.[0] || lastNodeState;
      const nextName = node ? node[0] : data.state;
      setText(byId('state-transition'), `Máy bơm: ${prevName} → ${nextName} (${clock.format(Date.now())})`);
      logEvent('MÁY BƠM', `Chuyển trạng thái: ${prevName} → ${nextName}.`, data.state === 'FAULT' ? 'bad' : (data.state === 'RUNNING' ? 'ok' : 'info'));
    } else {
      setText(byId('state-transition'), `Trạng thái máy bơm hiện tại: ${node ? node[0] : data.state}`);
    }
    lastNodeState = data.state;
  }

  renderPayload();
}

function updateControls() {
  if (!currentRole) {
    byId('start').disabled = true;
    byId('stop').disabled = true;
    return;
  }
  const starting = jobs.some(job => job.action === 'START' && job.record.status === 'sending');
  const stopping = jobs.some(job => job.action === 'STOP' && job.record.status === 'sending');
  byId('start').disabled = !service?.manual_start_allowed || starting || stopping;
  byId('stop').disabled = stopping;
  const scheduled = service?.mode === 'schedule';
  for (const id of ['pump-duty-number', 'apply-pump-duty', 'pump-limit-sec', 'apply-pump-limit', 'pump-rest-sec', 'apply-pump-rest']) {
    byId(id).disabled = scheduled;
  }
}

let currentLimitSec = 30;
let currentDutyPct = 75;
let currentRestSec = 6;

function updatePumpHeaderLabel() {
  const duration = service?.mode === 'schedule' ? 'theo lịch' : `${currentLimitSec} giây`;
  setText(byId('pump-limit-label'), `Công suất ${currentDutyPct}% · Thời gian chạy ${duration} · Nghỉ ${currentRestSec} giây`);
}

function syncPumpLimitUi(sec) {
  const clean = Math.round(sec * 10) / 10;
  currentLimitSec = clean;
  setText(byId('spec-run'), `Thời gian chạy: ${service?.mode === 'schedule' ? 'theo lịch' : `${clean}s`}`);
  updatePumpHeaderLabel();
  const limIn = byId('pump-limit-sec');
  if (limIn && document.activeElement !== limIn) {
    limIn.value = String(clean);
  }
}

function syncPumpDutyUi(pct) {
  const clean = Math.min(100, Math.max(10, Math.round(pct)));
  currentDutyPct = clean;
  updatePumpHeaderLabel();
  const dutyNumber = byId('pump-duty-number');
  if (dutyNumber && document.activeElement !== dutyNumber) dutyNumber.value = String(clean);
}

function syncPumpRestUi(sec) {
  const clean = Math.round(sec * 10) / 10;
  currentRestSec = clean;
  updatePumpHeaderLabel();
  const restIn = byId('pump-rest-sec');
  if (restIn && document.activeElement !== restIn) restIn.value = String(clean);
}

function showService(data) {
  service = data;
  setBadge(byId('broker'), data.broker_ready ? 'Kết nối MQTT sẵn sàng' : 'MQTT đang chờ',
    data.broker_ready ? 'ok' : 'warn');
  if (lastBrokerReady !== null && lastBrokerReady !== Boolean(data.broker_ready)) {
    logEvent('KẾT NỐI', data.broker_ready ? 'Kênh truyền MQTT đã sẵn sàng.' : 'Tạm mất kết nối tới kênh truyền MQTT.', data.broker_ready ? 'ok' : 'warn');
  }
  lastBrokerReady = Boolean(data.broker_ready);

  const modeText = data.mode === 'schedule' ? 'Đang vận hành theo lịch tưới đã lưu' : data.mode === 'auto'
    ? 'Đang vận hành tự động theo ngưỡng nhiệt độ'
    : (data.manual_start_allowed ? 'Đang ở chế độ điều khiển thủ công' : 'Đang bàn giao trạng thái an toàn');
  setText(byId('mode-status'), modeText);
  setBadge(byId('schedule-mode'), data.mode === 'schedule' ? 'Theo lịch đang bật' : 'Chưa kích hoạt',
    data.mode === 'schedule' ? 'ok' : 'quiet');
  for (const button of document.querySelectorAll('[data-mode]')) {
    button.setAttribute('aria-pressed', String(data.mode === button.dataset.mode));
    button.disabled = modeBusy || !currentRole;
  }
  for (const key of ['telemetry', 'command', 'ack']) {
    setText(byId('topic-' + key), data.topics?.[key] || '—');
  }

  const n2 = data.node_status?.node02;
  if (n2) {
    const label = n2.online ? 'Trạm phụ: trực tuyến' : `Trạm phụ: ngoại tuyến (${n2.reason || 'mất kết nối'})`;
    setText(byId('node02-status'), label);
  } else {
    setText(byId('node02-status'), 'Trạm phụ: chờ tín hiệu');
  }

  if (data.safety) {
    setText(byId('spec-ttl'), `Hiệu lực lệnh: ${Math.round(data.safety.command_ttl_ms / 1000)}s`);
    setText(byId('spec-ack'), `Hạn phản hồi: ${data.safety.ack_timeout_sec}s`);
    setText(byId('spec-stale'), `Cảnh báo cũ: ${Math.round(data.safety.stale_ms / 1000)}s`);
    if (Number.isFinite(data.safety.pump_duty_pct)) {
      syncPumpDutyUi(data.safety.pump_duty_pct);
    }
    if (Number.isFinite(data.safety.pump_rest_sec)) {
      syncPumpRestUi(data.safety.pump_rest_sec);
    }
  }
  const activeRunLimit = data.safety?.run_limit_sec ?? data.thresholds?.run_limit_sec;
  if (Number.isFinite(activeRunLimit)) {
    syncPumpLimitUi(activeRunLimit);
  }
  if (data.thresholds) {
    const sIn = byId('auto-start-temp');
    const eIn = byId('auto-stop-temp');
    if (sIn && document.activeElement !== sIn) sIn.value = String(data.thresholds.start_temp);
    if (eIn && document.activeElement !== eIn) eIn.value = String(data.thresholds.stop_temp);
  }
  if (data.last_backup) {
    const bEl = byId('backup-result');
    bEl.hidden = false;
    bEl.dataset.tone = 'ok';
    setText(bEl, `Bản sao gần nhất: ${data.last_backup.file} · ${data.last_backup.rows} dòng · toàn vẹn=${data.last_backup.integrity} · sha256=${data.last_backup.sha256.slice(0, 12)}…`);
  }
  updateControls();
}

function stateOf(record) {
  return commandStates[record.status] || commandStates.uncertain;
}

function commandDetail(record) {
  const late = record.late_ack;
  const lateText = late ? (late.result === 'executed' ? 'Phản hồi đến muộn.' : 'Từ chối đến muộn.') : '';
  const detail = reasons[record.reason] || record.reason || reasons[record.error] || record.detail || '';
  if (lateText) return [lateText, reasons[late.reason] || late.reason].filter(Boolean).join(' ');
  if (detail) return detail;
  const ackState = nodeStates[record.ack?.state];
  if (ackState) return 'Thiết bị báo ' + ackState[0].toLocaleLowerCase('vi-VN') + '.';
  return record.status === 'pending' ? 'Đang đợi thiết bị gửi xác nhận…' : '';
}

function renderJournal() {
  if (!jobs.length) return;
  const rows = document.createDocumentFragment();
  for (const { action, time, record } of jobs) {
    const row = document.createElement('tr');
    row.insertCell().textContent = clock.format(time);
    row.insertCell().textContent = actionLabels[action] || action;
    const badge = document.createElement('span');
    badge.className = 'badge';
    setBadge(badge, ...stateOf(record));
    row.insertCell().append(badge);
    const detail = row.insertCell();
    detail.className = 'journal-detail';
    detail.textContent = commandDetail(record) || '—';
    if (record.cmd_id) {
      detail.append(document.createElement('br'));
      const id = document.createElement('code');
      id.textContent = record.cmd_id;
      detail.append(id);
    }
    rows.append(row);
  }
  byId('journal-rows').replaceChildren(rows);
  updateJournalCount();
  const latest = jobs[0].record;
  const [label, tone] = stateOf(latest);
  const detail = commandDetail(latest);
  const feedback = byId('command-feedback');
  feedback.dataset.tone = tone;
  setText(feedback, detail ? label + ' · ' + detail : label);
  renderPayload();
  updateControls();
}

function renderPayload() {
  const record = jobs[0]?.record;
  const value = byId('payload-kind').value === 'command'
    ? (record?.cmd_id ? record : null)
    : sample?.mqtt_payload;
  setText(byId('payload'), value ? JSON.stringify(value, null, 2) : 'Chưa có bản tin.');
  byId('copy-payload').disabled = !value;
}

function sendCommand(action, extraBody = null) {
  if (!apiAvailable || !currentRole) return;
  const labelName = actionLabels[action] || action;
  const payload = { cmd: action };
  if (extraBody && typeof extraBody === 'object') {
    Object.assign(payload, extraBody);
  } else if (action === 'START' || action === 'PUMP_ON') {
    const limVal = Number(byId('pump-limit-sec')?.value);
    if (Number.isFinite(limVal) && limVal >= 3 && limVal <= 300) {
      payload.run_limit_sec = Math.round(limVal * 10) / 10;
    }
    const dutyVal = Number(byId('pump-duty-number')?.value);
    if (Number.isFinite(dutyVal) && dutyVal >= 10 && dutyVal <= 100) {
      payload.duty_pct = Math.round(dutyVal);
    }
    const restVal = Number(byId('pump-rest-sec')?.value);
    if (Number.isFinite(restVal) && restVal >= 0 && restVal <= 300) {
      payload.rest_sec = Math.round(restVal * 10) / 10;
    }
  }
  const job = { action, time: Date.now(), record: { status: 'sending' }, watch: true };
  jobs.unshift(job);
  if (jobs.length > 30) jobs.pop();
  logEvent('LỆNH', `Gửi thao tác "${labelName}" tới thiết bị.`, 'info');
  renderJournal();

  submission = submission.then(async () => {
    try {
      const res = await apiRequest('/api/commands', { method: 'POST', body: payload });
      job.record = res.data.status ? res.data : { ...res.data, status: 'rejected' };
      if (Number.isFinite(job.record.run_limit_sec)) {
        syncPumpLimitUi(job.record.run_limit_sec);
      }
      if (Number.isFinite(job.record.duty_pct)) {
        syncPumpDutyUi(job.record.duty_pct);
      }
      if (Number.isFinite(job.record.rest_sec)) {
        syncPumpRestUi(job.record.rest_sec);
      }
    } catch {
      job.record = { status: 'uncertain', reason: 'api_no_response' };
    }
    const [label, tone] = stateOf(job.record);
    const msg = commandDetail(job.record);
    logEvent('LỆNH', `${labelName}: ${label}${msg ? ' — ' + msg : ''}`, tone === 'ok' ? 'ok' : (tone === 'bad' ? 'bad' : 'warn'));
    renderJournal();
  });
}

function applyPumpLimit(secValue) {
  if (!apiAvailable || !currentRole) return;
  const val = Number(secValue);
  const feedback = byId('command-feedback');
  if (!Number.isFinite(val) || val < 3 || val > 300) {
    feedback.dataset.tone = 'bad';
    setText(feedback, 'Giới hạn thời gian chạy máy bơm phải từ 3 đến 300 giây.');
    return;
  }
  const clean = Math.round(val * 10) / 10;
  syncPumpLimitUi(clean);
  sendCommand('SET_LIMIT', { run_limit_sec: clean });
}

function applyPumpDuty(pctValue) {
  if (!apiAvailable || !currentRole) return;
  const val = Number(pctValue);
  const feedback = byId('command-feedback');
  if (!Number.isFinite(val) || val < 10 || val > 100) {
    feedback.dataset.tone = 'bad';
    setText(feedback, 'Công suất máy bơm phải từ 10% đến 100%.');
    return;
  }
  const clean = Math.round(val);
  syncPumpDutyUi(clean);
  sendCommand('SET_DUTY', { duty_pct: clean });
}

function applyPumpRest(secValue) {
  if (!apiAvailable || !currentRole) return;
  const val = Number(secValue);
  const feedback = byId('command-feedback');
  if (!Number.isFinite(val) || val < 0 || val > 300) {
    feedback.dataset.tone = 'bad';
    setText(feedback, 'Thời gian nghỉ phải từ 0 đến 300 giây.');
    return;
  }
  const clean = Math.round(val * 10) / 10;
  syncPumpRestUi(clean);
  sendCommand('SET_REST', { rest_sec: clean });
}

function sendJsonCommand(event) {
  event.preventDefault();
  if (!apiAvailable || !currentRole) return;
  const feedback = byId('json-feedback');
  feedback.hidden = true;
  let message;
  try {
    message = JSON.parse(byId('json-command').value);
  } catch {
    setText(feedback, 'Cú pháp JSON không hợp lệ.');
    feedback.hidden = false;
    return;
  }
  const allowedJson = ['START', 'STOP', 'PUMP_ON', 'PUMP_OFF', 'RESET', 'SET_LIMIT', 'SET_DUTY', 'SET_REST', 'STRIP_ON', 'STRIP_BLINK', 'STRIP_OFF', 'BUZZER', 'MELODY', 'BUZZER_OFF'];
  const keys = message && typeof message === 'object' ? Object.keys(message) : [];
  const validKeys = keys.every(k => k === 'cmd' || k === 'run_limit_sec' || k === 'duty_pct' || k === 'rest_sec');
  if (!message || !keys.length || !validKeys || !allowedJson.includes(message.cmd)) {
    setText(feedback, 'Hỗ trợ: PUMP_ON, PUMP_OFF, START, STOP, RESET, SET_LIMIT, SET_DUTY, SET_REST, STRIP_ON, STRIP_BLINK, STRIP_OFF, BUZZER, MELODY, BUZZER_OFF.');
    feedback.hidden = false;
    return;
  }
  const extra = {};
  if (message.run_limit_sec !== undefined) extra.run_limit_sec = Number(message.run_limit_sec);
  if (message.duty_pct !== undefined) extra.duty_pct = Number(message.duty_pct);
  if (message.rest_sec !== undefined) extra.rest_sec = Number(message.rest_sec);
  byId('payload-kind').value = 'command';
  sendCommand(message.cmd, Object.keys(extra).length ? extra : null);
}

async function pollCommands() {
  if (!currentRole) return;
  const waiting = jobs.filter(({ record, time, watch }) => watch && record.cmd_id &&
    (record.status === 'pending' || (record.status === 'expired' && !record.late_ack)) &&
    Date.now() - time < 60 * 60 * 1000);
  let changed = false;
  await Promise.all(waiting.map(async job => {
    try {
      const res = await apiRequest('/api/commands/' + encodeURIComponent(job.record.cmd_id));
      if (res.status === 404) {
        job.watch = false;
        return;
      }
      if (!res.ok) return;
      const record = res.data;
      if (record.status !== job.record.status ||
          record.reason !== job.record.reason ||
          Boolean(record.late_ack) !== Boolean(job.record.late_ack)) {
        job.record = record;
        changed = true;
        const [label, tone] = stateOf(record);
        const detail = commandDetail(record);
        const labelName = actionLabels[job.action] || job.action;
        logEvent('PHẢN HỒI', `${labelName}: ${label}${detail ? ' — ' + detail : ''}`, tone === 'ok' ? 'ok' : (tone === 'bad' ? 'bad' : 'warn'));
      }
    } catch {}
  }));
  if (changed) renderJournal();
}

async function changeMode(mode) {
  if (!currentRole || modeBusy || !service) return;
  const feedback = byId('mode-feedback');
  feedback.hidden = true;
  modeBusy = true;
  modeVersion++;
  showService(service);
  try {
    const res = await apiRequest('/api/mode', { method: 'PUT', body: { mode } });
    if (res.status === 403) {
      setText(feedback, 'Từ chối truy cập (HTTP 403): Chỉ Quản trị viên mới được đổi chế độ vận hành.');
      feedback.hidden = false;
      logEvent('PHÂN QUYỀN', 'Chặn thao tác đổi chế độ vận hành (HTTP 403 — yêu cầu quyền Quản trị).', 'bad');
    } else if (!res.ok || !res.data.mode) {
      setText(feedback, commandDetail(res.data) || 'Không chuyển được chế độ vận hành.');
      feedback.hidden = false;
    } else {
      service = { ...service, ...res.data };
      logEvent('CHẾ ĐỘ', `Chuyển sang chế độ ${modeLabels[res.data.mode] || res.data.mode}.`, 'ok');
    }
  } catch {
    setText(feedback, reasons.api_no_response);
    feedback.hidden = false;
  } finally {
    modeBusy = false;
    showService(service);
  }
}

function updateScheduleControls() {
  const allowed = currentRole === 'admin' && scheduleReady && !scheduleBusy;
  for (const el of document.querySelectorAll('#schedule-form input, #schedule-add, [data-schedule-action]')) {
    el.disabled = !allowed;
  }
}

function scheduleDate(value) {
  if (value == null) return '—';
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? scheduleClock.format(date) : String(value);
}

function scheduleReason(value) {
  return typeof value === 'string'
    ? value.split(':').map(code => scheduleReasons[code] || reasons[code] || code).join(' · ')
    : '';
}

function emptyScheduleRow(body, columns, message) {
  const cell = body.insertRow().insertCell();
  cell.colSpan = columns;
  cell.className = 'journal-empty';
  cell.textContent = message;
}

function renderScheduleSnapshot(data) {
  if (!Array.isArray(data.schedules) || !Array.isArray(data.history)) throw new Error('invalid_schedule_snapshot');
  const signature = JSON.stringify([data.schedules, data.history]);
  scheduleReady = true;
  setText(byId('schedule-status'), `${data.schedules.length} lịch đã lưu · ${currentRole === 'admin' ? 'Có quyền chỉnh sửa' : 'Chỉ xem lịch tưới'}`);
  if (signature === scheduleSignature) {
    updateScheduleControls();
    return;
  }
  const scheduleRows = byId('schedule-rows');
  scheduleRows.replaceChildren();
  if (!data.schedules.length) emptyScheduleRow(scheduleRows, 4, 'Chưa có lịch tưới.');
  for (const item of data.schedules) {
    const row = scheduleRows.insertRow();
    const planned = row.insertCell();
    planned.textContent = item.time;
    if (item.enabled && item.next_due) {
      const next = document.createElement('small');
      next.className = 'schedule-next';
      next.textContent = `Lần tới ${scheduleDate(item.next_due)}`;
      planned.append(next);
    }
    row.insertCell().textContent = `${item.duration_sec} giây`;
    const badge = document.createElement('span');
    badge.className = 'badge';
    setBadge(badge, item.enabled ? 'Đã bật' : 'Đã tắt', item.enabled ? 'ok' : 'quiet');
    row.insertCell().append(badge);
    const actions = document.createElement('div');
    actions.className = 'schedule-actions';
    for (const [action, label] of [['set_enabled', item.enabled ? 'Tắt' : 'Bật'], ['remove', 'Xóa']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-sm';
      button.dataset.scheduleAction = action;
      button.textContent = label;
      button.setAttribute('aria-label', `${label} lịch ${item.time}`);
      button.addEventListener('click', () => mutateSchedule({ action, id: item.id, ...(action === 'set_enabled' ? { enabled: !item.enabled } : {}) }));
      actions.append(button);
    }
    row.insertCell().append(actions);
  }
  const historyRows = byId('schedule-history');
  historyRows.replaceChildren();
  if (!data.history.length) emptyScheduleRow(historyRows, 3, 'Chưa có lần thực hiện nào.');
  for (const item of data.history) {
    const row = historyRows.insertRow();
    row.insertCell().textContent = scheduleDate(item.scheduled_at);
    const badge = document.createElement('span');
    badge.className = 'badge';
    setBadge(badge, ...(scheduleStates[item.status] || [item.status || '—', 'quiet']));
    row.insertCell().append(badge);
    const detail = row.insertCell();
    detail.className = 'journal-detail';
    detail.textContent = [`${item.duration_sec} giây`, scheduleReason(item.reason),
      item.started_at && `Bắt đầu ${scheduleDate(item.started_at)}`,
      item.finished_at && `Kết thúc ${scheduleDate(item.finished_at)}`].filter(Boolean).join(' · ');
    for (const [label, id] of [['Bật', item.cmd_id], ['Dừng', item.stop_cmd_id]]) {
      if (!id) continue;
      detail.append(document.createElement('br'));
      const code = document.createElement('code');
      code.textContent = `${label}: ${id}`;
      detail.append(code);
    }
  }
  scheduleSignature = signature;
  updateScheduleControls();
}

async function refreshSchedules() {
  if (!currentRole || scheduleBusy || scheduleRefreshing) return;
  const version = ++scheduleVersion;
  scheduleRefreshing = true;
  try {
    const res = await apiRequest('/api/schedules');
    if (version !== scheduleVersion || !currentRole) return;
    if (!res.ok) throw new Error('schedule_unavailable');
    renderScheduleSnapshot(res.data);
  } catch {
    if (version !== scheduleVersion || !currentRole) return;
    scheduleReady = false;
    setText(byId('schedule-status'), 'Không cập nhật được lịch tưới. Đang chờ kết nối lại.');
    updateScheduleControls();
  } finally {
    scheduleRefreshing = false;
  }
}

async function mutateSchedule(body) {
  if (!scheduleReady || scheduleBusy || currentRole !== 'admin') return;
  const feedback = byId('schedule-feedback');
  feedback.hidden = false;
  feedback.dataset.tone = 'quiet';
  setText(feedback, 'Đang lưu thay đổi…');
  const version = ++scheduleVersion;
  scheduleBusy = true;
  updateScheduleControls();
  try {
    const res = await apiRequest('/api/schedules', { method: 'POST', body });
    if (version !== scheduleVersion || !currentRole) return;
    if (!res.ok) {
      feedback.dataset.tone = 'bad';
      setText(feedback, res.data.detail || reasons[res.data.error] || 'Không lưu được lịch tưới.');
    } else {
      renderScheduleSnapshot(res.data);
      feedback.dataset.tone = 'ok';
      setText(feedback, 'Đã lưu thay đổi.');
    }
  } catch {
    if (version !== scheduleVersion || !currentRole) return;
    feedback.dataset.tone = 'bad';
    setText(feedback, 'Chưa xác minh được thay đổi. Sẽ cập nhật lại danh sách lịch.');
    scheduleReady = false;
  } finally {
    scheduleBusy = false;
    updateScheduleControls();
  }
}

async function saveAutoThresholds(event) {
  event.preventDefault();
  if (!apiAvailable || !currentRole) return;
  const feedback = byId('threshold-feedback');
  feedback.hidden = true;
  const startTemp = Number(byId('auto-start-temp').value);
  const stopTemp = Number(byId('auto-stop-temp').value);
  if (!Number.isFinite(startTemp) || !Number.isFinite(stopTemp) || stopTemp >= startTemp) {
    setText(feedback, 'Ngưỡng tắt phải nhỏ hơn ngưỡng bật.');
    feedback.hidden = false;
    return;
  }
  try {
    const res = await apiRequest('/api/thresholds', {
      method: 'POST',
      body: { start_temp: startTemp, stop_temp: stopTemp }
    });
    if (res.status === 403) {
      setText(feedback, 'Từ chối truy cập (HTTP 403): Chỉ Quản trị viên mới được chỉnh ngưỡng nhiệt độ.');
      feedback.hidden = false;
      logEvent('PHÂN QUYỀN', 'Chặn thao tác chỉnh ngưỡng nhiệt độ (HTTP 403 — yêu cầu quyền Quản trị).', 'bad');
    } else if (!res.ok || !res.data.thresholds) {
      setText(feedback, commandDetail(res.data) || 'Không cập nhật được ngưỡng nhiệt độ.');
      feedback.hidden = false;
    } else {
      service = { ...service, ...res.data };
      showService(service);
      logEvent('CẤU HÌNH', `Cập nhật ngưỡng tự động: bật ≥ ${number.format(startTemp)} °C, tắt ≤ ${number.format(stopTemp)} °C.`, 'ok');
    }
  } catch {
    setText(feedback, reasons.api_no_response);
    feedback.hidden = false;
  }
}

async function triggerBackup() {
  if (!apiAvailable || !currentRole) return;
  const btn = byId('run-backup');
  const out = byId('backup-result');
  btn.disabled = true;
  out.hidden = false;
  out.dataset.tone = 'quiet';
  setText(out, 'Đang tạo bản sao lưu trực tuyến và kiểm tra toàn vẹn…');
  try {
    const res = await apiRequest('/api/backup', { method: 'POST', body: {} });
    if (res.status === 403) {
      out.dataset.tone = 'bad';
      setText(out, 'Từ chối truy cập (HTTP 403): Chỉ Quản trị viên mới được phép sao lưu dữ liệu.');
      logEvent('PHÂN QUYỀN', 'Chặn thao tác sao lưu cơ sở dữ liệu (HTTP 403 — yêu cầu quyền Quản trị).', 'bad');
    } else if (!res.ok) {
      out.dataset.tone = 'bad';
      setText(out, res.data.detail || res.data.error || 'Sao lưu dữ liệu thất bại.');
    } else {
      out.dataset.tone = 'ok';
      setText(out, `Đã lưu: ${res.data.file} · ${res.data.rows} bản ghi · toàn vẹn=${res.data.integrity} · sha256=${res.data.sha256.slice(0, 12)}…`);
      logEvent('SAO LƯU', `Hoàn tất sao lưu ${res.data.file} (${res.data.rows} bản ghi, toàn vẹn=${res.data.integrity}).`, 'ok');
    }
  } catch {
    out.dataset.tone = 'bad';
    setText(out, reasons.api_no_response);
  } finally {
    btn.disabled = !currentRole;
  }
}

async function refreshDashboard() {
  if (!currentRole) return;
  const version = modeVersion;
  const device = selectedDevice;
  await Promise.all([
    apiRequest('/api/telemetry?device=' + encodeURIComponent(device)).then(
      res => device === selectedDevice && showSample(res.ok ? res.data : { availability: 'unavailable', device_id: device }),
      () => device === selectedDevice && showSample({ availability: 'unavailable', device_id: device })
    ),
    apiRequest('/api/state').then(
      res => {
        if (!modeBusy && version === modeVersion && res.ok) showService(res.data);
      },
      () => {
        if (modeBusy || version !== modeVersion) return;
        setBadge(byId('broker'), 'Mất kết nối trạng thái', 'bad');
        setBadge(byId('schedule-mode'), 'Mất kết nối trạng thái', 'bad');
        if (service) service.manual_start_allowed = false;
        updateControls();
      }
    ),
    pollCommands()
  ]);
  if (device === selectedDevice) pollTimer = setTimeout(refreshDashboard, 2000);
}

async function refreshHistory(showLoading = false) {
  if (!currentRole) return;
  const version = ++historyRequest;
  if (showLoading) {
    history = null;
    showAiot();
    drawHistory();
  }
  try {
    const res = await apiRequest(`/api/history?minutes=${minutes}&device=${encodeURIComponent(selectedDevice)}`);
    if (version !== historyRequest) return;
    history = res.ok ? res.data : { availability: 'unavailable', samples: [] };
  } catch {
    if (version !== historyRequest) return;
    history = { availability: 'unavailable', samples: [] };
  }
  showAiot();
  drawHistory();
}

const aiotLabels = {
  normal: ['Bình thường', 'ok'], alert: ['Nhiệt độ bất thường', 'bad'],
  warming: ['Đang lấy mốc', 'quiet'], invalid: ['Mẫu không hợp lệ', 'warn']
};
const celsius = value => number.format(value) + ' °C';
const verdict = alert => alert ? 'phát hiện' : 'không phát hiện';

function showAiot() {
  const rows = history?.samples || [];
  const last = rows.at(-1);
  const ai = last?.aiot;
  const count = rows.filter(r => r.aiot?.status === 'alert').length;
  byId('aiot-count').hidden = !count;
  setText(byId('aiot-count'), count + ' mẫu bất thường');
  const stale = last && (history.end_ms - last.ts > 30_000 ||
    (sample?.device_id === selectedDevice && sample.ts === last.ts && sample.availability === 'stale'));
  const state = stale ? availability.stale : aiotLabels[ai?.status] || ['Chờ dữ liệu', 'quiet'];
  setBadge(byId('aiot-status'), ...state);
  const ready = !stale && ai?.expected_c != null;
  setText(byId('aiot-detail'), ready
    ? `${clock.format(last.ts)} · EWMA ${celsius(ai.expected_c)} · Lệch ${celsius(ai.residual_c)} · Ngưỡng ±${celsius(ai.threshold_c)}`
    : (!stale && ai?.range_alert ? 'Nhiệt độ ngoài dải 0–60 °C' : ''));
  setText(byId('aiot-forest'), ready
    ? `Isolation Forest · ${ai.forest_score.toFixed(3)} (${ai.forest_alert ? 'nghi vấn' : 'ổn định'})` : '');
  byId('aiot-demo').disabled = !history && byId('aiot-demo-result').hidden;
}

async function toggleDemo() {
  const btn = byId('aiot-demo');
  const panel = byId('aiot-demo-result');
  const device = selectedDevice;
  panel.hidden = !panel.hidden;
  btn.setAttribute('aria-expanded', String(!panel.hidden));
  setText(btn, panel.hidden ? 'Mô phỏng +6,5 °C' : 'Đóng mô phỏng');
  if (panel.hidden) return;
  setText(panel, 'Đang mô phỏng…');
  try {
    const res = await apiRequest('/api/aiot/demo?device=' + encodeURIComponent(device));
    if (!res.ok || !res.data.simulated) throw new Error();
    if (device !== selectedDevice) return;
    const { temps, results, live_base } = res.data;
    const spike = results[1];
    const title = document.createElement('strong');
    title.textContent = `MÔ PHỎNG · ${temps.map(celsius).join(' → ')}`;
    panel.replaceChildren(title, ` · ${live_base ? 'Theo mẫu mới nhất' : 'Dùng nhiệt độ mẫu'}. Không lưu hay gửi lệnh.`,
      document.createElement('br'), `Kiểm dải 0–60 °C ${verdict(spike.range_alert)} · ` +
      `EWMA ${verdict(spike.status === 'alert')} · Isolation Forest ${verdict(spike.forest_alert)}`);
  } catch {
    setText(panel, 'Không chạy được mô phỏng. Hãy kiểm tra kết nối và đăng nhập.');
  }
}

function historyBounds(values, field) {
  const step = field === 'temp' ? 2 : 10;
  const low = Math.floor(Math.min(...values) / step) * step;
  const high = Math.ceil(Math.max(...values) / step) * step;
  if (low === high && field === 'hum' && high === 100) return [low - step, high];
  return [low, high === low ? low + step : high];
}

function chartPalette() {
  const styles = getComputedStyle(document.documentElement);
  const read = (name, fallback) => styles.getPropertyValue(name).trim() || fallback;
  return {
    surface: read('--chart-surface', '#f9fbf9'),
    grid: read('--chart-grid', '#dfe6e1'),
    axis: read('--chart-axis', '#55665e'),
    temp: read('--accent-temp', '#c94a24'),
    hum: read('--accent-hum', '#126b84')
  };
}

function drawSeries(rows, bounds, top, bottom, field, unit, color, palette) {
  const usable = rows.filter(row => validValue(row, field)).map(row => row[field]);
  if (!usable.length) {
    context.fillStyle = palette.axis;
    context.textAlign = 'center';
    context.fillText('Chưa có mẫu ' + (field === 'temp' ? 'nhiệt độ' : 'độ ẩm') + ' hợp lệ',
      (bounds.left + bounds.right) / 2, (top + bottom) / 2);
    return;
  }
  const [low, high] = historyBounds(usable, field);
  for (const fraction of [0, 0.5, 1]) {
    const y = bottom - fraction * (bottom - top);
    context.save();
    context.strokeStyle = palette.grid;
    context.lineWidth = 1;
    if (fraction !== 0) context.setLineDash([3, 4]);
    context.beginPath();
    context.moveTo(bounds.left, y);
    context.lineTo(bounds.right, y);
    context.stroke();
    context.restore();
    context.fillStyle = palette.axis;
    context.textAlign = 'right';
    context.fillText(number.format(low + fraction * (high - low)) + unit, bounds.left - 8, y);
  }

  const runs = [];
  let current = [];
  let lastTime = null;
  for (const row of rows) {
    if (!validValue(row, field)) {
      if (current.length) runs.push(current);
      current = [];
      lastTime = null;
      continue;
    }
    const point = {
      x: bounds.left + (row.ts - bounds.start) * bounds.scale,
      y: bottom - (row[field] - low) / (high - low) * (bottom - top),
      alert: field === 'temp' && row.aiot?.status === 'alert'
    };
    if (lastTime !== null && row.ts - lastTime > 30_000) {
      if (current.length) runs.push(current);
      current = [point];
    } else {
      current.push(point);
    }
    lastTime = row.ts;
  }
  if (current.length) runs.push(current);

  const areaGradient = context.createLinearGradient(0, top, 0, bottom);
  areaGradient.addColorStop(0, color);
  areaGradient.addColorStop(1, 'transparent');

  for (const run of runs) {
    if (run.length > 1) {
      context.save();
      context.globalAlpha = 0.14;
      context.fillStyle = areaGradient;
      context.beginPath();
      context.moveTo(run[0].x, bottom);
      for (const point of run) context.lineTo(point.x, point.y);
      context.lineTo(run[run.length - 1].x, bottom);
      context.closePath();
      context.fill();
      context.restore();

      context.save();
      context.strokeStyle = color;
      context.lineWidth = 2;
      context.lineJoin = 'round';
      context.lineCap = 'round';
      context.beginPath();
      context.moveTo(run[0].x, run[0].y);
      for (let i = 1; i < run.length; i++) context.lineTo(run[i].x, run[i].y);
      context.stroke();
      context.restore();
    } else {
      context.fillStyle = color;
      context.beginPath();
      context.arc(run[0].x, run[0].y, 2.6, 0, 2 * Math.PI);
      context.fill();
    }
  }

  const lastRun = runs[runs.length - 1];
  const latest = lastRun[lastRun.length - 1];
  context.save();
  context.fillStyle = color;
  context.strokeStyle = palette.surface;
  context.lineWidth = 2;
  context.beginPath();
  context.arc(latest.x, latest.y, 3.6, 0, 2 * Math.PI);
  context.fill();
  context.stroke();
  context.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--accent-bad');
  for (const run of runs) for (const point of run) {
    if (!point.alert) continue;
    context.beginPath();
    context.arc(point.x, point.y, 4.5, 0, 2 * Math.PI);
    context.fill();
    context.stroke();
  }
  context.restore();
}

function drawHistory() {
  const rows = history?.samples || [];
  const empty = byId('chart-empty');
  byId('chart-tooltip').hidden = true;
  empty.hidden = rows.length > 0;
  if (!rows.length) {
    const text = !currentRole
      ? 'Phiên làm việc chưa được xác thực.'
      : (!history ? 'Đang tải dữ liệu lịch sử…'
        : (history.availability === 'unavailable' ? 'Không đọc được dữ liệu lịch sử.'
          : `Chưa có mẫu đo của ${selectedDevice} trong ${minutes} phút vừa qua.`));
    setText(empty, text);
  }
  setText(byId('sample-count'), rows.length ? number.format(rows.length) + ' mẫu' : '');
  byId('export-csv').disabled = rows.length === 0;

  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!context || width <= 0 || height <= 0) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  chartBounds = null;
  if (!rows.length) return;
  const palette = chartPalette();
  const left = 48;
  const right = width - 14;
  const start = history.start_ms;
  const span = history.end_ms - start;
  chartBounds = { left, right, start, scale: (right - left) / span };
  context.font = '11px "Cascadia Mono", Consolas, ui-monospace, monospace';
  context.textBaseline = 'middle';
  const middle = (height - 22) / 2;
  drawSeries(rows, chartBounds, 14, middle - 10, 'temp', '°', palette.temp, palette);
  drawSeries(rows, chartBounds, middle + 14, height - 30, 'hum', '%', palette.hum, palette);
  context.fillStyle = palette.axis;
  const positions = width > 430 ? [0, 1 / 3, 2 / 3, 1] : [0, 0.5, 1];
  for (const fraction of positions) {
    context.textAlign = fraction === 0 ? 'left' : (fraction === 1 ? 'right' : 'center');
    context.fillText(axisClock.format(start + span * fraction), left + (right - left) * fraction, height - 12);
  }
}

function showChartPoint(event) {
  if (!chartBounds) return;
  const tooltip = byId('chart-tooltip');
  const x = event.offsetX;
  if (x < chartBounds.left || x > chartBounds.right) {
    tooltip.hidden = true;
    return;
  }
  const time = chartBounds.start + (x - chartBounds.left) / chartBounds.scale;
  const rows = history.samples;
  let low = 0;
  let high = rows.length - 1;
  while (low < high) {
    const mid = Math.floor((low + high) / 2);
    if (rows[mid].ts < time) low = mid + 1;
    else high = mid;
  }
  const nearest = low > 0 && time - rows[low - 1].ts < rows[low].ts - time ? rows[low - 1] : rows[low];
  if (Math.abs(nearest.ts - time) > 30_000) {
    tooltip.hidden = true;
    return;
  }
  const temp = validValue(nearest, 'temp') ? number.format(nearest.temp) + ' °C' : '—';
  const hum = validValue(nearest, 'hum') ? number.format(nearest.hum) + ' %' : '—';
  const warning = nearest.aiot?.status === 'alert' ? '\nAIoT · Nhiệt độ bất thường' : '';
  setText(tooltip, clock.format(nearest.ts) + '\nNhiệt độ ' + temp + ' · Độ ẩm ' + hum + warning);
  tooltip.hidden = false;
  tooltip.style.left = Math.max(5, Math.min(x + 9, canvas.clientWidth - tooltip.offsetWidth - 6)) + 'px';
}

function triggerDownload(filename, content) {
  const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function csvText(value) {
  const text = String(value ?? '').replace(/"/g, '""');
  return '"' + (/^\s*[=+@-]/.test(text) ? "'" : '') + text + '"';
}

function exportCsv() {
  if (!history?.samples.length) return;
  const rows = ['received_at_utc,device_id,temp_c,temp_valid,hum_percent,hum_valid,rain_binary,rain_valid,boot_id,seq,aiot_status,ewma_expected_c,forest_score,forest_alert'];
  for (const row of history.samples) {
    rows.push([
      new Date(row.ts).toISOString(),
      selectedDevice,
      Number.isFinite(row.temp) ? row.temp : '',
      validValue(row, 'temp') ? 1 : 0,
      Number.isFinite(row.hum) ? row.hum : '',
      validValue(row, 'hum') ? 1 : 0,
      Number.isFinite(row.rain) ? row.rain : '',
      validValue(row, 'rain') ? 1 : 0,
      csvText(row.boot_id), row.seq, row.aiot?.status, row.aiot?.expected_c,
      row.aiot?.forest_score, row.aiot?.forest_alert
    ].join(','));
  }
  triggerDownload(`nha-kinh-${selectedDevice}-${minutes}phut.csv`, rows.join('\r\n') + '\r\n');
}

function exportEventsCsv() {
  if (!activityEvents.length) return;
  const rows = ['time_utc,level,tag,message'];
  for (const item of activityEvents) {
    rows.push([new Date(item.time).toISOString(), item.level, csvText(item.tag), csvText(item.message)].join(','));
  }
  triggerDownload('nhat-ky-hoat-dong-nha-kinh.csv', rows.join('\r\n') + '\r\n');
}

for (const btn of document.querySelectorAll('[data-log-tab]')) {
  btn.addEventListener('click', () => {
    activeLogTab = btn.dataset.logTab;
    for (const opt of document.querySelectorAll('[data-log-tab]')) {
      opt.setAttribute('aria-pressed', String(opt === btn));
    }
    byId('panel-commands').hidden = activeLogTab !== 'commands';
    byId('panel-events').hidden = activeLogTab !== 'events';
    updateJournalCount();
  });
}

byId('device-select')?.addEventListener('change', (e) => {
  if (!byId('aiot-demo-result').hidden) toggleDemo();
  selectedDevice = e.target.value;
  lastAvailability = null;
  setText(byId('device'), selectedDevice);
  logEvent('TRẠM ĐO', `Chuyển sang theo dõi trạm ${selectedDevice}.`, 'info');
  if (currentRole) {
    if (pollTimer) clearTimeout(pollTimer);
    refreshDashboard();
    refreshHistory(true);
  }
});

byId('auto-threshold-form')?.addEventListener('submit', saveAutoThresholds);
byId('schedule-form')?.addEventListener('submit', event => {
  event.preventDefault();
  const time = byId('schedule-time').value;
  const duration = Number(byId('schedule-duration').value);
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time) || !Number.isInteger(duration) || duration < 3 || duration > 300) return;
  mutateSchedule({ action: 'add', time, duration_sec: duration });
});
byId('pump-limit-form')?.addEventListener('submit', (e) => {
  e.preventDefault();
  applyPumpLimit(byId('pump-limit-sec')?.value);
});
byId('apply-pump-duty')?.addEventListener('click', () => {
  applyPumpDuty(byId('pump-duty-number')?.value);
});
byId('pump-rest-form')?.addEventListener('submit', (e) => {
  e.preventDefault();
  applyPumpRest(byId('pump-rest-sec')?.value);
});
byId('run-backup')?.addEventListener('click', triggerBackup);
byId('logout')?.addEventListener('click', logoutSession);
byId('json-form')?.addEventListener('submit', sendJsonCommand);
byId('export-csv')?.addEventListener('click', exportCsv);
byId('aiot-demo').addEventListener('click', toggleDemo);
byId('export-events')?.addEventListener('click', exportEventsCsv);

for (const btn of document.querySelectorAll('[data-command]')) {
  btn.addEventListener('click', () => sendCommand(btn.dataset.command));
}
for (const btn of document.querySelectorAll('[data-mode]')) {
  btn.addEventListener('click', () => changeMode(btn.dataset.mode));
}
for (const btn of document.querySelectorAll('[data-minutes]')) {
  btn.addEventListener('click', () => {
    minutes = Number(btn.dataset.minutes);
    for (const opt of document.querySelectorAll('[data-minutes]')) {
      opt.setAttribute('aria-pressed', String(opt === btn));
    }
    refreshHistory(true);
  });
}

byId('payload-kind').addEventListener('change', () => { byId('copy-status').hidden = true; renderPayload(); });
byId('copy-payload').addEventListener('click', async () => {
  const status = byId('copy-status');
  try {
    await navigator.clipboard.writeText(byId('payload').textContent);
    setText(status, 'Đã sao chép JSON vào bộ nhớ tạm.');
  } catch {
    setText(status, 'Hãy bôi đen khung JSON để sao chép.');
  }
  status.hidden = false;
});

canvas.addEventListener('pointermove', showChartPoint);
canvas.addEventListener('pointerleave', () => { byId('chart-tooltip').hidden = true; });

renderActivityLog();
renderPayload();

if (apiAvailable) {
  new ResizeObserver(drawHistory).observe(canvas.parentElement);
  setInterval(updateRelativeAge, 1_000);
  restoreSession();
}
