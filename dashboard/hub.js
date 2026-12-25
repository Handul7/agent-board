(() => {
  const get = id => document.getElementById(id);
  const states = {attention:boardText("승인 대기"), working:boardText("작업 중"), complete:boardText("완료"), failed:boardText("실패"), ready:boardText("대기")};
  const alertNames = {attention:boardText("승인 요청"), complete:boardText("작업 완료"), failed:boardText("작업 실패")};
  const sourceStates = {connected:boardText("연결 확인"), partial:boardText("일부 연결"), offline:boardText("응답 없음"), setup:boardText("설정 대기"), waiting:boardText("신호 대기")};
  const hookSignals = {UserPromptSubmit:boardText("작업 시작"), PreToolUse:boardText("도구 실행"), PermissionRequest:boardText("승인 요청"),
    PostToolUse:boardText("도구 실행 완료"), Stop:boardText("작업 종료"), Interrupt:boardText("작업 중단"), SessionEnd:boardText("세션 종료"),
    PostToolBatch:boardText("도구 실행 완료"), StopFailure:boardText("작업 실패"), PreInvocation:boardText("작업 중"), Elicitation:boardText("입력 요청"), ElicitationResult:boardText("입력 완료")};
  const pages = ["desk", "agents", "alerts", "boards"];
  const avatars = new Set(["RODI","JARVIS","YUL","LUDWIG","ANNE","ARGOS","DOTS"]);
  const dateFormat = new Intl.DateTimeFormat(boardLocale, {month:"short", day:"numeric", hour:"numeric", minute:"2-digit"});
  const relativeTime = new Intl.RelativeTimeFormat(boardLocale, {numeric:"always"});
  const canNotify = window.isSecureContext && "Notification" in window;
  let hub;
  let seenEvents;
  let snapshot;
  let sourceSnapshot;

  function element(tag, className, text) {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
  }

  function page() {
    const requested = location.hash.slice(1);
    if (!requested || requested === "desk") return "desk";
    return hub?.enabled && pages.includes(requested) ? requested : "boards";
  }

  function showPage() {
    const shown = page();
    for (const name of pages) {
      get(name + "-page").hidden = name !== shown;
      const link = get("hub-nav").querySelector('[data-page="' + name + '"]');
      link.hidden = !hub?.enabled && (name === "agents" || name === "alerts");
      if (name === shown) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
  }

  function summaryCard(kind, label, value) {
    const card = element("div", "agent-stat " + kind);
    const caption = element("span", "stat-caption");
    const iconName = {attention:"attention", working:"activity", complete:"check"}[kind];
    const icon = element("span", "ui-icon icon-" + iconName);
    icon.setAttribute("aria-hidden","true");
    caption.append(icon, element("span", "", label));
    card.append(caption, element("strong", "", String(value || 0)));
    return card;
  }

  function formatTime(at) {
    return at > 0 ? dateFormat.format(new Date(at * 1000)) : "";
  }

  function pendingAge(at) {
    const minutes = Math.floor((Date.now() / 1000 - at) / 60);
    if (minutes < 1) return boardText("방금 요청");
    if (minutes < 60) return relativeTime.format(-minutes, "minute") + boardText(" 요청");
    if (minutes < 1440) return relativeTime.format(-Math.floor(minutes / 60), "hour") + boardText(" 요청");
    return relativeTime.format(-Math.floor(minutes / 1440), "day") + boardText(" 요청");
  }

  function updatePendingAge() {
    for (const item of document.querySelectorAll("[data-pending-since]")) {
      const age = pendingAge(Number(item.dataset.pendingSince));
      if (age !== item.textContent) item.textContent = age;
    }
  }

  function readButton(ids, title) {
    const read = element("button", "plain alert-read", boardText("읽음"));
    read.type = "button";
    read.setAttribute("aria-label", title + boardText(" 읽음 처리"));
    read.addEventListener("click", () => readAlerts(ids));
    return read;
  }

  function chatLink(entry) {
    if (!/^codex:\/\/threads\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(entry.url || "")) return null;
    const link = element("a", "chat-link", boardText("원래 채팅 열기"));
    link.href = entry.url;
    return link;
  }

  function row(entry, alert = false, inGroup = false) {
    const state = alert ? entry.kind : entry.state;
    const item = element("li", "agent-row" + (alert && !entry.seen ? " unread" : ""));
    const external = entry.source && entry.source !== "Codex";
    const icon = element("span", "agent-avatar " + (entry.source === "OpenClaw" ? "claw" : external ? "external" : ""));
    if (!alert && avatars.has(entry.agent)) {
      const frame = element("span", "agent-avatar-frame");
      const image = element("img");
      image.src = "/" + entry.agent.toLowerCase() + ".png";
      image.alt = "";
      frame.append(image);
      icon.append(frame);
    } else icon.textContent = (entry.source || "Codex").charAt(0).toUpperCase();
    icon.setAttribute("aria-hidden", "true");
    const details = element("div", "agent-details");
    const waiting = !alert && state === "attention" && entry.time > 0;
    const occurred = element("time", "agent-origin", waiting ? pendingAge(entry.time) : formatTime(entry.time));
    if (entry.time > 0) occurred.dateTime = new Date(entry.time * 1000).toISOString();
    if (waiting) {
      occurred.dataset.pendingSince = entry.time;
      occurred.title = formatTime(entry.time);
    }
    const origin = element("span", "agent-origin", [entry.source, entry.agent !== entry.source ? entry.agent : ""].filter(Boolean).join(" · "));
    if (occurred.textContent) {
      if (inGroup) details.append(occurred);
      else origin.append(" · ", occurred);
    }
    if (!inGroup) {
      details.append(origin, element("strong", "agent-title", entry.title));
      const link = chatLink(entry);
      if (link) details.append(link);
    }
    const status = element("span", "task-state " + state,
      alert ? (state === "attention" ? boardText("이전 승인 요청") : alertNames[state]) : states[state]);
    if (!inGroup) item.append(icon);
    item.append(details, status);
    if (alert && !entry.seen) item.append(readButton([entry.id], entry.title));
    return item;
  }

  function renderTasks(id, items, empty) {
    get(id).replaceChildren(...(items.length ? items.map(task => row(task)) : [element("li", "agent-empty", empty)]));
  }

  function sourceCard(source, state, details) {
    const card = element("details", "source-card");
    card.dataset.source = source;
    card.dataset.state = state;
    const previous = get("agent-sources").querySelector(`[data-source="${source}"]`);
    card.open = previous?.dataset.state === state ? previous.open : ["partial", "offline"].includes(state);
    const head = element("summary", "source-card-head");
    head.append(element("strong", "", source), element("span", "source-status " + state, sourceStates[state]));
    const fields = element("dl", "source-details");
    for (const [key, value] of details) {
      const field = element("div");
      field.append(element("dt", "", key), element("dd", "", value));
      fields.append(field);
    }
    card.append(head, fields);
    return card;
  }

  function sourceDetails(name, source) {
    const lastSignal = formatTime(source.lastSignal);
    if (source.total) {
      // These sources report through hooks. The others are polled.
      const hooks = [[boardText("이벤트 훅"), boardPhrase`${source.registered} / ${source.total} 등록`]];
      if (name === "Codex") hooks.push([boardText("채팅 목록"), source.chatsAvailable ? boardText("읽기 확인") : boardText("읽기 대기")]);
      hooks.push([boardText("마지막 작업 신호"), lastSignal ? [lastSignal, hookSignals[source.event]].filter(Boolean).join(" · ") : boardText("수신 기록 없음")]);
      return hooks;
    }
    const details = [[boardText("게이트웨이"), source.registered ? boardText("로컬 연결 설정됨") : boardText("설정 대기")]];
    if (source.approvalTotal) details.push([boardText("승인 목록 조회"), source.approvalChecks == null
      ? boardText("응답 대기") : boardPhrase`${source.approvalChecks} / ${source.approvalTotal} 확인`]);
    details.push([boardText("마지막 응답"), lastSignal || boardText("응답 기록 없음")]);
    return details;
  }

  function renderSources(sources) {
    // Codex first, then every connected adapter in the order the host reports them.
    const names = ["Codex", ...Object.keys(sources).filter(name => name !== "Codex")];
    get("agent-sources").replaceChildren(...names.filter(name => typeof sources[name] === "object")
      .map(name => sourceCard(name, sources[name].state, sourceDetails(name, sources[name]))));
  }

  function renderContent() {
    const pending = hub.tasks.filter(task => task.state === "attention");
    const working = hub.tasks.filter(task => task.state === "working");
    const history = hub.tasks.filter(task => task.state !== "attention" && task.state !== "working");
    get("agent-counts").replaceChildren(
      summaryCard("attention", boardText("승인 대기"), hub.counts.attention),
      summaryCard("working", boardText("작업 중"), hub.counts.working),
      summaryCard("complete", boardText("오늘 완료"), hub.counts.complete)
    );
    renderTasks("agent-pending", pending, boardText("승인 대기 중인 작업이 없어요."));
    renderTasks("agent-working", working, boardText("진행 중인 작업이 없어요."));
    renderTasks("agent-history", history, boardText("완료하거나 대기 중인 작업이 없어요."));
    get("agent-history-count").textContent = history.length ? String(history.length) : "";

    get("alert-summary").textContent = hub.unread ? boardText("읽지 않은 알림 ") + hub.unread + boardText("개") : boardText("읽지 않은 알림이 없어요.");
    get("unread-count").textContent = hub.unread;
    get("unread-count").hidden = !hub.unread;
    get("read-alerts").disabled = !hub.unread;
    renderAlerts(pending);
  }

  function renderAlerts(pending) {
    const activeEvents = new Set();
    const current = pending.map(task => {
      const events = hub.alerts.filter(alert => alert.kind === "attention" && alert.source === task.source &&
        alert.session === task.id && task.time > 0 && alert.time >= task.time);
      events.forEach(alert => activeEvents.add(alert.id));
      const unread = events.filter(alert => !alert.seen);
      const item = row(task);
      if (unread.length) item.append(readButton(unread.map(alert => alert.id), task.title));
      return item;
    });
    get("alert-pending").replaceChildren(...(current.length ? current :
      [element("li", "agent-empty", boardText("지금 승인할 요청이 없어요."))]));
    const list = get("hub-alerts");
    const opened = new Set([...list.querySelectorAll("details[open]")].map(group => group.dataset.key));
    const groups = new Map();
    for (const alert of hub.alerts) {
      if (activeEvents.has(alert.id)) continue;
      const key = alert.session ? JSON.stringify([alert.source, alert.session]) : alert.id;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(alert);
    }
    const items = [...groups].map(([key, entries]) => {
      if (entries.length === 1) {
        const item = row(entries[0], true);
        item.classList.add("alert-group");
        return item;
      }
      const item = element("li", "alert-group");
      const group = element("details");
      group.dataset.key = key;
      group.open = opened.has(key);
      const summary = element("summary", "alert-group-head");
      const info = element("span", "agent-details");
      const newest = entries[0];
      info.append(element("strong", "agent-title", newest.title),
        element("span", "agent-origin", [newest.source, formatTime(newest.time)].filter(Boolean).join(" · ")));
      const unread = entries.filter(alert => !alert.seen).length;
      summary.append(info, element("span", "feed-count", boardPhrase`${entries.length}건`));
      if (unread) summary.append(element("span", "task-state attention", boardPhrase`안 읽음 ${unread}`));
      const history = element("ul", "agent-list");
      history.append(...entries.map(alert => row(alert, true, true)));
      group.append(summary);
      const link = chatLink(newest);
      if (link) {
        const actions = element("div", "alert-group-actions");
        actions.append(link);
        group.append(actions);
      }
      group.append(history);
      item.append(group);
      return item;
    });
    list.replaceChildren(...(items.length ? items : [element("li", "agent-empty", boardText("아직 기록된 알림이 없어요."))]));
  }

  async function save(path, data) {
    const response = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || boardText("변경 사항을 저장할 수 없습니다."));
    return result;
  }

  async function readAlerts(ids) {
    try {
      await save("/api/alerts/read", {ids});
      await refresh();
    } catch (error) { notice(boardText(error.message)); }
  }

  function announce(alerts) {
    const previous = seenEvents;
    seenEvents = new Set(alerts.map(alert => alert.id));
    if (!previous) return;
    const recent = alerts.filter(alert => !alert.seen && !previous.has(alert.id));
    if (!recent.length) return;
    const alert = recent.find(item => item.kind === "attention") || recent[0];
    const title = alert.source + " · " + alertNames[alert.kind];
    notice(title + " · " + alert.title);
    if (canNotify && Notification.permission === "granted" && document.hidden) {
      try { new Notification(title, {tag:alert.id, body:alert.title}); } catch { /* The inbox remains available. */ }
    }
  }

  document.addEventListener("agent-board-status", event => {
    hub = event.detail;
    const toggle = get("hub-mode");
    toggle.hidden = !hub;
    toggle.textContent = hub?.enabled ? boardText("기존 보드 화면으로 전환") : boardText("에이전트 현황 켜기");
    if (hub?.enabled) {
      const {sources, ...content} = hub;
      const sourceSignature = JSON.stringify(sources);
      if (sourceSignature !== sourceSnapshot && typeof sources.Codex === "object") {
        renderSources(sources);
        sourceSnapshot = sourceSignature;
      }
      const signature = JSON.stringify(content);
      if (signature !== snapshot) {
        renderContent();
        announce(hub.alerts);
        snapshot = signature;
      }
      updatePendingAge();
    } else {
      seenEvents = null;
      snapshot = null;
      sourceSnapshot = null;
    }
    showPage();
  });

  get("read-alerts").addEventListener("click", () => readAlerts(hub.alerts.filter(alert => !alert.seen).map(alert => alert.id)));
  get("hub-mode").addEventListener("click", async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await save("/api/hub-mode", {enabled:!hub.enabled});
      history.replaceState(null, "", "#boards");
      await refresh();
    } catch (error) { notice(boardText(error.message)); }
    finally { button.disabled = false; }
  });
  if (canNotify && Notification.permission !== "denied") {
    const button = get("notify-browser");
    const label = button.querySelector(".notify-label");
    button.hidden = false;
    button.disabled = Notification.permission === "granted";
    if (button.disabled) label.textContent = boardText("브라우저 알림 켜짐");
    button.addEventListener("click", async () => {
      try {
        const permission = await Notification.requestPermission();
        button.disabled = permission !== "default";
        label.textContent = permission === "granted" ? boardText("브라우저 알림 켜짐") : boardText("브라우저 알림 켜기");
        notice(permission === "granted" ? boardText("페이지가 열린 동안 브라우저 알림을 받을 수 있어요.") : boardText("브라우저 알림 권한이 필요해요."));
      } catch { notice(boardText("이 브라우저에서 알림 권한을 열 수 없습니다.")); }
    });
  }
  window.addEventListener("hashchange", showPage);
  showPage();
})();
