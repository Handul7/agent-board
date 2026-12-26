// Desk follows the host roster even when a physical screen is asleep.
// Display preferences stay in this browser and never enter a board packet.
(() => {
  const root = $("#desk-page");
  const editor = $("#desk-editor");
  const edit = $("#desk-edit");
  const full = $("#desk-full");
  const scale = $(".desk-size input", root);
  const tasks = $(".desk-task select", root);
  const portraits = $(".desk-portraits", root);
  const waiting = $("#desk-waiting");
  const storageKey = "agent-board-desk";
  const units = {};
  const settings = {};
  const shown = {};
  let hiddenBoard;
  const idle = {name:"DOTS", state:"READY", title:"", source:""};
  const DEMO_KEYS = Object.keys(DESIGN_TASKS);
  const order = ["NEEDS YOU", "WORKING", "COMPLETE", "READY"];
  let mode = "focus";
  let active = selectedBoard;
  let data = latest;
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(storageKey)) || {}; } catch {}
  if (saved.mode === "home") mode = "home";
  if (Object.hasOwn(VARIANTS, saved.active)) active = saved.active;

  function save() {
    try { localStorage.setItem(storageKey, JSON.stringify({mode, active, settings})); } catch {}
  }

  for (const id of Object.keys(VARIANTS)) {
    const pref = saved.settings?.[id];
    const size = id === "round" ? 64 : 68;
    settings[id] = {
      size: Number.isInteger(pref?.size) && pref.size >= 45 && pref.size <= 71 ? pref.size : size,
      actor: BoardMotion.actors.includes(pref?.actor) ? pref.actor : "",
      badge: Number.isInteger(pref?.badge) && pref.badge > 0 ? pref.badge : 0,
    };
    const unit = $("#desk-device").content.firstElementChild.cloneNode(true);
    unit.classList.add(id);
    unit.addEventListener("click", () => openEditor(id));
    $(".desk-pair", root).append(unit);
    units[id] = unit;
  }

  for (const actor of ["", ...BoardMotion.actors]) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.actor = actor;
    button.title = actor ? actor.toUpperCase() : boardText("자동");
    if (actor) {
      const image = new Image();
      image.alt = button.title;
      image.src = "/" + actor + ".png";
      button.append(image);
    } else button.textContent = button.title;
    button.addEventListener("click", () => {
      settings[active].actor = actor;
      render();
      save();
    });
    portraits.append(button);
  }

  function roster(id) {
    const board = data?.boards[id];
    if (!board) return [];
    if (data.demo) {
      const examples = id === "square" ? ["working","attention","ready","complete"] : ["attention","working","ready","complete"];
      return examples.map(key => ({...DESIGN_TASKS[key], badge:DEMO_KEYS.indexOf(key) + 1}));
    }
    // An offline device's settings panel may use sample cards. Keep them out of Desk.
    if (!board.hasTasks) return [];
    return [...board.cards].sort((a,b) => order.indexOf(a.state) - order.indexOf(b.state));
  }

  function taskFor(id, cards, other) {
    const board = data?.boards[id];
    if (!cards.length) return idle;
    const pinned = cards.find(card => card.badge === settings[id].badge);
    if (pinned) return pinned;
    if (data.demo) return cards[0];
    if (board.view === "agent") {
      const selected = cards.find(card => card.badge === board.selected);
      if (selected) return selected;
    }
    // Each board assigns its own portraits. Break ties without demoting an alert.
    if (!other) return cards[0];
    const alternatives = cards.filter(card => card.badge !== other.badge);
    const first = alternatives[0];
    if (!first) return idle;
    return alternatives.find(card => card.state === first.state && card.name !== other.name) || first;
  }

  function setText(node, value) {
    if (node.textContent !== value) node.textContent = value;
  }

  function paint(id, other) {
    const unit = units[id];
    const board = data?.boards[id];
    const prefs = settings[id];
    const screen = $(".screen", unit);
    const focused = mode === "focus";
    const caption = $(".desk-caption", unit);
    const cards = roster(id);
    const counts = data?.demo ? DESIGN_OVERVIEWS[cards[0].state] : board?.overview || cards.reduce((result, card) => {
      result[STATES[card.state]]++;
      return result;
    }, {ready:0,working:0,attention:0,complete:0});
    // A pinned task never overrides the team totals on the overview.
    const priority = counts.attention ? "NEEDS YOU" : counts.working ? "WORKING" : "READY";
    const task = focused ? taskFor(id, cards, other)
      : cards.find(card => card.state === priority) || {...idle, state:priority};
    const actor = (focused && prefs.actor) || task.name.toLowerCase();
    const state = STATES[task.state] || "ready";
    const status = !data ? (hostUnavailable ? "Offline" : "…")
      : focused ? STATE_LABELS[task.state] : summaryLabel(state, counts[state], false);
    const title = state === "ready" && !(focused && prefs.badge === task.badge) ? "" : task.title;
    const connection = !board ? boardText(sessionExpired ? "세션 만료" : hostUnavailable ? "Mac 응답 없음" : "연결 확인 중")
      : data.demo ? "" : !board.method ? (board.paired ? boardText("오프라인") : statusOf(board)[0])
      : board.screen?.screenOn === false ? boardText("화면 꺼짐") : "";
    unit.dataset.active = String(active === id);
    unit.setAttribute("aria-expanded", String(active === id && !editor.hidden));
    unit.setAttribute("aria-label", [VARIANTS[id].name, actor.toUpperCase(), status, title, connection, boardText("화면 편집")].filter(Boolean).join(" · "));
    screen.classList.toggle("focused", focused);
    screen.dataset.state = data ? state : "offline";
    screen.style.setProperty("--face-width", prefs.size + "%");
    setText($(".summary-state", screen), status);
    setText($(".summary-name", screen), task.badge ? [actor.toUpperCase(), task.source].filter(Boolean).join(" / ") : "");
    const job = $(".summary-task", screen);
    setText(job, title);
    job.title = title;
    setText($(".summary-working", screen), data ? "Working " + counts.working : "");
    setText($(".summary-ready", screen), data ? "Ready " + counts.ready : "");
    setText($("b", caption), focused && data ? actor.toUpperCase() : VARIANTS[id].name);
    setText($(".desk-source", caption), focused ? task.source || "" : "");
    setText($(".desk-connection", caption), connection);
    const quota = paintUsage($(".screen-home", screen), id, focused && data && state === "ready" && !prefs.actor && !prefs.badge);
    if (quota) setText($("b", caption), VARIANTS[id].name);
    const canvas = $("canvas", screen);
    if (data) BoardPortraits.attach(canvas, actor, state, board.art?.[actor]);
    else canvas.motion = null;
    canvas.hidden = !data;
    return {badge:task.badge, name:actor.toUpperCase(), attention:task.state === "NEEDS YOU"};
  }

  // A pinned task or the one-board phone layout must never hide an approval.
  function showWaiting() {
    const ids = Object.keys(units);
    const onScreen = id => getComputedStyle(units[id]).display !== "none";
    const pending = new Set(), seen = new Set();
    let total = 0;
    for (const id of ids) {
      for (const card of roster(id)) if (card.state === "NEEDS YOU") pending.add(card.badge);
      if (data && !data.demo) total = Math.max(total, data.boards[id].overview?.attention || 0);
      if (shown[id]?.attention && onScreen(id)) seen.add(shown[id].badge);
    }
    const count = mode === "focus" && editor.hidden ? Math.max(total, pending.size) - seen.size : 0;
    hiddenBoard = ids.find(id => shown[id]?.attention && !onScreen(id) && !seen.has(shown[id].badge));
    waiting.hidden = count <= 0;
    waiting.disabled = !hiddenBoard && !data?.hub?.enabled;
    if (count > 0) setText(waiting, boardPhrase`확인 필요 ${count}건 더 있음`);
    for (const button of root.querySelectorAll("[data-device]"))
      button.classList.toggle("needs-you", button.dataset.device === hiddenBoard);
  }

  function editTask() {
    const prefs = settings[active];
    const cards = roster(active);
    const options = [new Option(boardText("작업 자동 선택"), "0")];
    for (const card of cards) {
      options.push(new Option(card.title || card.name, String(card.badge)));
    }
    const changed = options.length !== tasks.length || options.some((option, index) =>
      option.value !== tasks.options[index].value || option.text !== tasks.options[index].text);
    if (changed) tasks.replaceChildren(...options);
    tasks.value = cards.some(card => card.badge === prefs.badge) ? String(prefs.badge) : "0";
    tasks.disabled = !cards.length;
    for (const button of portraits.children) {
      button.setAttribute("aria-pressed", String(button.dataset.actor === prefs.actor));
    }
    setText($("h2", editor), VARIANTS[active].name);
    scale.value = prefs.size;
    setText($("output", editor), prefs.size + "%");
  }

  function render() {
    const owned = ownedBoards(data);
    if (!owned.includes(active)) active = owned[0];
    for (const id of Object.keys(units)) units[id].hidden = !owned.includes(id);
    $(".desk-switch", root).hidden = owned.length < 2;
    shown.square = paint("square");
    shown.round = paint("round", owned.includes("square") ? shown.square : undefined);
    root.classList.toggle("customizing", !editor.hidden);
    for (const button of root.querySelectorAll("[data-mode]"))
      button.setAttribute("aria-pressed", String(button.dataset.mode === mode));
    for (const button of root.querySelectorAll("[data-device]"))
      button.setAttribute("aria-pressed", String(button.dataset.device === active));
    edit.setAttribute("aria-expanded", String(!editor.hidden));
    if (!editor.hidden) editTask();
    showWaiting();
  }

  function openEditor(id) {
    active = id;
    mode = "focus";
    editor.hidden = false;
    render();
    save();
    root.scrollIntoView({block:"nearest"});
  }
  function closeEditor() {
    editor.hidden = true;
    render();
    edit.focus({preventScroll:true});
  }
  edit.addEventListener("click", () => editor.hidden ? openEditor(active) : closeEditor());
  $("#desk-close").addEventListener("click", closeEditor);
  $("#desk-settings").addEventListener("click", () => selectBoard(active));
  tasks.addEventListener("change", () => {
    settings[active].badge = Number(tasks.value);
    render();
    save();
  });
  scale.addEventListener("input", () => {
    settings[active].size = scale.valueAsNumber;
    $(".screen", units[active]).style.setProperty("--face-width", scale.value + "%");
    $("output", editor).textContent = scale.value + "%";
  });
  scale.addEventListener("change", save);
  for (const button of root.querySelectorAll("[data-mode], [data-device]")) {
    button.addEventListener("click", () => {
      if (button.dataset.mode) mode = button.dataset.mode;
      if (button.dataset.device) active = button.dataset.device;
      if (mode === "home") editor.hidden = true;
      render();
      save();
    });
  }

  waiting.addEventListener("click", () => {
    if (!hiddenBoard) { location.hash = "#agents"; return; }
    active = hiddenBoard;
    render();
    save();
  });
  new ResizeObserver(showWaiting).observe(root);

  // Keep a full-screen desk lit. Browsers drop the lock whenever the tab is hidden.
  let wakeLock = null;
  async function keepAwake() {
    if (wakeLock || document.hidden || !root.classList.contains("immersive")) return;
    try {
      const lock = await navigator.wakeLock?.request("screen");
      if (!lock) return;
      if (wakeLock || !root.classList.contains("immersive")) { lock.release(); return; }
      wakeLock = lock;
      lock.addEventListener("release", () => { if (wakeLock === lock) wakeLock = null; });
    } catch {}
  }
  document.addEventListener("visibilitychange", keepAwake);

  function immersive(enabled) {
    root.classList.toggle("immersive", enabled);
    for (const unit of Object.values(units)) unit.disabled = enabled;
    full.setAttribute("aria-pressed", String(enabled));
    full.title = boardText(enabled ? "전체 화면 종료" : "전체 화면");
    full.setAttribute("aria-label", full.title);
    if (enabled) keepAwake();
    else wakeLock?.release();
  }
  async function exit() {
    immersive(false);
    if (document.fullscreenElement === root) await document.exitFullscreen();
  }
  full.addEventListener("click", async () => {
    if (root.classList.contains("immersive")) return exit();
    editor.hidden = true;
    render();
    immersive(true);
    // Installed web apps and mobile Safari may only support the in-page fallback.
    try { await root.requestFullscreen?.(); } catch {}
  });
  document.addEventListener("fullscreenchange", () => immersive(document.fullscreenElement === root));
  document.addEventListener("keydown", event => {
    if (event.key !== "Escape" || root.hidden) return;
    if (root.classList.contains("immersive")) exit();
    else if (!editor.hidden) closeEditor();
  });
  window.addEventListener("hashchange", () => {
    if (root.classList.contains("immersive")) exit();
  });
  document.addEventListener("desk-status", event => {
    data = event.detail;
    render();
  });
  render();
})();

