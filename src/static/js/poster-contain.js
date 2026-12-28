(() => {
  const FALLBACK = "#242830";

  function hex(r, g, b) {
    return `#${[r, g, b].map((n) => n.toString(16).padStart(2, "0")).join("")}`;
  }

  function colorFromImage(image) {
    try {
      const canvas = document.createElement("canvas");
      const size = 32;
      canvas.width = size;
      canvas.height = size;
      const ctx = canvas.getContext("2d", { willReadFrequently: true });
      if (!ctx) {
        return FALLBACK;
      }
      ctx.drawImage(image, 0, 0, size, size);
      const { data } = ctx.getImageData(0, 0, size, size);
      const counts = new Map();
      const consider = (x, y) => {
        const i = (y * size + x) * 4;
        const r = data[i] & 0xf0;
        const g = data[i + 1] & 0xf0;
        const b = data[i + 2] & 0xf0;
        const key = `${r},${g},${b}`;
        counts.set(key, (counts.get(key) || 0) + 1);
      };
      for (let x = 0; x < size; x += 1) {
        consider(x, 0);
        consider(x, size - 1);
      }
      for (let y = 1; y < size - 1; y += 1) {
        consider(0, y);
        consider(size - 1, y);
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

  function applySample(frame, color) {
    if (!frame || !color || color === FALLBACK) {
      if (frame) {
        frame.dataset.dominantReady = "1";
      }
      return;
    }
    frame.style.backgroundColor = color;
    frame.dataset.dominantReady = "1";
  }

  function sampleDisplayed(frame, image) {
    const color = colorFromImage(image);
    if (color !== FALLBACK) {
      applySample(frame, color);
      return true;
    }
    return false;
  }

  function sampleCrossOrigin(frame, image) {
    const url = image.currentSrc || image.src;
    if (!url) {
      applySample(frame, FALLBACK);
      return;
    }
    const probe = new Image();
    probe.crossOrigin = "anonymous";
    probe.onload = () => {
      applySample(frame, colorFromImage(probe));
    };
    probe.onerror = () => {
      frame.dataset.dominantReady = "1";
    };
    probe.src = url;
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
    if (sampleDisplayed(frame, image)) {
      return;
    }
    sampleCrossOrigin(frame, image);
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
