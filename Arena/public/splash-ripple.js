const timeStep = 1000 / 120;
const waveSpeed = 155;
const wakeDuration = 3400;
const baselinePeriod = 7200;
const baselineSlope = .45;

function smoothstep(start, end, value) {
  const t = Math.max(0, Math.min(1, (value - start) / (end - start)));
  return t * t * (3 - 2 * t);
}

class WaveField {
  constructor(width, height, time) {
    this.spacing = Math.max(5, width / 330, height / 170);
    this.pad = 12;
    this.cols = Math.ceil(width / this.spacing) + 2 * this.pad + 1;
    this.rows = Math.ceil(height / this.spacing) + 2 * this.pad + 1;
    const size = this.cols * this.rows;
    this.front = new Float32Array(size);
    this.back = new Float32Array(size);
    this.next = new Float32Array(size);
    this.reveal = new Float32Array(size);
    this.damping = new Float32Array(size);
    this.now = time - timeStep;
    this.impulses = [];
    this.courantSquared = (waveSpeed * timeStep / 1000 / this.spacing) ** 2;

    // Damping increases beyond the visible grid to absorb outgoing waves.
    for (let y = 1; y < this.rows - 1; y++) {
      for (let x = 1; x < this.cols - 1; x++) {
        const edge = Math.min(x, y, this.cols - 1 - x, this.rows - 1 - y);
        this.damping[y * this.cols + x] = .005 + .061 * (1 - smoothstep(0, this.pad, edge));
      }
    }
  }

  excite({ x, y, strength }) {
    const centerX = x / this.spacing + this.pad;
    const centerY = y / this.spacing + this.pad;
    const radius = 10;
    for (let iy = Math.max(1, Math.floor(centerY - radius)); iy < Math.min(this.rows - 1, centerY + radius); iy++) {
      for (let ix = Math.max(1, Math.floor(centerX - radius)); ix < Math.min(this.cols - 1, centerX + radius); ix++) {
        const r2 = ((ix - centerX) ** 2 + (iy - centerY) ** 2) / 10;
        if (r2 < 10) this.back[iy * this.cols + ix] -= strength * (1 - r2 * .5) * Math.exp(-r2 * .5);
      }
    }
  }

  advance(time) {
    this.now = Math.max(this.now, time - 100);
    let consumed = 0;
    // Centered damped wave equation. The Courant number is below 1/sqrt(2).
    while (this.now + timeStep <= time + .001) {
      const nextTime = this.now + timeStep;
      while (consumed < this.impulses.length && this.impulses[consumed].time <= nextTime) {
        this.excite(this.impulses[consumed++]);
      }
      const { cols, rows, front, back, next, damping, reveal, courantSquared } = this;
      for (let y = 1; y < rows - 1; y++) {
        const end = (y + 1) * cols - 1;
        for (let i = y * cols + 1; i < end; i++) {
          const height = front[i];
          const laplacian = front[i - 1] + front[i + 1] + front[i - cols] + front[i + cols] - 4 * height;
          const decay = damping[i];
          next[i] = (2 * height - (1 - decay) * back[i] + courantSquared * laplacian) / (1 + decay);
          reveal[i] = Math.max(reveal[i] * .978, Math.abs(next[i]) * .67);
        }
      }
      this.back = front;
      this.front = next;
      this.next = back;
      this.now = nextTime;
    }
    if (consumed) this.impulses.splice(0, consumed);
  }

  sample(buffer, x, y) {
    const sx = Math.max(1, Math.min(this.cols - 2, x / this.spacing + this.pad));
    const sy = Math.max(1, Math.min(this.rows - 2, y / this.spacing + this.pad));
    const ix = Math.floor(sx);
    const iy = Math.floor(sy);
    const i = iy * this.cols + ix;
    const tx = sx - ix;
    const ty = sy - iy;
    return (1 - ty) * ((1 - tx) * buffer[i] + tx * buffer[i + 1]) +
      ty * ((1 - tx) * buffer[i + this.cols] + tx * buffer[i + this.cols + 1]);
  }
}

