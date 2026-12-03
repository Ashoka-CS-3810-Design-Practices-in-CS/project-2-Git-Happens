/* Visited path editor (P2). Every change is one small request to the server
   (P3), which checks the rules and sends back the whole path, so the page
   always shows what is really saved. The list works even without the map. */
(function () {
  const cfg = document.getElementById("path-config");
  if (!cfg) return;
  const canEdit = cfg.dataset.canEdit === "1";
  const csrf = document.querySelector("[name=csrfmiddlewaretoken]").value;
  const list = document.getElementById("path-list");
  const empty = document.getElementById("path-empty");
  const msg = document.getElementById("path-message");
  const mapEl = document.getElementById("path-map");
  let points = JSON.parse(document.getElementById("path-initial").textContent);
  let boundaries = [];

  const say = (text) => { msg.textContent = text || ""; msg.hidden = !text; };
  const pointUrl = (id, action) => cfg.dataset.pointUrl.replace("/0/move/", `/${id}/${action}/`);

  function send(url, body) {
    say("");
    return fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
      body: JSON.stringify(body || {})
    }).then(r => r.json().then(data => ({ ok: r.ok, data })))
      .then(({ ok, data }) => {
        if (data.points) { points = data.points; render(); }
        if (!ok) say(data.error || "That change couldn't be saved.");
      })
      .catch(() => say("That change couldn't be saved. Check your connection and try again."));
  }

  // ---- map (optional) ----
  let map = null, layer = null;
  if (typeof L !== "undefined") {
    map = LF.baseMap(mapEl, (text) => say(text + " You can still add places from the list."));
    layer = L.layerGroup().addTo(map);
    const rLat = parseFloat(mapEl.dataset.reportLat), rLng = parseFloat(mapEl.dataset.reportLng);
    if (!isNaN(rLat)) {
      L.circleMarker([rLat, rLng], { radius: 7, color: "#c62828", fillOpacity: .3 })
        .bindTooltip("Where you last had it").addTo(map);
    }
    LF.getJSON(mapEl.dataset.campusUrl).then(c => {
      boundaries = c.boundaries;
      LF.drawCampus(map, boundaries);
      fitPath();
    }).catch(() => {});
    if (canEdit) {
      map.on("click", (e) => {
        if (!LF.onCampus(e.latlng.lat, e.latlng.lng, boundaries)) {
          say("That spot is outside campus. Please pick a place on campus.");
          return;
        }
        send(cfg.dataset.addUrl, { lat: e.latlng.lat, lng: e.latlng.lng });
      });
    }
  } else {
    mapEl.hidden = true;
    say("The map couldn't load. You can still add places from the list.");
  }

  function fitPath() {
    if (map && points.length) map.fitBounds(L.latLngBounds(points.map(p => [p.lat, p.lng])),
                                            { padding: [40, 40], maxZoom: 18 });
  }

  function drawMap() {
    if (!map) return;
    layer.clearLayers();
    if (points.length > 1) {
      L.polyline(points.map(p => [p.lat, p.lng]),
                 { color: "#1d2733", weight: 3, dashArray: "6 6" }).addTo(layer);
    }
    points.forEach(p => {
      const m = L.marker([p.lat, p.lng], {
        draggable: canEdit, title: `Place ${p.step}`, alt: `Place ${p.step}`,
        icon: L.divIcon({ className: "", html: `<span class="step-pin">${p.step}</span>`,
                          iconSize: [28, 28], iconAnchor: [14, 14] })
      }).addTo(layer);
      if (p.landmark) m.bindTooltip(p.landmark);
      if (canEdit) m.on("dragend", () => {
        const ll = m.getLatLng();
        if (!LF.onCampus(ll.lat, ll.lng, boundaries)) {
          say("That spot is outside campus. Please pick a place on campus.");
          drawMap();
          return;
        }
        send(pointUrl(p.id, "move"), { lat: ll.lat, lng: ll.lng });
      });
    });
  }

  // ---- list ----
  function button(label, title, onClick, disabled) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "icon-btn"; b.textContent = label;
    b.title = title; b.setAttribute("aria-label", title); b.disabled = !!disabled;
    b.addEventListener("click", onClick);
    return b;
  }
  function moveTo(i, j) {
    const ids = points.map(p => p.id);
    const [id] = ids.splice(i, 1);
    ids.splice(j, 0, id);
    send(cfg.dataset.reorderUrl, { ids });
  }
  function renderList() {
    list.innerHTML = "";
    empty.hidden = points.length > 0;
    points.forEach((p, i) => {
      const li = document.createElement("li");
      li.className = "path-item";
      const name = document.createElement("span");
      name.className = "path-name";
      name.innerHTML = `<span class="step-pin small">${p.step}</span>`;
      name.append(" " + (p.landmark || `Spot at ${p.lat.toFixed(5)}, ${p.lng.toFixed(5)}`));
      li.append(name);
      if (canEdit) {
        const tools = document.createElement("span");
        tools.className = "path-tools";
        tools.append(
          button("↑", `Move place ${p.step} earlier`, () => moveTo(i, i - 1), i === 0),
          button("↓", `Move place ${p.step} later`, () => moveTo(i, i + 1), i === points.length - 1),
          button("✕", `Remove place ${p.step}`, () => send(pointUrl(p.id, "remove"))));
        li.append(tools);
      }
      list.append(li);
    });
  }
  function render() { renderList(); drawMap(); }

  const form = document.getElementById("path-add-form");
  if (form) form.addEventListener("submit", (e) => {
    e.preventDefault();
    const sel = document.getElementById("path-landmark");
    if (!sel.value) { say("Choose a place from the list first."); return; }
    send(cfg.dataset.addUrl, { landmark: sel.value }).then(() => { sel.value = ""; });
  });

  render();
  fitPath();
})();
