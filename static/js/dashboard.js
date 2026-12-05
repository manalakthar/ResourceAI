const COLORS = {High: '#d9534f', Medium: '#e8a33d', Low: '#3f9d78'};
const map = L.map('map', {scrollWheelZoom: true, zoomControl: true}).setView([14.7, 76.2], 7);
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
  {attribution: 'Tiles &copy; Esri &mdash; Source: Esri, DeLorme, NAVTEQ, USGS, Intermap, iPC, NRCAN, Esri Japan, METI, Esri China (Hong Kong), Esri (Thailand), TomTom', maxZoom: 18}).addTo(map);
const districtLayer = L.layerGroup().addTo(map);
const routeLayer = L.layerGroup().addTo(map);
const routeCache = new Map();
const routeInflight = new Map();
let chart = null;
let geojson = null;
let geoTask = null;
let shapes = null;
let fitted = false;
let showRoutes = true;
let renderToken = 0;
let current = null;

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

function riskRank(risk) {
  return risk === 'High' ? 3 : risk === 'Medium' ? 2 : risk === 'Low' ? 1 : 0;
}

function lookupLocations(rows) {
  const byName = {};
  rows.forEach(r => {
    const prev = byName[r.location];
    if (!prev || riskRank(r.risk) > riskRank(prev.risk)) byName[r.location] = r;
  });
  return byName;
}

function districtStyle(risk) {
  return {color: '#fff', weight: 1.4, opacity: 1, fillColor: COLORS[risk] || '#c5d0cf', fillOpacity: 0.62};
}

function popupHtml(r) {
  return `<b>${esc(r.location)}</b><br>Available: ${r.available_quantity} ${esc(r.unit)}<br>` +
    `Required: ${r.required_quantity} ${esc(r.unit)}<br>Balance: ${r.balance > 0 ? '+' : ''}${r.balance}<br>` +
    `Coverage: ${Math.round(r.coverage * 100)}% (${esc(r.risk)} risk)`;
}

function drawDistricts(d) {
  districtLayer.clearLayers();
  const byName = lookupLocations(d.locations);
  shapes = L.geoJSON(geojson, {
    style: f => districtStyle((byName[f.properties.name] || {}).risk),
    onEachFeature(f, lyr) {
      const r = byName[f.properties.name];
      lyr.bindTooltip(esc(f.properties.name), {sticky: true});
      lyr.bindPopup(r ? popupHtml(r) : `<b>${esc(f.properties.name)}</b><br>No data`);
      lyr.on({
        mouseover() { lyr.setStyle({weight: 2.6, color: '#143b3f', fillOpacity: 0.88}); },
        mouseout() { if (shapes) shapes.resetStyle(lyr); }
      });
    }
  }).addTo(districtLayer);
  if (!fitted) {
    map.fitBounds(shapes.getBounds(), {padding: [16, 16]});
    fitted = true;
  }
}

function ensureGeo() {
  if (geojson) return Promise.resolve(geojson);
  if (!geoTask) {
    geoTask = fetch('/static/geo/karnataka_districts.geojson').then(r => {
      if (!r.ok) throw new Error('geojson');
      return r.json();
    }).then(g => {
      geojson = g;
      return g;
    }).catch(err => {
      geoTask = null;
      throw err;
    });
  }
  return geoTask;
}

function drawRoute(t, route) {
  const road = route && route.coords;
  const latlngs = road ? route.coords : [[t.from_lat, t.from_lng], [t.to_lat, t.to_lng]];
  const tip = road
    ? `${esc(t.from)} to ${esc(t.to)}: ${t.quantity} ${esc(t.unit)}, ${route.km} km by road`
    : `${esc(t.from)} → ${esc(t.to)}: ${t.quantity} ${esc(t.unit)} (${t.distance_km} km)`;
  L.polyline(latlngs, {
    color: '#1f7a8c', weight: 2 + Math.min(t.quantity / 15, 6), opacity: .85, className: 'flow-line'
  }).bindTooltip(tip, {sticky: true}).addTo(routeLayer);
}

function routeKey(t) { return t.from + '|' + t.to; }

function rememberRoad(key, route) {
  const text = route && route.km != null ? route.km + ' km' : '—';
  document.querySelectorAll('td.road-km').forEach(td => {
    if (td.dataset.key === key) td.textContent = text;
  });
}

async function requestRoute(t) {
  const url = 'https://router.project-osrm.org/route/v1/driving/' +
    `${t.from_lng},${t.from_lat};${t.to_lng},${t.to_lat}?overview=full&geometries=geojson`;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 8000);
  try {
    const res = await fetch(url, {signal: ctrl.signal});
    if (!res.ok) throw new Error('status');
    const body = await res.json();
    const route = body.code === 'Ok' && body.routes && body.routes[0];
    if (!route || !route.geometry || !route.geometry.coordinates) throw new Error('empty');
    return {
      coords: route.geometry.coordinates.map(([lng, lat]) => [lat, lng]),
      km: Math.round(route.distance / 1000)
    };
  } catch (e) {
    return {fallback: true};
  } finally {
    clearTimeout(timer);
  }
}

