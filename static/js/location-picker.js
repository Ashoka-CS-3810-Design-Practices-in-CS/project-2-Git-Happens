/* Location picker on the report form (M3): click the map or choose a
   landmark. Spots outside campus are refused here for quick feedback; the
   server checks again (ER3). Without the map, the landmark list and the
   latitude/longitude boxes still work. */
(function () {
  const el = document.getElementById("location-map");
  if (!el) return;
  const lat = document.getElementById("id_latitude");
  const lng = document.getElementById("id_longitude");
  const landmark = document.getElementById("id_landmark");
  const msg = document.getElementById("location-message");
  const say = (text, isError) => {
    msg.textContent = text;
    msg.className = isError ? "error" : "help";
    msg.hidden = !text;
  };
  if (typeof L === "undefined") {
    el.hidden = true;
    say("The map couldn't load. Choose the nearest place, or type the latitude and longitude.", false);
    return;
  }

  const map = LF.baseMap(el, (text) =>
    say(text + " You can still choose the nearest place from the list.", false));
  let boundaries = [], landmarks = {}, marker = null;

  function place(la, ln, pan) {
    if (!LF.onCampus(la, ln, boundaries)) {
      say("That spot is outside campus. Please pick a place on campus.", true);
      return false;
    }
    say("", false);
    lat.value = Number(la).toFixed(6);
    lng.value = Number(ln).toFixed(6);
    if (!marker) {
      marker = L.marker([la, ln], { draggable: true, title: "Where it was", alt: "Chosen spot" })
        .addTo(map);
      let before = null;
      marker.on("dragstart", () => { before = marker.getLatLng(); });
      marker.on("dragend", () => {
        const p = marker.getLatLng();
        if (!place(p.lat, p.lng, false)) marker.setLatLng(before);
      });
    } else {
      marker.setLatLng([la, ln]);
    }
    if (pan) map.panTo([la, ln]);
    return true;
  }

  map.on("click", (e) => place(e.latlng.lat, e.latlng.lng, false));
  if (landmark) landmark.addEventListener("change", () => {
    const l = landmarks[landmark.value];
    if (l) place(l.lat, l.lng, true);
  });
  [lat, lng].forEach(input => input.addEventListener("change", () => {
    const la = parseFloat(lat.value), ln = parseFloat(lng.value);
    if (!isNaN(la) && !isNaN(ln)) place(la, ln, true);
  }));

  LF.getJSON(el.dataset.campusUrl).then(c => {
    boundaries = c.boundaries;
    c.landmarks.forEach(l => { landmarks[l.id] = l; });
    LF.drawCampus(map, boundaries);
  }).catch(() => {}).finally(() => {
    // Editing a report, or the form came back with an error: show the saved spot
    const la = parseFloat(lat.value), ln = parseFloat(lng.value);
    if (!isNaN(la) && !isNaN(ln)) { place(la, ln, false); map.setView([la, ln], 17); }
  });
})();
