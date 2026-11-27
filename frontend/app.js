let telemetryChartInstance = null;
let cachedDevices = [];

function switchTab(tabId, btnEl) {
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById(tabId).classList.add('active');
  if (btnEl) btnEl.classList.add('active');
}

function severityPill(sev) {
  const s = (sev || 'NORMAL').toUpperCase();
  let cls = 'pill-normal';
  if (s === 'WARNING' || s === 'ACKNOWLEDGED') cls = 'pill-warning';
  if (s === 'CRITICAL' || s === 'OPEN') cls = 'pill-critical';
  return `<span class="pill ${cls}">${s}</span>`;
}

async function refreshAll() {
  try {
    const resp = await fetch('/api/overview');
    const data = await resp.json();
    renderOverview(data);
  } catch (err) {
    console.error('Error sincronizando con backend AWS:', err);
  }
}

function renderOverview(data) {
  const health = data.health || {};
  const devicesObj = data.devices || { items: [] };
  const telemetryObj = data.telemetry || { items: [] };
  const incidentsObj = data.incidents || { items: [] };
  const s3Objects = data.s3_objects || [];

  cachedDevices = devicesObj.items || [];

  // Header metadata
  document.getElementById('awsAccountId').textContent = health.aws_account_id || '471112618125';
  document.getElementById('s3BucketLabel').textContent = health.s3_bucket || 'aegiscloud-sentinel';

  const lambdaBtn = document.getElementById('lambdaUrlBtn');
  if (health.lambda_function_url) {
    lambdaBtn.href = health.lambda_function_url;
    lambdaBtn.style.display = 'inline-flex';
  }

  // Circuit Breakers & Degraded Banner
  const cbDdb = (health.circuit_breakers && health.circuit_breakers.dynamodb) || { state: 'CLOSED' };
  const cbLam = (health.circuit_breakers && health.circuit_breakers.lambda) || { state: 'CLOSED' };
  const isDegraded = cbDdb.state !== 'CLOSED' || cbLam.state !== 'CLOSED';

  const banner = document.getElementById('failoverBanner');
  const dot = document.getElementById('globalStatusDot');
  const modeText = document.getElementById('globalModeText');

  if (isDegraded) {
    banner.classList.remove('hidden');
    dot.className = 'dot warn-dot';
    modeText.textContent = 'MODO FAILOVER ACTIVO (SQS + WAL)';
  } else {
    banner.classList.add('hidden');
    dot.className = 'dot live-dot';
    modeText.textContent = `AWS ${health.aws_region || 'us-east-1'} EN LÍNEA`;
  }

  // Service status badges
  updateServiceCard('svc-dynamodb', 'st-dynamodb', cbDdb.state);
  updateServiceCard('svc-lambda', 'st-lambda', cbLam.state);

  // KPIs
  document.getElementById('kpiDevicesCount').textContent = cachedDevices.length;
  document.getElementById('kpiDevicesSource').textContent = `Fuente: ${devicesObj.source || 'DynamoDB'}`;

  const avgHealth = cachedDevices.length
    ? (cachedDevices.reduce((acc, d) => acc + Number(d.health_score || 95), 0) / cachedDevices.length).toFixed(1)
    : '95.0';
  document.getElementById('kpiAvgHealth').textContent = `${avgHealth}%`;

  const walStats = health.wal_stats || { pending_wal_records: 0, replayed_wal_records: 0 };
  const sqsMetrics = health.sqs_metrics || { main_queue: {}, dlq: {} };
  const sqsMainCount = Number((sqsMetrics.main_queue && sqsMetrics.main_queue.messages_available) || 0);
  const sqsDlqCount = Number((sqsMetrics.dlq && sqsMetrics.dlq.messages_available) || 0);

  document.getElementById('kpiBufferedCount').textContent = walStats.pending_wal_records + sqsMainCount;
  document.getElementById('kpiReplayedSub').textContent = `Sincronizados por Auto-Healing: ${walStats.replayed_wal_records}`;
  document.getElementById('kpiDlqCount').textContent = sqsDlqCount;

  // Populate Device Selector
  const selectEl = document.getElementById('t_device_id');
  const currentVal = selectEl.value;
  selectEl.innerHTML = cachedDevices
    .map(d => `<option value="${d.device_id}">${d.device_id} — ${d.name}</option>`)
    .join('');
  if (currentVal && cachedDevices.some(d => d.device_id === currentVal)) {
    selectEl.value = currentVal;
  }

  // Telemetry Table
  document.getElementById('telemetrySourceBadge').textContent = telemetryObj.source || 'AMAZON_DYNAMODB_LIVE';
  const tBody = document.getElementById('telemetryTableBody');
  tBody.innerHTML = (telemetryObj.items || [])
    .slice(0, 15)
    .map(t => `
      <tr>
        <td><code>${t.event_id || '-'}</code></td>
        <td><strong>${t.device_id}</strong></td>
        <td>${Number(t.temperature_c || 0).toFixed(1)} °C</td>
        <td>${Number(t.pressure_psi || 0).toFixed(1)} PSI</td>
        <td>${Number(t.vibration_mms || 0).toFixed(2)} mm/s</td>
        <td><strong>${Number(t.health_score || 100).toFixed(1)}%</strong></td>
        <td>${severityPill(t.severity)}</td>
        <td><small>${t.processed_by || 'AWS_LAMBDA'}</small></td>
        <td><small>${(t.timestamp || '').replace('T', ' ').slice(0, 19)}</small></td>
      </tr>
    `)
    .join('');

  // Devices Table
  const dBody = document.getElementById('devicesTableBody');
  dBody.innerHTML = cachedDevices
    .map(d => `
      <tr>
        <td><code>${d.device_id}</code></td>
        <td><strong>${d.name}</strong></td>
        <td>${d.facility}<br/><small>${d.zone || ''}</small></td>
        <td>${Number(d.temperature_c || 0).toFixed(1)} °C / ${Number(d.pressure_psi || 0).toFixed(1)} PSI</td>
        <td><strong>${Number(d.health_score || 100).toFixed(1)}%</strong></td>
        <td>${severityPill(d.operational_status)}</td>
      </tr>
    `)
    .join('');

  // Resilience Audit Log Table
  const rBody = document.getElementById('resilienceLogTableBody');
  rBody.innerHTML = (health.resilience_logs || [])
    .map(l => `
      <tr>
        <td><code>${l.log_id}</code></td>
        <td><strong>${l.event_type}</strong></td>
        <td>${l.component}</td>
        <td>${severityPill(l.severity)}</td>
        <td>${l.details}</td>
        <td><small>${(l.timestamp || '').replace('T', ' ').slice(0, 19)}</small></td>
      </tr>
    `)
    .join('');

  // S3 Objects Table
  const s3Body = document.getElementById('s3ObjectsTableBody');
  s3Body.innerHTML = s3Objects
    .map(o => `
      <tr>
        <td><code>${o.key}</code></td>
        <td>${(Number(o.size_bytes || 0) / 1024).toFixed(2)} KB</td>
        <td><small>${(o.etag || '').slice(0, 12)}...</small></td>
        <td><small>${(o.last_modified || '').replace('T', ' ').slice(0, 19)}</small></td>
      </tr>
    `)
    .join('');

  // Incidents Table
  const incBody = document.getElementById('incidentsTableBody');
  incBody.innerHTML = (incidentsObj.items || [])
    .map(inc => `
      <tr>
        <td><code>${inc.incident_id}</code></td>
        <td><strong>${inc.device_id}</strong></td>
        <td><small>${inc.category || 'ALERT'}</small></td>
        <td>${severityPill(inc.severity)}</td>
        <td>${inc.description}<br/><small style="color:#34d399;">Mitigación: ${inc.auto_mitigation || 'Automática'}</small></td>
      </tr>
    `)
    .join('');

  renderChart(cachedDevices);
}

