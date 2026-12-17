let riskChart = null, impChart = null;
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pct = v => Math.round(Number(v) * 100) + '%';

function shortageBand(probability) {
  const p = Number(probability);
  if (p >= 0.5) return {level: 'high', color: '#d9534f', label: 'Shortage likely'};
  if (p >= 0.25) return {level: 'medium', color: '#e8a33d', label: 'Possible shortage'};
  return {level: 'low', color: '#3f9d78', label: 'No shortage expected'};
}

async function load(type) {
  const res = await fetch('/api/prediction?type=' + type, {cache: 'no-store'});
  const d = await res.json();
  const msg = document.getElementById('msg'), content = document.getElementById('content');
  if (!res.ok) {
    msg.hidden = false; content.hidden = true;
    msg.textContent = d.error;
    document.getElementById('meta').textContent = '';
    return;
  }
  msg.hidden = true; content.hidden = false;
  const demo = d.sources.includes('SAMPLE');
  document.getElementById('meta').textContent =
    `Predicting shortage ${d.horizon} · best model: ${d.best}` +
    (demo ? ' · trained on SIMULATED data: shows the pipeline works, not real accuracy' : '');

  const riskBox = document.getElementById('risk').parentElement;
  riskBox.style.height = Math.max(300, d.predictions.length * 28) + 'px';
  const bands = d.predictions.map(p => shortageBand(p.probability));
  if (riskChart) riskChart.destroy();
  riskChart = new Chart(document.getElementById('risk'), {
    type: 'bar',
    data: {labels: d.predictions.map(p => p.location),
      datasets: [{data: d.predictions.map(p => p.probability * 100),
        backgroundColor: bands.map(b => b.color), borderRadius: 4}]},
    options: {indexAxis: 'y', maintainAspectRatio: false, plugins: {legend: {display: false}},
      scales: {x: {min: 0, max: 100, title: {display: true, text: 'Probability (%)'}},
        y: {ticks: {autoSkip: false}}}}
  });
  if (impChart) impChart.destroy();
  impChart = new Chart(document.getElementById('imp'), {
    type: 'bar',
    data: {labels: d.importances.map(i => i.feature),
      datasets: [{data: d.importances.map(i => i.value), backgroundColor: '#1f7a8c', borderRadius: 4}]},
    options: {indexAxis: 'y', maintainAspectRatio: false, plugins: {legend: {display: false}}}
  });

  document.getElementById('evalnote').textContent =
    `Trained on ${d.train_range[0]} to ${d.train_range[1]} (${d.n_train} rows), tested on ${d.test_range[0]} to ` +
    `${d.test_range[1]} (${d.n_test} rows, ${pct(d.test_shortage_rate)} were shortages). Split by time, so no future data leaks in. ` +
    'The best model is chosen on test F1; with real data we would add a separate validation set. ' +
    'For warnings, recall (missed shortages) and precision (false alarms) matter more than accuracy.';
  const f = v => v.toFixed(2);
  document.getElementById('metrics').innerHTML =
    '<tr><th>Model</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1</th><th>TP</th><th>FP</th><th>FN</th><th>TN</th></tr>' +
    Object.entries(d.metrics).map(([n, m]) =>
      `<tr><td>${esc(n)}${n === d.best ? ' <span class="badge">selected</span>' : ''}</td><td>${f(m.accuracy)}</td>` +
      `<td>${f(m.precision)}</td><td>${f(m.recall)}</td><td>${f(m.f1)}</td><td>${m.tp}</td><td>${m.fp}</td><td>${m.fn}</td><td>${m.tn}</td></tr>`).join('');

  document.getElementById('preds').innerHTML =
    '<tr><th>Location</th><th>Category</th><th>Available now</th><th>Required now</th><th>Chance of shortage</th><th>Prediction for next month</th></tr>' +
    d.predictions.map((p, i) => `<tr><td>${esc(p.location)}</td><td>${esc(p.category)}</td>` +
      `<td>${p.available} ${esc(p.unit)}</td><td>${p.required} ${esc(p.unit)}</td><td>${pct(p.probability)}</td>` +
      `<td><span class="badge ${bands[i].level}">${bands[i].label}</span></td></tr>`).join('');
}

document.querySelectorAll('#seg button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('#seg button').forEach(x => x.classList.remove('on'));
  b.classList.add('on');
  load(b.dataset.type);
}));
load('water');
