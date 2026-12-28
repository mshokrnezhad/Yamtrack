(() => {
  const FALLBACK = "#242830";

  function hex(r, g, b) {
    return `#${[r, g, b].map((n) => n.toString(16).padStart(2, "0")).join("")}`;
  }

  function colorFromImage(image) {
    try {
      const canvas = document.createElement("canvas");
      canvas.width = 32;
      canvas.height = 32;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      if (!ctx) {
        return FALLBACK;
      }
      ctx.drawImage(image, 0, 0, 32, 32);
      const { data } = ctx.getImageData(0, 0, 32, 32);
      const counts = new Map();
      for (let i = 0; i < data.length; i += 16) {
        const r = data[i] & 0xf0;
        const g = data[i + 1] & 0xf0;
        const b = data[i + 2] & 0xf0;
        const key = `${r},${g},${b}`;
        counts.set(key, (counts.get(key) || 0) + 1);
      }
      let best = null;
      let bestCount = 0;
      counts.forEach((count, key) => {
        if (count > bestCount) {
          best = key;
          bestCount = count;
        }
      });
      if (!best) {
        return FALLBACK;
      }
      const [r, g, b] = best.split(",").map(Number);
      return hex(r, g, b);
    } catch (_error) {
      return FALLBACK;
    }
  }

  function imageReady(image) {
    if (!image || !image.complete || !image.naturalWidth) {
      return false;
    }
    if (image.classList.contains("lazyload") || image.classList.contains("lazyloading")) {
      return false;
    }
    return true;
  }

  function applyColor(frame, image) {
    if (!frame || frame.dataset.dominantReady === "1" || !imageReady(image)) {
      return;
    }
    const current = (frame.style.backgroundColor || "").replace(/\s/g, "");
    if (current && current !== "rgb(36,40,48)" && current !== "#242830") {
      frame.dataset.dominantReady = "1";
      return;
    }
    frame.style.backgroundColor = colorFromImage(image);
    frame.dataset.dominantReady = "1";
  }

  function watch(frame, image) {
    if (imageReady(image)) {
      applyColor(frame, image);
      return;
    }
    const onReady = () => applyColor(frame, image);
    image.addEventListener("load", onReady, { once: true });
    image.addEventListener("lazyloaded", onReady, { once: true });
  }

  function scan(root) {
    (root || document).querySelectorAll("[data-dominant-from-image]").forEach((frame) => {
      const image = frame.querySelector("img");
      if (image) {
        watch(frame, image);
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => scan());
  } else {
    scan();
  }
  document.body.addEventListener("htmx:afterSwap", (event) => scan(event.target));
})();