function createGrid(width, height) {
  const regular = [];
  const major = [];
  const edges = [];
  const left = Math.min(24, width * .12);
  const top = Math.min(32, height * .15);
  const right = width - left;
  const bottom = height - top;
  const columns = Math.max(1, Math.round((right - left) / 27));
  const rows = Math.max(1, Math.round((bottom - top) / 27));
  const baselineAmplitude = Math.min(17, top * .57, left * 2);

  function addLine(lines, x1, y1, x2, y2) {
    const segments = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 5));
    const vertices = new Float32Array((segments + 1) * 6);
    for (let segment = 0; segment <= segments; segment++) {
      const p = segment / segments;
      const x = x1 + (x2 - x1) * p;
      const y = y1 + (y2 - y1) * p;
      const amplitude = baselineAmplitude * smoothstep(width * .21, width * .82, x);
      const phase = Math.PI * 2 * 1.26 * (x + baselineSlope * y) / width;
      const pointerAmplitude = 36 * (.39 + .61 * smoothstep(width * .25, width * .57, x));
      const i = segment * 6;
      vertices[i] = x;
      vertices[i + 1] = y;
      vertices[i + 2] = amplitude;
      vertices[i + 3] = phase;
      // Reserve room for both displacements so the full grid stays on the canvas.
      vertices[i + 4] = Math.max(0, Math.min(pointerAmplitude, Math.min(x, width - x) - amplitude * baselineSlope - 2));
      vertices[i + 5] = Math.max(0, Math.min(pointerAmplitude, Math.min(y, height - y) - amplitude - 2));
    }
    lines.push(vertices);
  }

  for (let i = 0; i <= columns; i++) {
    const x = left + (right - left) * i / columns;
    addLine(i % 4 === 0 ? major : regular, x, top, x, bottom);
  }
  for (let i = 0; i <= rows; i++) {
    const y = top + (bottom - top) * i / rows;
    const lines = i === 0 || i === rows ? edges : i % 4 === 0 ? major : regular;
    addLine(lines, left, y, right, y);
  }
  return { regular, major, edges };
}

