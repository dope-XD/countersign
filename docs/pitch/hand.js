/* The robot hand holding a phone: the voice clone. A riso print in two inks (pink over violet) on paper.

   Every part is drawn once as SVG (with its grain), rasterised to a PNG when the page loads, and mounted as a rig
   of plain HTML layers. Motion only ever changes transform and opacity, so the browser just moves pictures around.
   All motion uses the Web Animations API, so a sequence can be finished, cancelled or seeked to any time.

   const rig = await Hand.mount(el, { parts: 'all' | 'phone' });
   rig.pose('incoming' | 'talking' | 'caught' | 'gone' | 'out');
   rig.arrive(delay); rig.caught(delay); rig.ringLoop(delay);
   rig.finish(); rig.stop(); */
(function () {
  const PINK = '#FF48B0', VIOLET = '#765BA7', PAPER = '#F2EDE4', INK = '#221C21';
  const W = 1000, H = 1200, SCALE = 2;
  const PH = { cx: 470, cy: 470, rot: -24, w: 300, h: 600 };
  const RAD = Math.PI / 180, C = Math.cos(24 * RAD), S = Math.sin(24 * RAD);
  const OUT = 'cubic-bezier(.22,1,.36,1)', EXPO = 'cubic-bezier(.16,1,.3,1)', INOUT = 'cubic-bezier(.65,0,.35,1)', IN = 'cubic-bezier(.55,0,.75,.35)';

  // phone-local -> rig coordinates (the phone is turned -24deg about its centre)
  const toG = (lx, ly) => [PH.cx + lx * C + ly * S, PH.cy - lx * S + ly * C];

  const DEFS = `<defs>
    <filter id="d" x="-20%" y="-20%" width="140%" height="140%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency="1.15" numOctaves="1" seed="7" result="n"/>
      <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  1.2 0 0 0 -0.1" result="na"/>
      <feComposite in="SourceAlpha" in2="na" operator="arithmetic" k1="0" k2="1" k3="-1" k4="0.08" result="dd"/>
      <feComponentTransfer in="dd" result="t"><feFuncA type="linear" slope="40" intercept="-0.4"/></feComponentTransfer>
      <feColorMatrix in="SourceGraphic" type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 60 0" result="solid"/>
      <feComposite in="solid" in2="t" operator="in"/>
    </filter>
    <filter id="halo" x="-30%" y="-30%" width="160%" height="160%" color-interpolation-filters="sRGB">
      <feMorphology operator="dilate" radius="14" in="SourceAlpha" result="m"/>
      <feGaussianBlur in="m" stdDeviation="26" result="b"/>
      <feTurbulence type="fractalNoise" baseFrequency="1.15" numOctaves="1" seed="3" result="n"/>
      <feColorMatrix in="n" type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  1.2 0 0 0 -0.1" result="na"/>
      <feComposite in="b" in2="na" operator="arithmetic" k1="0" k2=".9" k3="-1" k4="0" result="dd"/>
      <feComponentTransfer in="dd" result="t"><feFuncA type="linear" slope="40" intercept="-0.4"/></feComponentTransfer>
      <feFlood flood-color="${PINK}" result="f"/>
      <feComposite in="f" in2="t" operator="in"/>
    </filter>
    <linearGradient id="shT" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${VIOLET}"/><stop offset=".55" stop-color="${VIOLET}" stop-opacity=".25"/><stop offset="1" stop-color="${VIOLET}" stop-opacity="0"/></linearGradient>
    <linearGradient id="shB" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="${VIOLET}"/><stop offset=".55" stop-color="${VIOLET}" stop-opacity=".25"/><stop offset="1" stop-color="${VIOLET}" stop-opacity="0"/></linearGradient>
    <linearGradient id="hiT" x1="0" y1="0" x2="0" y2="1"><stop offset=".08" stop-color="${PAPER}" stop-opacity="0"/><stop offset=".24" stop-color="${PAPER}" stop-opacity=".95"/><stop offset=".42" stop-color="${PAPER}" stop-opacity="0"/></linearGradient>
    <linearGradient id="hiB" x1="0" y1="1" x2="0" y2="0"><stop offset=".08" stop-color="${PAPER}" stop-opacity="0"/><stop offset=".24" stop-color="${PAPER}" stop-opacity=".95"/><stop offset=".42" stop-color="${PAPER}" stop-opacity="0"/></linearGradient>
    <radialGradient id="ball" cx=".35" cy=".3" r=".75"><stop offset="0" stop-color="${PAPER}" stop-opacity=".9"/><stop offset=".25" stop-color="${PINK}" stop-opacity="0"/><stop offset="1" stop-color="${VIOLET}" stop-opacity="1"/></radialGradient>
    <linearGradient id="scr" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${PINK}"/><stop offset=".7" stop-color="${PINK}" stop-opacity=".55"/><stop offset="1" stop-color="${PINK}" stop-opacity=".25"/></linearGradient>
    <linearGradient id="scv" x1="1" y1="1" x2="0" y2="0"><stop offset="0" stop-color="${VIOLET}" stop-opacity=".55"/><stop offset=".5" stop-color="${VIOLET}" stop-opacity="0"/></linearGradient>
    <linearGradient id="glare" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="${PAPER}" stop-opacity="0"/><stop offset=".5" stop-color="${PAPER}" stop-opacity=".55"/><stop offset="1" stop-color="${PAPER}" stop-opacity="0"/></linearGradient>
    <linearGradient id="flood" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${VIOLET}"/><stop offset="1" stop-color="${VIOLET}" stop-opacity=".82"/></linearGradient>
  </defs>`;

  // a tapered cylinder from (0,0) to (L,0), rounded at both ends
  const taper = (L, w0, w1) => { const a = w0 / 2, b = w1 / 2; return `M0 ${-a} L${L} ${-b} A${b} ${b} 0 0 1 ${L} ${b} L0 ${a} A${a} ${a} 0 0 1 0 ${-a} Z`; };
  // is the side at local -y facing the light (top left)?
  const litTop = ang => { const a = ang * RAD; return Math.sin(a) * -0.6 + -Math.cos(a) * -0.8 > 0; };

  function seg(x, y, ang, L, w0, w1, o = {}) {
    const p = taper(L, w0, w1), top = litTop(ang);
    const cap = (top ? 1 : -1) * w0 * 0.36;
    const seam = o.seam ? `<rect x="-2" y="${-w0 * 0.47}" width="4.5" height="${w0 * 0.94}" fill="${PAPER}"/>` +
      `<circle cx="0" cy="${cap}" r="${w0 * 0.12}" fill="${VIOLET}"/><circle cx="0" cy="${cap}" r="${w0 * 0.05}" fill="${PINK}"/>` : '';
    const pad = o.pad ? `<ellipse cx="${L - w1 * 0.05}" cy="${(top ? -1 : 1) * w1 * 0.06}" rx="${w1 * 0.36}" ry="${w1 * 0.3}" fill="${PAPER}" opacity=".55" filter="url(#d)"/>` : '';
    return `<g transform="translate(${x} ${y}) rotate(${ang})">
      <path d="${p}" fill="${PAPER}" stroke="${PAPER}" stroke-width="10" stroke-linejoin="round"/>
      <path d="${p}" fill="${PINK}"/>
      <path d="${p}" fill="url(#${top ? 'shB' : 'shT'})" filter="url(#d)" style="mix-blend-mode:multiply"/>
      <path d="${p}" fill="url(#${top ? 'hiT' : 'hiB'})" filter="url(#d)"/>
      ${pad}${seam}</g>`;
  }
  const chain = (x, y, parts) => {   // [ang, L, w0, w1, opts] per segment
    let out = '', px = x, py = y; const joints = [[x, y]];
    parts.forEach(([ang, L, w0, w1, o = {}], i) => {
      out += seg(px, py, ang, L, w0, w1, { seam: i > 0, ...o });
      px += Math.cos(ang * RAD) * L; py += Math.sin(ang * RAD) * L; joints.push([px, py]);
    });
    return { svg: out, joints };
  };

  /* ---------- the drawing, in rig coordinates (1000 x 1200) ---------- */
  // thumb: from the palm, across the glass, to the answer button
  const THUMB = [[-128, 114, 96, 86], [-140, 78, 86, 76], [-151, 46, 76, 66, { pad: true }]];
  const THUMB_BASE = [760, 790];
  const THUMB_J = [THUMB_BASE];
  const thumbParts = THUMB.map(([ang, L, w0, w1, o = {}], i) => {
    const [x, y] = THUMB_J[i];
    THUMB_J.push([x + Math.cos(ang * RAD) * L, y + Math.sin(ang * RAD) * L]);
    return seg(x, y, ang, L, w0, w1, { seam: i > 0, ...o });
  });

  // fingers: from behind the phone, round its left edge, the tips resting on the glass
  const FINGERS = [[-62, 1, 50], [30, 1.06, 52], [118, .97, 48], [196, .8, 42]];
  const fingerSvg = ([ly, k, w]) => {
    const [bx, by] = toG(-196 * (0.9 + 0.1 * k), ly + 40);
    const c = chain(bx, by, [[-72, 52 * k, w, w * 0.94], [-18, 60 * k, w * 0.94, w * 0.84, { pad: true }]]);
    return { svg: c.svg, pivot: [bx, by] };
  };

  const phoneBody = () => {
    const r = `x="${-PH.w / 2}" y="${-PH.h / 2}" width="${PH.w}" height="${PH.h}" rx="46"`;
    return `<g transform="translate(${PH.cx} ${PH.cy}) rotate(${PH.rot})">
      <rect ${r} transform="translate(14 12)" fill="${VIOLET}"/>
      <rect ${r} transform="translate(14 12)" fill="${INK}" opacity=".35"/>
      <rect ${r} fill="${VIOLET}"/>
      <rect ${r} fill="${PINK}" opacity=".5" style="mix-blend-mode:multiply" transform="translate(2 -2)"/>
      <rect x="-137" y="-287" width="274" height="574" rx="34" fill="${INK}" opacity=".9"/>
      <rect x="${PH.w / 2 - 2}" y="-170" width="7" height="70" rx="3" fill="${INK}" opacity=".6"/>
    </g>`;
  };
  const PALM = 'M-150 -80 Q-150 -125 -105 -125 L105 -125 Q150 -125 150 -80 L138 70 Q130 125 76 125 L-84 125 Q-138 125 -142 70 Z';
  const palm = () => `<g transform="translate(628 722) rotate(-24)">
      <path d="${PALM}" fill="${PAPER}" stroke="${PAPER}" stroke-width="10"/>
      <path d="${PALM}" fill="${PINK}"/>
      <path d="${PALM}" fill="url(#shB)" filter="url(#d)" style="mix-blend-mode:multiply"/>
      <path d="${PALM}" fill="url(#hiT)" filter="url(#d)"/>
      <path d="M-120 60 Q0 82 120 60" stroke="${PAPER}" stroke-width="4" fill="none"/>
    </g>`;
  const arm = () => `
    <g transform="translate(772 902) rotate(62)">
      <path d="${taper(460, 176, 216)}" fill="${PAPER}" stroke="${PAPER}" stroke-width="10"/>
      <path d="${taper(460, 176, 216)}" fill="${PINK}"/>
      <path d="${taper(460, 176, 216)}" fill="url(#shB)" filter="url(#d)" style="mix-blend-mode:multiply"/>
      <path d="${taper(460, 176, 216)}" fill="url(#hiT)" filter="url(#d)"/>
      <rect x="96" y="-104" width="16" height="208" fill="${PAPER}"/>
      <rect x="112" y="-104" width="22" height="208" fill="${VIOLET}" opacity=".85"/>
    </g>
    <circle cx="772" cy="902" r="82" fill="${PAPER}"/>
    <circle cx="772" cy="902" r="76" fill="${PINK}"/>
    <circle cx="772" cy="902" r="76" fill="url(#ball)" filter="url(#d)" style="mix-blend-mode:multiply"/>`;

  // the silhouette, for the grain halo behind everything
  const phoneSil = () => `<g fill="${PINK}" transform="translate(${PH.cx} ${PH.cy}) rotate(${PH.rot})"><rect x="-150" y="-300" width="300" height="600" rx="46"/></g>`;
  const silhouette = () => `<g fill="${PINK}">
    <g transform="translate(628 722) rotate(-24)"><rect x="-150" y="-125" width="300" height="250" rx="40"/></g>
    <circle cx="772" cy="902" r="80"/>
    <g transform="translate(772 902) rotate(62)"><path d="${taper(460, 176, 216)}"/></g>
    ${thumbParts.join('')}</g>`;

  /* ---------- rasterise each part once; every hand on the page shares the PNGs ---------- */
  const PARTS = {
    halo: { box: [300, 400, 1000, 1000], svg: () => `<g filter="url(#halo)" opacity=".5">${silhouette()}</g>` },
    haloPhone: { box: [60, 0, 820, 960], svg: () => `<g filter="url(#halo)" opacity=".5">${phoneSil()}</g>` },
    arm: { box: [660, 790, 600, 640], svg: arm },
    palm: { box: [460, 560, 360, 380], svg: palm },
    phone: { box: [180, 110, 600, 740], svg: phoneBody },
    thumb0: { box: [600, 640, 230, 220], svg: () => thumbParts[0] },
    thumb1: { box: [560, 590, 180, 170], svg: () => thumbParts[1] },
    thumb2: { box: [520, 570, 150, 130], svg: () => thumbParts[2] },
  };
  FINGERS.forEach((f, i) => { const s = fingerSvg(f); PARTS['finger' + i] = { box: [s.pivot[0] - 90, s.pivot[1] - 130, 230, 220], svg: () => s.svg, pivot: s.pivot }; });

  const urls = {};
  const raster = (svgInner, [x, y, w, h], scale = SCALE) => new Promise((res, rej) => {
    const src = `<svg xmlns="http://www.w3.org/2000/svg" width="${w * scale}" height="${h * scale}" viewBox="${x} ${y} ${w} ${h}">${DEFS}${svgInner}</svg>`;
    const im = new Image();
    im.onload = () => {
      const c = document.createElement('canvas'); c.width = w * scale; c.height = h * scale;
      c.getContext('2d').drawImage(im, 0, 0);
      c.toBlob(b => res(URL.createObjectURL(b)), 'image/png');
    };
    im.onerror = rej;
    im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(src);
  });
  const SCREEN_BOX = [-137, -287, 274, 574];
  let ready = null;
  function prepare() {
    if (ready) return ready;
    ready = (async () => {
      await Promise.all(Object.entries(PARTS).map(async ([k, p]) => { urls[k] = await raster(p.svg(), p.box); }));
      urls.screen = await raster(`<rect x="-137" y="-287" width="274" height="574" rx="34" fill="${PAPER}"/>
        <rect x="-137" y="-287" width="274" height="574" rx="34" fill="url(#scr)" filter="url(#d)"/>
        <rect x="-137" y="-287" width="274" height="574" rx="34" fill="url(#scv)" filter="url(#d)" style="mix-blend-mode:multiply"/>`, SCREEN_BOX);
      urls.flood = await raster(`<rect x="-137" y="-287" width="274" height="574" rx="34" fill="url(#flood)"/>
        <rect x="-137" y="-287" width="274" height="574" rx="34" fill="url(#scr)" filter="url(#d)" opacity=".4" style="mix-blend-mode:multiply"/>`, SCREEN_BOX);
      urls.glare = await raster(`<path d="M-137 -60 L60 -287 L130 -287 L-137 40 Z" fill="url(#glare)" filter="url(#d)"/>`, SCREEN_BOX);
    })();
    return ready;
  }

  /* ---------- the rig ---------- */
  const CSS = `
  .hand{position:absolute;aspect-ratio:1000/1200;pointer-events:none}
  .hand .rig{position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:0 0;transform:scale(var(--k,1))}
  .hand .lay,.hand .grp{position:absolute;left:0;top:0;width:${W}px;height:${H}px}
  .hand img{position:absolute;display:block;user-select:none}
  .hand .scr{position:absolute;overflow:hidden;border-radius:34px;color:${INK}}
  .hand .scr > *{position:absolute;inset:0}
  .hand .st{padding:96px 30px 0}
  .hand .st .k{font:600 17px/1 Satoshi,"Segoe UI",sans-serif;letter-spacing:.02em;opacity:.8}
  .hand .st .nm{font:800 64px/1 "Bricolage Grotesque",sans-serif;font-stretch:88%;letter-spacing:-.03em;margin-top:14px;display:flex;align-items:center;gap:10px}
  .hand .st .nm svg{width:40px;height:40px}
  .hand .st .no{font:500 18px/1 Satoshi,sans-serif;margin-top:12px;opacity:.85}
  .hand .btn{position:absolute;width:64px;height:64px;border-radius:50%;top:443px;box-sizing:border-box}
  .hand .wave{display:flex;gap:6px;align-items:center;height:60px;margin-top:40px}
  .hand .wave i{display:block;width:7px;border-radius:4px;background:${INK};opacity:.8}
  .hand .ripple{position:absolute;inset:auto;width:70px;height:70px;border-radius:50%;border:4px solid ${INK};opacity:0}
  .hand .rings{position:absolute;left:0;top:0;width:${W}px;height:${H}px;overflow:visible}
  .hand .rings path{fill:none;stroke:${PINK};stroke-width:7;stroke-linecap:round;opacity:0}
  .hand .notch{position:absolute;inset:auto;left:107px;top:14px;width:60px;height:18px;border-radius:9px;background:${INK}}`;
  function css() {
    if (document.getElementById('hand-css')) return;
    const st = document.createElement('style'); st.id = 'hand-css'; st.textContent = CSS; document.head.appendChild(st);
  }

  const img = key => { const [x, y, w, h] = PARTS[key].box; return `<img src="${urls[key]}" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px" alt="">`; };
  const full = (key, extra = '') => `<img src="${urls[key]}" style="left:0;top:0;width:274px;height:574px;${extra}" alt="">`;
  const heart = `<svg viewBox="0 0 24 24"><path d="M12 21s-7.5-4.6-9.6-9.2C.8 8.3 3 4.5 6.6 4.5c2.2 0 3.6 1.2 4.4 2.5.8-1.3 2.2-2.5 4.4-2.5 3.6 0 5.8 3.8 4.2 7.3C19.5 16.4 12 21 12 21z" fill="${INK}"/></svg>`;
  const waveBars = [18, 34, 52, 28, 46, 60, 30, 42, 22, 38, 54, 26].map(h => `<i style="height:${h}px"></i>`).join('');

  async function mount(el, opts = {}) {
    css(); await prepare();
    const onlyPhone = opts.parts === 'phone';
    const [sx, sy] = [PH.cx - 137, PH.cy - 287];
    const piv = FINGERS.map((_, i) => PARTS['finger' + i].pivot);
    const rings = [[0, 1], [1, 1], [0, -1], [1, -1]].map(([r, side]) => {
      const [x, y] = toG(side * (172 + r * 32), -200);
      return `<path d="M${x.toFixed(1)} ${(y - 46 - r * 22).toFixed(1)} q ${side * (34 + r * 16)} ${46 + r * 22} 0 ${92 + r * 44}"/>`;
    }).join('');
    el.innerHTML = `<div class="rig"><div class="grp g-breath" style="transform-origin:600px 900px"><div class="grp g-all" style="transform-origin:760px 1000px">
      ${onlyPhone ? '' : `<div class="lay">${img('halo')}</div><div class="lay">${img('arm')}</div><div class="lay">${img('palm')}</div>`}
      <div class="grp g-phone" style="transform-origin:${PH.cx}px ${PH.cy}px">
        <div class="lay">${img('haloPhone')}</div><div class="lay">${img('phone')}</div>
        <div class="scr" style="left:${sx}px;top:${sy}px;width:274px;height:574px;transform:rotate(${PH.rot}deg);transform-origin:137px 287px">
          ${full('screen')}
          <div class="st st-in"><div class="k">Incoming call</div><div class="nm">Rahul ${heart}</div><div class="no">+91 98201 41207</div>
            <span class="btn" style="left:63px;background:${INK}"></span><span class="btn" style="left:147px;background:${PAPER};border:4px solid ${INK}"></span></div>
          <div class="st st-talk" style="opacity:0"><div class="k">On call · 00:07</div><div class="nm">Rahul ${heart}</div><div class="wave">${waveBars}</div></div>
          <div class="st-caught" style="opacity:0">${full('flood')}<div class="st" style="position:absolute;inset:0;padding:58px 26px 0 64px;color:${PAPER}"><div class="nm" style="font-size:66px;line-height:.95;display:block">Not<br>Rahul.</div></div></div>
          <div class="ripple" style="left:144px;top:440px"></div>
          ${full('glare', 'opacity:.7')}
          <div class="notch"></div>
        </div>
      </div>
      ${onlyPhone ? '' : `
      <div class="grp g-fingers">${FINGERS.map((_, i) => `<div class="lay g-f" style="transform-origin:${piv[i][0]}px ${piv[i][1]}px">${img('finger' + i)}</div>`).join('')}</div>
      <div class="grp g-t1" style="transform-origin:${THUMB_J[0][0]}px ${THUMB_J[0][1]}px">${img('thumb0')}
        <div class="grp g-t2" style="transform-origin:${THUMB_J[1][0]}px ${THUMB_J[1][1]}px">${img('thumb1')}
          <div class="grp g-t3" style="transform-origin:${THUMB_J[2][0]}px ${THUMB_J[2][1]}px">${img('thumb2')}</div></div></div>`}
      <svg class="rings" viewBox="0 0 ${W} ${H}">${rings}</svg>
    </div></div></div>`;
    const fit = () => el.querySelector('.rig').style.setProperty('--k', el.clientWidth / W);
    fit(); new ResizeObserver(fit).observe(el);
    return new Rig(el);
  }

  class Rig {
    constructor(el) {
      this.el = el; const q = s => el.querySelector(s);
      this.all = q('.g-all'); this.breath = q('.g-breath'); this.phone = q('.g-phone');
      this.t1 = q('.g-t1'); this.t2 = q('.g-t2'); this.t3 = q('.g-t3'); this.fingers = [...el.querySelectorAll('.g-f')];
      this.sIn = q('.st-in'); this.sTalk = q('.st-talk'); this.sCaught = q('.st-caught'); this.ripple = q('.ripple');
      this.rings = [...el.querySelectorAll('.rings path')];
      this.anims = [];
    }
    a(node, kf, o) { if (!node) return null; const an = node.animate(kf, { fill: 'both', ...o }); this.anims.push(an); return an; }
    stop() { this.anims.forEach(a => a.cancel()); this.anims = []; }
    finish() { this.anims.forEach(a => { try { if (a.effect.getTiming().iterations !== Infinity) a.finish(); } catch (e) {} }); }
    screen(which) { [['in', this.sIn], ['talk', this.sTalk], ['caught', this.sCaught]].forEach(([k, n]) => n && (n.style.opacity = k === which ? 1 : 0)); }
    pose(name) {
      this.stop(); this.all.style.opacity = ''; this.all.style.transform = '';
      if (name === 'out') this.all.style.transform = 'translate(300px,800px) rotate(14deg)';
      if (name === 'gone') this.all.style.opacity = 0;
      this.screen(name === 'talking' ? 'talk' : name === 'caught' ? 'caught' : 'in');
      this.a(this.breath, [{ transform: 'scale(1)' }, { transform: 'scale(1.004)' }], { duration: 2600, iterations: Infinity, direction: 'alternate', easing: 'ease-in-out', fill: 'none' });
    }
    buzz(at) {
      const kf = [0, -1.3, 1.3, -1, .9, -.5, 0].map(r => ({ transform: `rotate(${r}deg)` }));
      this.a(this.phone, kf, { delay: at, duration: 420, easing: 'ease-in-out', fill: 'none' });
      this.rings.forEach((r, i) => this.a(r, [{ opacity: 0 }, { opacity: 1, offset: .35 }, { opacity: 0 }], { delay: at + (i % 2) * 90, duration: 900, easing: 'ease-out', fill: 'none' }));
    }
    tap(at) {
      const bend = (n, deg) => this.a(n, [{ transform: 'rotate(0deg)' }, { transform: `rotate(${deg}deg)`, offset: .55 }, { transform: 'rotate(0deg)' }], { delay: at, duration: 340, easing: OUT });
      bend(this.t1, -3); bend(this.t2, 7); bend(this.t3, 12);
      this.a(this.ripple, [{ opacity: .9, transform: 'scale(.7)' }, { opacity: 0, transform: 'scale(2.3)' }], { delay: at + 190, duration: 520, easing: OUT, fill: 'none' });
    }
    swap(from, to, at) {
      this.a(from, [{ opacity: 1 }, { opacity: 0 }], { delay: at, duration: 220, easing: OUT });
      this.a(to, [{ opacity: 0 }, { opacity: 1 }], { delay: at, duration: 220, easing: OUT });
    }
    rise(at, dur = 950) { this.a(this.all, [{ transform: 'translate(300px,800px) rotate(14deg)' }, { transform: 'none' }], { delay: at, duration: dur, easing: EXPO }); }
    // the clone calls: the hand rises in, the phone buzzes twice, the thumb answers
    arrive(at = 0) {
      this.pose('incoming'); this.rise(at);
      this.buzz(at + 700); this.buzz(at + 1500);
      this.tap(at + 2250); this.swap(this.sIn, this.sTalk, at + 2440);
    }
    // the storyboard: the hand comes in mid-call, Rahul's phone says no, the screen floods, it lets go and leaves
    caught(at = 0) {
      this.pose('talking'); this.rise(0, 800);
      this.swap(this.sTalk, this.sCaught, at);
      this.fingers.forEach((f, i) => this.a(f, [{ transform: 'rotate(0deg)' }, { transform: `rotate(${-34 - i * 4}deg)` }], { delay: at + 420 + i * 40, duration: 380, easing: OUT }));
      this.a(this.t1, [{ transform: 'rotate(0deg)' }, { transform: 'rotate(24deg)' }], { delay: at + 440, duration: 380, easing: OUT });
      this.a(this.phone, [{ transform: 'none', opacity: 1 }, { transform: 'translate(-70px,620px) rotate(-26deg)', opacity: 0 }], { delay: at + 620, duration: 650, easing: IN });
      this.a(this.all, [{ transform: 'none', opacity: 1 }, { transform: 'translate(360px,780px) rotate(12deg)', opacity: 0 }], { delay: at + 900, duration: 700, easing: INOUT });
    }
    // the demo slide: it rises and keeps ringing
    ringLoop(at = 0) {
      this.pose('incoming'); this.rise(at);
      const kf = [0, -1.3, 1.3, -1, .9, -.5, 0, 0].map((r, i) => ({ transform: `rotate(${r}deg)`, offset: i < 7 ? i * 0.045 : 1 }));
      this.a(this.phone, kf, { delay: at + 600, duration: 1600, iterations: Infinity, easing: 'ease-in-out', fill: 'none' });
      this.rings.forEach((r, i) => this.a(r, [{ opacity: 0 }, { opacity: 1, offset: .12 }, { opacity: 0, offset: .45 }, { opacity: 0 }], { delay: at + 600 + (i % 2) * 90, duration: 1600, iterations: Infinity, easing: 'ease-out', fill: 'none' }));
    }
  }

  window.Hand = { mount, prepare, PINK, VIOLET, PAPER, INK };
})();
