// FindIT front-end helpers (plain JavaScript, no framework)
(function () {
  "use strict";
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;

  // Ask for confirmation before important actions: <form data-confirm="Are you sure?">
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // Photo picker with preview (+ drag and drop). Used by both report forms.
  document.querySelectorAll("[data-drop-zone]").forEach((zone) => {
    const input = document.getElementById(zone.dataset.dropZone);
    const preview = zone.querySelector("img");
    const prompt = zone.querySelector(".drop-prompt");
    zone.addEventListener("click", () => input.click());
    zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add("dragover"); }));
    ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove("dragover"); }));
    zone.addEventListener("drop", (e) => {
      if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; input.dispatchEvent(new Event("change")); }
    });
    input.addEventListener("change", () => {
      const file = input.files[0];
      if (!file) return;
      const maxMb = parseFloat(zone.dataset.maxMb || "5");
      if (file.size > maxMb * 1024 * 1024) {
        alert(`This photo is larger than ${maxMb} MB. Please choose a smaller one.`);
        input.value = "";
        return;
      }
      preview.src = URL.createObjectURL(file);
      preview.classList.remove("d-none");
      if (prompt) prompt.classList.add("d-none");
      if (zone.dataset.analyzeUrl) analysePhoto(zone.dataset.analyzeUrl, file);
    });
  });

  // Zero-effort reporting: send the photo to the server's AI and pre-fill the form.
  function analysePhoto(url, file) {
    const box = document.getElementById("ai-suggestion");
    if (!box) return;
    box.classList.remove("d-none");
    box.innerHTML = '<div class="d-flex align-items-center gap-2"><div class="spinner-border spinner-border-sm text-primary"></div>' +
      "<span>Analysing photo with AI… (the first time can take a little while)</span></div>";
    const data = new FormData();
    data.append("photo", file);
    fetch(url, { method: "POST", body: data, headers: { "X-CSRFToken": csrfToken } })
      .then((r) => r.json().then((j) => ({ ok: r.ok, body: j })))
      .then(({ ok, body }) => {
        if (!ok || body.error) throw new Error(body.error || "Analysis failed");
        const setIfEmpty = (id, value) => {
          const el = document.getElementById(id);
          if (el && value && !el.value) { el.value = value; el.classList.add("border-primary"); }
        };
        setIfEmpty("category", body.category);
        setIfEmpty("colour", body.colour);
        setIfEmpty("description", body.description);
        if (body.category_label) setIfEmpty("item_name", body.category_label);

        let html = '<div class="fw-semibold mb-1"><i class="bi bi-stars me-1"></i>AI suggestions (you can change anything)</div><ul class="mb-1 small">';
        if (body.category) {
          html += `<li>Category: <strong>${escapeHtml(body.category_label)}</strong> ` +
            (body.category_source === "text" ? "(the text on the photo looks like an ID card)"
                                             : `(confidence ${Math.round(body.confidence * 100)}%)`);
          if (body.alternatives.length) html += " — or: " + body.alternatives.map((a) => escapeHtml(a.label)).join(", ");
          html += "</li>";
        } else if (body.uncertain) {
          html += "<li>Category: the AI is not sure. Best guesses: " +
            body.alternatives.map((a) => `${escapeHtml(a.label)} (${Math.round(a.confidence * 100)}%)`).join(", ") +
            " — please choose the category yourself.</li>";
        } else if (!body.category_available) {
          html += "<li>Category: the object-recognition model is not loaded, please choose the category yourself.</li>";
        }
        if (body.colour) html += `<li>Main colour: <strong>${escapeHtml(body.colour)}</strong></li>`;
        if (body.description) html += `<li>Description: “${escapeHtml(body.description)}”</li>`;
        if (body.ocr_text) {
          html += `<li>Text read from the photo: <strong>${escapeHtml(body.ocr_text)}</strong><br>` +
            '<span class="text-muted"><i class="bi bi-lock me-1"></i>Used only to find the owner; this text is not ' +
            "shown to other students. Possible owners do see your photo.</span></li>";
        }
        html += `</ul><div class="text-muted small">Model: ${escapeHtml(body.model)}</div>`;
        box.innerHTML = html;
      })
      .catch((err) => {
        box.innerHTML = `<span class="text-danger"><i class="bi bi-exclamation-triangle me-1"></i>${escapeHtml(err.message)}. You can still fill in the form manually.</span>`;
      });
  }

  function escapeHtml(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
})();