export function initSplashRipple(canvas) {
  const hero = canvas?.closest(".arena-splash-hero");
  const splash = hero?.closest("#arena-splash");
  const ctx = splash && canvas.getContext("2d");
  if (!ctx) return;

  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const listeners = new AbortController();
  let surface;
  let field;
  let lastImpulse;
  let activeUntil = 0;
  let frame = 0;
  let themeChanged = true;
  let inViewport = false;
  let baselineTime = 0;
  let lastPaintTime;

  function resetWake() {
    field = undefined;
    lastImpulse = undefined;
    activeUntil = 0;
  }

  function visible() {
    return inViewport && !document.hidden && !splash.hidden && !canvas.hidden &&
      canvas.clientWidth > 0 && canvas.clientHeight > 0 && getComputedStyle(canvas).visibility === "visible";
  }

  function pause() {
    cancelAnimationFrame(frame);
    frame = 0;
    lastPaintTime = undefined;
    resetWake();
  }

  function updateSurface() {
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const scale = Math.min(2, window.devicePixelRatio || 1);
    if (!surface || width !== surface.width || height !== surface.height || scale !== surface.scale) {
      canvas.width = Math.round(width * scale);
      canvas.height = Math.round(height * scale);
      ctx.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
      surface = { width, height, scale, grid: createGrid(width, height) };
      resetWake();
      themeChanged = true;
    }
    if (themeChanged) {
      const styles = getComputedStyle(canvas);
      const accent = styles.getPropertyValue("--accent").trim() || "#0a72d6";
      const muted = styles.getPropertyValue("--muted").trim() || "#758fab";
      const dark = document.documentElement.dataset.theme === "dark";
      function lineGradient(leftColor) {
        const gradient = ctx.createLinearGradient(0, 0, width, 0);
        gradient.addColorStop(0, `color-mix(in srgb, ${leftColor} 4%, transparent)`);
        gradient.addColorStop(.33, `color-mix(in srgb, ${leftColor} 10%, transparent)`);
        gradient.addColorStop(.58, `color-mix(in srgb, ${accent} ${dark ? 38 : 23}%, transparent)`);
        gradient.addColorStop(1, `color-mix(in srgb, ${accent} ${dark ? 54 : 39}%, transparent)`);
        return gradient;
      }
      surface.gradient = lineGradient(muted);
      surface.edgeGradient = lineGradient(accent);
      surface.accent = accent;
      surface.font = `12px ${styles.getPropertyValue("--mono").trim() || "monospace"}`;
      themeChanged = false;
    }
  }

  function drawDigits(strength) {
    const { width, height, accent, font } = surface;
    ctx.font = font;
    ctx.textBaseline = "middle";
    ctx.fillStyle = accent;
    for (let x = 14; x < width; x += 19) {
      const emphasis = .24 + .76 * smoothstep(width * .25, width * .57, x);
      for (let y = 16; y < height; y += 21) {
        const wake = field.sample(field.reveal, x, y);
        const visibility = smoothstep(.012, .47, wake) * emphasis * strength;
        if (visibility < .018) continue;
        const hash = Math.imul(x + 97, 0x45d9f3b) ^ Math.imul(y + 41, 0x119de1f3);
        ctx.globalAlpha = .73 * visibility;
        ctx.fillText((hash >>> 15) & 1 ? "1" : "0", x, y);
      }
    }
    ctx.globalAlpha = 1;
  }

  function drawLines(lines, lineWidth, strength, phase) {
    ctx.lineWidth = lineWidth;
    ctx.beginPath();
    for (const vertices of lines) {
      for (let i = 0; i < vertices.length; i += 6) {
        const u = vertices[i];
        const v = vertices[i + 1];
        // A slow traveling wave displaces the grid across its direction of travel.
        const baseline = phase === undefined ? 0 : vertices[i + 2] * Math.sin(vertices[i + 3] - phase);
        let x = u - baselineSlope * baseline;
        let y = v + baseline;
        if (field) {
          const { front } = field;
          const dx = field.sample(front, u + 5, v) - field.sample(front, u - 5, v);
          const dy = field.sample(front, u, v + 5) - field.sample(front, u, v - 5);
          x += Math.tanh(dx) * vertices[i + 4] * strength;
          y += Math.tanh(dy) * vertices[i + 5] * strength;
        }
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
    }
    ctx.stroke();
  }

  function paint(time) {
    frame = 0;
    if (!visible()) {
      pause();
      return;
    }
    updateSurface();
    const motion = !reducedMotion.matches;
    if (!motion || time >= activeUntil) resetWake();
    let phase;
    if (motion) {
      const elapsed = lastPaintTime === undefined ? 0 : time - lastPaintTime;
      if (!field && elapsed > 0 && elapsed < 1000 / 30 - 1) {
        schedule();
        return;
      }
      baselineTime = (baselineTime + Math.min(elapsed, 100)) % baselinePeriod;
      phase = Math.PI * 2 * baselineTime / baselinePeriod;
      lastPaintTime = time;
    } else lastPaintTime = undefined;

    const strength = smoothstep(0, 450, activeUntil - time);
    ctx.clearRect(0, 0, surface.width, surface.height);
    if (field) {
      field.advance(time);
      drawDigits(strength);
    }
    ctx.strokeStyle = surface.gradient;
    drawLines(surface.grid.regular, .72, strength, phase);
    drawLines(surface.grid.major, 1.05, strength, phase);
    ctx.strokeStyle = surface.edgeGradient;
    drawLines(surface.grid.edges, 1.05, strength, phase);
    if (motion) schedule();
  }

  function schedule() {
    if (!frame) frame = requestAnimationFrame(paint);
  }

  function onPointerMove(event) {
    if (event.pointerType === "touch" || !event.isPrimary || reducedMotion.matches || !visible()) return;
    updateSurface();
    const bounds = canvas.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    if (x < 0 || y < 0 || x > bounds.width || y > bounds.height) return;
    const time = performance.now();
    field ??= new WaveField(surface.width, surface.height, time);

    if (!lastImpulse || event.pointerId !== lastImpulse.id || time - lastImpulse.time > 250) {
      field.impulses.push({ x, y, strength: .35, time });
    } else {
      const dx = x - lastImpulse.x;
      const dy = y - lastImpulse.y;
      const distance = Math.hypot(dx, dy);
      if (distance < 12) return;
      const speed = distance / Math.max(10, time - lastImpulse.time);
      const count = Math.min(12, Math.ceil(distance / 18));
      const strength = (.20 + .38 * smoothstep(.03, .5, speed)) / Math.sqrt(count);
      for (let i = 1; i <= count; i++) {
        const fraction = i / count;
        field.impulses.push({ x: lastImpulse.x + dx * fraction, y: lastImpulse.y + dy * fraction, strength, time });
      }
    }
    lastImpulse = { x, y, time, id: event.pointerId };
    activeUntil = time + wakeDuration;
    schedule();
  }

  const pointerOptions = { passive: true, signal: listeners.signal };
  const clearPointer = () => { lastImpulse = undefined; };
  hero.addEventListener("pointermove", onPointerMove, pointerOptions);
  hero.addEventListener("pointerleave", clearPointer, pointerOptions);
  hero.addEventListener("pointercancel", clearPointer, pointerOptions);
  window.addEventListener("resize", schedule, { signal: listeners.signal });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) pause();
    else schedule();
  }, { signal: listeners.signal });
  reducedMotion.addEventListener("change", schedule, { signal: listeners.signal });

  const resize = new ResizeObserver(schedule);
  resize.observe(canvas);
  const intersection = new IntersectionObserver(([entry]) => {
    inViewport = entry.isIntersecting;
    if (inViewport) schedule();
    else pause();
  });
  intersection.observe(canvas);
  const changes = new MutationObserver(() => {
    themeChanged = true;
    schedule();
  });
  changes.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  for (const element of [splash, hero, canvas]) {
    changes.observe(element, { attributes: true, attributeFilter: ["hidden", "class", "style"] });
  }
  schedule();

  return () => {
    listeners.abort();
    resize.disconnect();
    intersection.disconnect();
    changes.disconnect();
    pause();
  };
}
