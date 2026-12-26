/* The board's quota screen as SVG, in the same coordinates as firmware/AgentScreen/UsageView.h. */
const USAGE_COLORS = ["#d97757", "#4e8cff", "#10a37f"];  // Claude, Gemini and GPT brand colors.
const USAGE_NOTE = "#9c9bde", USAGE_LOW_COLOR = "#ff4d4d";
const USAGE_LOW = 20;

function usageTightest(tool) {
  return [...tool.windows].reverse().reduce((least, item) => item.left < least.left ? item : least);
}

function usageNote(item) {
  let minutes = Math.ceil((item.resets - Date.now() / 1000) / 60);
  if (minutes < 60) minutes = Math.ceil(minutes / 5) * 5;
  if (!item.resets || minutes <= 0) return item.left === 100 ? "Full" : `${item.label} limit`;
  const [size, unit] = minutes >= 2880 ? [1440, "d"] : minutes >= 60 ? [60, "h"] : [1, "m"];
  return `${item.label} resets ${Math.round(minutes / size)}${unit}`;
}

function boardUsage(tools, round) {
  const shown = tools.map((tool, index) => {
    if (!tool.windows.length) return {name:tool.name, left:null, note:"No data yet", color:USAGE_NOTE, noteColor:USAGE_NOTE};
    const item = usageTightest(tool);
    const low = item.left <= USAGE_LOW;
    return {name:tool.name, left:item.left, note:usageNote(item),
      color:low ? USAGE_LOW_COLOR : USAGE_COLORS[index], noteColor:low ? USAGE_LOW_COLOR : USAGE_NOTE};
  });
  const percent = (tool, unit) => tool.left === null ? "--" : tool.left + unit;
  const make = (tag, attributes, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const side = round ? 466 : 480;
  const svg = make("svg", {viewBox:`0 0 ${side} ${side}`, class:"board-usage", role:"img",
    "aria-label":shown.map(tool => `${tool.name} ${percent(tool, "%")}`).join(", ")});
  // A character of the board's font is 6 × 8 units, scaled by its size.
  const text = (value, x, y, size, fill, anchor = "start") => {
    const width = value.length * 6 * size - size;
    svg.append(make("text", {x, y:y + 7 * size, fill, "text-anchor":anchor, "font-size":9.6 * size,
      textLength:width, lengthAdjust:"spacingAndGlyphs"}, value));
  };
  if (!round) {
    text("Quota left", 240, 34, 3, "#57f0e7", "middle");
    shown.forEach((tool, index) => {
      const y = 84 + index * 126;
      text(tool.name, 46, y + 8, 4, tool.color);
      text(percent(tool, "%"), 430, y, 5, tool.color, "end");
      svg.append(make("rect", {x:46, y:y + 50, width:384, height:14, fill:"#21263a"}));
      svg.append(make("rect", {x:46, y:y + 50, width:3.84 * tool.left, height:14, fill:tool.color}));
      text(tool.note, 46, y + 74, 2, tool.noteColor);
    });
    return svg;
  }
  shown.forEach((tool, index) => {
    const radius = 206 - index * 22;
    const ring = {cx:233, cy:233, r:radius, fill:"none", "stroke-width":16};
    svg.append(make("circle", {...ring, stroke:"#21263a"}));
    if (tool.left) svg.append(make("circle", {...ring, stroke:tool.color, "stroke-linecap":"round", pathLength:100,
      "stroke-dasharray":`${tool.left} 100`, transform:"rotate(-90 233 233)"}));
  });
  text("Quota left", 233, 108, 2, "#57f0e7", "middle");
  shown.forEach((tool, index) => {
    const y = 156 + index * 64;
    text(tool.name, 116, y, 3, tool.color);
    text(tool.note.replace(/^.*(?=resets)/, ""), 116, y + 28, 2, tool.noteColor);
    text(percent(tool, ""), 350, y + 2, 5, tool.color, "end");
  });
  return svg;
}

/* Both limits of every tool on the overview page. */
const usageReset = new Intl.DateTimeFormat(boardLocale, {month:"short", day:"numeric", hour:"numeric", minute:"2-digit"});
const USAGE_WINDOWS = {"5h":boardText("5시간"), "Week":boardText("주간"), "Month":boardText("월간")};
let usageDrawn;

function renderUsage(tools) {
  const signature = JSON.stringify(tools);
  if (signature === usageDrawn) return;
  usageDrawn = signature;
  const element = (tag, className, text) => {
    const item = document.createElement(tag);
    if (className) item.className = className;
    if (text !== undefined) item.textContent = text;
    return item;
  };
  document.getElementById("agent-usage").hidden = !tools.length;
  document.getElementById("usage-list").replaceChildren(...tools.map((tool, index) => {
    const card = element("div", "usage-card");
    card.style.setProperty("--usage-color", USAGE_COLORS[index]);
    const head = element("div", "usage-head");
    head.append(element("strong", "", tool.name),
      element("span", "", tool.windows.length
        ? boardPhrase`${usageReset.format(new Date(tool.time * 1000))} 기준` : boardText("아직 기록이 없어요.")));
    card.append(head, ...tool.windows.map(item => {
      const line = element("div", "usage-line" + (item.left <= USAGE_LOW ? " low" : ""));
      const meter = element("meter");
      Object.assign(meter, {min:0, max:100, value:item.left});
      const label = USAGE_WINDOWS[item.label] || item.label;
      meter.setAttribute("aria-label", `${tool.name} ${label}`);
      line.append(element("span", "", label), meter, element("b", "", boardPhrase`${item.left}% 남음`),
        element("small", "", item.resets ? boardPhrase`${usageReset.format(new Date(item.resets * 1000))} 초기화` : ""));
      return line;
    }));
    return card;
  }));
}
