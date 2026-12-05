/* Campus map (M2): red pins for lost items, green for found, an icon per
   category, and a pop-up with a link. If anything fails (M4), a message says
   so and the list under the map keeps working. */
(function () {
  const el = document.getElementById("campus-map");
  if (!el) return;
  const msg = document.getElementById("map-message");
  const fail = (text) => {
    msg.textContent = text + " The list below still shows the reports.";
    msg.hidden = false;
  };
  if (typeof L === "undefined") {
    el.hidden = true;
    fail("The map couldn't load.");
    return;
  }

  const filters = { type: el.dataset.type || "", category: el.dataset.category || "" };
  const map = LF.baseMap(el, fail);
  const pins = L.layerGroup().addTo(map);

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
    c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function pinIcon(r) {
    const kind = r.type === "LOST" ? "lost" : "found";
    return L.divIcon({
      className: "",
      html: `<span class="pin pin-${kind}" title="${esc(r.category)}"><span>${LF.iconFor(r.category)}</span></span>`,
      iconSize: [34, 34], iconAnchor: [17, 34], popupAnchor: [0, -30]
    });
  }

  function popup(r) {
    const kind = r.type === "LOST" ? "Lost" : "Found";
    const where = r.landmark ? `Near ${esc(r.landmark)}${r.approximate ? " (approximate)" : ""}` : "";
    return `<strong><a href="${esc(r.url)}">${esc(r.title)}</a></strong><br>
            <span class="kind kind-${kind.toLowerCase()}">${kind}</span> ${esc(r.category)} · ${esc(r.status)}
            ${where ? `<br>${where}` : ""}`;
  }

  let timer = null, lastRequest = 0;
  function loadPins() {
    const b = map.getBounds();
    const params = new URLSearchParams({
      bbox: [b.getSouth(), b.getWest(), b.getNorth(), b.getEast()].map(n => n.toFixed(6)).join(",")
    });
    if (filters.type) params.set("type", filters.type);
    if (filters.category) params.set("category", filters.category);
    const id = ++lastRequest;
    const counter = document.getElementById("map-count");
    if (counter) counter.textContent = "Loading reports…";   // U1: loading state
    LF.getJSON(el.dataset.reportsUrl + "?" + params)
      .then(data => {
        if (id !== lastRequest) return; // an older answer arrived late
        pins.clearLayers();
        data.reports.forEach(r =>
          L.marker([r.lat, r.lng], { icon: pinIcon(r), title: r.title, alt: r.title })
            .bindPopup(popup(r)).addTo(pins));
        const count = document.getElementById("map-count");
        if (count) count.textContent = data.reports.length
          ? `${data.reports.length} report${data.reports.length === 1 ? "" : "s"} in view`
          : "No reports in this part of the map";
      })
      .catch((e) => fail("Reports couldn't be loaded on the map. " + (e instanceof TypeError ? LFHttp.offline : e.message)));
  }
  map.on("moveend", () => { clearTimeout(timer); timer = setTimeout(loadPins, 250); });

  LF.getJSON(el.dataset.campusUrl)
    .then(c => LF.drawCampus(map, c.boundaries))
    .catch(() => {})
    .finally(loadPins);
})();
