'use strict';

(function () {
  const PRESETS = {
    perspective: { yaw: 0.52, pitch: 0.42, zoom: 1.0 },
    front: { yaw: 0.0, pitch: 0.12, zoom: 1.08 },
    top: { yaw: 0.0, pitch: 1.32, zoom: 1.0 },
    right: { yaw: 1.57, pitch: 0.16, zoom: 1.08 }
  };

  const LIGHT = normalize([0.45, 0.78, 0.44]);

  function normalize(v) {
    const len = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / len, v[1] / len, v[2] / len];
  }

  function sub(a, b) {
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  }

  function cross(a, b) {
    return [
      a[1] * b[2] - a[2] * b[1],
      a[2] * b[0] - a[0] * b[2],
      a[0] * b[1] - a[1] * b[0]
    ];
  }

  function dot(a, b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  }

  function shadeHex(hex, factor) {
    const clean = hex.replace('#', '');
    const num = parseInt(clean, 16);
    const r = Math.max(0, Math.min(255, Math.round(((num >> 16) & 255) * factor)));
    const g = Math.max(0, Math.min(255, Math.round(((num >> 8) & 255) * factor)));
    const b = Math.max(0, Math.min(255, Math.round((num & 255) * factor)));
    return `rgb(${r}, ${g}, ${b})`;
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  class GreenhouseTwin3D {
    constructor(canvas, options = {}) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.onSelectPart = typeof options.onSelectPart === 'function' ? options.onSelectPart : () => {};
      this.onPresetChange = typeof options.onPresetChange === 'function' ? options.onPresetChange : () => {};

      this.camera = { ...PRESETS.perspective };
      this.target = { ...PRESETS.perspective };
      this.activePreset = 'perspective';

      this.state = {
        temp: null,
        hum: null,
        tempValid: false,
        humValid: false,
        nodeState: '',
        availability: 'preview',
        rssi: null,
        uptime: null,
        deviceId: 'node01',
        waterLevel: 65,
        buzzerPulseUntil: 0,
        alertHot: false
      };

      this.selectedPart = 'esp32';
      this.hoveredPart = null;
      this.hitAreas = [];
      this.dragging = false;
      this.dragMoved = false;
      this.lastPointer = { x: 0, y: 0 };
      this.rafId = 0;
      this.reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

      this._bindEvents();
      this.resize();
      this._scheduleFrame();
    }

    _bindEvents() {
      const c = this.canvas;
      c.style.touchAction = 'none';

      c.addEventListener('pointerdown', (e) => {
        this.dragging = true;
        this.dragMoved = false;
        this.lastPointer = { x: e.clientX, y: e.clientY };
        if (c.setPointerCapture) {
          try { c.setPointerCapture(e.pointerId); } catch {}
        }
        c.style.cursor = 'grabbing';
      });

      c.addEventListener('pointermove', (e) => {
        const rect = c.getBoundingClientRect();
        const px = e.clientX - rect.left;
        const py = e.clientY - rect.top;

        if (this.dragging) {
          const dx = e.clientX - this.lastPointer.x;
          const dy = e.clientY - this.lastPointer.y;
          if (Math.hypot(dx, dy) > 2) this.dragMoved = true;
          this.lastPointer = { x: e.clientX, y: e.clientY };
          this.target.yaw -= dx * 0.0095;
          this.target.pitch = clamp(this.target.pitch + dy * 0.0085, 0.05, 1.44);
          this.camera.yaw = this.target.yaw;
          this.camera.pitch = this.target.pitch;
          if (this.activePreset) {
            this.activePreset = '';
            this.onPresetChange('');
          }
          this._scheduleFrame();
          return;
        }

        const hit = this._hitTest(px, py);
        if (hit !== this.hoveredPart) {
          this.hoveredPart = hit;
          c.style.cursor = hit ? 'pointer' : 'grab';
          this._scheduleFrame();
        }
      });

      const endDrag = (e) => {
        if (!this.dragging) return;
        this.dragging = false;
        c.style.cursor = this.hoveredPart ? 'pointer' : 'grab';
        if (!this.dragMoved) {
          const rect = c.getBoundingClientRect();
          const hit = this._hitTest(e.clientX - rect.left, e.clientY - rect.top);
          if (hit) {
            this.selectPart(hit);
          }
        }
      };

      c.addEventListener('pointerup', endDrag);
      c.addEventListener('pointercancel', endDrag);
      c.addEventListener('pointerleave', () => {
        if (!this.dragging && this.hoveredPart) {
          this.hoveredPart = null;
          c.style.cursor = 'grab';
          this._scheduleFrame();
        }
      });

      c.addEventListener('wheel', (e) => {
        e.preventDefault();
        const factor = e.deltaY < 0 ? 1.09 : 0.92;
        this.target.zoom = clamp(this.target.zoom * factor, 0.72, 1.65);
        this._scheduleFrame();
      }, { passive: false });

      if (typeof ResizeObserver !== 'undefined' && c.parentElement) {
        new ResizeObserver(() => this.resize()).observe(c.parentElement);
      }
    }

    resize() {
      const w = this.canvas.clientWidth;
      const h = this.canvas.clientHeight;
      if (!w || !h) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
      this.width = w;
      this.height = h;
      this.dpr = dpr;
      this._scheduleFrame();
    }

    setPreset(name) {
      const preset = PRESETS[name];
      if (!preset) return;
      this.activePreset = name;
      // Keep shortest yaw rotation path
      const twoPi = Math.PI * 2;
      const delta = ((preset.yaw - this.camera.yaw + Math.PI) % twoPi + twoPi) % twoPi - Math.PI;
      this.target = {
        yaw: this.camera.yaw + delta,
        pitch: preset.pitch,
        zoom: preset.zoom
      };
      if (this.reducedMotion) {
        this.camera = { ...preset };
        this.target = { ...preset };
      }
      this.onPresetChange(name);
      this._scheduleFrame();
    }

    selectPart(partId) {
      this.selectedPart = partId;
      this.onSelectPart(partId);
      this._scheduleFrame();
    }

    updateState(patch) {
      Object.assign(this.state, patch);
      this._scheduleFrame();
    }

    pulseBuzzer(durationMs = 1400) {
      this.state.buzzerPulseUntil = performance.now() + durationMs;
      this._scheduleFrame();
    }

    _hitTest(px, py) {
      for (let i = this.hitAreas.length - 1; i >= 0; i--) {
        const area = this.hitAreas[i];
        if (area.type === 'rect') {
          if (px >= area.x && px <= area.x + area.w && py >= area.y && py <= area.y + area.h) {
            return area.part;
          }
        } else if (area.type === 'circle') {
          if (Math.hypot(px - area.x, py - area.y) <= area.r) {
            return area.part;
          }
        }
      }
      return null;
    }

    _project(p) {
      const cy = Math.cos(this.camera.yaw);
      const sy = Math.sin(this.camera.yaw);
      const cp = Math.cos(this.camera.pitch);
      const sp = Math.sin(this.camera.pitch);

      // Rotate around Y (yaw)
      const x1 = p[0] * cy - p[2] * sy;
      const z1 = p[0] * sy + p[2] * cy;
      const y1 = p[1];

      // Rotate around X (pitch)
      const y2 = y1 * cp - z1 * sp;
      const z2 = y1 * sp + z1 * cp;

      const camDist = 6.2;
      const depth = camDist - z2;
      const scale = (Math.min(this.width, this.height) * 1.18 * this.camera.zoom) / Math.max(1.5, depth);
      return {
        x: this.width * 0.5 + x1 * scale,
        y: this.height * 0.52 - y2 * scale,
        z: z2,
        scale
      };
    }

    _addBox(faces, cx, cy, cz, sx, sy, sz, color, options = {}) {
      const hx = sx / 2;
      const hy = sy / 2;
      const hz = sz / 2;
      const v = [
        [cx - hx, cy - hy, cz - hz],
        [cx + hx, cy - hy, cz - hz],
        [cx + hx, cy + hy, cz - hz],
        [cx - hx, cy + hy, cz - hz],
        [cx - hx, cy - hy, cz + hz],
        [cx + hx, cy - hy, cz + hz],
        [cx + hx, cy + hy, cz + hz],
        [cx - hx, cy + hy, cz + hz]
      ];
      const quads = [
        [4, 5, 6, 7], // +Z front
        [1, 0, 3, 2], // -Z back
        [0, 4, 7, 3], // -X left
        [5, 1, 2, 6], // +X right
        [3, 7, 6, 2], // +Y top
        [0, 1, 5, 4]  // -Y bottom
      ];

      for (const q of quads) {
        const pts = q.map((idx) => v[idx]);
        const n = normalize(cross(sub(pts[1], pts[0]), sub(pts[2], pts[0])));
        const diffuse = Math.max(0, dot(n, LIGHT));
        const factor = 0.58 + 0.44 * diffuse;
        const proj = pts.map((pt) => this._project(pt));
        const avgZ = (proj[0].z + proj[1].z + proj[2].z + proj[3].z) / 4;

        // Back-face cull opaque quads in screen space (winding check)
        const area = (proj[1].x - proj[0].x) * (proj[2].y - proj[0].y) -
                     (proj[2].x - proj[0].x) * (proj[1].y - proj[0].y);
        if (!options.doubleSided && area > 0) continue;

        faces.push({
          z: avgZ + (options.zBias || 0),
          pts: proj,
          fill: options.unlit ? color : shadeHex(color, factor),
          stroke: options.stroke || (options.alpha ? null : shadeHex(color, factor * 0.8)),
          lineWidth: options.lineWidth || 0.75,
          alpha: options.alpha ?? 1,
          part: options.part || null
        });
      }
    }

    _addCylinder(faces, cx, y0, y1, cz, rBottom, rTop, segments, color, options = {}) {
      const bottomRing = [];
      const topRing = [];
      for (let i = 0; i < segments; i++) {
        const a = (i / segments) * Math.PI * 2;
        const ca = Math.cos(a);
        const sa = Math.sin(a);
        bottomRing.push([cx + ca * rBottom, y0, cz + sa * rBottom]);
        topRing.push([cx + ca * rTop, y1, cz + sa * rTop]);
      }

      // Side facets
      for (let i = 0; i < segments; i++) {
        const next = (i + 1) % segments;
        const pts = [bottomRing[i], bottomRing[next], topRing[next], topRing[i]];
        const n = normalize(cross(sub(pts[1], pts[0]), sub(pts[2], pts[0])));
        const diffuse = Math.max(0, dot(n, LIGHT));
        const factor = 0.56 + 0.46 * diffuse;
        const proj = pts.map((p) => this._project(p));
        const avgZ = (proj[0].z + proj[1].z + proj[2].z + proj[3].z) / 4;
        faces.push({
          z: avgZ + (options.zBias || 0),
          pts: proj,
          fill: options.unlit ? color : shadeHex(color, factor),
          stroke: options.stroke || null,
          lineWidth: options.lineWidth || 0.6,
          alpha: options.alpha ?? 1,
          part: options.part || null
        });
      }

      // Top cap
      if (!options.openTop) {
        const projTop = topRing.map((p) => this._project(p));
        const avgZ = projTop.reduce((acc, p) => acc + p.z, 0) / projTop.length;
        faces.push({
          z: avgZ + 0.01 + (options.zBias || 0),
          pts: projTop,
          fill: options.topColor || shadeHex(color, 1.06),
          stroke: options.topStroke || options.stroke || null,
          lineWidth: options.lineWidth || 0.7,
          alpha: options.topAlpha ?? options.alpha ?? 1,
          part: options.part || null
        });
      }
    }

    _addLeaf(faces, origin, angle, tilt, length, width, color, sway) {
      const ca = Math.cos(angle + sway);
      const sa = Math.sin(angle + sway);
      const p0 = origin;
      const p1 = [
        origin[0] + ca * length * 0.48 - sa * width,
        origin[1] + tilt * length * 0.62,
        origin[2] + sa * length * 0.48 + ca * width
      ];
      const p2 = [
        origin[0] + ca * length,
        origin[1] + tilt * length * 0.78,
        origin[2] + sa * length
      ];
      const p3 = [
        origin[0] + ca * length * 0.48 + sa * width,
        origin[1] + tilt * length * 0.62,
        origin[2] + sa * length * 0.48 - ca * width
      ];
      const proj = [p0, p1, p2, p3].map((p) => this._project(p));
      const avgZ = (proj[0].z + proj[1].z + proj[2].z + proj[3].z) / 4;
      faces.push({
        z: avgZ + 0.02,
        pts: proj,
        fill: color,
        stroke: '#103c2a',
        lineWidth: 0.7,
        alpha: 0.96,
        part: 'plant'
      });
    }

    _scheduleFrame() {
      if (this.rafId) return;
      this.rafId = requestAnimationFrame((now) => {
        this.rafId = 0;
        this._render(now);
      });
    }

    _render(now) {
      if (!this.ctx || !this.width || !this.height) return;

      // Smoothly converge camera toward target
      const eps = 0.002;
      let needsNext = false;
      for (const k of ['yaw', 'pitch', 'zoom']) {
        const diff = this.target[k] - this.camera[k];
        if (Math.abs(diff) > eps) {
          this.camera[k] += diff * 0.16;
          needsNext = true;
        } else {
          this.camera[k] = this.target[k];
        }
      }

      const running = this.state.nodeState === 'RUNNING';
      const fault = this.state.nodeState === 'FAULT';
      const buzzerActive = now < this.state.buzzerPulseUntil;
      if (!this.reducedMotion && (running || fault || buzzerActive)) {
        needsNext = true;
      }

      const ctx = this.ctx;
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      ctx.clearRect(0, 0, this.width, this.height);

      // Soft studio backdrop gradient inside the 3D frame
      const bg = ctx.createRadialGradient(
        this.width * 0.5, this.height * 0.42, 20,
        this.width * 0.5, this.height * 0.5, Math.max(this.width, this.height) * 0.72
      );
      bg.addColorStop(0, '#f8f6f0');
      bg.addColorStop(1, '#e8e4da');
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, this.width, this.height);

      // Subtle perspective floor shadow
      const shadowCenter = this._project([0, -0.94, 0]);
      ctx.save();
      ctx.fillStyle = 'rgba(20, 33, 27, 0.09)';
      ctx.beginPath();
      ctx.ellipse(
        shadowCenter.x,
        shadowCenter.y + 4,
        1.75 * shadowCenter.scale,
        0.55 * shadowCenter.scale,
        0, 0, Math.PI * 2
      );
      ctx.fill();
      ctx.restore();

      const faces = [];
      const beam = 0.075;
      const W = 1.48;
      const H0 = -0.82;
      const H1 = 0.96;
      const D = 0.94;
      const aluColor = '#a8b1ad';

      // Base tray
      this._addBox(faces, 0, H0 - 0.045, 0, W * 2 + 0.08, 0.09, D * 2 + 0.08, '#dad5c9', { stroke: '#b5aea0' });
      this._addBox(faces, 0, H0 + 0.01, 0, W * 1.92, 0.025, D * 1.88, '#eef0ec', { stroke: '#c7cdc9' });

      // Translucent acrylic greenhouse side/back glass panes
      const glassColor = '#cfe3db';
      const addGlassPane = (pts) => {
        const proj = pts.map((p) => this._project(p));
        const avgZ = (proj[0].z + proj[1].z + proj[2].z + proj[3].z) / 4;
        faces.push({
          z: avgZ - 0.03,
          pts: proj,
          fill: glassColor,
          stroke: 'rgba(21, 94, 70, 0.16)',
          lineWidth: 0.7,
          alpha: 0.14
        });
      };
      addGlassPane([[-W, H0, -D], [W, H0, -D], [W, H1, -D], [-W, H1, -D]]);
      addGlassPane([[-W, H0, -D], [-W, H0, D], [-W, H1, D], [-W, H1, -D]]);
      addGlassPane([[W, H0, -D], [W, H0, D], [W, H1, D], [W, H1, -D]]);

      // Aluminium 2020 extrusion frame (4 posts, 4 bottom, 4 top, 2 roof bars)
      for (const sx of [-W, W]) {
        for (const sz of [-D, D]) {
          this._addBox(faces, sx, (H0 + H1) / 2, sz, beam, H1 - H0, beam, aluColor);
        }
      }
      for (const sy of [H0, H1]) {
        for (const sz of [-D, D]) {
          this._addBox(faces, 0, sy, sz, W * 2 + beam, beam, beam, aluColor);
        }
        for (const sx of [-W, W]) {
          this._addBox(faces, sx, sy, 0, beam, beam, D * 2 + beam, aluColor);
        }
      }

      // Top LED bar rail
      const ledBarColor = running ? '#f8e6b4' : '#737f7a';
      this._addBox(faces, 0, H1 - 0.12, -0.08, W * 1.55, 0.06, 0.14, '#5e6b65');
      this._addBox(faces, 0, H1 - 0.155, -0.08, W * 1.46, 0.028, 0.09, ledBarColor, { unlit: running });

      // Interior acrylic backplate holding ESP32 + DHT11
      this._addBox(faces, -0.78, -0.14, -0.26, 0.05, 1.24, 1.05, '#c7cfcc', { alpha: 0.78 });

      // ESP32 DevKit v1 PCB + RF shield
      this._addBox(faces, -0.92, -0.22, 0.34, 0.42, 0.28, 0.06, '#173e30', { part: 'esp32' });
      this._addBox(faces, -0.98, -0.19, 0.38, 0.18, 0.16, 0.04, '#b8c3be', { part: 'esp32' });
      this._addBox(faces, -0.75, -0.22, 0.38, 0.06, 0.09, 0.04, '#929e99', { part: 'esp32' });

      // DHT11 Sensor module (iconic blue cube mounted higher on frame)
      this._addBox(faces, -0.58, 0.44, -0.22, 0.22, 0.27, 0.13, '#1b7ea1', { part: 'dht11' });
      this._addBox(faces, -0.58, 0.28, -0.22, 0.14, 0.06, 0.05, '#2b3933', { part: 'dht11' });

      // Buzzer piezo cylinder (left-front)
      this._addCylinder(faces, -1.16, H0 + 0.02, H0 + 0.17, 0.52, 0.13, 0.13, 12, '#242c28', {
        topColor: '#37423d',
        part: 'buzzer'
      });

      // Control strip: LED đỏ (GPIO 26) + Hardware buttons START (GPIO 27) & STOP (GPIO 25)
      this._addBox(faces, -0.72, H0 + 0.07, 0.62, 0.56, 0.11, 0.28, '#26342e', { part: 'buttons' });
      // Red LED indicator (GPIO 26)
      const ledOn = running || (fault && Math.floor(now / 360) % 2 === 0);
      this._addCylinder(faces, -0.9, H0 + 0.125, H0 + 0.24, 0.62, 0.065, 0.055, 10, ledOn ? '#ef3e54' : '#7a2531', {
        unlit: ledOn,
        part: 'led'
      });
      // Green START button (GPIO 27)
      this._addCylinder(faces, -0.7, H0 + 0.125, H0 + 0.21, 0.62, 0.06, 0.058, 10, '#218b64', { part: 'buttons' });
      // Red STOP button (GPIO 25)
      this._addCylinder(faces, -0.53, H0 + 0.125, H0 + 0.21, 0.62, 0.06, 0.058, 10, '#c03147', { part: 'buttons' });

      // Pump / Actuator housing (center-front)
      const pumpColor = running ? '#1c6d51' : (fault ? '#96273a' : '#2d3934');
      this._addBox(faces, -0.18, H0 + 0.17, 0.45, 0.44, 0.3, 0.32, pumpColor, { part: 'actuator' });
      this._addCylinder(faces, 0.04, H0 + 0.13, H0 + 0.26, 0.45, 0.07, 0.07, 10, '#72807a', { part: 'actuator' });

      // Terracotta Plant Pot & 3D Botanical Plant (center-right)
      const potX = 0.36;
      const potZ = 0.02;
      this._addCylinder(faces, potX, H0 + 0.02, H0 + 0.42, potZ, 0.19, 0.26, 14, '#c85a32', {
        topColor: '#563928',
        part: 'plant'
      });
      this._addCylinder(faces, potX, H0 + 0.39, H0 + 0.45, potZ, 0.27, 0.28, 14, '#d46840', {
        openTop: true,
        part: 'plant'
      });
      const sway = this.reducedMotion ? 0 : Math.sin(now * 0.0022) * (running ? 0.05 : 0.015);
      const stemTop = [potX, H0 + 0.45, potZ];
      const leafSpecs = [
        [0.2, 0.55, 0.48, 0.12, '#1c6e4c'],
        [1.45, 0.68, 0.44, 0.11, '#25875e'],
        [2.65, 0.58, 0.46, 0.12, '#175a3e'],
        [3.9, 0.64, 0.43, 0.11, '#207a54'],
        [5.1, 0.72, 0.39, 0.10, '#2c9b6c'],
        [0.85, 0.92, 0.34, 0.09, '#31aa78'],
        [3.2, 0.96, 0.32, 0.085, '#289467']
      ];
      for (const [ang, tilt, len, wid, col] of leafSpecs) {
        this._addLeaf(faces, stemTop, ang, tilt, len, wid, col, sway);
      }

      // Cylindrical Water Tank (right side) + dynamic simulated water level
      const tankX = 1.04;
      const tankZ = 0.02;
      const tankBottom = H0 + 0.03;
      const tankHeight = 0.98;
      const waterFrac = clamp((this.state.waterLevel || 0) / 100, 0, 1);
      if (waterFrac > 0.02) {
        const waterTop = tankBottom + 0.02 + waterFrac * (tankHeight - 0.1);
        this._addCylinder(faces, tankX, tankBottom + 0.02, waterTop, tankZ, 0.29, 0.29, 16, '#1f88ab', {
          alpha: 0.76,
          topColor: '#50b5d4',
          topAlpha: 0.88,
          part: 'tank'
        });
      }
      // Glass tank shell
      this._addCylinder(faces, tankX, tankBottom, tankBottom + tankHeight, tankZ, 0.33, 0.33, 16, '#d9e5e1', {
        alpha: 0.26,
        stroke: 'rgba(65, 88, 79, 0.32)',
        topColor: '#eaf1ee',
        topAlpha: 0.22,
        topStroke: 'rgba(65, 88, 79, 0.45)',
        zBias: 0.04,
        part: 'tank'
      });

      // Sort back-to-front by camera depth Z
      faces.sort((a, b) => a.z - b.z);

      for (const face of faces) {
        ctx.save();
        if (face.alpha < 1) ctx.globalAlpha = face.alpha;
        ctx.beginPath();
        ctx.moveTo(face.pts[0].x, face.pts[0].y);
        for (let i = 1; i < face.pts.length; i++) {
          ctx.lineTo(face.pts[i].x, face.pts[i].y);
        }
        ctx.closePath();
        ctx.fillStyle = face.fill;
        ctx.fill();
        if (face.stroke) {
          ctx.strokeStyle = face.stroke;
          ctx.lineWidth = face.lineWidth;
          ctx.stroke();
        }
        ctx.restore();
      }

      // Draw water irrigation tube from tank -> pump -> pot
      const tubePts = [
        [tankX - 0.22, tankBottom + 0.18, tankZ + 0.22],
        [0.45, H0 + 0.16, 0.42],
        [0.05, H0 + 0.22, 0.45],
        [0.12, H0 + 0.48, 0.25],
        [potX - 0.08, H0 + 0.47, potZ + 0.06]
      ].map((p) => this._project(p));

      ctx.save();
      ctx.beginPath();
      ctx.moveTo(tubePts[0].x, tubePts[0].y);
      for (let i = 1; i < tubePts.length; i++) ctx.lineTo(tubePts[i].x, tubePts[i].y);
      ctx.strokeStyle = running ? '#1d82a6' : 'rgba(108, 122, 114, 0.55)';
      ctx.lineWidth = running ? 3.2 : 2.2;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.stroke();

      if (running && !this.reducedMotion) {
        ctx.strokeStyle = '#9ce4fa';
        ctx.lineWidth = 2;
        ctx.setLineDash([5, 9]);
        ctx.lineDashOffset = -(now * 0.035);
        ctx.stroke();
      }
      ctx.restore();

      // LED glow halo when active or fault
      if (ledOn) {
        const ledPos = this._project([-0.9, H0 + 0.24, 0.62]);
        const glowR = (running ? 26 : 30) * (this.camera.zoom * 0.9);
        const glow = ctx.createRadialGradient(ledPos.x, ledPos.y, 2, ledPos.x, ledPos.y, glowR);
        glow.addColorStop(0, 'rgba(239, 62, 84, 0.72)');
        glow.addColorStop(1, 'rgba(239, 62, 84, 0)');
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(ledPos.x, ledPos.y, glowR, 0, Math.PI * 2);
        ctx.fill();
      }

      // Buzzer acoustic ripple animation
      if (buzzerActive && !this.reducedMotion) {
        const buzPos = this._project([-1.16, H0 + 0.18, 0.52]);
        const phase = (now % 700) / 700;
        ctx.save();
        ctx.strokeStyle = `rgba(21, 94, 70, ${(1 - phase) * 0.75})`;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(buzPos.x, buzPos.y, 8 + phase * 30, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }

      // Interactive 3D callout pills + hit targets
      this._drawCallouts(ctx);

      if (needsNext) {
        this._scheduleFrame();
      }
    }

    _drawCallouts(ctx) {
      this.hitAreas = [];
      const s = this.state;
      const tempText = s.tempValid && Number.isFinite(s.temp) ? s.temp.toFixed(1).replace('.', ',') + '°C' : '—°C';
      const humText = s.humValid && Number.isFinite(s.hum) ? Math.round(s.hum) + '%' : '—%';
      const ledLabel = s.nodeState === 'RUNNING' ? 'LED đỏ · Bật' :
                       s.nodeState === 'FAULT' ? 'LED đỏ · Khóa' : 'LED đỏ · Tắt';
      const pumpLabel = s.nodeState === 'RUNNING' ? 'Tải · Đang chạy' :
                        s.nodeState === 'FAULT' ? 'Tải · Khóa lỗi' :
                        s.nodeState === 'RESTING' ? 'Tải · Đang nghỉ FSM' : 'Tải · Dừng';

      const callouts = [
        { part: 'dht11', anchor: [-0.58, 0.56, -0.22], dx: -14, dy: -26, text: `${tempText} · ${humText}`, tone: s.alertHot ? 'bad' : 'info' },
        { part: 'esp32', anchor: [-0.92, -0.05, 0.34], dx: -24, dy: -22, text: 'ESP32', tone: 'neutral' },
        { part: 'led', anchor: [-0.9, -0.56, 0.62], dx: -36, dy: 24, text: ledLabel, tone: s.nodeState === 'RUNNING' ? 'ok' : (s.nodeState === 'FAULT' ? 'bad' : 'neutral') },
        { part: 'buzzer', anchor: [-1.16, -0.62, 0.52], dx: -44, dy: -6, text: 'Buzzer', tone: 'neutral' },
        { part: 'actuator', anchor: [-0.14, -0.48, 0.45], dx: 18, dy: 24, text: pumpLabel, tone: s.nodeState === 'RUNNING' ? 'ok' : 'neutral' },
        { part: 'plant', anchor: [0.36, -0.1, 0.02], dx: 16, dy: -26, text: 'Chậu cây', tone: 'neutral' },
        { part: 'tank', anchor: [1.04, 0.06, 0.02], dx: 16, dy: -20, text: `Nước (MP) · ${Math.round(s.waterLevel)}%`, tone: 'info' }
      ];

      ctx.save();
      ctx.font = '600 11px "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif';
      ctx.textBaseline = 'middle';

      for (const item of callouts) {
        const anchor = this._project(item.anchor);
        const padX = 8;
        const pillH = 22;
        const textW = ctx.measureText(item.text).width;
        const pillW = textW + padX * 2;
        const rawX = anchor.x + item.dx - pillW / 2;
        const rawY = anchor.y + item.dy - pillH / 2;
        const x = clamp(rawX, 8, this.width - pillW - 8);
        const y = clamp(rawY, 8, this.height - pillH - 36);
        const cx = x + pillW / 2;
        const cy = y + pillH / 2;
        const selected = this.selectedPart === item.part;
        const hovered = this.hoveredPart === item.part;

        // Leader line & anchor dot
        ctx.strokeStyle = selected ? '#155e46' : 'rgba(20, 33, 27, 0.32)';
        ctx.lineWidth = selected ? 1.5 : 1;
        ctx.beginPath();
        ctx.moveTo(anchor.x, anchor.y);
        ctx.lineTo(cx, cy);
        ctx.stroke();

        ctx.fillStyle = selected ? '#155e46' : '#4f5d55';
        ctx.beginPath();
        ctx.arc(anchor.x, anchor.y, selected ? 4 : 2.8, 0, Math.PI * 2);
        ctx.fill();

        // Pill background
        let bg = 'rgba(252, 251, 248, 0.93)';
        let border = selected ? '#155e46' : (hovered ? '#4f5d55' : 'rgba(20, 33, 27, 0.18)');
        let ink = '#14211b';
        if (selected) {
          bg = '#13241d';
          ink = '#f4f7f5';
        } else if (item.tone === 'ok') {
          bg = 'rgba(227, 243, 236, 0.96)';
          border = '#7bc2a4';
          ink = '#11543d';
        } else if (item.tone === 'bad') {
          bg = 'rgba(251, 232, 236, 0.96)';
          border = '#e298a8';
          ink = '#991b32';
        }

        const r = 7;
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.lineTo(x + pillW - r, y);
        ctx.quadraticCurveTo(x + pillW, y, x + pillW, y + r);
        ctx.lineTo(x + pillW, y + pillH - r);
        ctx.quadraticCurveTo(x + pillW, y + pillH, x + pillW - r, y + pillH);
        ctx.lineTo(x + r, y + pillH);
        ctx.quadraticCurveTo(x, y + pillH, x, y + pillH - r);
        ctx.lineTo(x, y + r);
        ctx.quadraticCurveTo(x, y, x + r, y);
        ctx.closePath();

        ctx.fillStyle = bg;
        ctx.fill();
        ctx.strokeStyle = border;
        ctx.lineWidth = selected ? 1.5 : 1;
        ctx.stroke();

        ctx.fillStyle = ink;
        ctx.textAlign = 'center';
        ctx.fillText(item.text, cx, cy + 0.5);

        this.hitAreas.push({ type: 'circle', x: anchor.x, y: anchor.y, r: 14, part: item.part });
        this.hitAreas.push({ type: 'rect', x, y, w: pillW, h: pillH, part: item.part });
      }
      ctx.restore();
    }
  }

  window.GreenhouseTwin3D = GreenhouseTwin3D;
})();
