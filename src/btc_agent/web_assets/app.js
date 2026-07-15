let expiry = null;
let currentAlertSignalId = null;
const $ = id => document.getElementById(id);
const pct = value => value == null ? '--' : `${(value * 100).toFixed(1)}%`;
const metric = value => value == null ? '--' : Number(value).toFixed(3);
const price = value => value == null ? '--' : Number(value).toLocaleString('zh-CN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function escapeHtml(value) {
  const node = document.createElement('div');
  node.textContent = String(value);
  return node.innerHTML;
}

function renderList(id, items, limit = 4) {
  $(id).innerHTML = (items?.length ? items.slice(0, limit) : ['无'])
    .map(item => `<li>${escapeHtml(item)}</li>`)
    .join('');
}

function tick() {
  if (!expiry) {
    $('countdown').textContent = '--';
    return;
  }
  const remaining = Math.max(0, new Date(expiry) - new Date());
  const minutes = String(Math.floor(remaining / 60000)).padStart(2, '0');
  const seconds = String(Math.floor(remaining % 60000 / 1000)).padStart(2, '0');
  $('countdown').textContent = `${minutes}:${seconds}`;
}

function acknowledgeSignal() {
  if (currentAlertSignalId != null) {
    localStorage.setItem('acknowledgedSignalId', String(currentAlertSignalId));
  }
  $('newSignalAlert').className = 'new-signal-alert hidden';
  document.querySelector('.signal-card')?.classList.remove('fresh-signal', 'up', 'down');
  document.title = 'BTC 事件概率智能体';
}

function highlightNewSignal(signal) {
  if (!signal?.id) return;
  const ageMs = Date.now() - new Date(signal.created_at).getTime();
  const acknowledged = localStorage.getItem('acknowledgedSignalId') === String(signal.id);
  if (ageMs < 0 || ageMs > 120000 || acknowledged) return;

  const prediction = signal.prediction;
  const direction = prediction.direction === 'UP' ? '看多' : '看空';
  const probability = Math.max(prediction.probability_up, prediction.probability_down);
  currentAlertSignalId = signal.id;
  $('alertDirection').textContent = direction;
  $('alertProbability').textContent = pct(probability);
  $('alertPrice').textContent = price(signal.entry_price);
  $('alertTime').textContent = `发布于 ${new Date(signal.created_at).toLocaleTimeString()}`;
  $('newSignalAlert').className = `new-signal-alert ${prediction.direction.toLowerCase()}`;
  const card = document.querySelector('.signal-card');
  card?.classList.remove('up', 'down');
  card?.classList.add('fresh-signal', prediction.direction.toLowerCase());
  document.title = `🔔 新信号：${direction} ${pct(probability)}`;
}

