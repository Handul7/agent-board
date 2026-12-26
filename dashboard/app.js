const $ = (selector, root = document) => root.querySelector(selector);
const VARIANTS = {
  square: {name: boardText("사각형 보드"), device: "AMOLED · 480×480", defaults: {face:[240,227,20],name:[240,67,4],title:[240,423,75],status:[240,387,4]}},
  round: {name: boardText("원형 보드"), device: "1.75C · AMOLED 466×466", defaults: {face:[240,227,20],name:[240,67,4],title:[240,423,75],status:[240,387,4]}}
};
const SIZES = {face:[4,21],name:[2,7],title:[45,110],status:[2,7]};
const DEFAULT_BUTTONS = {userShort:"next",userLong:"wifi",bootShort:"previous",bootLong:"connection",powerShort:"rotate"};
const BUTTONS = Object.keys(DEFAULT_BUTTONS);
const DEFAULT_TOUCH = {tap:"none",doubleTap:"connection",hold:"usage",up:"alerts",down:"home",left:"next",right:"previous",tapLeft:"previous",tapRight:"next"};
const TOUCH_DEAD_ZONE_PERCENT = 4;
const TOUCH_LABELS = {tapLeft:boardText("왼쪽 터치"),tapRight:boardText("오른쪽 터치"),doubleTap:boardText("두 번 터치"),hold:boardText("길게 누르기"),up:boardText("위로 스와이프"),down:boardText("아래로 스와이프"),left:boardText("왼쪽으로 스와이프"),right:boardText("오른쪽으로 스와이프")};
const ACTIONS = {none:boardText("동작 없음"),next:boardText("다음 채팅"),previous:boardText("이전 채팅"),wifi:boardText("Wi-Fi 설정 화면"),first:boardText("첫 채팅"),
  connection:boardText("연결 상태 화면"),pair:boardText("블루투스 페어링"),home:boardText("전체 현황"),alerts:boardText("최근 알림"),usage:boardText("남은 사용량")};
const DEFAULT_POWER = {mode:"on",brightness:55,on:480,off:1380,idle:120};
const BLE_SERVICE = "87347a44-f791-4c5b-8d8c-45366063c2a9";
const BLE_INFO = "dd5db409-456d-4c51-ba0d-7767606a9867";
const BLE_WIFI = "a32f5a7f-f210-483d-85b8-383154f89f18";
const BLE_WIFI_SCAN = "a32f5a7f-f210-483d-85b8-383154f89f19";
function boardBluetoothFilters(board, deviceName) {
  const fallback = board === "round" ? "Agent Board Round" : "Agent Board Square";
  return [...new Set([deviceName, fallback].filter(Boolean))]
    .map(name => ({name, services:[BLE_SERVICE]}));
}
const KEY_LABELS = {
  square: [boardText("GPIO18 짧게"),boardText("GPIO18 길게"),boardText("BOOT 짧게"),boardText("BOOT 길게"),boardText("PWR 짧게")],
  round: [null,null,boardText("BOOT 짧게"),boardText("BOOT 길게"),boardText("PWR 짧게")]
};
const STATES = {"READY":"ready","WORKING":"working","NEEDS YOU":"attention","COMPLETE":"complete","OFFLINE":"offline"};
const STATE_LABELS = {"READY":"Ready","WORKING":"Working","NEEDS YOU":"Check","COMPLETE":"Done","OFFLINE":"Offline"};
const DESIGN_OVERVIEWS = {
  "READY": {attention:0,working:0,ready:4,complete:0},
  "WORKING": {attention:0,working:2,ready:1,complete:0},
  "NEEDS YOU": {attention:1,working:2,ready:1,complete:0},
  "COMPLETE": {attention:0,working:0,ready:3,complete:1}
};
const DESIGN_TASKS = {
  working:{name:"RODI", source:"Codex", title:boardText("영상 이미지 정리"), state:"WORKING"},
  attention:{name:"ANNE", source:"OpenClaw", title:boardText("보고서 발송"), state:"NEEDS YOU"},
  complete:{name:"JARVIS", source:"Codex", title:boardText("문서 정리"), state:"COMPLETE"},
  ready:{name:"DOTS", source:"Codex", title:"", state:"READY"}
};
// view: "idle" for the clock, "usage" for the quota, or empty for the character.
function paintUsage(home, id, view) {
  const tools = latest?.usage || [];
  const usage = $(".summary-usage", home);
  usage.hidden = !view || (view === "usage" && !tools.length);
  home.classList.toggle("shows-usage", !usage.hidden);
  home.classList.toggle("shows-idle", view === "idle");
  if (!usage.hidden) usage.replaceChildren(view === "idle" ? boardIdle(tools, id === "round", latest?.weather || "")
    : boardUsage(tools, id === "round"));
  return !usage.hidden;
}
function summaryLabel(state, count, focused) {
  if (state === "ready") return focused ? "Ready" : "All ready";
  if (state === "complete") return "Done";
  const label = state === "attention" ? "Check" : "Working";
  return focused && count <= 1 ? label : `${label} ${count}`;
}
const DESIGN_ALERTS = [
  {kind:"attention",title:boardText("보고서 발송"),age:"3 min ago"},
  {kind:"complete",title:boardText("문서 정리"),age:"12 min ago"}
];
const BOARD_ALERT_LABELS = {attention:STATE_LABELS["NEEDS YOU"],complete:STATE_LABELS.COMPLETE,failed:"Failed"};
const PREVIEW_CONTROLS = {previewMode:"[data-preview-mode]", previewPage:"[data-preview-page]", previewState:"[data-preview-state]"};
const PREVIEW_PANELS = {
  connection:["Connection",""],
  wifi:["Wi-Fi setup","Wi-Fi setup is open on the board."],
  pairing:["Bluetooth pairing","Check the code on the board."]
};
const PANEL_ACTION = {connection:"connection", wifi:"wifi", pair:"pairing"};
const ALERT_HOME_HINTS = {
  doubleTap:"Double tap", hold:"Hold", up:"Swipe up", down:"Swipe down", left:"Swipe left",
  right:"Swipe right", tapLeft:"Tap left", tapRight:"Tap right"
};
const EMPTY_CARDS = [
  {badge:1,name:"RODI",state:"WORKING",title:boardText("ESP32 보드 연결 점검")},
  {badge:2,name:"JARVIS",state:"NEEDS YOU",title:boardText("확인이 필요한 작업")},
  {badge:3,name:"DOTS",state:"READY",title:boardText("외부 Wi-Fi 연결 준비")}
];
const exact = (layoutA, layoutB) => Object.keys(SIZES).every(key =>
  layoutA[key].every((value, index) => value === layoutB[key][index]));
