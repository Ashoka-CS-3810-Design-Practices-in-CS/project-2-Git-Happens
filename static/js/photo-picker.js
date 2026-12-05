/* Photo picker on the report form (F3): previews of the chosen photos and
   quick, clear messages for a wrong type, a file over 10 MB or more than 5
   photos. The server checks everything again (ER1); this is just faster
   feedback. Without JavaScript the plain file box still works. */
(function () {
  const input = document.getElementById("id_photos");
  const list = document.getElementById("photo-previews");
  const msg = document.getElementById("photo-message");
  if (!input || !list || !msg) return;

  const MAX = 5, MAX_BYTES = 10 * 1024 * 1024;
  const TYPES = ["image/jpeg", "image/png", "image/webp"];
  const already = Number(list.dataset.already || 0);
  let urls = [];

  function say(text) {
    msg.textContent = text;
    msg.hidden = !text;
  }

  input.addEventListener("change", () => {
    urls.forEach((u) => URL.revokeObjectURL(u));
    urls = [];
    list.replaceChildren();
    const files = Array.from(input.files || []);
    const problems = [];
    if (already + files.length > MAX) {
      const left = Math.max(0, MAX - already);
      problems.push(`A report can have at most ${MAX} photos. You can add ${left} more.`);
    }
    files.forEach((f, i) => {
      if (!TYPES.includes(f.type)) problems.push(`"${f.name}": photos must be JPEG, PNG or WebP.`);
      else if (f.size > MAX_BYTES) problems.push(`"${f.name}": each photo can be at most 10 MB.`);
      const li = document.createElement("li");
      if (TYPES.includes(f.type)) {
        const img = document.createElement("img");
        const url = URL.createObjectURL(f);
        urls.push(url);
        img.src = url;
        img.alt = `Preview of photo ${i + 1}: ${f.name}`;
        li.appendChild(img);
      } else {
        li.textContent = f.name;
        li.className = "photo-failed";
      }
      list.appendChild(li);
    });
    say(problems.join(" "));
    input.setAttribute("aria-invalid", problems.length ? "true" : "false");
    if (problems.length) input.setAttribute("aria-describedby", "photo-message");
  });

  input.form.addEventListener("submit", (e) => {
    if (!msg.hidden) {
      e.preventDefault();
      input.focus();
      return;
    }
    // U1: show that something is happening while photos upload, and stop a
    // second click from posting twice
    const button = e.submitter || input.form.querySelector("button[type=submit]");
    if (button) {
      const text = (input.files && input.files.length) ? "Uploading photos…" : "Saving…";
      setTimeout(() => { button.disabled = true; button.textContent = text; }, 0);
    }
  });
})();
