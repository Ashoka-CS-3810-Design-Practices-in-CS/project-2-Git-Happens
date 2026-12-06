/* Shared map helpers for the campus map (M2) and the location picker (M3). */
window.LF = window.LF || {};
(function (LF) {
  LF.CENTER = [28.9457, 77.1020]; // Ashoka main campus, used until the outline loads
  LF.TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  LF.ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

  LF.ICONS = {
    "Bags": "🎒", "Books and stationery": "📚", "Clothing": "👕", "Electronics": "💻",
    "ID cards": "🪪", "Jewellery and accessories": "💍", "Keys": "🔑",
    "Wallets and money": "👛", "Water bottles": "🧴", "Other": "📦"
  };
  LF.iconFor = function (category) { return LF.ICONS[category] || "📦"; };

  /* Same rule as maps.models.CampusBoundary.contains (ray casting). */
  LF.inside = function (lat, lng, points) {
    let inside = false;
    for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
      const [yi, xi] = points[i], [yj, xj] = points[j];
      if ((yi > lat) !== (yj > lat)) {
        const xCross = xi + (lat - yi) * (xj - xi) / (yj - yi);
        if (lng < xCross) inside = !inside;
      }
    }
    return inside;
  };
  LF.onCampus = function (lat, lng, boundaries) {
    if (!boundaries || boundaries.length === 0) return true; // nothing loaded yet: allow
    return boundaries.some(b => LF.inside(lat, lng, b.points));
  };

  /* A base map with OpenStreetMap pictures. Calls onFail(text) if the pictures
     never arrive (M4), so the page can show a message and keep working. */
  LF.baseMap = function (el, onFail) {
    const map = L.map(el).setView(LF.CENTER, 16);
    const tiles = L.tileLayer(LF.TILE_URL, {
      maxZoom: 19, attribution: LF.ATTRIBUTION,
      // OpenStreetMap refuses map pictures (403 "Access blocked") from pages that
      // send no Referer. The site hides it by default (same-origin), so the map
      // pictures alone send the site's address, as OSM's tile policy asks.
      referrerPolicy: "strict-origin-when-cross-origin"
    }).addTo(map);
    let loaded = 0, errors = 0, warned = false;
    const warn = () => {
      if (warned || loaded > 0) return;
      warned = true;
      onFail("Map pictures aren't loading right now (check your internet connection).");
    };
    tiles.on("tileload", () => { loaded++; });
    tiles.on("tileerror", () => { errors++; if (errors >= 4) warn(); });
    setTimeout(warn, 8000);
    return map;
  };

  LF.drawCampus = function (map, boundaries) {
    if (!boundaries.length) return;
    const group = L.featureGroup(boundaries.map(b =>
      L.polygon(b.points, { color: "#b9a99c", weight: 2, fill: false, dashArray: "6 4",
                            interactive: false })));
    group.addTo(map);
    map.fitBounds(group.getBounds(), { padding: [10, 10] });
  };

  LF.getJSON = function (url) {
    return fetch(url, { headers: { "Accept": "application/json" }, credentials: "same-origin" })
      .then(LFHttp.read)
      .then(res => { if (!res.ok) throw new Error(res.data.error); return res.data; });
  };
})(window.LF);
