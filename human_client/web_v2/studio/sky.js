// A deterministic landscape, drawn once at the current display resolution.
export function landscape() {
  const sky = document.querySelector('.gate-sky');
  const canvas = document.createElement('canvas');
  sky.replaceChildren(canvas);
  const signature = document.createElement('div');
  signature.className = 'signature';
  signature.innerHTML = '<span>◈ &nbsp; STUDIO &nbsp; / &nbsp; 03</span><strong>Cyberspace</strong>';
  sky.append(signature);
  const context = canvas.getContext('2d');
  if (!context) return;
  function draw() {
    const w = sky.clientWidth,
      h = sky.clientHeight;
    if (!w || !h) return;
    const scale = Math.min(devicePixelRatio, 2);
    canvas.width = w * scale;
    canvas.height = h * scale;
    context.scale(scale, scale);
    let seed = 671;
    const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const horizon = h * 0.66;
    const x = w * 0.49,
      y = h * 0.49,
      r = Math.min(w * 0.19, h * 0.165);
    const glow = context.createRadialGradient(x, y, 0, x, y, h * 0.7);
    glow.addColorStop(0, '#f98d84');
    glow.addColorStop(0.32, '#533f86');
    glow.addColorStop(0.67, '#182143');
    glow.addColorStop(1, '#0b1020');
    context.fillStyle = glow;
    context.fillRect(0, 0, w, h);
    for (let i = 0; i < 450; i++) {
      context.fillStyle = 'rgba(237,245,255,' + random() * 0.85 + ')';
      const size = random() * 1.7;
      context.fillRect(random() * w, random() * h * 0.65, size, size);
    }
    context.save();
    context.beginPath();
    context.arc(x, y, r, 0, Math.PI * 2);
    context.clip();
    const sun = context.createLinearGradient(0, y - r, 0, y + r);
    sun.addColorStop(0, '#fff6c5');
    sun.addColorStop(1, '#ff7464');
    context.fillStyle = sun;
    context.fillRect(x - r, y - r, 2 * r, r);
    for (let i = 0; i < 14; i++) context.fillRect(x - r, y + (i * r) / 14, 2 * r, (r / 14) * (1 - i / 17));
    context.restore();
    for (let j = 0; j < 5; j++) {
      context.beginPath();
      context.moveTo(0, horizon);
      for (let i = 0; i <= w; i += 2) {
        const u = i / w;
        const ridge =
          0.46 + 0.16 * Math.sin(u * 17 + j * 18) + 0.06 * Math.cos(u * 47 + j * 4) + random() * 0.028;
        context.lineTo(i, horizon - h * (0.11 - j * 0.021 + Math.abs(u - 0.52) * ridge * 0.79));
      }
      context.lineTo(w, horizon);
      context.fillStyle = ['#885883', '#60477b', '#40396d', '#272950', '#131932'][j];
      context.fill();
    }
    context.fillStyle = '#10152b';
    context.fillRect(0, horizon, w, h - horizon);
    context.strokeStyle = '#827df35c';
    context.beginPath();
    for (let i = -28; i <= 28; i++) {
      context.moveTo(x + (i * w) / 95, horizon);
      context.lineTo(x + (i * w) / 8, h);
    }
    for (let i = 0; i < 18; i++) {
      const line = horizon + (h - horizon) * Math.pow(i / 18, 2.4);
      context.moveTo(0, line);
      context.lineTo(w, line);
    }
    context.stroke();
  }
  new ResizeObserver(draw).observe(sky);
}
