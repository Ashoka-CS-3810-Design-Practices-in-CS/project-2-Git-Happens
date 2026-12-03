/* Chat page (C2). Instead of a live connection, the page asks the server for
   new messages every 10 to 15 seconds (A4: polling), and right after you send. */
(function () {
  const cfg = document.getElementById("chat-config");
  if (!cfg) return;
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const box = document.getElementById("chat-body");
  const err = document.getElementById("chat-error");
  const status = document.getElementById("chat-status");
  let lastId = 0, timer = null, busy = false;

  function add(m) {
    if (m.id <= lastId) return;
    lastId = m.id;
    const li = document.createElement("li");
    li.className = "bubble" + (m.mine ? " mine" : "");
    const who = document.createElement("span");
    who.className = "who";
    who.textContent = (m.mine ? "You" : m.sender) + " · " + m.sentAt;
    li.append(who, document.createTextNode(m.body));   // text only, never HTML
    log.append(li);
  }
  function scrollDown() { log.scrollTop = log.scrollHeight; }

  function readOnly() {
    if (form) form.remove();
    status.textContent = "This chat is now read-only because the report is finished.";
    status.hidden = false;
  }

  function poll() {
    if (busy) return schedule();
    busy = true;
    fetch(cfg.dataset.pollUrl + "?after=" + lastId, { credentials: "same-origin" })
      .then(r => r.ok ? r.json() : Promise.reject())
      .then(data => {
        const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
        data.messages.forEach(add);
        if (data.messages.length && atBottom) scrollDown();
        if (data.readOnly) readOnly();
      })
      .catch(() => {})   // a missed check is fine; the next one catches up
      .finally(() => { busy = false; schedule(); });
  }
  function schedule() {
    clearTimeout(timer);
    if (document.hidden) return;             // no checking while the tab is in the background
    timer = setTimeout(poll, 10000 + Math.random() * 5000);   // 10 to 15 seconds
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });

  if (form) {
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const body = box.value.trim();
      if (!body) return;
      err.hidden = true;
      const data = new FormData(form);
      fetch(cfg.dataset.sendUrl, { method: "POST", body: data, credentials: "same-origin",
                                   headers: { "Accept": "application/json" } })
        .then(r => r.json().then(d => ({ ok: r.ok, d })))
        .then(({ ok, d }) => {
          if (!ok) {
            err.textContent = d.error || "Your message couldn't be sent.";
            err.hidden = false;
            if (d.code === "ER7") readOnly();
            return;
          }
          box.value = "";
          add(d.message);
          scrollDown();
        })
        .catch(() => { err.textContent = "Your message couldn't be sent. Check your connection."; err.hidden = false; });
    });
    box.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
    });
  }

  JSON.parse(document.getElementById("chat-initial").textContent).forEach(add);
  scrollDown();
  schedule();
})();
