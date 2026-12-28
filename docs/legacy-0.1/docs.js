"use strict";
(async function () {
  const status = document.getElementById("copy-status");
  function fallbackCopy(text) {
    const field = document.createElement("textarea");
    field.value = text;
    field.style.cssText = "position:fixed;left:0;top:0;opacity:0;pointer-events:none";
    document.body.appendChild(field);
    field.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } finally { field.remove(); }
    if (!ok) throw new Error("Copy unavailable");
  }
  document.querySelectorAll("[data-copy]").forEach((button) => {
    const code = button.closest(".codebox").querySelector("code");
    let resetTimer;
    button.addEventListener("click", async () => {
      window.clearTimeout(resetTimer);
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          try { await navigator.clipboard.writeText(code.textContent); }
          catch (_) { fallbackCopy(code.textContent); }
        } else { fallbackCopy(code.textContent); }
        button.textContent = "Copied";
        button.dataset.state = "success";
        status.textContent = "Code copied to clipboard.";
      } catch (_) {
        button.textContent = "Select code";
        button.dataset.state = "error";
        status.textContent = "Copy unavailable. Select the code and copy it manually.";
      }
      button.focus({ preventScroll: true });
      resetTimer = window.setTimeout(() => {
        button.textContent = "Copy";
        delete button.dataset.state;
      }, 1900);
    });
  });
})();
