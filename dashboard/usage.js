/* The board's idle and quota screens as SVG, in the same coordinates as firmware/AgentScreen/UsageView.h. */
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

const usagePercent = (tool, unit) => tool.left === null ? "--" : tool.left + unit;

function usageShown(tools) {
  return tools.map((tool, index) => {
    if (!tool.windows.length) return {name:tool.name, left:null, note:"No data yet", color:USAGE_NOTE, noteColor:USAGE_NOTE};
    const item = usageTightest(tool);
    const low = item.left <= USAGE_LOW;
    return {name:tool.name, left:item.left, note:usageNote(item),
      color:low ? USAGE_LOW_COLOR : USAGE_COLORS[index], noteColor:low ? USAGE_LOW_COLOR : USAGE_NOTE};
  });
}

function boardPicture(side, label) {
  const make = (tag, attributes, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const svg = make("svg", {viewBox:`0 0 ${side} ${side}`, class:"board-usage", role:"img", "aria-label":label});
  // A character of the board's font is 6 × 8 units, scaled by its size.
  const text = (value, x, y, size, fill, anchor = "start") => {
    const width = value.length * 6 * size - size;
    svg.append(make("text", {x, y:y + 7 * size, fill, "text-anchor":anchor, "font-size":9.6 * size,
      textLength:width, lengthAdjust:"spacingAndGlyphs"}, value));
  };
  return {svg, make, text};
}

/* The idle screen, the same on both boards: one ring of three parts around the time. temperature: 3C or empty. */
function boardIdle(tools, round, temperature) {
  const side = round ? 466 : 480, middle = side / 2;
  const shown = usageShown(tools), now = new Date();
  const clock = [now.getHours(), now.getMinutes()].map(value => String(value).padStart(2, "0")).join(":");
  const [, month, day] = now.toDateString().split(" ");
  const date = `${now.toDateString().slice(0, 3)} ${Number(day)} ${month}`;
  const degrees = temperature && `${temperature.slice(0, -1)}°${temperature.slice(-1)}`;
  const {svg, make, text} = boardPicture(side, [clock, date, degrees,
    ...shown.map(tool => `${tool.name} ${usagePercent(tool, "%")}`)].filter(Boolean).join(", "));
  const part = 2 * Math.PI / shown.length, gap = 0.13, radius = 207;
  const arc = (from, to, color) => {
    const point = angle => `${middle + radius * Math.sin(angle)} ${middle - radius * Math.cos(angle)}`;
    svg.append(make("path", {d:`M ${point(from)} A ${radius} ${radius} 0 ${to - from > Math.PI ? 1 : 0} 1 ${point(to)}`,
      fill:"none", stroke:color, "stroke-width":14, "stroke-linecap":"round"}));
  };
  shown.forEach((tool, index) => {
    const from = Math.PI + index * part + gap / 2, length = part - gap;
    arc(from, from + length, "#21263a");
    if (tool.left) arc(from, from + length * tool.left / 100, tool.color);
  });
  text(clock, middle, middle - 116, 10, "#ffffff", "middle");
  const width = (value, size) => value.length * 6 * size - size;
  const total = width(date, 3) + (temperature ? 26 + width(temperature.slice(0, -1), 3) + 16 + width("C", 3) : 0);
  let x = middle - total / 2;
  text(date, x, middle - 10, 3, USAGE_NOTE);
  if (temperature) {
    x += width(date, 3) + 26;
    text(temperature.slice(0, -1), x, middle - 10, 3, "#ffffff");
    x += width(temperature.slice(0, -1), 3) + 4;
    svg.append(make("rect", {x:x + 1, y:middle - 9, width:6, height:6, fill:"none", stroke:"#ffffff", "stroke-width":2}));
    text(temperature.slice(-1), x + 12, middle - 10, 3, "#ffffff");
  }
  shown.forEach((tool, index) => {
    const center = middle + (2 * index - shown.length + 1) * 50;
    text(tool.name, center, middle + 52, 2, tool.color, "middle");
    text(usagePercent(tool, "%"), center, middle + 78, 3, tool.color, "middle");
  });
  return svg;
}

function boardUsage(tools, round) {
  const shown = usageShown(tools), side = round ? 466 : 480;
  const {svg, make, text} = boardPicture(side, shown.map(tool => `${tool.name} ${usagePercent(tool, "%")}`).join(", "));
  if (!round) {
    text("Quota left", 240, 34, 3, "#57f0e7", "middle");
    shown.forEach((tool, index) => {
      const y = 84 + index * 126;
      text(tool.name, 46, y + 8, 4, tool.color);
      text(usagePercent(tool, "%"), 430, y, 5, tool.color, "end");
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
    text(usagePercent(tool, ""), 350, y + 2, 5, tool.color, "end");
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
