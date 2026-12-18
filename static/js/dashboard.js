const map = L.map('map', {scrollWheelZoom: true, zoomControl: true}).setView([14.7, 76.2], 7);
if (typeof ResizeObserver !== 'undefined') {
  new ResizeObserver(() => map.invalidateSize({animate: false})).observe(document.getElementById('map'));
}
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
let loadToken = 0;
let current = null;

const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

function lookupLocations(rows) {
  const byName = {};
  rows.forEach(r => {
    const prev = byName[r.location];
    if (!prev || (r.probability || 0) > (prev.probability || 0)) byName[r.location] = r;
  });
  return byName;
}

function districtStyle(row) {
  return {color: '#fff', weight: 1.4, opacity: 1, fillColor: row && row.band ? row.band.color : '#c5d0cf', fillOpacity: 0.62};
}

function haversineKm(a, b) {
  const rad = deg => deg * Math.PI / 180;
  const p1 = rad(a.lat), p2 = rad(b.lat);
  const h = Math.sin((p2 - p1) / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(rad(b.lng - a.lng) / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.sqrt(h));
}

function closestSupplyRoutes(rows) {
  const known = rows.filter(r => r.band && r.lat != null && r.lng != null);
  return known.filter(r => r.band.level !== 'low').map(dest => {
    let best = null, bestKm = Infinity;
    known.forEach(src => {
      if (src.location === dest.location) return;
      const km = haversineKm(src, dest);
      if (km < bestKm || (km === bestKm && best && src.location < best.location)) {
        best = src;
        bestKm = km;
      }
    });
    if (!best) return null;
    return {
      from: dest.location, to: best.location,
      from_lat: dest.lat, from_lng: dest.lng, to_lat: best.lat, to_lng: best.lng,
      unit: dest.unit, distance_km: Math.round(bestKm),
      label: dest.band.label, closestLabel: best.band.label,
      color: dest.band.color, probability: dest.probability
    };
  }).filter(Boolean);
}

function popupHtml(r) {
  const chance = r.band ? `${esc(r.band.label)} (${Math.round(r.probability * 100)}%)` : 'No prediction';
  return `<b>${esc(r.location)}</b><br>Prediction for next month: ${chance}<br>` +
    `Available now: ${r.available_quantity} ${esc(r.unit)}<br>Required now: ${r.required_quantity} ${esc(r.unit)}`;
}

function drawDistricts(d) {
  districtLayer.clearLayers();
  const byName = lookupLocations(d.locations);
  shapes = L.geoJSON(geojson, {
    style: f => districtStyle(byName[f.properties.name]),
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
  const km = road ? `${route.km} km by road` : `${t.distance_km} km`;
  const tip = `${esc(t.from)} → ${esc(t.to)}: ${t.quantity} ${esc(t.unit)} (${km})`;
  L.polyline(latlngs, {
    color: t.color || '#1f7a8c', weight: 2 + Math.min(t.quantity / 15, 6), opacity: .9, className: 'flow-line'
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
  const myLoad = ++loadToken;
  document.getElementById('meta').textContent = `Loading ${type} data...`;
  const dashPromise = fetch('/api/dashboard?type=' + type, {cache: 'no-store'}).then(r => r.json());
  const predPromise = fetch('/api/prediction?type=' + type, {cache: 'no-store'}).then(async r => ({ok: r.ok, body: await r.json()}));

  const d = await dashPromise;
  if (myLoad !== loadToken) return;
  render(d);

  const pred = await predPromise;
  if (myLoad !== loadToken) return;
  if (pred.ok && pred.body && Array.isArray(pred.body.predictions)) {
    const byLoc = {};
    pred.body.predictions.forEach(row => { byLoc[row.location] = row; });
    d.locations.forEach(loc => {
      const row = byLoc[loc.location];
      if (!row) return;
      loc.probability = row.probability;
      loc.band = shortageBand(row.probability);
    });
    render(d);
  }
}

function render(d) {
  current = d;
  const token = ++renderToken;
  routeLayer.clearLayers();
  const L_ = d.locations, unit = L_.length ? L_[0].unit : '';
  const likely = L_.filter(r => r.band && r.band.level === 'high').length;
  const possible = L_.filter(r => r.band && r.band.level === 'medium').length;
  const clear = L_.filter(r => r.band && r.band.level === 'low').length;
  document.getElementById('meta').textContent =
    `${d.type === 'water' ? 'Water' : 'Food'} · prediction for next month, from ${d.date} · source: ${d.sources.join(', ')}` +
    (d.sources.includes('SAMPLE') ? ' (demo data, not real observations)' : '');
  const moved = d.transfers.reduce((a, t) => a + t.quantity, 0);
  document.getElementById('cards').innerHTML = [
    ['Shortage likely', likely, 'red'], ['Possible shortage', possible, 'medium'],
    ['No shortage expected', clear, 'green'], ['Suggested to move', `${moved} ${unit}`, '']
  ].map(c => `<div class="card ${c[2]}"><span>${c[0]}</span><b>${esc(c[1])}</b></div>`).join('');

  ensureGeo().then(() => {
    if (token === renderToken) drawDistricts(d);
  }).catch(() => {});

  const box = document.getElementById('chart').parentElement;
  box.style.height = Math.max(400, L_.length * 32) + 'px';
  map.invalidateSize({animate: false});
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
          `<td>${t.quantity} ${esc(t.unit)}</td><td>${t.distance_km} km</td><td class="road-km" data-key="${esc(key)}">${road}</td></tr>`;
      }).join('')
    : '<tr><td>No transfers needed: there is no surplus or no deficit.</td></tr>';
  document.getElementById('unmet').textContent = d.unmet && d.unmet.length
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
