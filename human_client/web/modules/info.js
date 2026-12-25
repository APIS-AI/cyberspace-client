let tip = null;
let open = null;

function box() {
  if (tip) return tip;
  tip = document.createElement('div');
  tip.className = 'info-tip';
  tip.setAttribute('role', 'tooltip');
  tip.hidden = true;
  document.body.append(tip);
  document.addEventListener('scroll', () => {
    if (open && open.isConnected) place(open);
    else hide();
  }, true);
  const observer = new MutationObserver(() => {
    if (open && !open.isConnected) hide();
  });
  observer.observe(document.body, { childList: true, subtree: true });
  return tip;
}

function place(mark) {
  const node = box();
  const rect = mark.getBoundingClientRect();
  const margin = 8;
  const gap = 8;
  const measured = node.getBoundingClientRect();
  const width = measured.width || 256;
  const height = measured.height || 40;
  const half = width / 2;
  const minCenter = margin + half;
  const maxCenter = Math.max(minCenter, window.innerWidth - margin - half);
  const center = Math.min(maxCenter, Math.max(minCenter, rect.left + rect.width / 2));
  const spaceAbove = rect.top - margin;
  const spaceBelow = window.innerHeight - rect.bottom - margin;
  const placeAbove = spaceAbove >= height + gap || spaceAbove >= spaceBelow;
  let top = placeAbove ? rect.top - height - gap : rect.bottom + gap;
  const maxTop = Math.max(margin, window.innerHeight - margin - height);
  top = Math.min(Math.max(margin, top), maxTop);
  node.classList.toggle('below', !placeAbove);
  node.style.left = `${Math.round(center)}px`;
  node.style.top = `${Math.round(top)}px`;
}

function show(mark) {
  const text = mark.dataset.info || '';
  if (!text) return;
  open = mark;
  const node = box();
  node.textContent = text;
  node.hidden = false;
  place(mark);
}

function hide() {
  open = null;
  if (tip) tip.hidden = true;
}

export function infoMark(text) {
  const note = String(text || '').trim();
  const mark = document.createElement('button');
  mark.type = 'button';
  mark.className = 'info-mark';
  mark.dataset.info = note;
  mark.setAttribute('aria-label', note ? `Info. ${note}` : 'Info');
  const glyph = document.createElement('span');
  glyph.setAttribute('aria-hidden', 'true');
  glyph.textContent = 'i';
  mark.append(glyph);
  const sync = () => {
    const on = mark.matches(':hover') || document.activeElement === mark;
    if (on) show(mark);
    else if (open === mark) hide();
  };
  mark.addEventListener('mouseenter', sync);
  mark.addEventListener('mouseleave', sync);
  mark.addEventListener('focus', sync);
  mark.addEventListener('blur', sync);
  return mark;
}
