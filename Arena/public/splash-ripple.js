function smoothstep(start, end, value) {
  const t = Math.max(0, Math.min(1, (value - start) / (end - start)));
  return t * t * (3 - 2 * t);
}

function drawGrid(ctx, width, height, accent, muted, dark) {
  const left = Math.min(17, width * .1);
  const right = width - left;
  const top = Math.min(12, height * .08);
  const bottom = height - top;
  const gridHeight = bottom - top;
  const onset = width * (width < 610 ? .14 : .33);
  const horizontalAmplitude = Math.min(12, left * .85);
  const verticalAmplitude = Math.min(64, gridHeight * .25);
  const columns = Math.max(1, Math.round((right - left) / 27));
  const rows = Math.max(1, Math.round(gridHeight / 27));
  const gradient = ctx.createLinearGradient(0, 0, width, 0);
  gradient.addColorStop(0, `color-mix(in srgb, ${muted} 10%, transparent)`);
  gradient.addColorStop(.33, `color-mix(in srgb, ${muted} 16%, transparent)`);
  gradient.addColorStop(.58, `color-mix(in srgb, ${accent} ${dark ? 38 : 23}%, transparent)`);
  gradient.addColorStop(1, `color-mix(in srgb, ${accent} ${dark ? 54 : 39}%, transparent)`);
  ctx.strokeStyle = gradient;

  function drawLine(x1, y1, x2, y2, major) {
    const segments = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 5));
    ctx.beginPath();
    ctx.lineWidth = major ? 1.05 : .72;
    for (let i = 0; i <= segments; i++) {
      const p = i / segments;
      const x = x1 + (x2 - x1) * p;
      const y = y1 + (y2 - y1) * p;
      const ramp = smoothstep(onset, width * .8, x);
      const vertical = (y - top) / gridHeight;
      const phase = (x - onset) / (width - onset);
      // Taper the vertical displacement to zero at the two grid edges.
      const u = x + horizontalAmplitude * ramp * Math.sin(vertical * 6.25 + phase * 5);
      const v = y + verticalAmplitude * ramp * Math.sin(Math.PI * vertical) *
        Math.sin(phase * 10.8 - vertical * 4.4);
      if (i === 0) ctx.moveTo(u, v);
      else ctx.lineTo(u, v);
    }
    ctx.stroke();
  }

  for (let i = 0; i <= columns; i++) {
    const x = left + (right - left) * i / columns;
    drawLine(x, top, x, bottom, i % 4 === 0);
  }
  for (let i = 0; i <= rows; i++) {
    const y = top + gridHeight * i / rows;
    drawLine(left, y, right, y, i === 0 || i === rows || i % 4 === 0);
  }
}

export function initSplashRipple(canvas) {
  const splash = canvas?.closest("#arena-splash");
  const ctx = splash && canvas.getContext("2d");
  if (!ctx) return;

  let frame = 0;

  function paint() {
    frame = 0;
    const { clientWidth: width, clientHeight: height } = canvas;
    if (splash.hidden || canvas.hidden || !width || !height) return;

    const styles = getComputedStyle(canvas);
    const accent = styles.getPropertyValue("--accent").trim() || "#0a72d6";
    const muted = styles.getPropertyValue("--muted").trim() || "#758fab";
    const dark = document.documentElement.dataset.theme === "dark";
    const scale = Math.min(2, window.devicePixelRatio || 1);
    const pixelWidth = Math.round(width * scale);
    const pixelHeight = Math.round(height * scale);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
    }
    ctx.setTransform(pixelWidth / width, 0, 0, pixelHeight / height, 0, 0);
    ctx.clearRect(0, 0, width, height);
    drawGrid(ctx, width, height, accent, muted, dark);
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(paint);
  }

  const resize = new ResizeObserver(schedule);
  resize.observe(canvas);
  const changes = new MutationObserver(schedule);
  changes.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  changes.observe(splash, { attributes: true, attributeFilter: ["hidden"] });
  changes.observe(canvas, { attributes: true, attributeFilter: ["hidden"] });
  window.addEventListener("resize", schedule);
  schedule();

  return () => {
    resize.disconnect();
    changes.disconnect();
    window.removeEventListener("resize", schedule);
    cancelAnimationFrame(frame);
  };
}
