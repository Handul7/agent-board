// The dashboard and boards share a little-endian RGB565 portrait format.
const BoardPortraits = (() => {
  const width = 64, height = 40;
  const background = 0x0842;

  async function encode(file) {
    if (!file || !["image/png","image/jpeg","image/webp"].includes(file.type) || file.size > 5 * 1024 * 1024)
      throw new Error(boardText("이미지를 불러오지 못했어요."));
    const image = await createImageBitmap(file);
    try {
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d", {willReadFrequently:true});
      const scale = Math.min(width / image.width, height / image.height);
      const w = Math.max(1,Math.round(image.width * scale)), h = Math.max(1,Math.round(image.height * scale));
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(image, Math.floor((width - w) / 2), Math.floor((height - h) / 2), w, h);
      const rgba = ctx.getImageData(0,0,width,height).data;
      let binary = "";
      for (let i = 0; i < rgba.length; i += 4) {
        const rgb = rgba[i + 3] < 128 ? background :
          ((rgba[i] >> 3) << 11) | ((rgba[i + 1] >> 2) << 5) | (rgba[i + 2] >> 3);
        binary += String.fromCharCode(rgb & 255, rgb >> 8);
      }
      return btoa(binary);
    } finally {
      image.close();
    }
  }

  function attach(canvas, actor, state, pixels) {
    if (!pixels) {
      canvas.customPortrait = null;
      BoardMotion.attach(canvas, actor, state);
      return;
    }
    if (canvas.customPortrait === pixels) return;
    canvas.motion = null;
    canvas.customPortrait = pixels;
    const bytes = atob(pixels);
    const tile = document.createElement("canvas");
    tile.width = width;
    tile.height = height;
    const painter = tile.getContext("2d");
    const output = painter.createImageData(width,height);
    for (let index = 0; index < width * height; ++index) {
      const rgb = bytes.charCodeAt(index * 2) | (bytes.charCodeAt(index * 2 + 1) << 8);
      output.data[index * 4] = Math.round(((rgb >> 11) & 31) * 255 / 31);
      output.data[index * 4 + 1] = Math.round(((rgb >> 5) & 63) * 255 / 63);
      output.data[index * 4 + 2] = Math.round((rgb & 31) * 255 / 31);
      output.data[index * 4 + 3] = rgb === background ? 0 : 255;
    }
    painter.putImageData(output,0,0);
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0,0,canvas.width,canvas.height);
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(tile,0,0,canvas.width,canvas.height);
  }

  return {encode, attach};
})();
