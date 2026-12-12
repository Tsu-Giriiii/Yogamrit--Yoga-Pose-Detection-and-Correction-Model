(function () {
  "use strict";

  const SECTION_TITLES = {
    overview: "Overview",
    "live-detection": "Live Asana Detection",
    "posture-analysis": "Posture Analysis",
    "asana-guide": "Asana Guide",
    "model-analytics": "Model Analytics",
    about: "About the Project",
  };

  const state = {
    sessionId:
      sessionStorage.getItem("yogamrit_session_id") ||
      (crypto.randomUUID ? crypto.randomUUID() : String(Date.now())),
    modelKey: "dnn",
    activeSection: "overview",
    guideEntries: [],
    lastResult: null,
    latestPieB64: null,
    latestLineB64: null,
    stream: null,
    activeVideoEl: null,
    facingMode: "user",
    runningLoop: false,
    inFlight: false,
    videoMode: false,
  };
  sessionStorage.setItem("yogamrit_session_id", state.sessionId);

  const domCache = {};
  function $(id) {
    let el = domCache[id];
    if (!el || !el.isConnected) {
      el = document.getElementById(id);
      if (el) domCache[id] = el;
    }
    return el;
  }

  function setChartImage(wrapId, b64, altText) {
    const wrap = $(wrapId);
    if (!wrap || !b64) return;
    const src = `data:image/png;base64,${b64}`;
    const existing = wrap.querySelector("img");
    if (existing) {
      existing.src = src;
    } else {
      wrap.innerHTML = `<img src="${src}" alt="${altText}">`;
    }
  }

  function setActiveSection(sectionKey) {
    state.activeSection = sectionKey;
    document.querySelectorAll(".view-section").forEach((el) => {
      el.classList.toggle("active", el.id === `section-${sectionKey}`);
    });
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.section === sectionKey);
    });
    const titleEl = $("topbar-title");
    if (titleEl && SECTION_TITLES[sectionKey]) {
      titleEl.textContent = SECTION_TITLES[sectionKey];
    }
    if (state.lastResult) {
      if (sectionKey === "posture-analysis") {
        updatePostureAnalysis(state.lastResult);
      } else if (sectionKey === "model-analytics") {
        updateModelAnalytics(state.lastResult);
      }
    }
    closeMobileSidebar();
  }

  function closeMobileSidebar() {
    document.getElementById("sidebar")?.classList.remove("open");
    document.getElementById("sidebar-overlay")?.classList.remove("open");
  }

  function openMobileSidebar() {
    document.getElementById("sidebar")?.classList.add("open");
    document.getElementById("sidebar-overlay")?.classList.add("open");
  }

  function initNavigation() {
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => setActiveSection(btn.dataset.section));
    });
    document.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.addEventListener("click", () => setActiveSection(btn.dataset.nav));
    });
    document
      .getElementById("mobile-menu-btn")
      ?.addEventListener("click", openMobileSidebar);
    document
      .getElementById("sidebar-overlay")
      ?.addEventListener("click", closeMobileSidebar);
  }

  function initQRModal() {
    const modal = document.getElementById("qr-modal");
    const svgWrap = document.getElementById("qr-svg-container");
    const urlDisplay = document.getElementById("qr-url-display");
    const copyBtn = document.getElementById("copy-url-btn");
    const downloadBtn = document.getElementById("download-qr-btn");

    function openModal() {
      const shareUrl = window.location.origin + window.location.pathname;
      urlDisplay.textContent = shareUrl;
      svgWrap.innerHTML = window.YogamritQR.renderSVG(shareUrl, 210);
      modal.classList.add("open");
    }

    function closeModal() {
      modal.classList.remove("open");
    }

    document.getElementById("open-qr-btn")?.addEventListener("click", openModal);
    document
      .getElementById("open-qr-btn-side")
      ?.addEventListener("click", openModal);
    document
      .getElementById("close-qr-btn")
      ?.addEventListener("click", closeModal);
    modal?.addEventListener("click", (e) => {
      if (e.target === modal) closeModal();
    });

    copyBtn?.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(urlDisplay.textContent);
        copyBtn.textContent = "Copied!";
        setTimeout(() => (copyBtn.textContent = "Copy URL"), 1500);
      } catch {
        copyBtn.textContent = "Copy failed";
      }
    });

    downloadBtn?.addEventListener("click", () => {
      const svg = svgWrap.innerHTML;
      const blob = new Blob([svg], { type: "image/svg+xml" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "yogamrit-qr.svg";
      a.click();
      URL.revokeObjectURL(url);
    });
  }

  async function initHealthAndOverview() {
    const dot = document.getElementById("engine-status-dot");
    const txt = document.getElementById("engine-status-text");
    const chipsWrap = document.getElementById("overview-pose-chips");

    try {
      const [healthRes, guideRes] = await Promise.all([
        fetch("/api/health"),
        fetch("/api/guide"),
      ]);
      const health = await healthRes.json();
      const guide = await guideRes.json();

      state.guideEntries = guide.poses || [];
      if (health.status === "ok") {
        dot?.classList.add("online");
        if (txt) txt.textContent = "Engine ready (DNN default)";
      }

      if (chipsWrap && state.guideEntries.length) {
        chipsWrap.innerHTML = "";
        state.guideEntries.forEach((pose) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "pose-chip";
          btn.textContent = pose.asana_name;
          btn.addEventListener("click", () => {
            setActiveSection("asana-guide");
            window.YogamritApp?.focusGuidePose?.(pose.id);
          });
          chipsWrap.appendChild(btn);
        });
      }

      window.YogamritApp?.onGuideLoaded?.(state.guideEntries);
      renderModelsTable(health.models || []);
    } catch (err) {
      console.error("Failed to load health/guide:", err);
      if (txt) txt.textContent = "Engine offline";
    }
  }

  function renderModelsTable(models) {
    const tbody = document.getElementById("ma-models-tbody");
    if (!tbody || !models.length) return;
    tbody.innerHTML = models
      .map(
        (m) => `<tr>
          <td><strong>${escapeHtml(m.label)}</strong></td>
          <td class="mono">${escapeHtml(m.filename)}</td>
          <td>${escapeHtml(m.framework)}</td>
          <td>${m.is_default ? '<span class="badge badge-primary">Default</span>' : "Secondary"}</td>
          <td><span class="badge ${m.loaded ? "badge-good" : ""}">${
          m.loaded ? "Loaded" : "On Demand"
        }</span></td>
        </tr>`
      )
      .join("");
  }

  function renderAsanaGuide(entries, highlightId = null) {
    const grid = document.getElementById("guide-grid");
    const catSelect = document.getElementById("guide-category-filter");
    if (!grid) return;

    if (catSelect && catSelect.options.length === 1 && entries.length) {
      const cats = Array.from(new Set(entries.map((e) => e.category).filter(Boolean)));
      cats.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c;
        opt.textContent = c;
        catSelect.appendChild(opt);
      });
    }

    const q = (document.getElementById("guide-search")?.value || "").trim().toLowerCase();
    const cat = catSelect?.value || "all";

    const filtered = entries.filter((e) => {
      if (cat !== "all" && e.category !== cat) return false;
      if (!q) return true;
      const haystack = [
        e.asana_name,
        e.category,
        e.focus,
        ...(e.dos || []),
        ...(e.donts || []),
        ...(e.benefits || []),
        ...(e.precautions || []),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });

    if (!filtered.length) {
      grid.innerHTML = '<div class="empty-state">No matching asanas found.</div>';
      return;
    }

    const mkList = (items) =>
      `<ul class="guide-list">${(items || [])
        .map((x) => `<li>${escapeHtml(x)}</li>`)
        .join("")}</ul>`;

    grid.innerHTML = filtered
      .map(
        (e) => `
      <article class="card" id="guide-card-${escapeHtml(e.id)}" style="${
          highlightId === e.id ? "border-color:var(--primary);box-shadow:0 0 0 2px var(--primary-soft);" : ""
        }">
        <div class="card-header">
          <div>
            <h3 class="card-title">${escapeHtml(e.asana_name)}</h3>
            <p class="card-subtitle">${escapeHtml(e.focus || "")}</p>
          </div>
          <span class="badge badge-primary">${escapeHtml(e.category || "Asana")}</span>
        </div>
        <div class="guide-block-title" style="color:var(--good);">Do's</div>
        ${mkList(e.dos)}
        <div class="guide-block-title" style="color:var(--bad);">Don'ts</div>
        ${mkList(e.donts)}
        <div class="guide-block-title" style="color:var(--primary);">Benefits</div>
        ${mkList(e.benefits)}
        <div class="guide-block-title" style="color:var(--warn);">Precautions</div>
        ${mkList(e.precautions)}
      </article>`
      )
      .join("");

    if (highlightId) {
      document
        .getElementById(`guide-card-${highlightId}`)
        ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  function initAsanaGuideControls() {
    document.getElementById("guide-search")?.addEventListener("input", () => {
      renderAsanaGuide(state.guideEntries);
    });
    document
      .getElementById("guide-category-filter")
      ?.addEventListener("change", () => {
        renderAsanaGuide(state.guideEntries);
      });
  }

  function updateModelAnalytics(res) {
    document.getElementById("ma-active-model").textContent =
      res.model_label || "DNN Classifier";
    document.getElementById("ma-active-framework").textContent =
      res.model_key === "lstm" ? "PyTorch" : "TensorFlow / Keras";
    document.getElementById("ma-confidence").textContent =
      res.confidence !== null && res.confidence !== undefined
        ? `${res.confidence.toFixed(1)}%`
        : "\u2014";
    document.getElementById("ma-avg-accuracy").textContent =
      res.avg_accuracy !== null && res.avg_accuracy !== undefined
        ? `${res.avg_accuracy.toFixed(1)}%`
        : "\u2014";
    document.getElementById("ma-frames").textContent = String(
      res.frames_processed || 0
    );

    const probWrap = document.getElementById("ma-prob-bars");
    if (probWrap) {
      if (res.class_probabilities && res.class_probabilities.length) {
        probWrap.className = "";
        probWrap.innerHTML = res.class_probabilities
          .map(
            (item) => `
          <div class="prob-row">
            <span>${escapeHtml(item.name)}</span>
            <div class="prob-track"><div class="prob-fill" style="width:${Math.min(
              100,
              Math.max(0, item.probability)
            )}%;"></div></div>
            <span class="mono" style="text-align:right;">${item.probability.toFixed(
              1
            )}%</span>
          </div>`
          )
          .join("");
      } else {
        probWrap.className = "empty-state";
        probWrap.textContent =
          "Run Live Asana Detection or upload an image with visible body landmarks to view real-time class probabilities.";
      }
    }

    const countsTbody = document.getElementById("ma-counts-tbody");
    if (countsTbody && res.pose_counts) {
      const entries = Object.entries(res.pose_counts);
      const totalClassified = entries.reduce((acc, [, v]) => acc + v, 0);
      if (totalClassified === 0) {
        countsTbody.innerHTML =
          '<tr><td colspan="3" style="text-align:center;color:var(--text-muted);padding:18px;">No classified frames in this session yet.</td></tr>';
      } else {
        countsTbody.innerHTML = entries
          .map(([label, count]) => {
            const pct = ((count / totalClassified) * 100).toFixed(1);
            return `<tr>
              <td>${escapeHtml(label)}</td>
              <td class="mono">${count}</td>
              <td class="mono">${pct}%</td>
            </tr>`;
          })
          .join("");
      }
    }

    setChartImage("ma-pie-wrap", res.pie_chart_b64 || state.latestPieB64, "Pose Distribution Pie Chart");
    setChartImage("ma-line-wrap", res.line_plot_b64 || state.latestLineB64, "Posture Accuracy Timeline");
  }

  function initModelSelector() {
    const select = document.getElementById("global-model-select");
    select?.addEventListener("change", async () => {
      state.modelKey = select.value;
      const txt = document.getElementById("engine-status-text");
      if (txt) txt.textContent = `Loading ${select.value.toUpperCase()}...`;
      try {
        const res = await fetch("/api/models/load", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ model_key: state.modelKey }),
        });
        const data = await res.json();
        if (data.models) renderModelsTable(data.models);
        if (txt) {
          txt.textContent = `Engine ready (${state.modelKey.toUpperCase()} active)`;
        }
      } catch (err) {
        console.error("Model switch error:", err);
      }
    });
  }

  function showLiveAlert(msg) {
    const el = document.getElementById("live-alert");
    if (!el) return;
    if (!msg) {
      el.style.display = "none";
      el.textContent = "";
    } else {
      el.style.display = "inline-flex";
      el.textContent = msg;
    }
  }

  const HTML_ESCAPE_MAP = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  };

  function escapeHtml(text) {
    if (text === null || text === undefined) return "";
    return String(text).replace(/[&<>"']/g, (ch) => HTML_ESCAPE_MAP[ch]);
  }

  function renderGuidanceInto(container, guide) {
    if (!container) return;
    const key = guide ? guide.asana_name : "";
    if (container.dataset.guideKey === key) return; // same pose, nothing to rebuild
    container.dataset.guideKey = key;
    if (!guide) {
      container.className = "empty-state";
      container.style.padding = "16px";
      container.textContent =
        "Hold a supported yoga pose in view to display real-time Do's, Don'ts, Benefits & Precautions.";
      return;
    }
    container.className = "";
    container.style.padding = "0";
    const mkList = (items) =>
      `<ul class="guide-list">${(items || [])
        .map((x) => `<li>${escapeHtml(x)}</li>`)
        .join("")}</ul>`;

    container.innerHTML = `
      <div style="font-weight:650;font-size:14px;color:var(--primary);margin-bottom:6px;">${escapeHtml(
        guide.asana_name
      )}</div>
      <div class="guide-block-title">Do's</div>${mkList(guide.dos)}
      <div class="guide-block-title">Don'ts</div>${mkList(guide.donts)}
      <div class="guide-block-title">Benefits</div>${mkList(guide.benefits)}
      <div class="guide-block-title">Precautions</div>${mkList(guide.precautions)}
    `;
  }

  const OVERLAY_COLORS = ["#00ff00", "#ffff00", "#ff0000"];

  function clearOverlay() {
    const canvas = $("overlay-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  }

  function drawOverlay(overlay, videoEl) {
    const canvas = $("overlay-canvas");
    if (!canvas) return;
    if (canvas.style.display === "none") canvas.style.display = "block";
    const stageBox = canvas.parentElement;
    if (!stageBox || !videoEl || !videoEl.videoWidth || !videoEl.videoHeight) {
      clearOverlay();
      return;
    }

    const boxW = stageBox.clientWidth || 640;
    const boxH = stageBox.clientHeight || 480;
    if (canvas.width !== boxW || canvas.height !== boxH) {
      canvas.width = boxW;
      canvas.height = boxH;
    }

    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, boxW, boxH);
    if (!overlay || !overlay.points || !overlay.segments) return;

    const vidAspect = videoEl.videoWidth / videoEl.videoHeight;
    const boxAspect = boxW / boxH;
    let drawW, drawH, drawX, drawY;
    if (vidAspect > boxAspect) {
      drawW = boxW;
      drawH = boxW / vidAspect;
      drawX = 0;
      drawY = (boxH - drawH) / 2;
    } else {
      drawH = boxH;
      drawW = boxH * vidAspect;
      drawX = (boxW - drawW) / 2;
      drawY = 0;
    }

    const pts = overlay.points;
    const segs = overlay.segments;
    const showAll = Boolean(overlay.show_all_points);

    ctx.lineWidth = 2;
    const r = 4.5;
    for (const drawErrors of [false, true]) {
      for (let idx = 0; idx < segs.length; idx++) {
        const [aIdx, bIdx, cIdx, statusCode] = segs[idx];
        const isErr = statusCode > 0;
        if (isErr !== drawErrors) continue;
        if (!isErr && !showAll) continue;

        const clr = OVERLAY_COLORS[statusCode] || OVERLAY_COLORS[0];
        const ax = drawX + pts[aIdx][0] * drawW;
        const ay = drawY + pts[aIdx][1] * drawH;
        const bx = drawX + pts[bIdx][0] * drawW;
        const by = drawY + pts[bIdx][1] * drawH;
        const cx = drawX + pts[cIdx][0] * drawW;
        const cy = drawY + pts[cIdx][1] * drawH;

        ctx.strokeStyle = clr;
        ctx.fillStyle = clr;

        ctx.beginPath();
        ctx.moveTo(bx, by);
        ctx.lineTo(cx, cy);
        ctx.moveTo(bx, by);
        ctx.lineTo(ax, ay);
        ctx.stroke();

        ctx.beginPath();
        ctx.moveTo(ax + r, ay);
        ctx.arc(ax, ay, r, 0, Math.PI * 2);
        ctx.moveTo(cx + r, cy);
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.moveTo(bx + r, by);
        ctx.arc(bx, by, r, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  function updatePostureAnalysis(res) {
    const seg = res.segment_counts || { accurate: 0, imperfect: 0, flawed: 0 };
    $("pa-accurate-count").textContent = String(seg.accurate || 0);
    $("pa-imperfect-count").textContent = String(seg.imperfect || 0);
    $("pa-flawed-count").textContent = String(seg.flawed || 0);
    $("pa-threshold").textContent = `${res.angle_threshold}\u00b0`;
    $("pa-orientation").textContent = `Orientation: ${
      res.orientation_used || "\u2014"
    }`;

    const paBadge = $("pa-pose-badge");
    if (paBadge) {
      paBadge.textContent = res.pose || "No Active Pose";
      paBadge.className = `badge ${
        res.pose && res.pose !== "No Asana" ? "badge-primary" : ""
      }`;
    }

    setChartImage("pa-pie-wrap", res.pie_chart_b64 || state.latestPieB64, "Pose Distribution Pie Chart");
    setChartImage("pa-line-wrap", res.line_plot_b64 || state.latestLineB64, "Accuracy Over Time Line Plot");

    const tbody = $("pa-joint-tbody");
    if (tbody) {
      if (res.joint_details && res.joint_details.length) {
        tbody.innerHTML = res.joint_details
          .map((j) => {
            const cls =
              j.status === "accurate"
                ? "badge-good"
                : j.status === "imperfect"
                ? "badge-warn"
                : "badge-bad";
            return `<tr>
              <td>${escapeHtml(j.joint)}</td>
              <td class="mono">${j.measured_angle}&deg;</td>
              <td class="mono">${j.reference_angle}&deg;</td>
              <td class="mono">${j.deviation}&deg;</td>
              <td><span class="badge ${cls}">${escapeHtml(j.status)}</span></td>
            </tr>`;
          })
          .join("");
      } else {
        tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-muted);padding:20px;">Waiting for a classified asana to compute joint angle deviations.</td></tr>`;
      }
    }
  }

  function updateUIWithResult(res) {
    state.lastResult = res;
    if (res.pie_chart_b64) state.latestPieB64 = res.pie_chart_b64;
    if (res.line_plot_b64) state.latestLineB64 = res.line_plot_b64;

    const framesEl = $("overview-session-frames");
    if (framesEl) framesEl.textContent = String(res.frames_processed || 0);

    const feedImg = $("annotated-feed");
    const placeholder = $("stage-placeholder");
    if (state.activeVideoEl) {
      drawOverlay(res.overlay, state.activeVideoEl);
    } else if (res.annotated_frame_b64 && feedImg) {
      feedImg.src = `data:image/jpeg;base64,${res.annotated_frame_b64}`;
      feedImg.style.display = "block";
      if (placeholder) placeholder.style.display = "none";
    }

    const poseEl = $("live-pose-name");
    if (poseEl) poseEl.textContent = res.pose || "Waiting for pose...";

    const lmBadge = $("live-landmarks-badge");
    if (lmBadge) {
      lmBadge.textContent = res.landmarks_detected
        ? "Landmarks Detected"
        : "No Landmarks";
      lmBadge.className = `badge ${
        res.landmarks_detected ? "badge-good" : "badge-warn"
      }`;
    }

    const confEl = $("live-confidence");
    if (confEl) {
      confEl.textContent =
        res.confidence !== null && res.confidence !== undefined
          ? `${res.confidence.toFixed(1)}%`
          : "\u2014";
    }

    const avgAccEl = $("live-avg-accuracy");
    if (avgAccEl) {
      avgAccEl.textContent =
        res.avg_accuracy !== null && res.avg_accuracy !== undefined
          ? `${res.avg_accuracy.toFixed(1)}%`
          : "\u2014";
    }

    const threshEl = $("live-threshold");
    if (threshEl) threshEl.textContent = `${res.angle_threshold}\u00b0`;

    const orientEl = $("live-orientation");
    if (orientEl) orientEl.textContent = res.orientation_used || "\u2014";

    renderGuidanceInto($("live-guidance-body"), res.guide);

    if (state.activeSection === "posture-analysis") {
      updatePostureAnalysis(res);
    } else if (state.activeSection === "model-analytics") {
      window.YogamritApp?.onResultUpdated?.(res);
    }
  }

  async function sendCanvasFrame(canvas, opts = {}) {
    if (state.inFlight && !opts.force) return false;
    state.inFlight = true;
    const t0 = performance.now();

    try {
      const blob = await new Promise((resolve) =>
        canvas.toBlob(resolve, "image/jpeg", 0.7)
      );
      if (!blob) return false;
      const t1 = performance.now(); // JPEG encode done

      const fd = new FormData();
      fd.append("image", blob, "frame.jpg");
      fd.append("session_id", state.sessionId);
      fd.append("model_key", state.modelKey);
      fd.append(
        "mirror",
        String(
          opts.mirror !== undefined
            ? opts.mirror
            : $("toggle-mirror")?.checked ?? true
        )
      );
      fd.append(
        "show_all_points",
        String($("toggle-points")?.checked ?? true)
      );
      fd.append("force_detect", String(Boolean(opts.forceDetect)));
      fd.append("return_frame", String(opts.returnFrame !== false));

      const resp = await fetch("/api/analyze", { method: "POST", body: fd });
      const t2 = performance.now(); // headers received
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const t3 = performance.now(); // body downloaded + parsed
      updateUIWithResult(data);
      const t4 = performance.now(); // DOM updated

      const tm = data.timing || {};
      const net = Math.max(0, Math.round(t2 - t1 - (tm.server_ms || 0)));
      const fpsEl = $("live-fps-badge");
      if (fpsEl) {
        fpsEl.textContent =
          `Total ${Math.round(t4 - t0)} ms | enc ${Math.round(t1 - t0)} | ` +
          `srv ${Math.round(tm.server_ms || 0)} | net ${net} | ` +
          `parse ${Math.round(t3 - t2)} | render ${Math.round(t4 - t3)}`;
      }
      console.log("[perf]", { ...tm, enc: t1 - t0, net, parse: t3 - t2, render: t4 - t3 });
      return true;
    } catch (err) {
      console.error("Frame analysis error:", err);
      showLiveAlert("Failed to analyze frame. Check server connection.");
      return false;
    } finally {
      state.inFlight = false;
    }
  }

  const CAPTURE_WIDTH = 640; // tune in Stage 2
  function scheduleVideoElementLoop(videoEl, isWebcam) {
    const canvas = $("capture-canvas");
    const ctx = canvas.getContext("2d");
    state.activeVideoEl = videoEl;

    async function step() {
      if (!state.runningLoop) return;
      if (isWebcam && !state.stream) return;
      if (!isWebcam && (videoEl.paused || videoEl.ended)) {
        state.runningLoop = false;
        return;
      }

      let sent = false;
      if (videoEl.videoWidth > 0 && videoEl.videoHeight > 0 && !state.inFlight) {
        const targetW = CAPTURE_WIDTH;
        const targetH = Math.round(
          (videoEl.videoHeight / videoEl.videoWidth) * targetW
        );
        if (canvas.width !== targetW || canvas.height !== targetH) {
          canvas.width = targetW;
          canvas.height = targetH;
        }
        const mirror = isWebcam
          ? ($("toggle-mirror")?.checked ?? true)
          : false;
        videoEl.classList.toggle("mirrored", mirror);
        videoEl.style.transform = mirror ? "scaleX(-1)" : "";
        ctx.drawImage(videoEl, 0, 0, targetW, targetH);
        sent = await sendCanvasFrame(canvas, {
          mirror,
          returnFrame: false,
        });
      }

      if (state.runningLoop) {
        setTimeout(step, sent ? 0 : 100);
      }
    }

    state.runningLoop = true;
    step();
  }

  function stopAllStreams() {
    state.runningLoop = false;
    state.videoMode = false;
    state.activeVideoEl = null;
    if (state.stream) {
      state.stream.getTracks().forEach((t) => t.stop());
      state.stream = null;
    }
    const camVid = $("webcam-video");
    if (camVid) {
      camVid.style.display = "none";
      camVid.classList.remove("mirrored");
      camVid.style.transform = "";
      camVid.srcObject = null;
    }
    const upVid = $("upload-video");
    if (upVid) {
      upVid.pause();
      upVid.style.display = "none";
      upVid.removeAttribute("src");
    }
    const overlayCanvas = $("overlay-canvas");
    if (overlayCanvas) {
      clearOverlay();
      overlayCanvas.style.display = "none";
    }
    const feedImg = $("annotated-feed");
    const placeholder = $("stage-placeholder");
    if (feedImg && feedImg.style.display === "none" && placeholder) {
      placeholder.style.display = "";
    }
    const stopVidBtn = $("stop-video-btn");
    if (stopVidBtn) stopVidBtn.style.display = "none";

    $("start-cam-btn").disabled = false;
    $("stop-cam-btn").disabled = true;
    const fpsEl = $("live-fps-badge");
    if (fpsEl) fpsEl.textContent = "Status: Idle";
  }

  async function startWebcam() {
    stopAllStreams();
    showLiveAlert("");

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showLiveAlert(
        "Browser webcam access requires HTTPS (or localhost). Use HTTPS or Upload Image / Video."
      );
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: state.facingMode,
          width: { ideal: 640 },
          height: { ideal: 480 },
        },
        audio: false,
      });
      state.stream = stream;
      const vid = $("webcam-video");
      const mirror = $("toggle-mirror")?.checked ?? true;
      vid.classList.toggle("mirrored", mirror);
      vid.style.transform = mirror ? "scaleX(-1)" : "";
      vid.srcObject = stream;
      await vid.play();

      vid.style.display = "block";
      const overlayCanvas = $("overlay-canvas");
      if (overlayCanvas) overlayCanvas.style.display = "block";
      const feedImg = $("annotated-feed");
      if (feedImg) feedImg.style.display = "none";
      const placeholder = $("stage-placeholder");
      if (placeholder) placeholder.style.display = "none";

      $("start-cam-btn").disabled = true;
      $("stop-cam-btn").disabled = false;
      scheduleVideoElementLoop(vid, true);
    } catch (err) {
      console.error("Webcam error:", err);
      showLiveAlert(
        "Could not access camera. Verify camera permissions or use Upload Image / Video."
      );
    }
  }

  function initLiveStudio() {
    document
      .getElementById("start-cam-btn")
      ?.addEventListener("click", startWebcam);
    document
      .getElementById("stop-cam-btn")
      ?.addEventListener("click", stopAllStreams);

    document
      .getElementById("flip-cam-btn")
      ?.addEventListener("click", async () => {
        state.facingMode =
          state.facingMode === "user" ? "environment" : "user";
        if (state.stream) await startWebcam();
      });

    document
      .getElementById("stop-video-btn")
      ?.addEventListener("click", stopAllStreams);

    document
      .getElementById("media-upload-input")
      ?.addEventListener("change", (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        stopAllStreams();
        showLiveAlert("");

        const canvas = document.getElementById("capture-canvas");
        const ctx = canvas.getContext("2d");

        if (file.type.startsWith("image/")) {
          const feedImg = $("annotated-feed");
          if (feedImg) feedImg.style.display = "none";
          const img = new Image();
          img.onload = async () => {
            const maxW = 720;
            const scale = img.width > maxW ? maxW / img.width : 1;
            canvas.width = Math.round(img.width * scale);
            canvas.height = Math.round(img.height * scale);
            ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
            await sendCanvasFrame(canvas, {
              force: true,
              forceDetect: true,
              mirror: false,
              returnFrame: true,
            });
            URL.revokeObjectURL(img.src);
          };
          img.src = URL.createObjectURL(file);
        } else if (file.type.startsWith("video/")) {
          const upVid = $("upload-video");
          const stopVidBtn = $("stop-video-btn");
          upVid.src = URL.createObjectURL(file);
          upVid.loop = true;
          upVid.onloadeddata = () => {
            upVid.style.display = "block";
            const overlayCanvas = $("overlay-canvas");
            if (overlayCanvas) overlayCanvas.style.display = "block";
            const feedImg = $("annotated-feed");
            if (feedImg) feedImg.style.display = "none";
            const placeholder = $("stage-placeholder");
            if (placeholder) placeholder.style.display = "none";
            upVid.play();
            if (stopVidBtn) stopVidBtn.style.display = "inline-flex";
            scheduleVideoElementLoop(upVid, false);
          };
        }
        e.target.value = "";
      });

    document
      .getElementById("reset-session-btn")
      ?.addEventListener("click", async () => {
        await fetch("/api/session/reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: state.sessionId }),
        });
        state.lastResult = null;
        state.latestPieB64 = null;
        state.latestLineB64 = null;
        clearOverlay();
        document.getElementById("live-pose-name").textContent = "Waiting...";
        document.getElementById("live-confidence").textContent = "\u2014";
        document.getElementById("live-avg-accuracy").textContent = "\u2014";
        document.getElementById("overview-session-frames").textContent = "0";
        document.getElementById("pa-accurate-count").textContent = "0";
        document.getElementById("pa-imperfect-count").textContent = "0";
        document.getElementById("pa-flawed-count").textContent = "0";
        document.getElementById("pa-pie-wrap").innerHTML =
          '<div class="empty-state" style="width:100%;">Analyze a yoga pose frame to generate the distribution chart.</div>';
        document.getElementById("pa-line-wrap").innerHTML =
          '<div class="empty-state" style="width:100%;">Analyze a yoga pose frame to generate the accuracy timeline.</div>';
        document.getElementById("pa-joint-tbody").innerHTML =
          '<tr><td colspan="5" style="text-align:center;color:var(--text-muted);padding:20px;">Session reset. Analyze a frame to view joint comparison.</td></tr>';
        renderGuidanceInto(document.getElementById("live-guidance-body"), null);
        window.YogamritApp?.onSessionReset?.();
      });
  }

  window.YogamritApp = {
    state,
    setActiveSection,
    escapeHtml,
    onGuideLoaded: (entries) => renderAsanaGuide(entries),
    focusGuidePose: (poseId) => renderAsanaGuide(state.guideEntries, poseId),
    onResultUpdated: (res) => updateModelAnalytics(res),
    onSessionReset: () => {
      document.getElementById("ma-confidence").textContent = "\u2014";
      document.getElementById("ma-avg-accuracy").textContent = "\u2014";
      document.getElementById("ma-frames").textContent = "0";
      const probWrap = document.getElementById("ma-prob-bars");
      if (probWrap) {
        probWrap.className = "empty-state";
        probWrap.textContent =
          "Run Live Asana Detection or upload an image with visible body landmarks to view real-time class probabilities.";
      }
      const countsTbody = document.getElementById("ma-counts-tbody");
      if (countsTbody) {
        countsTbody.innerHTML =
          '<tr><td colspan="3" style="text-align:center;color:var(--text-muted);padding:18px;">No frames processed in this session yet.</td></tr>';
      }
      document.getElementById("ma-pie-wrap").innerHTML =
        '<div class="empty-state" style="width:100%;">No pose distribution chart generated yet.</div>';
      document.getElementById("ma-line-wrap").innerHTML =
        '<div class="empty-state" style="width:100%;">No accuracy timeline generated yet.</div>';
    },
  };

  document.addEventListener("DOMContentLoaded", () => {
    initNavigation();
    initQRModal();
    initModelSelector();
    initLiveStudio();
    initAsanaGuideControls();
    initHealthAndOverview();
  });
})();