function updateServiceCard(cardId, badgeId, state) {
  const card = document.getElementById(cardId);
  const badge = document.getElementById(badgeId);
  if (!card || !badge) return;
  if (state === 'CLOSED') {
    card.classList.remove('degraded');
    badge.className = 'svc-status status-ok';
    badge.textContent = 'CLOSED (OK)';
  } else {
    card.classList.add('degraded');
    badge.className = 'svc-status status-open';
    badge.textContent = `${state} (FAILOVER)`;
  }
}

function renderChart(devices) {
  const ctx = document.getElementById('telemetryChart').getContext('2d');
  const labels = devices.map(d => d.device_id);
  const temps = devices.map(d => Number(d.temperature_c || 0));
  const pressures = devices.map(d => Number(d.pressure_psi || 0));
  const healths = devices.map(d => Number(d.health_score || 0));

  if (telemetryChartInstance) {
    telemetryChartInstance.data.labels = labels;
    telemetryChartInstance.data.datasets[0].data = temps;
    telemetryChartInstance.data.datasets[1].data = pressures;
    telemetryChartInstance.data.datasets[2].data = healths;
    telemetryChartInstance.update();
    return;
  }

  telemetryChartInstance = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [
        {
          label: 'Temperatura (°C)',
          data: temps,
          backgroundColor: 'rgba(245, 158, 11, 0.75)',
          borderColor: '#f59e0b',
          borderWidth: 1,
          borderRadius: 5,
        },
        {
          label: 'Presión (PSI)',
          data: pressures,
          backgroundColor: 'rgba(59, 130, 246, 0.75)',
          borderColor: '#3b82f6',
          borderWidth: 1,
          borderRadius: 5,
        },
        {
          label: 'Health Score (%)',
          data: healths,
          backgroundColor: 'rgba(16, 185, 129, 0.75)',
          borderColor: '#10b981',
          borderWidth: 1,
          borderRadius: 5,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: '#cbd5e1' } },
      },
      scales: {
        x: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(51,65,85,0.3)' } },
        y: { ticks: { color: '#94a3b8' }, grid: { color: 'rgba(51,65,85,0.3)' } },
      },
    },
  });
}