const clone = layout => JSON.parse(JSON.stringify(layout));
const timeFormat = new Intl.DateTimeFormat(boardLocale, {timeStyle:"medium"});
const seenAt = value => value ? timeFormat.format(new Date(value * 1000)) : boardText("기록 없음");
const lastResponseFormat = new Intl.DateTimeFormat(boardLocale, {dateStyle:"medium", timeStyle:"short"});
const lastResponse = value => value ? lastResponseFormat.format(new Date(value * 1000)) : boardText("기록 없음");
const timeAgo = value => {
  if (!(value > 0)) return "";
  const minutes = Math.max(0, Math.floor(((latest?.now || Date.now() / 1000) - value) / 60));
  if (!minutes) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} h ago`;
  return `${Math.floor(minutes / 1440)} d ago`;
};
const methodLabel = method => method === "ble" ? "Bluetooth LE" : method === "wifi" ? "Wi-Fi · Funnel" : method === "usb" ? "USB" : "";
const minutes = value => value ? Number(value.slice(0, 2))*60 + Number(value.slice(3)) : null;
const asTime = value => value === null ? "" :
  [Math.floor(value / 60), value % 60].map(number => String(number).padStart(2, "0")).join(":");
let latest;
let updating = false;
let hostUnavailable = false;
let messageTimer;

function notice(text) {
  const banner = $("#notice");
  banner.hidden = false;
  banner.textContent = text;
  clearTimeout(messageTimer);
  messageTimer = setTimeout(() => { banner.hidden = true; }, 4500);
}
function statusOf(data) {
  if (hostUnavailable) return [boardText("연결 확인 불가"), "waiting"];
  if (data.method) return [boardText("연결됨"), "live"];
  return data.lastSeen || data.lastMethod ? [boardText("오프라인"), "offline"] : [boardText("연결 대기"), "waiting"];
}

function uptimeLabel(seconds) {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return boardPhrase`${minutes}분`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return boardPhrase`${hours}시간 ${minutes % 60}분`;
  return boardPhrase`${Math.floor(hours / 24)}일 ${hours % 24}시간`;
}

class BoardView {
  constructor(id, config) {
    this.id = id;
    this.config = config;
    this.part = "face";
    this.previewBadge = null;
    this.previewMode = "live";
    this.previewPage = "focus";
    this.previewUsage = false;
    this.previewState = "READY";
    this.activeEditor = null;
    this.saved = clone(config.defaults);
    this.draft = clone(this.saved);
    this.liveLayout = clone(this.saved);
    this.savedButtons = {...DEFAULT_BUTTONS};
    this.draftButtons = {...DEFAULT_BUTTONS};
    this.savedTouch = {...DEFAULT_TOUCH};
    this.draftTouch = {...DEFAULT_TOUCH};
    this.savedPower = {...DEFAULT_POWER};
    this.draftPower = {...DEFAULT_POWER};
    this.data = {cards:EMPTY_CARDS, example:true};
    this.root = $("#board-template").content.firstElementChild.cloneNode(true);
    this.root.classList.add(id);
    this.liveBle = new BoardBleLive(id, message => {
      this.bleLiveMessage = message;
      this.paintPower();
    }, () => this.data.name);
    $(".ble-live-connect", this.root).addEventListener("click", () => this.liveBle.start());
    $(".ble-live-stop", this.root).addEventListener("click", () => this.liveBle.stop());
    this.workArea = $(".settings-workspace", this.root);
    $(".close-layout", this.root).addEventListener("click", () => {
      this.openSettings(null);
      this.settingToggles.layout.focus();
    });
    $(".setup-wifi", this.root).addEventListener("click", () => this.openSettings("wifi", true));
    $(".setup-ble", this.root).addEventListener("click", () => this.openSettings("ble", true));
    $(".copy-summary", this.root).addEventListener("click", () => this.copySummary());
    this.firmwareFile = $(".firmware-file", this.root);
    this.firmwareFile.addEventListener("change", () => { this.firmwareMessage = ""; this.paintFirmware(); });
    $(".firmware-send", this.root).addEventListener("click", () => this.sendFirmware());
    $(".firmware-clear", this.root).addEventListener("click", () => this.clearFirmware());
    $(".edit-gestures", this.root).addEventListener("click", () => this.openSettings("touch", true));
    $(".try-gestures", this.root).addEventListener("click", () => {
      this.resetPreviewInput();
      this.previewMode = "design";
      this.previewPage = "home";
      this.gestureResult = boardText("화면을 누르거나 밀어 보세요. 인식한 동작이 여기에 표시돼요.");
      this.paint();
      $("[data-preview-mode=design]", this.root).focus({preventScroll:true});
      $(".stage", this.root).scrollIntoView({block:"nearest"});
    });
    $("h2", this.root).textContent = config.name;
    $(".device", this.root).textContent = config.device;
    this.screen = $(".screen", this.root);
    this.editors = {layout: $(".layout-editor", this.root), buttons: $(".button-editor", this.root),
      touch: $(".touch-editor", this.root), power: $(".power-editor", this.root),
      wifi: $(".wifi-editor", this.root), ble: $(".ble-editor", this.root),
      rotation: $(".rotation-editor", this.root), art: $(".art-editor", this.root)};
    this.settingToggles = Object.fromEntries(Object.keys(this.editors).map(key => {
      const panel = this.editors[key];
      const toggle = $("[data-settings=" + key + "]", this.root);
      panel.id = this.id + "-" + key + "-settings";
      toggle.setAttribute("aria-controls", panel.id);
      toggle.addEventListener("click", () => this.openSettings(this.activeEditor === key ? null : key, true));
      return [key, toggle];
    }));
    this.artSlot = $(".art-character", this.root);
    this.artFile = $(".art-file", this.root);
    this.artSave = $(".art-save", this.root);
    this.artReset = $(".art-reset", this.root);
    this.artUndo = $(".art-undo", this.root);
    this.artCanvas = $(".art-preview", this.root);
    for (const actor of BoardMotion.actors) this.artSlot.add(new Option(actor.toUpperCase(), actor));
    this.artSlot.addEventListener("change", () => {
      this.artDraft = null;
      this.artFile.value = "";
      this.artMessage = "";
      this.paintArt();
    });
    this.artFile.addEventListener("change", () => this.previewPortrait());
    this.artSave.addEventListener("click", () => this.savePortrait(this.artDraft?.pixels));
    this.artReset.addEventListener("click", () => this.savePortrait(null));
    this.artUndo.addEventListener("click", () => this.savePortrait(null, true));
    this.rotationField = $(".rotation-angle", this.root);
    this.rotationSave = $(".rotation-save", this.root);
    this.rotationField.addEventListener("change", () => this.paint());
    this.rotationSave.addEventListener("click", () => this.saveRotation());
    this.wifiForm = $(".wifi-form", this.root);
    this.wifiNetworks = [];
    this.wifiManual = false;
    this.wifiFields = $(".wifi-fields", this.wifiForm);
    this.wifiFields.id = this.id + "-wifi-fields";
    this.wifiManualToggle = $(".wifi-manual-toggle", this.wifiForm);
    this.wifiManualToggle.setAttribute("aria-controls", this.wifiFields.id);
    this.wifiManualToggle.addEventListener("click", () => {
      this.wifiManual = !this.wifiManual;
      if (!this.wifiManual) this.wifiPassword.value = "";
      this.paintWifi();
      if (this.wifiManual) this.wifiName.focus();
    });
    this.wifiPicker = $(".wifi-networks", this.wifiForm);
    this.wifiName = $(".wifi-name", this.wifiForm);
    this.wifiPassword = $(".wifi-password", this.wifiForm);
    this.wifiPicker.addEventListener("change", () => {
      this.wifiPassword.value = "";
      this.wifiResult = "";
      this.paintWifi();
    });
    $(".wifi-scan", this.wifiForm).addEventListener("click", () => this.scanWifi());
    $(".wifi-boot", this.wifiForm).append($(".button-map", this.root).cloneNode(true));
    this.wifiForm.addEventListener("submit", event => {
      event.preventDefault();
      this.saveWifi();
    });
    this.keyStatus = $(".button-state", this.root);
    this.keySend = $(".key-send", this.root);
    this.keyUndo = $(".key-undo", this.root);
    $(".key-hint", this.root).textContent = id === "square"
      ? boardText("GPIO18은 +/KEY, BOOT는 − 버튼이에요. 길게 누르기는 약 1.4초입니다.")
      : boardText("충전기에 연결한 보드에서 화면을 깨우고 오른쪽 아래 BOOT를 약 1.4초 누르면 Wi-Fi 설정이 열려요.");
    this.keyFields = Object.fromEntries(BUTTONS.flatMap((slot, index) => {
      const label = KEY_LABELS[id][index];
      if (!label) return [];
      return [[slot, this.actionField(".button-editor .key-settings", label, value => {
        this.draftButtons[slot] = value;
        this.paintButtons();
      })]];
    }));
    this.touchFields = Object.entries(TOUCH_LABELS).map(([slot, label]) => this.actionField(".touch-settings", label, value => {
      this.draftTouch[slot] = value;
      this.paintTouch();
    }));
    this.guideActions = Object.entries(TOUCH_LABELS).map(([slot, label]) => {
      const row = document.createElement("div");
      const gesture = document.createElement("dt");
      gesture.textContent = label;
      const action = document.createElement("dd");
      row.append(gesture, action);
      $(".guide-mapping", this.root).append(row);
      return [slot, action];
    });
    $(".touch-reset", this.root).addEventListener("click", () => { this.draftTouch = {...DEFAULT_TOUCH}; this.paintTouch(); });
    $(".touch-undo", this.root).addEventListener("click", () => { this.draftTouch = {...this.savedTouch}; this.paintTouch(); });
    $(".touch-send", this.root).addEventListener("click", () => this.sendTouch());
    this.controls = [$(".x", this.root), $(".y", this.root), $(".size", this.root)];
    this.outputs = [$(".x-value", this.root), $(".y-value", this.root), $(".size-value", this.root)];
    for (const button of this.root.querySelectorAll("[data-tab]")) {
      button.addEventListener("click", () => { this.part = button.dataset.tab; this.paint(); });
    }
    this.controls.forEach((control, index) => control.addEventListener("input", () => {
      this.draft[this.part][index] = Number(control.value);
      this.paint();
    }));
    for (const part of this.root.querySelectorAll("[data-part]")) {
      part.addEventListener("pointerdown", event => this.startDrag(event, part));
      part.addEventListener("pointermove", event => this.drag(event));
      const done = () => { this.dragStart = null; };
      part.addEventListener("pointerup", done);
      part.addEventListener("pointercancel", done);
      part.addEventListener("click", () => {
        if (this.activeEditor === "layout") { this.part = part.dataset.part; this.paint(); }
      });
    }
    this.screen.addEventListener("pointerdown", event => {
      if (!event.isPrimary || event.button !== 0 || this.previewMode !== "design" ||
          this.screen.classList.contains("editing") || this.activeEditor === "rotation") return;
      const start = {id:event.pointerId, x:event.clientX, y:event.clientY, moved:false, held:false};
      this.swipeStart = start;
      start.holdTimer = setTimeout(() => {
        if (this.swipeStart !== start || start.moved) return;
        start.held = true;
        this.previewGesture("hold");
      }, 800);
      this.screen.setPointerCapture(event.pointerId);
    });
    this.screen.addEventListener("contextmenu", event => {
      if (this.previewMode === "design" && !this.screen.classList.contains("editing")) event.preventDefault();
    });
    this.screen.addEventListener("pointermove", event => {
      const start = this.swipeStart;
      if (start?.id !== event.pointerId) return;
      const jitter = this.screen.clientWidth * 24 / (this.id === "round" ? 466 : 480);
      if (Math.max(Math.abs(event.clientX - start.x), Math.abs(event.clientY - start.y)) >= jitter)
        start.moved = true;
    });
    this.screen.addEventListener("pointerup", event => {
      const start = this.swipeStart;
      if (start?.id !== event.pointerId) return;
      this.swipeStart = null;
      clearTimeout(start.holdTimer);
      if (start.held) return;
      const dx = event.clientX - start.x;
      const dy = event.clientY - start.y;
      const scale = this.screen.clientWidth / (this.id === "round" ? 466 : 480);
      if (Math.abs(dy) >= 36 * scale && Math.abs(dy) > Math.abs(dx) * 1.25) this.previewGesture(dy < 0 ? "up" : "down");
      else if (Math.abs(dx) >= 36 * scale && Math.abs(dx) > Math.abs(dy) * 1.25) this.previewGesture(dx < 0 ? "left" : "right");
      else if (!start.moved && Math.max(Math.abs(dx), Math.abs(dy)) < 24 * scale) {
        const rect = this.screen.getBoundingClientRect();
        const position = (start.x - rect.left) / rect.width;
        const tap = position < (100 - TOUCH_DEAD_ZONE_PERCENT) / 200 ? "tapLeft"
          : position >= (100 + TOUCH_DEAD_ZONE_PERCENT) / 200 ? "tapRight" : "tap";
        this.previewGesture(tap);
      }
    });
    this.screen.addEventListener("lostpointercapture", () => {
      clearTimeout(this.swipeStart?.holdTimer);
      this.swipeStart = null;
    });
    $(".previous", this.root).addEventListener("click", () => this.step(-1));
    $(".next", this.root).addEventListener("click", () => this.step(1));
    for (const [field, selector] of Object.entries(PREVIEW_CONTROLS)) {
      for (const button of this.root.querySelectorAll(selector)) {
        button.addEventListener("click", () => {
          this.resetPreviewInput();
          this[field] = button.dataset[field];
          this.previewUsage = false;
          this.paint();
        });
      }
    }
    $(".reset", this.root).addEventListener("click", () => { this.draft = clone(config.defaults); this.paint(); });
    $(".undo", this.root).addEventListener("click", () => { this.draft = clone(this.saved); this.paint(); });
    $(".send", this.root).addEventListener("click", () => this.send());
    $(".key-reset", this.root).addEventListener("click", () => {
      this.draftButtons = {...DEFAULT_BUTTONS};
      this.paintButtons();
    });
    this.keyUndo.addEventListener("click", () => {
      this.draftButtons = {...this.savedButtons};
      this.paintButtons();
    });
    this.keySend.addEventListener("click", () => this.sendButtons());
    this.powerFields = {
      mode: $(".power-mode", this.root), brightness: $(".brightness", this.root),
      on: $(".power-on", this.root), off: $(".power-off", this.root), idle: $(".power-idle", this.root)
    };
    for (const [key, input] of Object.entries(this.powerFields)) {
      input.addEventListener("input", () => {
        this.draftPower[key] = key === "mode" ? input.value :
          key === "brightness" || key === "idle" ? Number(input.value) : minutes(input.value);
        this.paintPower();
      });
    }
    $(".power-toggle", this.root).addEventListener("click", () => this.togglePower());
    $(".power-save", this.root).addEventListener("click", () => this.savePower());
    $(".power-undo", this.root).addEventListener("click", () => {
      this.draftPower = {...this.savedPower};
      this.paintPower();
    });
    $(".ble-start", this.root).addEventListener("click", () => this.startPairing());
    $(".ble-connect", this.root).addEventListener("click", () => this.connectBluetooth());
    $("#boards").append(this.root);
    this.paint();
  }
  resetPreviewInput() {
    clearTimeout(this.previewTap?.timer);
    clearTimeout(this.swipeStart?.holdTimer);
    this.previewTap = this.swipeStart = null;
    this.gestureResult = "";
  }
  actionField(container, name, onChange) {
    const label = document.createElement("label");
    label.className = "key-setting";
    const text = document.createElement("span");
    text.className = "key-label";
    text.textContent = name;
    const wrap = document.createElement("span");
    wrap.className = "key-select";
    const select = document.createElement("select");
    select.setAttribute("aria-label", name);
    for (const [value, action] of Object.entries(ACTIONS)) select.add(new Option(action, value));
    if (container === ".button-editor .key-settings") select.add(new Option(boardText("화면 90° 회전"), "rotate"));
    select.addEventListener("change", () => onChange(select.value));
    wrap.append(select);
    label.append(text, wrap);
    $(container, this.root).append(label);
    return select;
  }
  previewGesture(gesture) {
    const mapping = this.activeEditor === "touch" ? this.draftTouch : this.savedTouch;
    const tap = ["tapLeft", "tap", "tapRight"].includes(gesture);
    if (tap && PREVIEW_PANELS[this.previewPage]) {
      this.previewPage = this.returnPage || "home";
      this.gestureResult = boardText("한 번 터치 · 이전 화면");
      this.paint();
      return;
    }
    if (tap && mapping.doubleTap !== "none") {
      if (this.previewTap) {
        const previous = this.previewTap;
        clearTimeout(previous.timer);
        this.previewTap = null;
        if (previous.gesture === gesture) return this.previewAction("doubleTap", mapping.doubleTap);
        this.previewAction(previous.gesture, previous.action);
      }
      const action = mapping[gesture];
      this.previewTap = {
        gesture, action, timer: setTimeout(() => {
          this.previewTap = null;
          this.previewAction(gesture, action);
        }, 240)
      };
      return;
    }
    this.previewAction(gesture, mapping[gesture]);
  }
  previewAction(gesture, action) {
    const panel = Boolean(PREVIEW_PANELS[this.previewPage]);
    const usageOpen = this.previewUsage;
    this.previewUsage = false;
    this.gestureResult = [TOUCH_LABELS[gesture] || boardText("가운데 터치"), ACTIONS[action]].join(" · ");
    if (this.previewPage === "pairing" && action !== "pair") {
      this.gestureResult = boardText("페어링을 닫으려면 한 번 탭하세요.");
    } else if (!panel && ["next", "previous", "first"].includes(action)) {
      const amount = action === "first" ? -this.activeIndex()
        : action === "previous" ? -1 : this.previewPage === "agent" ? 1 : 0;
      this.step(amount);
      return;
    } else if (action === "usage") {
      this.previewPage = "focus";
      this.previewUsage = !usageOpen;
    } else if (["home", "alerts"].includes(action)) {
      this.previewPage = action === "home" && this.previewPage === "home" ? "focus" : action;
    } else if (PANEL_ACTION[action]) {
      if (!panel) this.returnPage = this.previewPage;
      this.previewPage = (action === "connection" && panel) || this.previewPage === PANEL_ACTION[action]
        ? this.returnPage || "home" : PANEL_ACTION[action];
    } else if (panel) {
      this.gestureResult = boardText("이 화면을 닫으려면 한 번 탭하세요.");
    }
    this.paint();
  }
  openSettings(key, focus = false) {
    this.resetPreviewInput();
    this.activeEditor = key;
    this.root.classList.toggle("arranging", key === "layout");
    this.workArea.hidden = !key;
    if (key === "rotation" && !this.data.method) this.previewMode = "design";
    if (key === "layout") {
      this.previewMode = "design";
      this.previewPage = "agent";
    }
    for (const [name, panel] of Object.entries(this.editors)) {
      panel.hidden = name !== key;
      this.settingToggles[name].setAttribute("aria-expanded", String(name === key));
    }
    this.paint();
    if (key && focus) {
      const heading = $(".editor-heading", this.editors[key]);
      heading.focus({preventScroll:true});
      if (key === "layout" && this.root.clientWidth < 720) {
        // The sticky stage may already cover the controls at the old scroll position.
        $(".panel-content", this.root).scrollIntoView({block:"start"});
      } else {
        heading.scrollIntoView({block:"nearest"});
      }
    }
  }
  startDrag(event, part) {
    if (this.activeEditor !== "layout" || this.previewMode !== "design" || event.button !== 0) return;
    this.part = part.dataset.part;
    const [x,y] = this.draft[this.part];
    this.dragStart = [event.clientX,event.clientY,x,y,this.screen.clientWidth];
    part.setPointerCapture(event.pointerId);
    this.paint();
  }
  drag(event) {
    if (!this.dragStart) return;
    const [px,py,x,y,width] = this.dragStart;
    const fit = value => Math.max(0, Math.min(480, Math.round(value)));
    this.draft[this.part][0] = fit(x + (event.clientX - px) * 480 / width);
    this.draft[this.part][1] = fit(y + (event.clientY - py) * 480 / width);
    this.paint();
  }
  activeIndex() {
    const {cards, selected} = this.data;
    if (this.previewBadge !== null) {
      const index = cards.findIndex(card => card.badge === this.previewBadge);
      if (index >= 0) return index;
      this.previewBadge = null;
    }
    return Math.max(0,cards.findIndex(card => card.badge === selected));
  }
  step(amount) {
    const count = this.data.cards.length;
    const card = this.data.cards[(this.activeIndex() + amount + count) % count];
    this.previewBadge = card.badge === this.data.selected ? null : card.badge;
    this.previewPage = "agent";
    this.paint();
  }
  update(data) {
    if (data.method === "wifi" && !data.usbConnected && !this.wifiBusy) this.wifiResult = "";
    if (!this.rotationBusy && Number(this.rotationField.value) === (this.data.rotation ?? 0))
      this.rotationField.value = String(data.rotation ?? 0);
    const dirty = !exact(this.draft, this.saved);
    const dirtyButtons = this.buttonsDirty();
    const dirtyTouch = this.touchDirty();
    const dirtyPower = this.powerDirty();
    this.saved = clone(data.layout);
    if (data.applied || !data.saved) this.liveLayout = clone(data.layout);
    if (!dirty) this.draft = clone(data.layout);
    this.savedButtons = {...(data.buttons || DEFAULT_BUTTONS)};
    if (!dirtyButtons) this.draftButtons = {...this.savedButtons};
    this.savedTouch = {...DEFAULT_TOUCH, ...data.touch, tap:"none"};
    if (!dirtyTouch) this.draftTouch = {...this.savedTouch};
    this.savedPower = {...DEFAULT_POWER, ...data.power};
    if (!dirtyPower) this.draftPower = {...this.savedPower};
    if (!this.initialStatus) {
      if (latest.demo && !this.activeEditor) this.previewMode = "design";
      if (!latest.demo && ["127.0.0.1", "localhost"].includes(location.hostname)) this.liveBle.restore();
      this.initialStatus = true;
    }
    this.data = data;
    this.paint();
  }
  paint() {
    const data = this.data;
    $("h2", this.root).textContent = data.name || this.config.name;
    const [label, state] = statusOf(data);
    const tag = $(".connection", this.root);
    tag.hidden = Boolean(latest?.demo);
    tag.className = `connection pill ${state}`;
    tag.textContent = data.method === "ble" ? boardText("BLE 작업 연결됨") : data.method === "wifi" ? boardText("Wi-Fi 연결됨")
      : data.method === "usb" ? boardText("USB 연결됨") : label;
    this.paintSetup();
    $(".signal-fact", this.root).hidden = !Number.isFinite(data.rssi);
    $(".signal", this.root).textContent = Number.isFinite(data.rssi) ? `${data.rssi} dBm` : "";
    $(".method", this.root).textContent = methodLabel(data.method) || (data.lastMethod ? methodLabel(data.lastMethod) + boardText(" · 마지막") : boardText("미연결"));
    $(".seen", this.root).textContent = lastResponse(data.lastSeen);
    const firmware = data.firmware || {};
    const restarts = {power:"전원 켜짐", software:"설정 또는 업데이트 후 재시작", crash:"오류로 재시작",
      watchdog:"응답 없음으로 재시작", brownout:"전압 부족으로 재시작", other:"기타"};
    $(".restart-fact", this.root).hidden = !firmware.restart;
    $(".restart", this.root).textContent = firmware.restart ? boardText(restarts[firmware.restart]) : "";
    const net = firmware.net;
    const facts = {
      build: firmware.build,
      uptime: net ? uptimeLabel(net.uptime) : "",
      reuse: net ? boardPhrase`요청 ${net.polls}회 · 새 연결 ${net.handshakes}회` : "",
      drops: firmware.wifiDrops == null ? "" : boardPhrase`${firmware.wifiDrops}회 · ${firmware.requestFailures}회`
        + (firmware.lastError ? ` (${boardText("마지막 오류")} ${firmware.lastError})` : ""),
    };
    for (const [key, value] of Object.entries(facts)) {
      $(`.${key}-fact`, this.root).hidden = !value;
      $(`.${key}`, this.root).textContent = value || "";
    }
    this.paintFirmware();
    $(".firmware-fact", this.root).hidden = !firmware.staged;
    $(".firmware", this.root).textContent = !firmware.staged ? ""
      : firmware.installed ? boardPhrase`${firmware.staged} 설치됨`
      : firmware.supported ? boardPhrase`${firmware.staged} 전송 중`
      : boardPhrase`${firmware.staged} 대기 · Wi-Fi 연결과 새 펌웨어 필요`;
    const dirty = !exact(this.draft,this.saved);
    const applied = $(".applied", this.root);
    applied.dataset.state = dirty || (data.saved && !data.applied) ? "pending" : data.applied ? "applied" : "";
    applied.textContent = dirty ? boardText("편집 중")
      : data.applied ? boardText("보드 적용 확인") : data.saved ? data.method ? boardText("보드 응답 대기") : boardText("저장 · 연결 대기") : boardText("기본 배치");
    this.settingToggles.layout.dataset.dirty = String(dirty);
    this.paintPreview();
    this.root.querySelectorAll("[data-tab]").forEach(button =>
      button.setAttribute("aria-pressed", String(button.dataset.tab === this.part)));
    const [minimum, maximum] = SIZES[this.part];
    this.controls[2].min = minimum;
    this.controls[2].max = maximum;
    this.controls.forEach((element,index) => { element.value = this.draft[this.part][index]; });
    this.outputs.forEach((output,index) => { output.textContent = this.controls[index].value; });
    $(".send", this.root).disabled = !dirty || this.sending || !latest;
    $(".undo", this.root).disabled = !dirty;
    this.paintButtons();
    this.paintTouch();
    this.paintPower();
    this.paintRotation();
    this.paintArt();
    this.paintWifi();
  }
  paintSetup() {
    const setup = $(".setup-callout", this.root);
    setup.hidden = !latest || Boolean(this.data.method) || this.activeEditor === "wifi" || Boolean(latest.demo && this.activeEditor);
    if (setup.hidden) return;
    const demo = latest.demo;
    const returning = Boolean(this.data.lastMethod);
    $(".setup-title", setup).textContent = boardText(demo ? "기기 없이 둘러보기" : returning ? "보드 연결 확인" : "보드 연결하기");
    $(".setup-description", setup).textContent = boardText(demo ? "예시 화면에서 배치와 조작을 시험할 수 있어요."
      : returning ? this.data.lastMethod === "ble" ? "Bluetooth 설정을 열고 전송 시작을 눌러 보드를 다시 선택하세요."
        : this.data.lastMethod === "usb" ? "마지막 연결은 USB예요. 데이터 케이블로 이 Mac에 다시 연결하세요."
        : "마지막 연결은 Wi-Fi예요. 보드 전원과 2.4GHz 공유기 또는 핫스팟을 확인하세요."
      : "보드를 이 Mac에 USB로 연결하고 agent-board 폴더에서 python3 remote_setup.py board를 실행하세요.");
    $(".setup-wifi", setup).hidden = demo || this.data.lastMethod === "ble";
    $(".setup-ble", setup).hidden = demo;
  }
  paintFirmware() {
    const firmware = this.data?.firmware || {};
    const file = this.firmwareFile.files[0];
    const live = latest && !latest.demo;
    $(".firmware-upload", this.root).hidden = !live;
    $(".firmware-send", this.root).disabled = !live || this.firmwareBusy || !file;
    $(".firmware-clear", this.root).disabled = !live || this.firmwareBusy || !firmware.staged;
    this.firmwareFile.disabled = this.firmwareBusy;
    $(".firmware-state", this.root).textContent = this.firmwareMessage
      || (this.firmwareBusy ? boardText("펌웨어를 올리고 있어요.")
      : file ? boardPhrase`${file.name} · ${Math.round(file.size / 1024).toLocaleString()} KB`
      : firmware.staged && !firmware.installed
        ? boardText("보드가 Wi-Fi로 다음 응답할 때 설치하고 재시작해요. 전원을 연결해 두세요.")
      : boardText("배포된 agent-board 파일이나 직접 빌드한 AgentScreen.ino.bin을 고르세요. 이 보드 모델용인지 Mac이 확인해요."));
  }
  async sendFirmware() {
    const file = this.firmwareFile.files[0];
    if (!file || this.firmwareBusy) return;
    const limit = this.data?.firmware?.maxSize;
    if (limit && file.size > limit) {
      this.firmwareMessage = boardText("이 보드의 앱 영역보다 큰 파일이에요.");
      this.paintFirmware();
      return;
    }
    this.firmwareBusy = true;
    this.firmwareMessage = "";
    this.paintFirmware();
    try {
      const response = await fetch(`/api/firmware/${this.id}`, {
        method:"POST", headers:{"Content-Type":"application/octet-stream"}, body:file, redirect:"manual"
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || boardText("펌웨어를 보내지 못했어요."));
      this.firmwareFile.value = "";
      notice(boardPhrase`펌웨어 ${data.firmware.staged}을 준비했어요.`);
      await refresh();
    } catch (error) {
      this.firmwareMessage = boardText(error.message);
    } finally {
      this.firmwareBusy = false;
      this.paintFirmware();
    }
  }
  async clearFirmware() {
    if (this.firmwareBusy) return;
    this.firmwareBusy = true;
    try {
      const response = await fetch(`/api/firmware-clear/${this.id}`, {
        method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"
      });
      if (!response.ok) throw new Error(boardText("대기 중인 펌웨어를 지우지 못했어요."));
      notice(boardText("대기 중인 펌웨어를 지웠어요."));
      await refresh();
    } catch (error) {
      this.firmwareMessage = error.message;
    } finally {
      this.firmwareBusy = false;
      this.paintFirmware();
    }
  }
  async copySummary() {
    const data = this.data;
    const transport = methodLabel(data.method) || (data.lastMethod
      ? methodLabel(data.lastMethod) + boardText(" · 마지막") : boardText("미연결"));
    const report = [this.config.name,statusOf(data)[0],transport,
      boardPhrase`응답 ${lastResponse(data.lastSeen)}`,data.applied ? boardText("레이아웃 적용 확인") : boardText("레이아웃 적용 미확인"),
      data.firmware?.build ? boardPhrase`빌드 ${data.firmware.build}` : "",
      data.firmware?.net ? boardPhrase`요청 ${data.firmware.net.polls}회 · 새 연결 ${data.firmware.net.handshakes}회` : ""]
      .filter(Boolean).join(" · ");
    try { await navigator.clipboard.writeText(report); notice(boardText("보드 상태 요약을 복사했어요.")); }
    catch { notice(boardText("이 브라우저에서 클립보드에 접근할 수 없습니다.")); }
  }
  paintArt() {
    if (this.activeEditor !== "art") return;
    const slot = this.artSlot.value;
    const saved = this.data.art?.[slot];
    BoardPortraits.attach(this.artCanvas, slot, "ready", this.artDraft?.pixels || saved);
    this.artSave.disabled = !latest || this.artBusy || !this.artDraft;
    this.artReset.disabled = !latest || this.artBusy || !saved;
    this.artUndo.disabled = !latest || this.artBusy || !(this.data.artUndo || []).includes(slot);
    $(".art-state", this.root).textContent = this.artMessage
      || (this.data.method && this.data.displayVersion < 4
        ? boardText("이미지 적용에는 새 보드 펌웨어가 필요해요.")
        : saved ? boardText(this.data.artApplied ? "보드에서 이미지를 확인했어요." : "저장됨 · 보드 연결 후 반영")
        : "");
  }
  async previewPortrait() {
    const file = this.artFile.files[0];
    const slot = this.artSlot.value;
    this.artDraft = null;
    this.artMessage = "";
    if (!file) { this.paintArt(); return; }
    try {
      const pixels = await BoardPortraits.encode(file);
      if (this.artFile.files[0] !== file || this.artSlot.value !== slot) return;
      this.artDraft = {pixels};
    } catch {
      if (this.artFile.files[0] === file) {
        this.artFile.value = "";
        this.artMessage = boardText("이미지를 불러오지 못했어요.");
      }
    }
    this.paintArt();
  }
  async savePortrait(pixels, undo = false) {
    if (pixels === undefined || this.artBusy) return;
    this.artBusy = true;
    this.artMessage = "";
    this.artSlot.disabled = this.artFile.disabled = true;
    this.paintArt();
    try {
      await this.requestPower("portrait", undo ? {name:this.artSlot.value, undo:true} : {name:this.artSlot.value, pixels});
      this.artFile.value = "";
      this.artDraft = null;
      notice(boardText(undo ? "이전 이미지로 되돌렸어요." : pixels === null ? "기본 이미지가 적용됐어요." : "이미지를 저장했어요."));
      await refresh();
    } catch (error) {
      this.artMessage = boardText(error.message || "이미지를 저장하지 못했어요.");
    } finally {
      this.artBusy = false;
      this.artSlot.disabled = this.artFile.disabled = false;
      this.paint();
    }
  }
  paintRotation() {
    const desired = this.data.rotation ?? 0;
    const reported = this.data.screen?.rotation;
    const compatible = !this.data.method || this.data.displayVersion >= 3;
    const angle = Number(this.rotationField.value);
    this.rotationSave.disabled = !latest || !compatible || this.rotationBusy || angle === desired;
    this.rotationField.disabled = this.rotationBusy;
    $(".rotation-state", this.root).textContent = this.rotationError
      || (this.rotationBusy ? boardText("회전을 적용하고 있어요.")
        : !compatible ? boardText("실물에 적용하려면 보드의 펌웨어 업데이트가 필요해요.")
        : reported === desired ? boardPhrase`보드 적용 확인 · ${reported}°`
        : boardPhrase`${desired}° 저장됨 · 보드 적용 대기`);
  }
  async saveRotation() {
    if (this.rotationSave.disabled) return;
    this.rotationBusy = true;
    this.rotationError = "";
    this.paintRotation();
    try {
      await this.requestPower("rotation", {angle:Number(this.rotationField.value)});
      await refresh();
    } catch (error) {
      this.rotationError = boardText(error.message);
    } finally {
      this.rotationBusy = false;
      this.paint();
    }
  }
  wifiAccess() {
    const local = ["127.0.0.1", "localhost"].includes(location.hostname);
    const ready = Boolean(local && latest && !latest.demo && latest.origin && this.data.paired);
    const usb = ready && Boolean(this.data.usbConnected);
    const bluetooth = ready && Boolean(navigator.bluetooth?.requestDevice) && this.data.method !== "wifi" && !this.liveBle.running;
    return {local, usb, bluetooth};
  }
  paintWifi() {
    const {method, paired} = this.data;
    const {local, usb, bluetooth} = this.wifiAccess();
    const available = usb || bluetooth;
    const listed = this.wifiNetworks.length > 0;
    const fieldsOpen = available && (listed || this.wifiManual);
    const selected = this.wifiNetworks[this.wifiPicker.value];
    const choosing = listed && this.wifiPicker.value === "choose";
    $(".wifi-search", this.wifiForm).hidden = !available;
    const needsTailscale = Boolean(latest && !latest.demo && !latest.origin);
    $(".wifi-guide", this.root).hidden = !needsTailscale;
    $(".wifi-setup-command", this.root).hidden = !needsTailscale || !local;
    this.wifiFields.hidden = !fieldsOpen;
    $(".wifi-actions", this.wifiForm).hidden = !fieldsOpen || choosing;
    $(".wifi-network-picker", this.wifiForm).hidden = !listed;
    $(".wifi-manual", this.wifiForm).hidden = choosing || Boolean(selected);
    this.wifiPassword.closest("label").hidden = choosing || Boolean(selected && !selected.secured);
    this.wifiManualToggle.hidden = listed;
    this.wifiManualToggle.disabled = this.wifiBusy;
    this.wifiManualToggle.setAttribute("aria-expanded", String(fieldsOpen));
    this.wifiName.required = fieldsOpen && !choosing && !selected;
    const scan = $(".wifi-scan", this.wifiForm);
    scan.disabled = !available || this.wifiBusy;
    scan.textContent = listed ? boardText("다시 찾기") : boardText("주변 Wi-Fi 찾기");
    $(".wifi-boot", this.wifiForm).hidden = !bluetooth || usb;
    const save = $(".wifi-save", this.wifiForm);
    for (const field of [this.wifiPicker, this.wifiName, this.wifiPassword, save]) {
      field.disabled = !fieldsOpen || this.wifiBusy;
    }
    if (choosing) save.disabled = true;
    this.wifiPassword.required = fieldsOpen && Boolean(selected?.secured);
    if (selected && !selected.secured) {
      this.wifiPassword.value = "";
      this.wifiPassword.disabled = true;
    }
    save.textContent = usb && !this.wifiBluetooth?.device.gatt.connected
      ? boardText("USB로 등록") : boardText("블루투스로 등록");
    $(".wifi-state", this.wifiForm).textContent = (!latest || (method === "wifi" && !usb && !this.wifiBusy) ? "" : this.wifiResult) || (latest?.demo
      ? boardText("데모에서는 Wi-Fi를 등록할 수 없어요.")
      : !latest ? boardText("Mac 응답 없음")
      : method === "wifi" && !usb ? boardText("연결됨 · Wi-Fi로 작업 상태를 받고 있어요.")
      : !local ? boardText("이 Mac의 로컬 대시보드에서 Wi-Fi를 등록하세요.")
      : !latest.origin ? boardText("보드가 접속할 Tailscale HTTPS 주소를 먼저 설정해 주세요.")
      : !paired ? boardText("보드용 연결 설정을 먼저 만들어 주세요.")
      : selected ? boardText(selected.secured ? "선택한 네트워크의 비밀번호를 입력하세요." : "개방형 네트워크예요. 바로 등록할 수 있어요.")
      : listed ? boardText(choosing ? "사용할 2.4GHz 네트워크를 선택하세요." : "숨김 네트워크의 이름을 입력하세요.")
      : usb ? boardText("보드 주변의 2.4GHz Wi-Fi를 검색하거나 이름을 직접 입력하세요.")
      : bluetooth ? boardText("보드 화면을 깨우고 BOOT를 길게 눌러 ‘WI-FI SETUP’을 연 뒤 주변 Wi-Fi를 찾아보세요.")
      : boardText("블루투스 등록은 같은 Mac의 Chrome에서 대시보드를 열어 주세요."));
  }
  async saveWifi() {
    if ($(".wifi-save", this.wifiForm).disabled) return;
    const selected = this.wifiNetworks[this.wifiPicker.value];
    const body = JSON.stringify({ssid:selected?.ssid ?? this.wifiName.value, password:this.wifiPassword.value});
    const usb = this.data.usbConnected && !this.wifiBluetooth?.device.gatt.connected;
    this.wifiPassword.value = "";
    this.wifiBusy = true;
    this.wifiResult = usb ? boardText("USB로 Wi-Fi 설정을 전송하고 있어요.") : boardText("목록에서 보드를 선택하세요.");
    this.paintWifi();
    try {
      if (usb) await this.requestWifiSettings("wifi", body);
      else await this.sendWifiByBluetooth(body);
      this.wifiName.value = "";
      this.wifiManual = false;
      this.setWifiNetworks([]);
      this.wifiResult = usb ? boardText("보드에 저장했어요. USB를 빼고 충전기에 연결한 뒤 연결 상태를 확인하세요.")
        : boardText("보드에 저장했어요. 재시작한 뒤 위의 연결 상태를 확인하세요.");
      await refresh();
    } catch (error) {
      this.wifiResult = boardText(error.message);
    } finally {
      this.wifiBusy = false;
      this.paintWifi();
    }
  }
  async requestWifiSettings(route, body) {
    const response = await fetch(`/api/${route}/${this.id}`, {
      method:"POST", headers:{"Content-Type":"application/json"}, body
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || boardText("Wi-Fi 설정을 준비하지 못했어요."));
    return data;
  }
  setWifiNetworks(networks) {
    this.wifiNetworks = networks;
    this.wifiPassword.value = "";
    const prompt = new Option(boardText("네트워크 선택"), "choose");
    prompt.disabled = true;
    this.wifiPicker.replaceChildren(prompt, ...networks.map(({ssid, secured}, index) =>
      new Option(secured ? ssid : ssid + boardText(" · 개방형"), String(index))),
      new Option(boardText("직접 입력 · 숨김 네트워크"), ""));
    this.wifiPicker.value = "choose";
  }
  async scanWifi() {
    const {usb, bluetooth} = this.wifiAccess();
    if (this.wifiBusy || (!usb && !bluetooth)) return;
    this.wifiBusy = true;
    this.wifiResult = usb ? boardText("보드가 USB로 주변 Wi-Fi를 검색하고 있어요.") : boardText("목록에서 에이전트 보드를 선택하세요.");
    this.paintWifi();
    try {
      const networks = usb
        ? (await this.requestWifiSettings("wifi-scan", "{}")).networks
        : await this.scanWifiByBluetooth();
      this.setWifiNetworks(networks);
      this.wifiResult = networks.length ? ""
        : boardText("주변 네트워크를 찾지 못했어요. 다시 찾거나 이름을 직접 입력하세요.");
    } catch (error) {
      this.wifiResult = boardText(error.message);
    } finally {
      this.wifiBusy = false;
      this.paintWifi();
    }
  }
  async scanWifiByBluetooth() {
    let bluetooth;
    try {
      bluetooth = await this.openWifiBluetooth();
      const scan = await bluetooth.service.getCharacteristic(BLE_WIFI_SCAN).catch(() => {
        throw new Error(boardText("이 보드에서 주변 Wi-Fi 검색을 쓰려면 펌웨어 업데이트가 필요해요."));
      });
      this.wifiResult = boardText("보드가 주변 2.4GHz Wi-Fi를 찾고 있어요.");
      this.paintWifi();
      const encoder = new TextEncoder();
      await scan.writeValueWithResponse(encoder.encode("scan"));
      const until = Date.now() + 20000;
      let status;
      do {
        await new Promise(resolve => setTimeout(resolve, 300));
        status = await scan.readValue();
        if (status.getUint8(0) !== 1) break;
      } while (Date.now() < until);
      if (status.getUint8(0) !== 2 || status.byteLength !== 2)
        throw new Error(boardText("보드가 검색을 끝내지 못했어요. ‘WI-FI SETUP’을 다시 열어 주세요."));
      const networks = [];
      const decoder = new TextDecoder();
      for (let index = 0; index < status.getUint8(1); ++index) {
        const command = String.fromCharCode(65 + index);
        await scan.writeValueWithResponse(encoder.encode(command + "0"));
        const head = await scan.readValue();
        if (head.byteLength < 3 || head.getUint8(0) !== 16) throw new Error(boardText("검색 목록을 받지 못했어요."));
        const bytes = new Uint8Array(32);
        const first = new Uint8Array(head.buffer, head.byteOffset + 2, head.byteLength - 2);
        bytes.set(first);
        let length = first.length;
        if (length === 18) {
          await scan.writeValueWithResponse(encoder.encode(command + "1"));
          const tail = await scan.readValue();
          if (tail.byteLength < 2 || tail.getUint8(0) !== 16) throw new Error(boardText("검색 목록을 받지 못했어요."));
          const last = new Uint8Array(tail.buffer, tail.byteOffset + 2, tail.byteLength - 2);
          bytes.set(last, length);
          length += last.length;
        }
        networks.push({ssid:decoder.decode(bytes.subarray(0,length)), secured:Boolean(head.getUint8(1))});
      }
      return networks;
    } catch (error) {
      if (bluetooth?.device.gatt.connected) bluetooth.device.gatt.disconnect();
      throw error;
    }
  }
  async openWifiBluetooth() {
    if (this.wifiBluetooth?.device.gatt.connected) return this.wifiBluetooth;
    let device;
    let characteristic;
    let service;
    try {
      device = await navigator.bluetooth.requestDevice({filters:boardBluetoothFilters(this.id, this.data.name)});
      const server = await device.gatt.connect();
      service = await server.getPrimaryService(BLE_SERVICE);
      characteristic = await service.getCharacteristic(BLE_WIFI);
      this.wifiResult = boardText("Mac에서 페어링을 요청하면 보드에 표시된 코드를 입력하세요.");
      this.paintWifi();
      const until = Date.now() + 90000;
      let status;
      for (;;) {
        try {
          status = await characteristic.readValue();
          break;
        } catch (error) {
          if (!server.connected || Date.now() >= until) throw error;
          await new Promise(resolve => setTimeout(resolve, 950));
        }
      }
      if (status.getUint8(0) === 4)
        throw new Error(boardText("보드에 ‘WI-FI SETUP’이 보일 때만 검색할 수 있어요. BOOT를 길게 눌러 다시 열어 주세요."));
    } catch (error) {
      if (device?.gatt.connected) device.gatt.disconnect();
      if (error.message.startsWith(boardText("보드에 ‘WI-FI SETUP’"))) throw error;
      if (!device && error.name === "NotFoundError")
        throw new Error(boardText("보드 선택을 완료하지 않았어요. ‘WI-FI SETUP’ 화면을 열고 다시 시도하세요."));
      throw new Error(boardText("보드의 ‘WI-FI SETUP’ 화면과 페어링 코드를 확인하세요. 이전 펌웨어는 USB 등록을 사용하세요."));
    }
    this.wifiBluetooth = {device, service, characteristic};
    device.addEventListener("gattserverdisconnected", () => {
      this.wifiBluetooth = null;
      this.paintWifi();
    }, {once:true});
    return this.wifiBluetooth;
  }
  async sendWifiByBluetooth(body) {
    const {device, characteristic} = await this.openWifiBluetooth();
    try {
      const {packet} = await this.requestWifiSettings("wifi-bluetooth", body);
      this.wifiResult = boardText("블루투스로 Wi-Fi 설정을 전송하고 있어요.");
      this.paintWifi();
      const bytes = Uint8Array.from(atob(packet), char => char.charCodeAt(0));
      try {
        for (let offset = 0; offset < bytes.length; offset += 20)
          await characteristic.writeValueWithResponse(bytes.subarray(offset, offset + 20));
        const until = Date.now() + 1800;
        do {
          const status = (await characteristic.readValue()).getUint8(0);
          if (status === 2) return;
          if (status === 3) throw new Error(boardText("보드가 Wi-Fi 설정을 저장하지 못했어요."));
          await new Promise(resolve => setTimeout(resolve, 125));
        } while (Date.now() < until);
      } finally {
        bytes.fill(0);
      }
      throw new Error(boardText("보드에서 저장을 확인하지 못했어요. ‘WI-FI SETUP’을 다시 열고 시도하세요."));
    } finally {
      if (device.gatt.connected) device.gatt.disconnect();
    }
  }
  paintPreview() {
    const {cards, selected, screen, method, view, viewVersion, overview} = this.data;
    const design = this.previewMode === "design";
    // The board turns its picture so it reads upright on the rotated device, so the live
    // preview stays upright too. Only the rotation editor turns it, to show the direction.
    const angle = this.activeEditor === "rotation" ? Number(this.rotationField.value) : 0;
    const dark = !design && screen?.screenOn === false;
    const disconnected = !design && !method;
    this.screen.style.rotate = `${dark || disconnected ? 0 : angle}deg`;
    const page = design ? this.previewPage : view || "agent";
    const index = design ? this.activeIndex() : Math.max(0, cards.findIndex(card => card.badge === selected));
    const card = cards[index];
    const showPage = !dark && !disconnected;
    const editing = design && page === "agent" && this.activeEditor === "layout";
    const detail = showPage && page === "agent";
    this.screen.setAttribute("aria-label", design ? boardText("보드 디자인 미리보기") : boardText("보드가 보낸 화면 상태"));
    this.screen.classList.toggle("design", design);
    this.screen.classList.toggle("editing", editing);
    this.screen.classList.toggle("panel-dark", !showPage);
    $(".preview-pages", this.root).hidden = !design;
    $(".preview-states", this.root).hidden = !design || !["home", "focus", "agent"].includes(page);
    $(".stepper", this.root).hidden = !design || page !== "agent";
    $(".previous", this.root).disabled = $(".next", this.root).disabled = cards.length < 2;
    for (const [field, selector] of Object.entries(PREVIEW_CONTROLS)) {
      for (const button of this.root.querySelectorAll(selector)) {
        button.setAttribute("aria-pressed", String(button.dataset[field] === this[field]));
      }
    }
    $(".preview-tools", this.root).hidden = !design;
    $(".preview-kind", this.root).textContent = design ? boardText("미리보기 조작은 보드에 적용되지 않아요.") : "";
    const result = $(".gesture-result", this.root);
    result.hidden = !design || !this.gestureResult;
    if (result.textContent !== (this.gestureResult || "")) result.textContent = this.gestureResult || "";
    for (const part of this.screen.querySelectorAll(".screen-part, .screen-dots")) {
      part.hidden = !detail;
      if (part.matches("button")) part.tabIndex = editing ? 0 : -1;
    }
    const showHome = showPage && (page === "home" || page === "focus");
    this.screen.classList.toggle("focused", showHome && page === "focus");
    const showAlerts = showPage && page === "alerts";
    const home = $(".screen-home", this.root);
    const alerts = $(".screen-alerts", this.root);
    home.hidden = !showHome;
    alerts.hidden = !showAlerts;
    const message = $(".screen-message", this.root);
    message.hidden = detail || showHome || showAlerts;
    if (!detail) $(".screen-part.screen-face canvas", this.root).motion = null;
    if (!showHome) $(".summary-face canvas", this.root).motion = null;
    if (detail) {
      this.paintAgent(card, index, design, Boolean(viewVersion));
    } else if (showHome) {
      this.paintHome(home, design ? DESIGN_OVERVIEWS[this.previewState] : overview, design);
    } else if (showAlerts) {
      this.paintBoardAlerts(design ? DESIGN_ALERTS : overview?.alerts, design || overview?.attention > 0);
      const mapping = design && this.activeEditor === "touch" ? this.draftTouch : this.savedTouch;
      const slot = Object.keys(ALERT_HOME_HINTS).find(key => mapping[key] === "home");
      $(".alert-home-hint", alerts).textContent = (design || viewVersion >= 2 && this.data.touchApplied) && slot
        ? ALERT_HOME_HINTS[slot] + ": home" : "";
    } else {
      this.screen.dataset.state = "offline";
      const panel = page === "pair" ? PREVIEW_PANELS.pairing : PREVIEW_PANELS[page];
      const [title, subtitle] = disconnected ? hostUnavailable ? ["Host offline", boardText("Mac 연결을 확인하세요.")]
        : this.data.lastMethod ? ["Offline", boardText("보드의 다음 응답을 기다리고 있어요.")]
        : ["Waiting", boardText("보드를 연결하면 화면이 표시돼요.")]
        : dark ? ["Screen off", boardText("보드 화면이 꺼져 있어요. 보드를 터치하거나 화면 켜기를 누르세요.")]
        : panel || ["Waiting", ""];
      $(".summary-state", message).textContent = title;
      $("span", message).textContent = design && panel ? "Tap to return"
        : page === "connection" && showPage ? methodLabel(method) || "Waiting" : subtitle;
    }
  }
  paintAgent(card, index, design, modern) {
    const name = $(".screen-name", this.root);
    const title = $(".screen-title", this.root);
    const face = $(".screen-part.screen-face", this.root);
    const status = $(".screen-state", this.root);
    const state = design ? this.previewState : card.state;
    name.textContent = (design || modern) && card.source ? `${card.name} / ${card.source}` : card.name;
    title.textContent = this.data.example || card.badge === 0 ? boardText(card.title) : card.title;
    const actor = card.name.toLowerCase();
    BoardPortraits.attach(face.firstElementChild, actor, STATES[state] || "ready", this.data.art?.[actor]);
    face.setAttribute("aria-label", card.name);
    status.textContent = STATE_LABELS[state] || state;
    face.dataset.state = this.screen.dataset.state = STATES[state] || "offline";
    $(".screen-dots", this.root).replaceChildren(...this.data.cards.map((_, i) => {
      const dot = document.createElement("i");
      if (i === index) dot.className = "current";
      return dot;
    }));
    const layout = design ? this.draft : this.liveLayout;
    for (const [key, element] of Object.entries({name,title,face,status})) {
      const [x,y,size] = layout[key];
      element.style.left = `${x/4.8}%`;
      element.style.top = `${y/4.8}%`;
      element.classList.toggle("active", key === this.part);
      if (key === "face") element.style.width = `${18*size/4.8}%`;
      else if (key === "title") {
        element.style.fontSize = `${0.067*size}cqw`;
        const textWidth = Math.min(98, 0.867 * size);
        const chord = Math.sqrt(Math.max(0, 222 ** 2 - (Math.abs(y - 240) + 12) ** 2)) / 2.4;
        element.style.width = `${this.id === "round" ? Math.min(textWidth, Math.max(10, chord)) : textWidth}%`;
      } else element.style.fontSize = `${1.43*size}cqw`;
    }
  }
  paintHome(home, counts, design) {
    const {attention = 0, working = 0, ready = 0} = counts || {};
    const highlight = attention ? "attention" : design && this.previewState === "COMPLETE" ? "complete"
      : working ? "working" : "ready";
    this.screen.dataset.state = highlight;
    const focused = this.screen.classList.contains("focused");
    $(".summary-state", home).textContent = summaryLabel(highlight, attention || working, focused);
    const sprite = $(".summary-face", home);
    const target = attention ? this.data.cards.find(item => item.state === "NEEDS YOU")
      : working ? this.data.cards.find(item => item.state === "WORKING") : null;
    const example = DESIGN_TASKS[highlight];
    const featured = design ? example : target;
    const character = featured?.name || "DOTS";
    const actor = character.toLowerCase();
    BoardPortraits.attach($("canvas", sprite), actor, highlight, this.data.art?.[actor]);
    sprite.dataset.state = highlight;
    $(".summary-name", home).textContent = featured ? [featured.name, featured.source].filter(Boolean).join(" / ") : "";
    $(".summary-task", home).textContent = focused && highlight === "ready" ? "" : featured?.title || "";
    $(".summary-working", home).textContent = `${STATE_LABELS.WORKING} ${working}`;
    $(".summary-ready", home).textContent = `${STATE_LABELS.READY} ${ready}`;
    // An idle board shows a clock instead of a character. Older firmware shows the quota there.
    const version = design ? 2 : this.data.usageVersion;
    paintUsage(home, this.id, !focused || !version ? "" : design && this.previewUsage ? "usage"
      : highlight === "ready" ? (version > 1 ? "idle" : "usage") : "");
  }
  paintBoardAlerts(events, hasAttention) {
    this.screen.dataset.state = hasAttention ? "attention" : "offline";
    const list = $(".screen-events", this.root);
    list.replaceChildren(...(events || []).slice(0, 2).map(event => {
      const item = document.createElement("div");
      item.className = "screen-event";
      item.dataset.kind = event.kind;
      const label = document.createElement("strong");
      label.textContent = BOARD_ALERT_LABELS[event.kind];
      const time = document.createElement("span");
      time.className = "event-age";
      time.textContent = event.age || timeAgo(event.time);
      const title = document.createElement("span");
      title.className = "event-title";
      title.textContent = event.title;
      item.append(label, time, title);
      return item;
    }));
    if (!list.children.length) list.textContent = "No alerts";
  }
  buttonsDirty() {
    return BUTTONS.some(slot => this.draftButtons[slot] !== this.savedButtons[slot]);
  }
  touchDirty() {
    return Object.keys(DEFAULT_TOUCH).some(slot => this.draftTouch[slot] !== this.savedTouch[slot]);
  }
  paintTouch() {
    const dirty = this.touchDirty();
    const {method, touchVersion, touchApplied, touchSaved} = this.data;
    const draft = this.activeEditor === "touch" && this.previewMode === "design" && dirty;
    const mapping = draft ? this.draftTouch : this.savedTouch;
    for (const [slot, node] of this.guideActions) node.textContent = ACTIONS[mapping[slot]];
    $(".guide-source", this.root).textContent = boardText(draft ? "미리보기에서 시험할 배정"
      : touchApplied ? "보드가 확인한 배정" : touchSaved ? "저장된 배정 · 보드 확인 대기" : "기본 터치 배정");
    this.settingToggles.touch.dataset.dirty = String(dirty);
    Object.keys(TOUCH_LABELS).forEach((slot, index) => {
      const select = this.touchFields[index];
      if (select.value !== this.draftTouch[slot]) select.value = this.draftTouch[slot];
    });
    $(".touch-state", this.root).textContent = dirty ? boardText("제스처를 편집 중이에요.")
      : method && !touchVersion ? boardText("연결된 보드에 제스처를 지원하는 펌웨어가 필요해요.")
      : method && touchVersion < 4 ? boardText("전체 현황·최근 알림에 쓰는 새 제스처에는 펌웨어 업데이트가 필요해요.")
      : method && touchVersion < 5 && touchSaved && Object.values(this.savedTouch).includes("usage")
      ? boardText("남은 사용량을 바로 열려면 펌웨어 업데이트가 필요해요.")
      : touchApplied ? boardText("보드 제스처 적용 확인")
      : touchSaved ? boardText("저장됨 · 보드 적용 대기")
      : method ? boardText("제스처 적용 대기") : boardText("보드가 연결되면 저장한 제스처가 전송돼요.");
    $(".touch-send", this.root).disabled = !latest || !dirty || !!this.sendingTouch;
    $(".touch-undo", this.root).disabled = !dirty || !!this.sendingTouch;
  }
  async sendTouch() {
    this.sendingTouch = true;
    this.paintTouch();
    try {
      this.savedTouch = {...await this.requestPower("touch", this.draftTouch)};
      this.data.touchSaved = true;
      this.data.touchApplied = false;
      notice(boardPhrase`${this.config.name} 터치 제스처를 저장했어요.`);
      await refresh();
    } catch (error) { notice(boardText(error.message)); }
    finally { this.sendingTouch = false; this.paintTouch(); }
  }
  paintButtons() {
    const dirty = this.buttonsDirty();
    for (const [slot, select] of Object.entries(this.keyFields)) {
      const value = this.draftButtons[slot];
      if (select.value !== value) select.value = value;
    }
    const {buttonsApplied, buttonsSaved, method, buttonsVersion = 0} = this.data;
    this.settingToggles.buttons.dataset.dirty = String(dirty);
    this.keyStatus.dataset.state = dirty || (buttonsSaved && !buttonsApplied) ? "pending" : buttonsApplied ? "applied" : "";
    this.keyStatus.textContent = dirty ? boardText("변경 내용을 전송할 수 있어요.")
      : method && buttonsVersion < 3 && Object.values(this.savedButtons).includes("rotate")
      ? boardText("버튼으로 회전하려면 펌웨어 업데이트가 필요해요.")
      : method && buttonsVersion < 2 && Object.values(this.savedButtons).some(value => ["home", "alerts"].includes(value))
      ? boardText("전체 현황·최근 알림을 버튼에서 열려면 펌웨어 업데이트가 필요해요.")
      : method && buttonsVersion < 4 && Object.values(this.savedButtons).includes("usage")
      ? boardText("남은 사용량을 바로 열려면 펌웨어 업데이트가 필요해요.")
      : buttonsApplied ? boardText("버튼 설정 적용 확인")
      : buttonsSaved ? method ? boardText("보드의 버튼 설정 응답 대기") : boardText("저장됨 · 보드 연결 대기")
      : boardText("기본 버튼 배정");
    this.keyUndo.disabled = !dirty;
    this.keySend.disabled = !dirty || this.sendingButtons || !latest;
  }
  async sendButtons() {
    this.sendingButtons = true;
    this.paintButtons();
    try {
      const response = await fetch(`/api/buttons/${this.id}`, {
        method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(this.draftButtons)
      });
      const json = await response.json();
      if (!response.ok) throw new Error(json.error || boardText("버튼 설정 전송 실패"));
      this.savedButtons = {...json.buttons};
      this.data.buttonsSaved = true;
      this.data.buttonsApplied = false;
      notice(boardPhrase`${this.config.name} 버튼 설정을 저장했어요.`);
      await refresh();
    } catch (error) { notice(boardText(error.message) || boardText("버튼 설정을 전송할 수 없습니다.")); }
    finally { this.sendingButtons = false; this.paintButtons(); }
  }
  powerDirty() {
    return Object.keys(DEFAULT_POWER).some(key => this.draftPower[key] !== this.savedPower[key]);
  }
  paintPower() {
    const dirty = this.powerDirty();
    const settings = this.draftPower;
    const {screen = {}, supportsDisplay, displayVersion = 0, powerApplied, powerSaved, screenOverride = {}} = this.data;
    const scheduled = settings.mode === "schedule";
    const valid = !scheduled || (settings.on !== null && settings.off !== null && settings.on !== settings.off);
    this.settingToggles.power.dataset.dirty = String(dirty);
    for (const [key, input] of Object.entries(this.powerFields)) {
      const value = key === "on" || key === "off" ? asTime(settings[key]) : String(settings[key]);
      if (input.value !== value) input.value = value;
    }
    $(".daily-hours", this.root).hidden = !scheduled;
    this.powerFields.idle.disabled = supportsDisplay && displayVersion < 2;
    $(".idle-hint", this.root).textContent = this.powerFields.idle.disabled
      ? boardText("자동 절전을 지원하는 펌웨어가 필요합니다.")
      : boardText("화면만 잠들어요. 보드를 터치하거나 버튼을 누르면 다시 켜집니다.");
    $(".power-timezone", this.root).textContent = boardPhrase`Mac 시간대 · ${latest?.timezone || boardText("확인 중")}`;
    $(".brightness-value", this.root).textContent = settings.brightness + "%";
    $(".power-status", this.root).textContent = !valid ? boardText("켜는 시간과 끄는 시간을 다르게 설정하세요.")
      : dirty ? boardText("화면 설정을 전송할 수 있어요.")
      : powerApplied ? (scheduled && !screen.clockReady ? boardText("예약 저장됨 · 보드 시간 동기화 대기") : boardText("화면 설정 적용 확인"))
      : powerSaved ? boardText("저장됨 · 보드 적용 대기") : boardText("기본 화면 설정");
    $(".power-save", this.root).disabled = !latest || !dirty || !valid || !!this.powerBusy;
    $(".power-undo", this.root).disabled = !dirty || !!this.powerBusy;
    const label = typeof screen.screenOn === "boolean"
      ? boardPhrase`${screen.screenOn ? boardText("화면 켜짐") : boardText("화면 꺼짐")} · 밝기 ${screen.brightness}%`
      : boardText("화면 상태 대기");
    $(".screen-report", this.root).textContent = label + (scheduled && screenOverride.expires ? boardText(" · 임시") : "");
    $(".screen-control", this.root).hidden = !this.data.method || typeof screen.screenOn !== "boolean";
    const quick = $(".power-toggle", this.root);
    $(".power-label", quick).textContent = typeof screen.screenOn === "boolean" ? (screen.screenOn ? boardText("화면 끄기") : boardText("화면 켜기"))
      : boardText("화면 켜기·끄기");
    quick.disabled = !latest || !supportsDisplay || typeof screen.screenOn !== "boolean" || !!this.powerBusy;
    $(".ble-start", this.root).disabled = !latest || latest.demo || !supportsDisplay || this.pairBusy;
    $(".ble-connect", this.root).disabled = !latest || latest.demo || !navigator.bluetooth?.requestDevice || !!this.bleBusy || this.liveBle.running;
    $(".ble-live-connect", this.root).disabled = !latest || latest.demo || !navigator.bluetooth?.requestDevice ||
      !["127.0.0.1", "localhost"].includes(location.hostname) || this.liveBle.running || !!this.bleBusy;
    $(".ble-live-stop", this.root).hidden = !this.liveBle.running;
    $(".ble-live-state", this.root).textContent = this.bleLiveMessage || boardText("보드를 깨우고 BOOT를 길게 누른 뒤 BLE 작업 전송을 시작하세요.");
    $(".ble-help", this.root).textContent = this.bleMessage || (latest?.demo
      ? boardText("데모에서는 Bluetooth 기기를 연결할 수 없어요.")
      : !navigator.bluetooth ? boardText("Mac의 Chrome에서 Bluetooth 설정을 열어 주세요.")
      : screen.pairing === 2
      ? boardText("보드가 블루투스로 페어링됐어요.")
      : screen.pairing === 1 ? boardText("기기를 선택한 뒤 보드에 뜬 6자리 코드를 입력하세요.")
      : !this.data.method ? boardText("보드를 깨우고 BOOT를 길게 눌러 6자리 코드를 띄운 뒤 기기를 선택하세요.")
      : boardText("페어링 모드를 켠 뒤 가까이 있는 보드의 화면 상태를 확인할 수 있어요."));
  }
  async requestPower(kind, payload) {
    const response = await fetch(`/api/${kind}/${this.id}`, {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || boardText("보드에 전송할 수 없습니다."));
    return data[kind];
  }
  async savePower() {
    this.powerBusy = true;
    this.paintPower();
    try {
      this.savedPower = {...await this.requestPower("power", this.draftPower)};
      this.data.powerSaved = true;
      this.data.powerApplied = false;
      notice(boardPhrase`${this.config.name}의 화면 설정을 저장했어요.`);
      await refresh();
    } catch (error) { notice(boardText(error.message)); }
    finally { this.powerBusy = false; this.paintPower(); }
  }
  async togglePower() {
    this.powerBusy = true;
    this.paintPower();
    try {
      const power = await this.requestPower("screen", {on:!this.data.screen.screenOn});
      if (!this.powerDirty()) this.draftPower = {...power};
      this.savedPower = {...power};
      notice(boardText("화면 제어를 보냈어요."));
      await refresh();
    } catch (error) { notice(boardText(error.message)); }
    finally { this.powerBusy = false; this.paintPower(); }
  }
  async startPairing() {
    this.bleMessage = "";
    this.pairBusy = true;
    this.paintPower();
    try {
      await this.requestPower("pairing", {});
      notice(boardText("페어링 모드를 보드에 요청했어요."));
      await refresh();
    } catch (error) { notice(boardText(error.message)); }
    finally { this.pairBusy = false; this.paintPower(); }
  }
  async connectBluetooth() {
    this.bleBusy = true;
    this.bleMessage = boardText("블루투스 기기를 선택하고 보드의 코드를 입력하세요.");
    this.paintPower();
    let step = "device", device;
    try {
      device = await navigator.bluetooth.requestDevice({filters:boardBluetoothFilters(this.id, this.data.name)});
      step = "connection";
      const server = await device.gatt.connect();
      step = "service";
      const service = await server.getPrimaryService(BLE_SERVICE);
      step = "characteristic";
      const characteristic = await service.getCharacteristic(BLE_INFO);
      step = "read";
      let data;
      const until = Date.now() + 90000;
      for (;;) {
        try {
          data = await characteristic.readValue();
          break;
        } catch (error) {
          if (!server.connected || Date.now() >= until) throw error;
          await new Promise(resolve => setTimeout(resolve, 950));
        }
      }
      if (data.byteLength < 4 || data.getUint8(0) !== 1) throw new Error(boardText("보드의 응답 형식이 올바르지 않아요."));
      this.bleMessage = boardPhrase`연결 확인 · 화면 ${data.getUint8(1) ? boardText("켜짐") : boardText("꺼짐")} · 밝기 ${data.getUint8(2)}%`;
      device.addEventListener("gattserverdisconnected", () => {
        this.bleMessage = boardText("블루투스 연결 끊김");
        this.paintPower();
      }, {once:true});
    } catch (error) {
      if (device?.gatt.connected) device.gatt.disconnect();
      this.bleMessage = error.name === "NotFoundError" ? boardText("기기 선택을 취소했어요.")
        : boardText("블루투스 연결을 완료하지 못했어요. 보드에 표시된 코드를 확인하세요.");
      console.warn("Bluetooth pairing:", step, error.message);
    } finally { this.bleBusy = false; this.paintPower(); }
  }
  async send() {
    this.sending = true;
    this.paint();
    const requested = clone(this.draft);
    try {
      const response = await fetch(`/api/layout/${this.id}`, {
        method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(requested)
      });
      const json = await response.json();
      if (!response.ok) throw new Error(json.error || boardText("전송 실패"));
      this.saved = clone(json.layout);
      this.data.saved = true;
      this.data.applied = false;
      notice(boardPhrase`${this.config.name}의 레이아웃을 저장했어요. 보드의 적용 응답을 기다립니다.`);
      await refresh();
    } catch (error) { notice(boardText(error.message) || boardText("레이아웃을 전송할 수 없습니다.")); }
    finally { this.sending = false; this.paint(); }
  }
}
const views = Object.entries(VARIANTS).map(([id, variant]) => new BoardView(id,variant));
let selectedBoard = "square";
let chooseBoard = true;
try {
  const savedBoard = localStorage.getItem("agent-board-profile");
  if (Object.hasOwn(VARIANTS, savedBoard)) { selectedBoard = savedBoard; chooseBoard = false; }
} catch {}

// Every board model in VARIANTS gets a button, so a new model needs no markup.
function boardButtons(attribute, className = "") {
  return Object.entries(VARIANTS).map(([id, {name}]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.setAttribute(attribute, id);
    const icon = document.createElement("span");
    icon.className = "ui-icon icon-" + id;
    icon.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.textContent = name;
    button.append(icon, label);
    return button;
  });
}
$("#board-picker").append(...boardButtons("data-board", "plain"));

function showSelectedBoard() {
  const picker = $("#board-picker");
  for (const button of picker.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.board === selectedBoard));
  }
  for (const view of views) {
    if (view.id !== selectedBoard && !view.root.hidden) view.resetPreviewInput();
    view.root.hidden = view.id !== selectedBoard;
  }
}

// Someone with one board should not see the other shape. Before the first connection both are shown.
function ownedBoards(data) {
  const ids = Object.keys(VARIANTS);
  const owned = ids.filter(id => data?.boards[id].method || data?.boards[id].lastMethod);
  return data?.demo || !owned.length ? ids : owned;
}

function selectBoard(id) {
  selectedBoard = id;
  chooseBoard = false;
  try { localStorage.setItem("agent-board-profile", selectedBoard); } catch {}
  showSelectedBoard();
  document.dispatchEvent(new CustomEvent("board-selected"));
}
$("#board-picker").addEventListener("click", event => {
  const button = event.target.closest("button[data-board]");
  if (button) selectBoard(button.dataset.board);
});
showSelectedBoard();

const ACTIVE_POLL_MS = 3200;
const HIDDEN_POLL_MS = 20000;
let pollTimer = null;
let sessionExpired = false;

function scheduleRefresh() {
  clearTimeout(pollTimer);
  pollTimer = null;
  if (sessionExpired) return;
  pollTimer = setTimeout(refresh, document.hidden ? HIDDEN_POLL_MS : ACTIVE_POLL_MS);
}

async function refresh() {
  if (updating) return;
  updating = true;
  clearTimeout(pollTimer);
  pollTimer = null;
  const host = $("#host");
  try {
    const response = await fetch("/api/status", {cache:"no-store", redirect:"manual"});
    const contentType = response.headers.get("content-type") || "";
    if (response.type === "opaqueredirect" || response.status === 401 ||
        (response.ok && !contentType.includes("application/json"))) {
      const expired = new Error("session-expired");
      expired.code = "session-expired";
      throw expired;
    }
    if (!response.ok) throw new Error(boardText("Mac 응답 없음"));
    latest = await response.json();
    hostUnavailable = false;
    sessionExpired = false;
    $("#board-error").hidden = true;
    if (chooseBoard) {
      if (!latest.boards.square.method && latest.boards.round.method || !ownedBoards(latest).includes("square")) selectedBoard = "round";
      chooseBoard = false;
    }
    document.dispatchEvent(new CustomEvent("agent-board-status", {detail:latest.hub}));
    const hostName = !latest.demo && latest.hostName;
    host.textContent = latest.demo ? boardText("로컬 예시")
      : hostName ? boardText("연결됨") : boardText("Mac 연결됨");
    host.title = hostName || "";
    if (hostName) {
      const label = document.createElement("span");
      label.textContent = hostName + " ·";
      host.prepend(label);
    }
    host.className = "pill live";
    renderUsage(latest.usage || []);
    for (const view of views) view.update(latest.boards[view.id]);
    showSelectedBoard();
    const access = $("#access");
    access.hidden = !latest.adminOrigin;
    if (latest.adminOrigin) access.textContent = boardPhrase`외부 콘솔 · ${latest.adminOrigin}` +
      (latest.adminAuth === "legacy" ? " · " + boardText("Access JWT 직접 검증 꺼짐") : "");
    access.title = latest.adminAuth === "legacy" ? boardText("remote_setup.py cloudflare로 팀 이름과 AUD를 등록하세요.") : "";
  } catch (error) {
    hostUnavailable = true;
    latest = null;
    const isExpired = error?.code === "session-expired";
    sessionExpired = isExpired;
    host.textContent = boardText(isExpired ? "세션 만료" : "Mac 응답 없음");
    host.title = "";
    host.className = "pill offline";
    const banner = $("#board-error");
    if (isExpired) {
      const reload = document.createElement("button");
      reload.type = "button";
      reload.className = "plain";
      reload.textContent = boardText("다시 로그인");
      reload.style.marginLeft = "10px";
      reload.addEventListener("click", () => location.reload());
      banner.replaceChildren(document.createTextNode(boardText("로그인 세션이 만료됐어요. 다시 로그인해 주세요.")), reload);
    } else {
      banner.textContent = boardText("Mac 대시보드가 응답하지 않아요. 호스트가 켜져 있는지 확인하세요. 자동으로 다시 연결합니다.");
    }
    banner.hidden = false;
    for (const view of views) {
      view.data.method = null; view.data.example = true;
      view.data.applied = false; view.data.buttonsApplied = false;
      view.data.supportsTouch = false; view.data.touchApplied = false;
      view.data.supportsDisplay = false; view.data.screen = {}; view.data.powerApplied = false; view.paint();
    }
  } finally {
    updating = false;
    document.dispatchEvent(new CustomEvent("desk-status", {detail:latest}));
    scheduleRefresh();
  }
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !sessionExpired) refresh();
  else scheduleRefresh();
});
refresh();