async function refresh() {
  try {
    const response = await fetch('/api/overview');
    const data = await response.json();
    $('status').textContent = '运行中';
    $('status').className = 'status live';
    $('model').textContent = `${data.provider} / ${data.model}`;
    $('error').className = data.last_error ? 'error' : 'error hidden';
    $('error').textContent = data.last_error || '';

    const monitor = data.monitor || {};
    const features = monitor.features || {};
    const statusNames = {
      starting: '正在启动', warming_up: '数据预热中', disconnected: '行情断开',
      observing: '持续观察', candidate_confirming: '候选确认中',
      signal_cooldown: '信号5分钟冷却中', model_cooldown: '模型评估冷却中',
      active_signal_limit: '等待当前信号结算', missing_api_key: '缺少API密钥',
      llm_confirming: '大模型确认中', signal_published: '已发布新信号',
      llm_rejected: '大模型已拒绝', error: '运行异常', running: '运行中',
    };
    $('monitorMode').textContent = monitor.mode === 'event' ? '事件驱动' : '固定时间';
    $('monitorStatus').textContent = statusNames[monitor.status] || monitor.status || '--';
    $('monitorScore').textContent = features.composite_score == null
      ? '--' : Number(features.composite_score).toFixed(3);
    $('monitorConfirmation').textContent = `${monitor.confirmation_count || 0}/${monitor.confirmation_required || '--'}`;
    $('monitorFlow').textContent = features.taker_flow_imbalance == null
      ? '--' : Number(features.taker_flow_imbalance).toFixed(3);
    $('monitorDepth').textContent = features.depth_imbalance_10s == null
      ? '--' : Number(features.depth_imbalance_10s).toFixed(3);

    const signal = data.latest;
    if (signal) {
      const prediction = signal.prediction;
      expiry = signal.expires_at;
      $('direction').textContent = prediction.direction === 'UP' ? '看多' : '看空';
      $('direction').className = `direction ${prediction.direction.toLowerCase()}`;
      $('pUp').textContent = pct(prediction.probability_up);
      $('pDown').textContent = pct(prediction.probability_down);
      $('upBar').style.width = pct(prediction.probability_up);
      $('downBar').style.width = pct(prediction.probability_down);
      $('entry').textContent = price(signal.entry_price);
      $('thesis').textContent = prediction.thesis;
      renderList('evidence', prediction.supporting_evidence, 4);
      renderList('conflicts', prediction.conflicting_evidence, 3);
      highlightNewSignal(signal);
    }

    const stats = data.performance;
    $('count').textContent = stats.settled_count;
    $('accuracy').textContent = pct(stats.accuracy);
    $('baseline').textContent = pct(stats.baseline_accuracy);
    $('brier').textContent = metric(stats.mean_brier_score);
    $('logloss').textContent = metric(stats.mean_log_loss);
    $('ece').textContent = pct(stats.expected_calibration_error);

    $('calibration').innerHTML = data.calibration.length
      ? data.calibration.map(bucket => `
          <div class="bucket">
            <span>${bucket.probability_range} · ${bucket.count}条</span>
            <b>${pct(bucket.accuracy)}</b>
            <small>平均信心 ${pct(bucket.mean_confidence)}</small>
          </div>`).join('')
      : '<span>等待足够的已结算样本</span>';

    const candidateStatus = {
      waiting_confirmation: '等待连续确认', cooldown: '冷却跳过',
      active_limit: '等待已有信号', published: '已发布', rejected: '模型拒绝',
      error: '异常',
    };
    $('candidates').innerHTML = data.candidates.length
      ? data.candidates.slice(0, 5).map(item => `<tr>
          <td>${new Date(item.created_at).toLocaleString()}</td>
          <td>${item.direction === 'UP' ? '看多' : '看空'}</td>
          <td>${Number(item.score).toFixed(3)}</td>
          <td>${candidateStatus[item.status] || escapeHtml(item.status)}</td>
          <td>${pct(item.model_probability)}</td>
          <td>${escapeHtml(item.note || '--')}</td>
        </tr>`).join('')
      : '<tr><td colspan="6">尚未出现达到门槛的候选事件</td></tr>';

    $('history').innerHTML = data.history.slice(0, 50).map(item => {
      const prediction = item.prediction;
      const result = item.is_correct == null ? '待结算' : item.is_correct ? '命中' : '未命中';
      const direction = prediction.direction === 'UP' ? '看多' : '看空';
      const version = [item.model_name, item.strategy_version].filter(Boolean).join(' / ') || '旧版本';
      const resultClass = item.is_correct == null ? '' : item.is_correct ? 'win' : 'loss';
      return `<tr>
        <td>${new Date(item.created_at).toLocaleString()}</td>
        <td>${direction}</td>
        <td>${pct(Math.max(prediction.probability_up, prediction.probability_down))}</td>
        <td>${price(item.entry_price)}</td>
        <td>${price(item.exit_price)}</td>
        <td>${escapeHtml(version)}</td>
        <td class="${resultClass}">${result}</td>
      </tr>`;
    }).join('');
  } catch (_) {
    $('status').textContent = '连接失败';
    $('status').className = 'status';
  }
}

setInterval(tick, 1000);
// Match the backend's default five-second composite-score evaluation cycle.
setInterval(refresh, 5000);
$('ackSignal').addEventListener('click', acknowledgeSignal);
refresh();
tick();