async function sendPresetTelemetry(mode) {
  if (mode === 'NORMAL') {
    document.getElementById('t_temp').value = (68 + Math.random() * 6).toFixed(1);
    document.getElementById('t_press').value = (98 + Math.random() * 8).toFixed(1);
    document.getElementById('t_vib').value = (2.5 + Math.random() * 1.2).toFixed(1);
    document.getElementById('t_power').value = (310 + Math.random() * 35).toFixed(1);
  } else if (mode === 'WARNING') {
    document.getElementById('t_temp').value = '88.4';
    document.getElementById('t_press').value = '129.0';
    document.getElementById('t_vib').value = '7.4';
    document.getElementById('t_power').value = '440.0';
  } else if (mode === 'CRITICAL') {
    document.getElementById('t_temp').value = '99.6';
    document.getElementById('t_press').value = '146.5';
    document.getElementById('t_vib').value = '10.2';
    document.getElementById('t_power').value = '535.0';
  }
  await submitCustomTelemetry(new Event('submit'));
}

async function submitCustomTelemetry(e) {
  if (e && e.preventDefault) e.preventDefault();
  const payload = {
    device_id: document.getElementById('t_device_id').value || 'NODE-GDL-TURB-01',
    facility: document.getElementById('t_facility').value,
    temperature_c: parseFloat(document.getElementById('t_temp').value),
    pressure_psi: parseFloat(document.getElementById('t_press').value),
    vibration_mms: parseFloat(document.getElementById('t_vib').value),
    power_kw: parseFloat(document.getElementById('t_power').value),
  };

  const toast = document.getElementById('lastIngestionResult');
  toast.classList.remove('hidden');
  toast.innerHTML = '⏳ Enviando trama de telemetría al pipeline AWS...';

  const resp = await fetch('/api/telemetry', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const res = await resp.json();

  if (res.degraded) {
    toast.innerHTML = `🛡️ <strong>[FAILOVER RESILIENTE ACTIVO]</strong> Estado: <code>${res.status}</code> | Asegurado en SQS (<code>${res.sqs_message_id}</code>) y SQLite WAL (<code>${res.wal_id}</code>) en ${res.latency_ms} ms con <strong>0% pérdida de datos</strong>.`;
  } else {
    const ev = (res.lambda_result && res.lambda_result.evaluation) || {};
    toast.innerHTML = `✅ <strong>[PROCESADO POR AWS LAMBDA &rarr; DYNAMODB]</strong> Evento: <code>${res.lambda_result ? res.lambda_result.event_id : ''}</code> | Severidad: <strong>${ev.severity || 'NORMAL'}</strong> | Health Score: <strong>${ev.health_score || 100}%</strong> (${res.latency_ms} ms)`;
  }
  await refreshAll();
}

async function submitDevice(e) {
  e.preventDefault();
  const payload = {
    device_id: document.getElementById('d_id').value.trim(),
    name: document.getElementById('d_name').value.trim(),
    facility: document.getElementById('d_facility').value.trim(),
    zone: document.getElementById('d_zone').value.trim(),
    temperature_c: parseFloat(document.getElementById('d_temp').value),
    pressure_psi: parseFloat(document.getElementById('d_press').value),
  };
  await fetch('/api/devices', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  document.getElementById('d_id').value = '';
  document.getElementById('d_name').value = '';
  await refreshAll();
}

async function createS3Snapshot() {
  const resp = await fetch('/api/s3/snapshot', { method: 'POST' });
  const res = await resp.json();
  alert(`Snapshot DR guardado exitosamente en Amazon S3:\ns3://${res.bucket}/${res.key}`);
  await refreshAll();
}

async function triggerChaos(action) {
  const consoleEl = document.getElementById('chaosActionOutput');
  consoleEl.innerHTML = `⏳ Ejecutando prueba de resiliencia: <strong>${action}</strong> ...`;

  const resp = await fetch('/api/chaos', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action }),
  });
  const res = await resp.json();
  consoleEl.innerHTML = `<strong>Resultado [${action}]:</strong> <code>${JSON.stringify(res)}</code>`;
  await refreshAll();
}

window.addEventListener('DOMContentLoaded', () => {
  refreshAll();
});
