/* The board's quota screen as SVG, in the same coordinates as firmware/AgentScreen/UsageView.h. */
const USAGE_COLORS = ["#63cfff", "#b59aff", "#7be3a5"];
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
  const shown = tools.slice(0, 3).map((tool, index) => {
    const item = usageTightest(tool);
    return {name:tool.name, left:item.left, note:usageNote(item),
      color:item.left <= USAGE_LOW ? "#ffa552" : USAGE_COLORS[index]};
  });
  const make = (tag, attributes, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const side = round ? 466 : 480;
  const svg = make("svg", {viewBox:`0 0 ${side} ${side}`, class:"board-usage", role:"img",
    "aria-label":shown.map(tool => `${tool.name} ${tool.left}%`).join(", ")});
  // A character of the board's font is 6 × 8 units, scaled by its size.
  const text = (value, x, y, size, fill, anchor = "start") => {
    const width = value.length * 6 * size - size;
    svg.append(make("text", {x, y:y + 7 * size, fill, "text-anchor":anchor, "font-size":9.6 * size,
      textLength:width, lengthAdjust:"spacingAndGlyphs"}, value));
  };
  if (!round) {
    const pitch = shown.length === 3 ? 126 : 150;
    text("Quota left", 240, 34, 3, "#57f0e7", "middle");
    shown.forEach((tool, index) => {
      const y = 84 + (378 - pitch * shown.length) / 2 + index * pitch;
      text(tool.name, 46, y + 16, 3, tool.color);
      text(`${tool.left}%`, 430, y, 5, tool.color, "end");
      svg.append(make("rect", {x:46, y:y + 50, width:384, height:14, fill:"#21263a"}));
      svg.append(make("rect", {x:46, y:y + 50, width:3.84 * tool.left, height:14, fill:tool.color}));
      text(tool.note, 46, y + 74, 2, "#9c9bde");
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
  const full = shown.length === 3;
  text("Quota left", 233, full ? 110 : 92, 2, "#57f0e7", "middle");
  if (full) {
    shown.forEach((tool, index) => {
      const y = 158 + index * 64;
      text(tool.name, 116, y, 2, tool.color);
      text(tool.note.replace(/^.*(?=resets)/, ""), 116, y + 22, 2, "#9c9bde");
      text(String(tool.left), 350, y, 5, tool.color, "end");
    });
    return svg;
  }
  const single = shown.length === 1;
  const size = single ? 9 : 5, name = single ? 4 : 3, block = 8 * (size + name + 2) + 18;
  shown.forEach((tool, index) => {
    const y = 233 + (single ? 0 : 12) - (block * shown.length + 22 * (shown.length - 1)) / 2 + index * (block + 22);
    text(tool.name, 233, y, name, tool.color, "middle");
    text(`${tool.left}%`, 233, y + 8 * name + 10, size, tool.color, "middle");
    text(tool.note, 233, y + 8 * (name + size) + 18, 2, "#9c9bde", "middle");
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
  document.getElementById("usage-list").replaceChildren(...tools.map(tool => {
    const card = element("div", "usage-card");
    const head = element("div", "usage-head");
    head.append(element("strong", "", tool.name),
      element("span", "", boardPhrase`${usageReset.format(new Date(tool.time * 1000))} 기준`));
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
