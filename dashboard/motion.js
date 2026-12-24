// Motion shared by the dashboard and the device-frame packer.
const BoardMotion = (() => {
  const portraits = {};
  const actors = ["rodi", "jarvis", "yul", "ludwig", "anne", "argos", "dots"];
  const states = ["ready", "working", "attention", "complete"];
  const period = {ready:14000, working:9600};
  const originalSize = {width: 144, height: 112};
  // x, top, width, height, adjacent face-color sample x, resting eyelid y
  const eyes = {
    rodi: [[64, 63, 7, 11, 62, 69], [88, 63, 11, 11, 87, 69]],
    ludwig: [[54, 60, 5, 9, 52, 66], [82, 60, 7, 9, 80, 66]],
    dots: [[43, 54, 10, 17, 41, 64], [67, 54, 10, 17, 65, 64]],
  };
  const eyelidColor = {rodi: "#2e2231", ludwig: "#302130", dots: "#f8f1cb"};

  function portraitFrame(img, key, frame) {
    const result = document.createElement("canvas");
    const {width, height} = originalSize;
    result.width = width;
    result.height = height;
    const art = result.getContext("2d");
    art.drawImage(img, 0, 0, width, height, 0, 0, width, height);
    if (frame === "open" || !eyes[key]) return result;

    for (const [x, y, w, h, sample, lid] of eyes[key]) {
      const face = art.getImageData(sample, y, 1, h).data;
      for (let row = 0; row < h; row++) {
        const [r, g, b] = face.subarray(row * 4, row * 4 + 3);
        art.fillStyle = `rgb(${r} ${g} ${b})`;
        art.fillRect(x, y + row, w, 1);
      }
      art.fillStyle = eyelidColor[key];
      if (frame === "half") {
        const pupilWidth = key === "dots" ? w : 5;
        const pupilX = Math.floor(x + (w - pupilWidth) / 2);
        const pupilHeight = key === "dots" ? 7 : 5;
        art.fillRect(pupilX + 1, lid - 2, pupilWidth - 2, pupilHeight);
        art.fillRect(pupilX, lid - 1, pupilWidth, pupilHeight - 2);
      } else {
        art.fillRect(x + 1, lid, w - 2, 2);
        art.fillRect(x, lid - 1, 1, 2);
        art.fillRect(x + w - 1, lid - 1, 1, 2);
      }
    }
    return result;
  }


  function layer(width, height) {
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    return canvas;
  }

  function separateBaton(art) {
    const {width, height} = art;
    const body = layer(width, height), baton = layer(width, height);
    const bodyCtx = body.getContext("2d", {willReadFrequently: true});
    const batonCtx = baton.getContext("2d");
    bodyCtx.drawImage(art, 0, 0);
    const pixels = bodyCtx.getImageData(0, 0, width, height);
    const isolated = batonCtx.createImageData(width, height);
    for (let y = 53; y <= 91; y++) {
      const center = Math.round(15 + (y - 56) * 0.72);
      for (let x = center - 6; x <= center + 6; x++) {
        const i = (y * width + x) * 4;
        isolated.data.set(pixels.data.subarray(i, i + 4), i);
        pixels.data[i + 3] = 0;
      }
    }
    bodyCtx.putImageData(pixels, 0, 0);
    batonCtx.putImageData(isolated, 0, 0);
    return {body, baton};
  }

  async function load(key) {
    if (!actors.includes(key)) throw new Error("Unknown board character");
    const img = new Image();
    img.src = "/" + key + ".png";
    await img.decode();
    portraits[key] = Object.fromEntries(["open", "half", "closed"].map(frame => {
      const still = portraitFrame(img, key, frame);
      return [frame, {still, ...(key === "rodi" ? separateBaton(still) : {})}];
    }));
  }

  function pulse(time, start, duration) {
    const progress = (time - start) / duration;
    return progress > 0 && progress < 1 ? Math.sin(progress * Math.PI) ** 2 : 0;
  }

  function ease(time, start, duration) {
    const progress = Math.min(1, Math.max(0, (time - start) / duration));
    return progress * progress * (3 - 2 * progress);
  }

  function blink(time, start) {
    const age = time - start;
    if (age < 0 || age >= 190) return "open";
    return age < 45 || age >= 115 ? "half" : "closed";
  }

  function pose(state, actor, time) {
    let frame = "open";
    let x = 0, y = 0, tilt = 0, baton = 0, stretch = 1;

    if (state === "ready") {
      const breath = pulse(time, 55, 1250);
      y = -4 * breath;
      stretch += 0.022 * breath;
      frame = blink(time, 600);
    } else if (state === "working") {
      const first = pulse(time, 80, 360);
      const second = pulse(time, 475, 375);
      if (actor === "rodi") {
        baton = 0.20 * first - 0.105 * second;
        y = -4 * first - 3 * second;
        tilt = 0.013 * first;
      } else if (actor === "ludwig") {
        const read = ease(time, 75, 240) - ease(time, 555, 380);
        tilt = 0.047 * read;
        y = 6 * read;
        stretch -= 0.026 * read;
      } else {
        x = 5 * first - 4 * second;
        y = -10 * first - 6 * second;
        stretch += 0.025 * first - 0.025 * pulse(time, 420, 155);
      }
      frame = blink(time, 920);
    } else if (state === "attention") {
      const listen = ease(time, 55, 220) - 0.32 * ease(time, 325, 340);
      y = -7 * listen;
      x = (actor === "dots" ? 4 : -2) * listen;
      tilt = -0.036 * listen;
      stretch += 0.018 * listen;
    } else if (state === "complete") {
      const jump = pulse(time, 100, 650);
      const settle = pulse(time, 615, 360);
      y = 2 * pulse(time, 0, 140) - 15 * jump + 2 * settle;
      stretch += 0.018 * jump - 0.046 * settle;
      frame = blink(time, 365);
    }
    return {
      frame, x: Math.round(x), y: Math.round(y),
      tilt: Math.round(tilt * 500) / 500, baton: Math.round(baton * 100) / 100,
      stretch: Math.round(stretch * 200) / 200,
    };
  }

  function drawPortrait(ctx, key, motion, cx, cy, width) {
    const art = portraits[key]?.[motion.frame];
    if (!art) return;
    const {width: sourceWidth, height: sourceHeight} = originalSize;
    const scale = width / sourceWidth;
    const left = Math.round(cx - width / 2);
    const top = Math.round(cy - sourceHeight * scale / 2);
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    ctx.translate(left + motion.x, top + motion.y);
    ctx.scale(scale, scale);
    if (motion.tilt || motion.stretch !== 1) {
      ctx.translate(71, 99);
      ctx.rotate(motion.tilt);
      ctx.scale(1, motion.stretch);
      ctx.translate(-71, -99);
    }
    if (motion.baton) {
      ctx.drawImage(art.body, 0, 0);
      ctx.translate(39, 91);
      ctx.rotate(motion.baton);
      ctx.drawImage(art.baton, -39, -91);
    } else {
      ctx.drawImage(art.still, 0, 0);
    }
    ctx.restore();
  }
  const glyphs = {
    working: {
      rows: [
        "....r....",
        "....r....",
        "...rrr...",
        "..rrhrr..",
        "rrrhhhrrr",
        "..rrhrr..",
        "...rrr...",
        "....r....",
        "....r....",
      ],
      ink: {r: "#92a8ff", h: "#e2edff"},
    },
    smallStar: {
      rows: [
        "...r...",
        "...r...",
        "..rrr..",
        "rrrhrrr",
        "..rrr..",
        "...r...",
        "...r...",
      ],
      ink: {r: "#a2b5ff", h: "#e4ebff"},
    },
    smallFlower: {
      rows: [
        ".pp.pp.",
        "phppphp",
        "ppyhypp",
        ".pyyyp.",
        "ppyyypp",
        "phppphp",
        ".pp.pp.",
      ],
      ink: {p: "#92dbad", h: "#ddf8d7", y: "#ffe298"},
    },
    smallQuestion: {
      rows: [
        ".hhhha.",
        "hh..haa",
        "hh...aa",
        "....haa",
        "...haa.",
        "..haa..",
        "..hh...",
        ".......",
        "..hh...",
        "..hh...",
      ],
      ink: {h: "#ffd18b", a: "#ffac55"},
    },
    attention: {
      rows: [
        "..eeeeeee..",
        ".eedddddee.",
        ".eddhhhhde.",
        ".edhhddhde.",
        ".eddddhhde.",
        ".edddhhdde.",
        ".eddddddde.",
        ".edddhhdde.",
        ".eedddddee.",
        "..eeeeeee..",
        "......ee...",
      ],
      ink: {e: "#be7b4e", d: "#221916", h: "#ffc477"},
    },
    bud: {
      rows: [
        "...........",
        "...........",
        "...........",
        "....ppp....",
        "....php....",
        "....php....",
        ".....s.....",
        ".....s.....",
        "...s.s.s...",
        "....sss....",
        "...........",
      ],
      ink: {p: "#8ee0b4", h: "#f4d583", s: "#57ae79"},
    },
    complete: {
      rows: [
        "....ppp....",
        "....php....",
        ".ppppppppp.",
        ".phpyyyphp.",
        ".pppyyyppp.",
        "...pyyyp...",
        "..phppphp..",
        "..ppp.ppp..",
        ".....s.....",
        "...s.s.s...",
        "....sss....",
      ],
      ink: {p: "#8fe3bb", h: "#d9fce4", y: "#ffe291", s: "#58ad78"},
    },
  };

  const mainEffectAnchors = {
    working: [394, 150],
    attention: [415, 194],
    bud: [397, 152],
    complete: [397, 152],
  };
  const accentAnchors = [[107, 148], [402, 281]];

  function effectFor(state, time) {
    if (state === "working") {
      const first = pulse(time, 80, 360);
      const second = pulse(time, 475, 375);
      const flare = Math.round(Math.max(first, 0.76 * second) * 8) / 8;
      const left = Math.round(first * 8) / 8;
      const right = Math.round(second * 8) / 8;
      return [
        ["working", 7, 0.74 + 0.26 * flare, 0.20 * flare],
        ["smallStar", 4, 0.66 + 0.29 * left],
        ["smallStar", 3, 0.64 + 0.27 * right],
      ];
    }
    if (state === "attention") {
      return [["attention", 6, 1], ["smallQuestion", 4, 0.92], ["smallQuestion", 3, 0.85]];
    }
    if (state === "complete") {
      const bloom = time >= 315;
      return [
        [bloom ? "complete" : "bud", 6, 1],
        ["smallFlower", 4, time >= 315 ? 0.88 : 0],
        ["smallFlower", 3, time >= 460 ? 0.84 : 0],
      ];
    }
    return [];
  }

  // Keep the visual language fixed while clearing Anne's wide hair and Yul's headpiece.
  function effectAnchor(actor, glyph, index) {
    if (actor === "anne" && index < 2) {
      if (glyph === "working" || glyph === "smallStar") return index ? [88,128] : [418,192];
      if (glyph === "attention" || glyph === "smallQuestion") return index ? [88,124] : [424,214];
      return index ? [86,116] : [418,188];
    }
    if (actor === "yul" && glyph === "working") return [408,160];
    return index ? accentAnchors[index - 1] : mainEffectAnchors[glyph];
  }

  function drawEffects(ctx, effects, actor) {
    for (const [index, [glyph, cell, glow, halo]] of effects.entries()) {
      if (!glow) continue;
      const [x, y] = effectAnchor(actor, glyph, index);
      const {rows, ink} = glyphs[glyph];
      const left = Math.round(x - rows[0].length * cell / 2);
      const top = Math.round(y - rows.length * cell / 2);
      ctx.save();
      if (halo) {
        const radius = 38;
        const light = ctx.createRadialGradient(x, y, 4, x, y, radius);
        light.addColorStop(0, "#9aacff");
        light.addColorStop(1, "#9aacff00");
        ctx.globalAlpha = halo;
        ctx.fillStyle = light;
        ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
      }
      ctx.globalAlpha = glow;
      for (const [row, line] of rows.entries()) {
        for (let column = 0; column < line.length; column++) {
          const color = ink[line[column]];
          if (!color) continue;
          ctx.fillStyle = color;
          ctx.fillRect(left + column * cell, top + row * cell, cell, cell);
        }
      }
      ctx.restore();
    }
  }

  // The transparent tile covers x=0..480 and y=74..374 on the design canvas.
  function paint(canvas, actor, state, time) {
    const g = canvas.getContext("2d", {willReadFrequently:true});
    g.save();
    g.clearRect(0, 0, canvas.width, canvas.height);
    g.scale(canvas.width / 480, canvas.height / 300);
    g.translate(0, -74);
    drawEffects(g, effectFor(state, time), actor);
    drawPortrait(g, actor, pose(state, actor, time), 240, 227, 362);
    g.restore();
  }
  const pending = new Map();
  function prepare(key) {
    if (!pending.has(key)) pending.set(key, load(key).catch(error => {pending.delete(key); throw error;}));
    return pending.get(key);
  }
  const stepMs = 50;
  const endMs = 1350;
  function attach(canvas, actor, state) {
    const previous = canvas.motion;
    if (previous?.actor === actor && previous?.state === state) return;
    const animation = {actor, state};
    canvas.motion = animation;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    prepare(actor).then(() => {
      const start = performance.now();
      let last = -1;
      function render(now) {
        if (canvas.motion !== animation || !canvas.isConnected) return;
        const elapsed = Math.max(0, now - start);
        const age = reduced ? endMs : period[state] ? elapsed % period[state] : elapsed;
        const frame = Math.floor(Math.min(endMs, age) / stepMs);
        if (frame !== last) paint(canvas, actor, state, frame * stepMs);
        last = frame;
        if (!reduced && (period[state] || age < endMs)) {
          const wait = period[state] && age >= endMs ? period[state] - age : stepMs - age % stepMs;
          setTimeout(() => requestAnimationFrame(render), Math.max(1, wait));
        }
      }
      render(start);
    }).catch(error => { if (canvas.motion === animation) canvas.motion = null; console.error(error); });
  }
  return {actors, states, prepare, paint, attach, stepMs, endMs};
})();
