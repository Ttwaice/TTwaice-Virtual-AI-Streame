(() => {
  "use strict";
  // ?mute=1  — переглядати без звуку (щоб не дублювати звук, коли OBS теж відкритий)
  // ?debug=1 — панель тесту: емоції та повзунок рота
  const params = new URLSearchParams(location.search);
  let MUTED = params.get("mute") === "1";
  const DEBUG = params.get("debug") === "1";
  const PREVIEW = params.get("preview") === "1";   // вікно програми: не рахуємо його як відкритий OBS

  const root = document.getElementById("avatar");
  const hint = document.getElementById("sound-hint");

  let skinName = "placeholder";
  let avatar = null;                       // {setMouth, setBlink, setMood, moods}; скіни: placeholder | layers | frames
  let thinking = false, forcedMood = null, moodTimer = null;
  let talking = false, level = 0, debugOpen = null;
  let audioCtx = null, analyser = null, analyserBuf = null, outGain = null;

  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

  // ---------- настрій ----------
  function applyMood() {
    if (avatar) avatar.setMood(forcedMood || (thinking ? "thinking" : "idle"));
  }
  function releaseMoodSoon() {
    clearTimeout(moodTimer);
    moodTimer = setTimeout(() => { forcedMood = null; applyMood(); }, 1500);
  }

  // ---------- аватар-заглушка (малюється кодом) ----------
  function buildPlaceholder() {
    root.style.setProperty("--ar", "2 / 3");
    root.innerHTML = `
      <svg viewBox="0 0 400 600" xmlns="http://www.w3.org/2000/svg">
        <ellipse cx="200" cy="545" rx="135" ry="120" fill="#6c5ce7"/>
        <circle cx="200" cy="270" r="140" fill="#ffd9b3"/>
        <g id="eyes" style="transform-box:fill-box;transform-origin:center">
          <ellipse cx="150" cy="250" rx="16" ry="22" fill="#2d2d2d"/>
          <ellipse cx="250" cy="250" rx="16" ry="22" fill="#2d2d2d"/>
        </g>
        <g id="eyes-happy" opacity="0" fill="none" stroke="#2d2d2d" stroke-width="8" stroke-linecap="round">
          <path d="M130 258 Q150 228 170 258"/><path d="M230 258 Q250 228 270 258"/>
        </g>
        <circle id="cheeks-l" cx="112" cy="305" r="20" fill="#ff7675" opacity="0"/>
        <circle id="cheeks-r" cx="288" cy="305" r="20" fill="#ff7675" opacity="0"/>
        <ellipse id="mouth" cx="200" cy="340" rx="22" ry="4" fill="#8b2c2c"/>
        <g id="thought" opacity="0" fill="#fff" stroke="#999" stroke-width="3">
          <circle cx="318" cy="150" r="9"/><circle cx="338" cy="122" r="14"/>
          <ellipse cx="372" cy="80" rx="26" ry="20"/>
        </g>
        <text x="200" y="592" text-anchor="middle" font-family="sans-serif" font-size="14" fill="#fff9">ЗАГЛУШКА — замініть скіном</text>
      </svg>`;
    const q = (id) => root.querySelector("#" + id);
    const eyes = q("eyes"), eyesHappy = q("eyes-happy"), mouth = q("mouth");
    let blink = false, look = 0;
    const renderEyes = () => {
      eyes.style.transform = `translateY(${look}px) scaleY(${blink ? 0.1 : 1})`;
    };
    return {
      moods: ["idle", "happy", "thinking"],
      setMouth(open) {
        mouth.setAttribute("ry", 4 + open * 34);
        mouth.setAttribute("rx", 22 - open * 5);
      },
      setBlink(b) { if (b !== blink) { blink = b; renderEyes(); } },
      setMood(m) {
        const happy = m === "happy";
        eyes.style.display = happy ? "none" : "";
        eyesHappy.setAttribute("opacity", happy ? 1 : 0);
        q("cheeks-l").setAttribute("opacity", happy ? 0.7 : 0);
        q("cheeks-r").setAttribute("opacity", happy ? 0.7 : 0);
        q("thought").setAttribute("opacity", m === "thinking" ? 1 : 0);
        look = m === "thinking" ? -12 : 0;
        renderEyes();
      },
    };
  }

  // ---------- аватар із шарів дизайнера (PNG однакового розміру) ----------
  function buildLayers(skin) {
    root.style.setProperty("--ar", `${skin.width} / ${skin.height}`);
    const base = `/skins/${skinName}/`;
    const mk = () => {
      const img = new Image();
      img.className = "layer";
      img.style.visibility = "hidden";
      root.appendChild(img);
      return img;
    };
    const set = (img, file) => {
      if (!file) { img.style.visibility = "hidden"; return; }
      img.onerror = () => console.warn("Не знайдено шар:", base + file);
      img.src = base + file;
      img.style.visibility = "visible";
    };
    const body = mk(), eyes = mk(), mouth = mk(), overlay = mk();   // порядок = z-order
    const emotions = skin.emotions || {};
    const mouths = skin.mouth || [];

    // прелоад усіх картинок, щоб не було миготіння
    [skin.body, skin.eyes && skin.eyes.open, skin.eyes && skin.eyes.closed, ...mouths,
     ...Object.values(emotions).flatMap((e) => Object.values(e))]
      .filter(Boolean).forEach((f) => { new Image().src = base + f; });

    let mood = "idle", blink = false, mouthIdx = -1;
    const emo = () => emotions[mood] || {};
    const render = () => {
      const e = emo(), d = skin.eyes || {};
      set(eyes, blink ? (e.eyes_closed || d.closed) : (e.eyes_open || d.open));
      set(overlay, e.overlay);
    };
    set(body, skin.body);
    render();
    return {
      moods: ["idle", ...Object.keys(emotions).filter((k) => k !== "idle")],
      setMouth(open) {
        if (!mouths.length) return;
        const idx = Math.min(mouths.length - 1, Math.floor(open * mouths.length));
        if (idx !== mouthIdx) { mouthIdx = idx; set(mouth, mouths[idx]); }
      },
      setBlink(b) { if (b !== blink) { blink = b; render(); } },
      setMood(m) { mood = m; render(); },
    };
  }

  // ---------- аватар із готових кадрів (type: "frames") ----------
  // Кожна емоція — це цілі кадри: рот закритий/відкритий, і (необов'язково) такі самі кадри із закритими очима для моргання.
  // skin.json: { "type": "frames", "width", "height", "default": "neutral", "aliases": {"idle": "neutral"},
  //              "emotions": { "neutral": { "closed": "..png", "open": "..png", "closed_blink": "..png", "open_blink": "..png" } } }
  function buildFrames(skin) {
    root.style.setProperty("--ar", `${skin.width} / ${skin.height}`);
    const base = `/skins/${skinName}/`;
    const emotions = skin.emotions || {};
    const aliases = skin.aliases || {};
    const fallbackEmotion = emotions[skin.default] ? skin.default : Object.keys(emotions)[0];
    const canvas = document.createElement("canvas");
    canvas.className = "layer";
    canvas.width = skin.width;
    canvas.height = skin.height;
    root.appendChild(canvas);
    const ctx = canvas.getContext("2d");

    // Усі кадри заздалегідь розпаковуємо в пам'ять (ImageBitmap), щоб зміна емоції чи моргання не гальмувала.
    const frames = {};                          // файл -> ImageBitmap | HTMLImageElement
    const loadFrame = async (file) => {
      try {
        const blob = await (await fetch(base + file)).blob();
        frames[file] = window.createImageBitmap ? await createImageBitmap(blob) : await new Promise((ok, fail) => {
          const img = new Image();
          img.onload = () => ok(img);
          img.onerror = fail;
          img.src = URL.createObjectURL(blob);
        });
        render();
      } catch (err) {
        console.warn("Не вдалося завантажити кадр:", base + file, err);
      }
    };
    const order = [fallbackEmotion, ...Object.keys(emotions).filter((k) => k !== fallbackEmotion)];
    order.forEach((name) => Object.values(emotions[name] || {}).forEach((f) => loadFrame(f)));

    let mood = "idle", mouthOpen = false, blink = false, drawn = null;
    const resolve = (m) => {
      if (emotions[m]) return m;
      if (emotions[aliases[m]]) return aliases[m];
      return fallbackEmotion;
    };
    const pick = () => {
      const e = emotions[resolve(mood)] || {};
      const state = mouthOpen ? "open" : "closed";
      return (blink && e[state + "_blink"]) || e[state] || e.closed;
    };
    function render() {
      const file = pick();
      const img = file && frames[file];
      if (!img || file === drawn) return;       // ще вантажиться — лишається попередній кадр
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      drawn = file;
    }
    return {
      moods: ["idle", ...Object.keys(emotions)],
      setMouth(open) {                          // гістерезис, щоб рот не «тремтів» на межі
        const next = mouthOpen ? open > 0.14 : open > 0.28;
        if (next !== mouthOpen) { mouthOpen = next; render(); }
      },
      setBlink(b) { if (b !== blink) { blink = b; render(); } },
      setMood(m) { if (m !== mood) { mood = m; render(); } },
    };
  }

  // ---------- головний цикл анімації ----------
  let nextBlink = 2500, blinkUntil = 0;
  function frame(t) {
    let open = 0;
    if (talking && analyser) {
      analyser.getByteTimeDomainData(analyserBuf);
      let sum = 0;
      for (const v of analyserBuf) { const x = (v - 128) / 128; sum += x * x; }
      level = level * 0.5 + Math.sqrt(sum / analyserBuf.length) * 0.5;
      open = clamp((level - 0.015) * 7, 0, 1);
    } else {
      level *= 0.7;
    }
    if (debugOpen !== null) open = debugOpen;

    if (avatar) {
      avatar.setMouth(open);
      if (t > nextBlink) { blinkUntil = t + 130; nextBlink = t + 2000 + Math.random() * 4000; }
      avatar.setBlink(t < blinkUntil);
      const breathe = Math.sin(t / 1700);                 // «дихання»
      root.style.transform =
        `translateY(${breathe * 5 - open * 4}px) scale(${1 + breathe * 0.004})`;
    }
    requestAnimationFrame(frame);
  }

  // ---------- звук ----------
  function ensureAudio() {
    if (audioCtx) return;
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 1024;
    analyserBuf = new Uint8Array(analyser.fftSize);
    const out = audioCtx.createGain();
    out.gain.value = MUTED ? 0 : 1;
    outGain = out;
    analyser.connect(out);
    out.connect(audioCtx.destination);
  }

  async function playSpeech(m) {
    ensureAudio();
    thinking = false;                       // говоримо — вже не «думаємо»
    clearTimeout(moodTimer);
    forcedMood = m.emotion || null;
    applyMood();

    const a = new Audio(m.url);
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      talking = false;
      releaseMoodSoon();
      fetch(`/done?id=${m.id}`).catch(() => {});
    };
    a.addEventListener("ended", finish);
    a.addEventListener("error", finish);
    try {
      audioCtx.createMediaElementSource(a).connect(analyser);
      audioCtx.resume().catch(() => {});
      await a.play();
      talking = true;
      if (audioCtx.state !== "running") hint.style.display = "block";
    } catch (err) {
      console.warn("Не вдалося відтворити звук:", err);
      hint.style.display = "block";
      finish();
    }
  }
  // вікно програми вмикає й вимикає звук на льоту (наприклад, коли відкрито OBS)
  window.addEventListener("message", (e) => {
    if (e.origin !== location.origin || !e.data || typeof e.data.mute !== "boolean") return;
    MUTED = e.data.mute;
    if (outGain) outGain.gain.value = MUTED ? 0 : 1;
  });
  hint.addEventListener("click", () => {
    ensureAudio();
    audioCtx.resume().then(() => { hint.style.display = "none"; });
  });

  // ---------- панель тесту (?debug=1) ----------
  function buildDebug() {
    const p = document.createElement("div");
    p.style.cssText = "position:fixed;left:8px;bottom:8px;background:#000b;color:#fff;" +
      "font:13px sans-serif;padding:8px;border-radius:8px;z-index:9;max-width:260px";
    p.innerHTML = "<div style='margin-bottom:6px'>Тест аватара</div>";
    const row = document.createElement("div");
    row.style.cssText = "display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px";
    [...avatar.moods, "авто"].forEach((name) => {
      const b = document.createElement("button");
      b.textContent = name;
      b.onclick = () => {
        clearTimeout(moodTimer);
        forcedMood = name === "авто" ? null : name;
        applyMood();
      };
      row.appendChild(b);
    });
    const slider = document.createElement("input");
    slider.type = "range"; slider.min = 0; slider.max = 100; slider.value = 0;
    slider.oninput = () => { debugOpen = slider.value / 100; };
    const auto = document.createElement("button");
    auto.textContent = "рот: авто";
    auto.onclick = () => { debugOpen = null; slider.value = 0; };
    p.append(row, "Рот: ", slider, auto);
    document.body.appendChild(p);
  }

  // ---------- фон-сцена (необов'язково) ----------
  // cfg.background = {"image": "backgrounds/room.jpg", "avatar": {"left": 26.9, "top": 21.0, "width": 44.4}}
  // Усі числа — відсотки від сцени 16:9. Висота аватара випливає з його пропорцій; що виходить за низ сцени, обрізається.
  function applyBackground(bg) {
    if (!bg || !bg.image) return;
    const stage = document.getElementById("stage");
    const a = bg.avatar || {};
    const num = (v, d) => (typeof v === "number" && isFinite(v) ? v : d);
    stage.style.setProperty("--bg", `url("/${String(bg.image).replace(/^\/+/, "")}")`);
    stage.style.setProperty("--ax", `${num(a.left, 25)}%`);
    stage.style.setProperty("--ay", `${num(a.top, 20)}%`);
    stage.style.setProperty("--aw", `${num(a.width, 45)}%`);
    stage.classList.add("scene");
  }

  // ---------- старт ----------
  async function init() {
    const cfg = await (await fetch("/api/config")).json();
    skinName = cfg.skin;
    applyBackground(cfg.background);
    const skin = await (await fetch(`/skins/${skinName}/skin.json`)).json();
    avatar = skin.type === "frames" ? buildFrames(skin)
           : skin.type === "layers" ? buildLayers(skin) : buildPlaceholder();
    applyMood();
    if (DEBUG) buildDebug();
    requestAnimationFrame(frame);

    const es = new EventSource(PREVIEW ? "/events?preview=1" : "/events");     // сам перепідключається при обриві
    es.onmessage = (ev) => {
      const m = JSON.parse(ev.data);
      if (m.type === "speak") playSpeech(m);
      else if (m.type === "state") { thinking = m.state === "thinking"; applyMood(); }
      else if (m.type === "reload") location.reload();      // змінили скін у програмі
    };
  }
  init().catch((e) => console.error("Помилка ініціалізації аватара:", e));
})();