// A deterministic still scene, repainted only when the stage changes size.
(() => {
  function drawNight(canvas) {
    const width = Math.round(canvas.clientWidth / 2);
    const height = Math.round(canvas.clientHeight / 2);
    if (!width || !height || (canvas.width === width && canvas.height === height)) return;
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    let seed = 3241;
    function random() {
      seed = (seed * 16807) % 2147483647;
      return seed / 2147483647;
    }
    function block(x, y, w, h, color) {
      ctx.fillStyle = color;
      ctx.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h));
    }
    const beach = Math.round(height * .744);
    const sky = ctx.createLinearGradient(0, 0, 0, beach);
    for (const [stop, tone] of [[0,"#090d24"],[.35,"#1c2151"],[.66,"#544180"],[.87,"#a96594"],[1,"#ffac88"]]) {
      sky.addColorStop(stop, tone);
    }
    block(0, 0, width, beach, sky);
    const moonX = Math.round(width * .082);
    const moonY = Math.round(height * .206);
    const moonRadius = Math.round(Math.min(width * .034, height * .044));
    const halo = ctx.createRadialGradient(moonX,moonY,0,moonX,moonY,moonRadius*5);
    halo.addColorStop(0,"#ffdbbf23");
    halo.addColorStop(1,"#ffd3ff00");
    block(0, 0, width, beach, halo);
    for (let i=0; i<width*beach/240; i++) {
      const x = random() * width, y = random() * beach * .88;
      if (Math.hypot(x-moonX,y-moonY) < moonRadius*1.4) continue;
      const bright = random();
      block(x,y,1,1,bright>.8?"#fff4d6d9":bright>.46?"#cfc6ff96":"#9695d966");
      if (bright > .967) {
        block(x-1,y,3,1,"#ffeac090");
        block(x,y-1,1,3,"#ffeac090");
        block(x,y,1,1,"#fffbef");
      }
    }
    for (let x=-moonRadius;x<=moonRadius;x++) {
      for (let y=-moonRadius;y<=moonRadius;y++) {
        if (Math.hypot(x,y) <= moonRadius && Math.hypot(x-moonRadius*.45,y+moonRadius*.37)>moonRadius*.94)
          block(moonX+x,moonY+y,1,1,"#ffe6bb");
      }
    }
    for (let i=0;i<24;i++) {
      const x = random()*width, y = (random()*.35+.42)*beach;
      const span = Math.floor(12+random()*40);
      for (let p=0;p<7;p++) {
        block(x+(random()-.5)*span, y+random()*6, span*random()*.8+4, 1+random()*2, "#ed99b51a");
      }
      block(x-span*.4,y+8,span,1,"#ffb4c526");
    }
    const water = ctx.createLinearGradient(0,beach,0,height);
    water.addColorStop(0,"#a95f88");
    water.addColorStop(.18,"#493566");
    water.addColorStop(.48,"#20214a");
    water.addColorStop(1,"#0a0d23");
    block(0,beach,width,height-beach,water);
    for (let i=0; i<width*2; i++) {
      const y=random()*(height-beach);
      block(random()*width,beach+y,random()*12+1,1,random()>.48?"#ecabc218":"#0d0b2f50");
    }
    function pine(x,base,h,color) {
      const w = Math.ceil(h*.11);
      block(x,base-h,1,h,color);
      for (let step=2;step<h*.92;step++) {
        const spread = (.18 + .84*step/h)*w*(.47+((step*6/h)%1)*.7);
        const left = Math.round(spread*(random()*.5+.7));
        const right = Math.round(spread*(random()*.5+.7));
        block(x-left,base-h+step,left+right+1,1,color);
      }
    }
    function ridge(ys,base,color,trees) {
      let jitter = 0;
      for (let x=0; x<width; x++) {
        const at = x/width*(ys.length-1);
        const k = Math.floor(at);
        jitter = jitter*.88+(random()-.5)*2.2;
        const y = Math.round(height*(ys[k]+(ys[k+1]-ys[k])*(at-k))+jitter);
        const bottom = Math.round(base*height);
        if (y>=bottom) continue;
        block(x,y,1,bottom-y,color);
        if (trees && random()<.4) pine(x,y+2,3+Math.floor(trees*random()),color);
      }
    }
    ridge([.53,.61,.56,.63,.52,.59,.65,.56,.62,.54,.6,.48,.58],.744,"#563e78",0);
    ridge([.63,.55,.68,.61,.67,.64,.7,.66,.59,.665,.54],.744,"#342b5e",0);
    ridge([.61,.67,.72,.655,.7,.736,.68,.69,.73,.65,.6],.744,"#262347",5);
    for (let i=0; i<width/5; i++) {
      const x=Math.floor(random()*width);
      const y=beach-Math.ceil(random()*3);
      if (Math.sin(x*.18)+Math.sin(x*.082)<0) continue;
      block(x,y,random()>.8?2:1,1,random()>.46?"#ffd292":"#ff9275");
      block(x,beach+random()*7,1,1,"#ffb88870");
    }
    ridge([.66,.75,.84,.81,.87,.91,.85,.83,.815,.74,.64],.8,"#191938",9);
    ridge([.71,.85,.94,.98,1.06,1.1,.99,.93,.89,.84,.67],1.05,"#10132a",12);
    for (let i=0;i<width/2;i++) {
      const side = random()>.5 ? 1 : 0;
      const dist = random()**2*.245;
      const x = Math.round((side ? 1-dist : dist)*width);
      const h = Math.round((.02+random()*.37*(1-dist/.25))*height);
      const base = Math.round((.83+dist*.82+random()*.09)*height);
      pine(x,base,h,"#0d1025");
    }
    for (const [x,h] of [[.017,.52],[.052,.37],[.104,.26],[.91,.34],[.974,.49],[.991,.41]]) {
      pine(Math.floor(width*x),Math.floor(height*.91),Math.floor(height*h),"#080b1d");
    }
    const shade = ctx.createLinearGradient(0,height*.69,0,height);
    shade.addColorStop(0,"#080b1d00");
    shade.addColorStop(.7,"#070b1b94");
    shade.addColorStop(1,"#060916eb");
    block(0,Math.round(height*.69),width,height,shade);
  }
  const skyCanvas = document.querySelector(".night-sky");
  new ResizeObserver(() => drawNight(skyCanvas)).observe(skyCanvas);
  drawNight(skyCanvas);
})();