function fetchRoute(t) {
  const key = routeKey(t);
  if (routeCache.has(key)) return Promise.resolve(routeCache.get(key));
  if (routeInflight.has(key)) return routeInflight.get(key);
  const pending = requestRoute(t).then(result => {
    routeCache.set(key, result);
    routeInflight.delete(key);
    return result;
  });
  routeInflight.set(key, pending);
  return pending;
}

function loadRoutes(transfers, token) {
  const queue = transfers.slice();
  const workers = Math.min(3, queue.length);
  const run = async () => {
    while (queue.length && token === renderToken) {
      const t = queue.shift();
      const route = await fetchRoute(t);
      if (token !== renderToken) return;
      rememberRoad(routeKey(t), route);
      if (showRoutes) drawRoute(t, route);
    }
  };
  for (let i = 0; i < workers; i++) run();
}

async function load(type) {
  const res = await fetch('/api/dashboard?type=' + type);
  const d = await res.json();
  render(d);
}

function render(d) {
  current = d;
  const token = ++renderToken;
  routeLayer.clearLayers();
  const L_ = d.locations, unit = L_.length ? L_[0].unit : '';
  const deficits = L_.filter(r => r.status === 'Deficit').length;
  const surplus = L_.filter(r => r.status === 'Surplus').length;
  const moved = d.transfers.reduce((a, t) => a + t.quantity, 0);
  document.getElementById('meta').textContent =
    `${d.type === 'water' ? 'Water' : 'Food'} · data from ${d.date} · source: ${d.sources.join(', ')}` +
    (d.sources.includes('SAMPLE') ? ' (demo data, not real observations)' : '');
  document.getElementById('cards').innerHTML = [
    ['Locations tracked', L_.length, ''], ['In deficit', deficits, 'red'],
    ['In surplus', surplus, 'green'], ['Suggested to move', `${moved} ${unit}`, '']
  ].map(c => `<div class="card ${c[2]}"><span>${c[0]}</span><b>${esc(c[1])}</b></div>`).join('');

  ensureGeo().then(() => {
    if (token === renderToken) drawDistricts(d);
  }).catch(() => {});

  const box = document.getElementById('chart').parentElement;
  box.style.height = Math.max(400, L_.length * 32) + 'px';
  if (chart) chart.destroy();
  chart = new Chart(document.getElementById('chart'), {
    type: 'bar',
    data: {labels: L_.map(r => r.location), datasets: [
      {label: 'Available', data: L_.map(r => r.available_quantity), backgroundColor: '#1f7a8c', borderRadius: 4},
      {label: 'Required', data: L_.map(r => r.required_quantity), backgroundColor: '#c5d6d6', borderRadius: 4}]},
    options: {maintainAspectRatio: false, indexAxis: 'y',
      plugins: {legend: {position: 'bottom'}},
      scales: {x: {title: {display: true, text: unit}}, y: {ticks: {autoSkip: false}}}}
  });

  const tbl = document.getElementById('tbl');
  tbl.innerHTML = d.transfers.length
    ? '<tr><th>From</th><th>To</th><th>Category</th><th>Quantity</th><th>Distance</th><th>Road distance</th></tr>' +
      d.transfers.map(t => {
        const key = routeKey(t);
        const cached = routeCache.get(key);
        const road = cached ? (cached.km != null ? cached.km + ' km' : '—') : '…';
        return `<tr><td>${esc(t.from)}</td><td>${esc(t.to)}</td><td>${esc(t.category)}</td>` +
          `<td>${t.quantity} ${esc(t.unit)}</td><td>${t.distance_km} km</td>` +
          `<td class="road-km" data-key="${esc(key)}">${road}</td></tr>`;
      }).join('')
    : '<tr><td>No transfers needed: there is no surplus or no deficit.</td></tr>';
  document.getElementById('unmet').textContent = d.unmet.length
    ? 'Still unmet after transfers: ' + d.unmet.map(u => `${u.location} (${u.quantity} ${u.unit})`).join(', ') : '';

  if (d.transfers.length) loadRoutes(d.transfers, token);
}

document.querySelectorAll('#seg button').forEach(b => b.addEventListener('click', () => {
  document.querySelectorAll('#seg button').forEach(x => x.classList.remove('on'));
  b.classList.add('on');
  load(b.dataset.type);
}));
const routeToggle = document.getElementById('show-routes');
showRoutes = routeToggle.checked;
routeToggle.addEventListener('change', () => {
  showRoutes = routeToggle.checked;
  routeLayer.clearLayers();
  if (!showRoutes || !current) return;
  current.transfers.forEach(t => {
    const route = routeCache.get(routeKey(t));
    if (route) drawRoute(t, route);
  });
});
load('water');
