// Space theme: the real sky over your city right now. Stars, constellations,
// the Moon and planets are computed locally from a star catalog and orbital
// elements, so it needs no internet. Hover anything for its name and a fact.
(function () {
  const canvas = document.getElementById("sky");
  const ctx = canvas.getContext("2d");
  const tip = document.getElementById("skyTip");
  const label = document.getElementById("skyLabel");
  const FACTS = window.SKY_FACTS || { constellations: {}, stars: {} };

  const D2R = Math.PI / 180;
  const R2D = 180 / Math.PI;
  const OBLIQUITY = 23.43928 * D2R;

  let loc = { lat: 40.4168, lon: -3.7038, city: "Madrid" };
  let catalog = null;
  let active = false;
  let W = 0, H = 0, dpr = 1;
  let scene = null; // projected objects for drawing and hovering
  let hovered = null;
  let timer = null;

  // ------------------------------------------------------------- astronomy
  const norm360 = (d) => ((d % 360) + 360) % 360;
  const julian = (date) => date.getTime() / 86400000 + 2440587.5;

  function siderealDeg(jd, lon) {
    const gmst = 280.46061837 + 360.98564736629 * (jd - 2451545.0);
    return norm360(gmst + lon);
  }

  function altAz(raDeg, decDeg, lstDeg, latDeg) {
    const H = (lstDeg - raDeg) * D2R;
    const dec = decDeg * D2R, lat = latDeg * D2R;
    const sinAlt = Math.sin(dec) * Math.sin(lat) + Math.cos(dec) * Math.cos(lat) * Math.cos(H);
    const alt = Math.asin(Math.max(-1, Math.min(1, sinAlt)));
    const az = Math.atan2(
      -Math.sin(H) * Math.cos(dec),
      Math.cos(lat) * Math.sin(dec) - Math.sin(lat) * Math.cos(dec) * Math.cos(H)
    );
    return { alt: alt * R2D, az: norm360(az * R2D) };
  }

  // Keplerian elements (J2000) and rates per century, from JPL's
  // "Approximate Positions of the Planets" (valid 1800-2050).
  const ELEMENTS = {
    Mercury: [0.38709927, 0.00000037, 0.20563593, 0.00001906, 7.00497902, -0.00594749, 252.2503235, 149472.67411175, 77.45779628, 0.16047689, 48.33076593, -0.12534081],
    Venus: [0.72333566, 0.0000039, 0.00677672, -0.00004107, 3.39467605, -0.0007889, 181.9790995, 58517.81538729, 131.60246718, 0.00268329, 76.67984255, -0.27769418],
    Earth: [1.00000261, 0.00000562, 0.01671123, -0.00004392, -0.00001531, -0.01294668, 100.46457166, 35999.37244981, 102.93768193, 0.32327364, 0, 0],
    Mars: [1.52371034, 0.00001847, 0.0933941, 0.00007882, 1.84969142, -0.00813131, -4.55343205, 19140.30268499, -23.94362959, 0.44441088, 49.55953891, -0.29257343],
    Jupiter: [5.202887, -0.00011607, 0.04838624, -0.00013253, 1.30439695, -0.00183714, 34.39644051, 3034.74612775, 14.72847983, 0.21252668, 100.47390909, 0.20469106],
    Saturn: [9.53667594, -0.0012506, 0.05386179, -0.00050991, 2.48599187, 0.00193609, 49.95424423, 1222.49362201, 92.59887831, -0.41897216, 113.66242448, -0.28867794],
    Uranus: [19.18916464, -0.00196176, 0.04725744, -0.00004397, 0.77263783, -0.00242939, 313.23810451, 428.48202785, 170.9542763, 0.40805281, 74.01692503, 0.04240589],
    Neptune: [30.06992276, 0.00026291, 0.00859048, 0.00005105, 1.77004347, 0.00035372, -55.12002969, 218.45945325, 44.96476227, -0.32241464, 131.78422574, -0.00508664],
  };

  function helio(name, T) {
    const e0 = ELEMENTS[name];
    const a = e0[0] + e0[1] * T;
    const e = e0[2] + e0[3] * T;
    const I = (e0[4] + e0[5] * T) * D2R;
    const L = e0[6] + e0[7] * T;
    const wbar = e0[8] + e0[9] * T;
    const node = (e0[10] + e0[11] * T) * D2R;
    const w = wbar * D2R - node;
    const M = norm360(L - wbar) * D2R;
    let E = M + e * Math.sin(M);
    for (let i = 0; i < 8; i++) E -= (E - e * Math.sin(E) - M) / (1 - e * Math.cos(E));
    const xp = a * (Math.cos(E) - e);
    const yp = a * Math.sqrt(1 - e * e) * Math.sin(E);
    const cw = Math.cos(w), sw = Math.sin(w), cn = Math.cos(node), sn = Math.sin(node), ci = Math.cos(I), si = Math.sin(I);
    return {
      x: (cw * cn - sw * sn * ci) * xp + (-sw * cn - cw * sn * ci) * yp,
      y: (cw * sn + sw * cn * ci) * xp + (-sw * sn + cw * cn * ci) * yp,
      z: sw * si * xp + cw * si * yp,
    };
  }

  function eclToEq(x, y, z) {
    const xe = x;
    const ye = y * Math.cos(OBLIQUITY) - z * Math.sin(OBLIQUITY);
    const ze = y * Math.sin(OBLIQUITY) + z * Math.cos(OBLIQUITY);
    return {
      ra: norm360(Math.atan2(ye, xe) * R2D),
      dec: Math.atan2(ze, Math.hypot(xe, ye)) * R2D,
      dist: Math.hypot(xe, ye, ze),
    };
  }

  function planets(jd) {
    const T = (jd - 2451545.0) / 36525;
    const earth = helio("Earth", T);
    const out = [];
    for (const name of ["Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Uranus", "Neptune"]) {
      const p = helio(name, T);
      const eq = eclToEq(p.x - earth.x, p.y - earth.y, p.z - earth.z);
      out.push({ name, ...eq });
    }
    const sun = eclToEq(-earth.x, -earth.y, -earth.z);
    return { list: out, sun };
  }

  function moon(jd, sunRa, sunDec) {
    const d = jd - 2451545.0;
    const L0 = 218.316 + 13.176396 * d;
    const Mm = (134.963 + 13.064993 * d) * D2R;
    const F = (93.272 + 13.22935 * d) * D2R;
    const D = (297.85 + 12.190749 * d) * D2R;
    const Ms = (357.529 + 0.98560028 * d) * D2R;
    const lam = (L0 + 6.289 * Math.sin(Mm) + 1.274 * Math.sin(2 * D - Mm) + 0.658 * Math.sin(2 * D) +
      0.214 * Math.sin(2 * Mm) - 0.186 * Math.sin(Ms) - 0.114 * Math.sin(2 * F)) * D2R;
    const bet = (5.128 * Math.sin(F) + 0.28 * Math.sin(Mm + F) + 0.277 * Math.sin(Mm - F) +
      0.173 * Math.sin(2 * D - F)) * D2R;
    const ra = norm360(Math.atan2(Math.sin(lam) * Math.cos(OBLIQUITY) - Math.tan(bet) * Math.sin(OBLIQUITY), Math.cos(lam)) * R2D);
    const dec = Math.asin(Math.sin(bet) * Math.cos(OBLIQUITY) + Math.cos(bet) * Math.sin(OBLIQUITY) * Math.sin(lam)) * R2D;
    // Phase from the angle between Sun and Moon.
    const cosElong = Math.sin(sunDec * D2R) * Math.sin(dec * D2R) +
      Math.cos(sunDec * D2R) * Math.cos(dec * D2R) * Math.cos((ra - sunRa) * D2R);
    const lit = (1 - cosElong) / 2;
    const waxing = norm360(ra - sunRa) < 180;
    return { ra, dec, lit, waxing };
  }

  // ----------------------------------------------------------- appearance
  function bvColor(bv) {
    if (bv == null || isNaN(bv)) return [255, 255, 255];
    const stops = [
      [-0.3, [155, 176, 255]], [0.0, [202, 216, 255]], [0.3, [248, 247, 255]],
      [0.6, [255, 244, 234]], [0.9, [255, 226, 190]], [1.3, [255, 204, 150]], [2.0, [255, 170, 110]],
    ];
    if (bv <= stops[0][0]) return stops[0][1];
    for (let i = 1; i < stops.length; i++) {
      if (bv <= stops[i][0]) {
        const [b0, c0] = stops[i - 1], [b1, c1] = stops[i];
        const t = (bv - b0) / (b1 - b0);
        return c0.map((v, k) => Math.round(v + (c1[k] - v) * t));
      }
    }
    return stops[stops.length - 1][1];
  }

  function bvType(bv) {
    if (bv == null || isNaN(bv)) return "Star";
    if (bv < 0) return "Hot blue-white star (B type)";
    if (bv < 0.3) return "White star (A type)";
    if (bv < 0.58) return "Yellow-white star (F type)";
    if (bv < 0.81) return "Yellow star like the Sun (G type)";
    if (bv < 1.4) return "Orange star (K type)";
    return "Cool red star (M type)";
  }

  const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  const direction = (az) => COMPASS[Math.round(az / 45) % 8];

  const PLANET_INFO = {
    Mercury: { color: [214, 200, 182], fact: "The smallest planet and the closest to the Sun. A year there lasts just 88 days." },
    Venus: { color: [255, 246, 214], fact: "The hottest planet, around 465 °C under thick acid clouds. After the Moon, it's the brightest thing in the night sky." },
    Mars: { color: [255, 150, 110], fact: "The red planet, colored by rusty dust. It has the tallest volcano in the solar system, Olympus Mons." },
    Jupiter: { color: [255, 232, 196], fact: "The biggest planet: more than 1,300 Earths would fit inside. Its Great Red Spot is a storm wider than Earth." },
    Saturn: { color: [246, 222, 170], fact: "Its rings are over 250,000 km wide but mostly only tens of meters thick. The planet is light enough to float on water." },
    Uranus: { color: [178, 230, 238], fact: "An ice giant tipped on its side, so each pole gets 42 years of sunlight, then 42 years of darkness. Too faint to see without binoculars." },
    Neptune: { color: [130, 160, 255], fact: "The windiest planet, with winds over 2,000 km/h. One orbit around the Sun takes 165 years. You need a telescope to see it." },
  };

  // ------------------------------------------------------------ projection
  function project(alt, az) {
    // Zenith in the middle of the screen, north up, east on the left (looking up).
    const R = Math.hypot(W, H) / 2;
    const r = R * Math.tan(((90 - alt) / 2) * D2R);
    return { x: W / 2 - r * Math.sin(az * D2R), y: H / 2 - r * Math.cos(az * D2R) };
  }

  function build() {
    if (!catalog) return;
    const now = new Date();
    const jd = julian(now);
    const lst = siderealDeg(jd, loc.lon);
    const pos = (ra, dec) => {
      const h = altAz(ra, dec, lst, loc.lat);
      return { ...h, ...project(h.alt, h.az) };
    };

    const stars = [];
    for (const s of catalog.stars) {
      const [ra, dec, mag, bv, name, desig, con] = s;
      const p = pos(ra, dec);
      if (p.alt < -1) continue;
      stars.push({ kind: "star", ra, dec, mag, bv, name, desig, con, ...p });
    }

    const cons = [];
    for (const [id, c] of Object.entries(catalog.constellations)) {
      const segs = [];
      for (const line of c.lines || []) {
        segs.push(line.map(([ra, dec]) => pos(ra, dec)));
      }
      const center = pos(c.c[0], c.c[1]);
      const visible = segs.some((seg) => seg.some((p) => p.alt > 0)) || center.alt > 0;
      if (visible) cons.push({ kind: "con", id, name: c.name, es: c.es, segs, center });
    }

    const pl = planets(jd);
    const sunH = altAz(pl.sun.ra, pl.sun.dec, lst, loc.lat);
    const bodies = [];
    for (const p of pl.list) {
      const h = pos(p.ra, p.dec);
      if (h.alt > -1) bodies.push({ kind: "planet", name: p.name, dist: p.dist, ...h });
    }
    const m = moon(jd, pl.sun.ra, pl.sun.dec);
    const mh = pos(m.ra, m.dec);
    if (mh.alt > -1) bodies.push({ kind: "moon", name: "Moon", lit: m.lit, waxing: m.waxing, ...mh });

    const sunP = project(sunH.alt, sunH.az);
    scene = { stars, cons, bodies, sunAlt: sunH.alt, sun: sunP, when: now };
    const day = sunH.alt > -6;
    label.textContent = `${loc.city} sky · live${day ? " · daytime, shown as if dark" : ""}`;
  }

  // ---------------------------------------------------------------- drawing
  function draw() {
    if (!scene) return;
    ctx.clearRect(0, 0, W, H);
    const g = ctx.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, Math.hypot(W, H) / 2);
    g.addColorStop(0, "#02030b");
    g.addColorStop(0.7, "#050818");
    g.addColorStop(1, "#0b1030");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, H);

    // Constellation lines
    for (const c of scene.cons) {
      const hot = hovered && hovered.kind === "con" && hovered.id === c.id;
      ctx.strokeStyle = hot ? "rgba(190,205,255,0.8)" : "rgba(150,170,255,0.24)";
      ctx.lineWidth = hot ? 1.4 : 0.8;
      for (const seg of c.segs) {
        ctx.beginPath();
        seg.forEach((p, i) => (i ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
        ctx.stroke();
      }
    }
    // Constellation names
    ctx.font = `500 9.5px ${getComputedStyle(document.body).fontFamily}`;
    ctx.textAlign = "center";
    for (const c of scene.cons) {
      if (c.center.alt < 3) continue;
      const hot = hovered && hovered.kind === "con" && hovered.id === c.id;
      ctx.fillStyle = hot ? "rgba(220,228,255,0.9)" : "rgba(170,185,240,0.34)";
      ctx.fillText(c.name.toUpperCase().split("").join(" "), c.center.x, c.center.y);
    }

    // Stars
    for (const s of scene.stars) {
      if (s.alt < 0) continue;
      const r = Math.max(0.6, 3.3 - s.mag * 0.52);
      const [cr, cg, cb] = bvColor(s.bv);
      const a = Math.max(0.38, Math.min(1, 1.25 - s.mag * 0.13));
      if (s.mag < 1.6) {
        const glow = ctx.createRadialGradient(s.x, s.y, 0, s.x, s.y, r * 5);
        glow.addColorStop(0, `rgba(${cr},${cg},${cb},0.35)`);
        glow.addColorStop(1, `rgba(${cr},${cg},${cb},0)`);
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(s.x, s.y, r * 5, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = `rgba(${cr},${cg},${cb},${a})`;
      ctx.beginPath();
      ctx.arc(s.x, s.y, r, 0, Math.PI * 2);
      ctx.fill();
      if (hovered === s) {
        ctx.strokeStyle = "rgba(220,228,255,0.8)";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(s.x, s.y, r + 6, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Planets and Moon
    ctx.font = `500 10px ${getComputedStyle(document.body).fontFamily}`;
    for (const b of scene.bodies) {
      if (b.alt < 0) continue;
      if (b.kind === "moon") {
        drawMoon(b);
      } else {
        const info = PLANET_INFO[b.name];
        const [cr, cg, cb] = info.color;
        const big = ["Venus", "Jupiter"].includes(b.name) ? 3.4 : ["Mars", "Saturn", "Mercury"].includes(b.name) ? 2.8 : 1.8;
        const glow = ctx.createRadialGradient(b.x, b.y, 0, b.x, b.y, big * 6);
        glow.addColorStop(0, `rgba(${cr},${cg},${cb},0.4)`);
        glow.addColorStop(1, `rgba(${cr},${cg},${cb},0)`);
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(b.x, b.y, big * 6, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = `rgb(${cr},${cg},${cb})`;
        ctx.beginPath();
        ctx.arc(b.x, b.y, big, 0, Math.PI * 2);
        ctx.fill();
        if (b.name === "Saturn") {
          ctx.strokeStyle = `rgba(${cr},${cg},${cb},0.7)`;
          ctx.lineWidth = 0.8;
          ctx.beginPath();
          ctx.ellipse(b.x, b.y, big * 2.4, big * 0.9, -0.4, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.fillStyle = hovered === b ? "rgba(255,255,255,0.95)" : "rgba(235,225,200,0.6)";
        ctx.fillText(b.name, b.x, b.y - big - 9);
      }
    }

    // Compass letters at the screen edges
    ctx.fillStyle = "rgba(170,180,230,0.35)";
    ctx.font = `600 10px ${getComputedStyle(document.body).fontFamily}`;
    ctx.fillText("N", W / 2, 74);
    ctx.fillText("S", W / 2, H - 34);
    ctx.textAlign = "left";
    ctx.fillText("E", 10, H / 2);
    ctx.textAlign = "right";
    ctx.fillText("W", W - 10, H / 2);
    ctx.textAlign = "center";
  }

  function drawMoon(b) {
    const r = 11;
    ctx.save();
    const glow = ctx.createRadialGradient(b.x, b.y, r, b.x, b.y, r * 4);
    glow.addColorStop(0, `rgba(240,240,255,${0.25 * b.lit + 0.05})`);
    glow.addColorStop(1, "rgba(240,240,255,0)");
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(b.x, b.y, r * 4, 0, Math.PI * 2);
    ctx.fill();
    // Dark disc, the lit half facing the Sun, then the terminator as an ellipse.
    const ang = Math.atan2(scene.sun.y - b.y, scene.sun.x - b.x);
    ctx.translate(b.x, b.y);
    ctx.rotate(ang);
    ctx.fillStyle = "rgb(55,59,78)";
    ctx.beginPath();
    ctx.arc(0, 0, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#f2f1ea";
    ctx.beginPath();
    ctx.arc(0, 0, r, -Math.PI / 2, Math.PI / 2); // the half toward +x (the Sun)
    ctx.fill();
    const rx = Math.abs(1 - 2 * b.lit) * r;
    ctx.fillStyle = b.lit < 0.5 ? "rgb(55,59,78)" : "#f2f1ea";
    ctx.beginPath();
    ctx.ellipse(0, 0, Math.max(rx, 0.01), r, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
    ctx.fillStyle = hovered === b ? "rgba(255,255,255,0.95)" : "rgba(235,235,245,0.6)";
    ctx.fillText("Moon", b.x, b.y - r - 9);
  }

  // ----------------------------------------------------------------- hover
  function moonPhaseName(b) {
    const p = b.lit;
    if (p < 0.03) return "New Moon";
    if (p > 0.97) return "Full Moon";
    if (Math.abs(p - 0.5) < 0.06) return b.waxing ? "First quarter" : "Last quarter";
    if (p < 0.5) return b.waxing ? "Waxing crescent" : "Waning crescent";
    return b.waxing ? "Waxing gibbous" : "Waning gibbous";
  }

  function where(o) {
    return `${Math.round(o.alt)}° above the horizon, towards ${direction(o.az)}`;
  }

  function describe(o) {
    if (o.kind === "moon") {
      return {
        name: "The Moon",
        sub: `${moonPhaseName(o)} · ${Math.round(o.lit * 100)}% lit`,
        fact: "About 384,000 km away. It's slowly drifting away from Earth, about 3.8 cm every year.",
        meta: where(o),
      };
    }
    if (o.kind === "planet") {
      const km = o.dist * 149.6;
      const lightMin = (o.dist * 499) / 60;
      return {
        name: o.name,
        sub: "Planet",
        fact: PLANET_INFO[o.name].fact,
        meta: `${km.toFixed(0)} million km away (light takes ${lightMin < 90 ? lightMin.toFixed(0) + " min" : (lightMin / 60).toFixed(1) + " h"}) · ${where(o)}`,
      };
    }
    if (o.kind === "con") {
      return {
        name: o.name,
        sub: o.es && o.es !== o.name ? `Constellation · ${o.es}` : "Constellation",
        fact: FACTS.constellations[o.id] || "",
        meta: where(o.center),
      };
    }
    const key = (o.name || "").replace(/ /g, "_");
    const info = FACTS.stars[key];
    const conName = catalog.constellations[o.con] ? catalog.constellations[o.con].name : o.con;
    const title = o.name || `${o.desig || "Star"}`;
    const meta = [`Brightness ${o.mag.toFixed(1)}`];
    if (info) meta.push(`${info[1]} light-years away`);
    meta.push(where(o));
    return {
      name: title,
      sub: `${info ? info[0] : bvType(o.bv)} · in ${conName}`,
      fact: info ? info[2] : "",
      meta: meta.join(" · "),
    };
  }

  function segDist(px, py, a, b) {
    const dx = b.x - a.x, dy = b.y - a.y;
    const len = dx * dx + dy * dy;
    let t = len ? ((px - a.x) * dx + (py - a.y) * dy) / len : 0;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (a.x + t * dx), py - (a.y + t * dy));
  }

  function pick(x, y) {
    if (!scene) return null;
    let best = null, bestScore = Infinity;
    for (const b of scene.bodies) {
      if (b.alt < 0) continue;
      const d = Math.hypot(b.x - x, b.y - y);
      if (d < 18 && d < bestScore) { best = b; bestScore = d; }
    }
    if (best) return best;
    for (const s of scene.stars) {
      if (s.alt < 0 || s.mag > 4.6) continue;
      const d = Math.hypot(s.x - x, s.y - y);
      if (d > 12) continue;
      const score = d - (5 - s.mag) * 1.6;
      if (score < bestScore) { best = s; bestScore = score; }
    }
    if (best) return best;
    for (const c of scene.cons) {
      for (const seg of c.segs) {
        for (let i = 1; i < seg.length; i++) {
          if (seg[i].alt < 0 && seg[i - 1].alt < 0) continue;
          const d = segDist(x, y, seg[i - 1], seg[i]);
          if (d < 7 && d < bestScore) { best = c; bestScore = d; }
        }
      }
    }
    if (best) return best;
    for (const c of scene.cons) {
      if (c.center.alt < 3) continue;
      const d = Math.hypot(c.center.x - x, c.center.y - y);
      if (d < 36 && d < bestScore) { best = c; bestScore = d; }
    }
    return best;
  }

  const BLOCKERS = ".card, .composer, .controls, .topbar, .panel-layer.open, .theme-pop.open, .timeblock, .caption.show";

  function overOrb(e) {
    const wrap = e.target.closest && e.target.closest(".orb-wrap");
    if (!wrap) return false;
    const r = wrap.getBoundingClientRect();
    return Math.hypot(e.clientX - (r.left + r.width / 2), e.clientY - (r.top + r.height / 2)) < r.width * 0.2;
  }

  function onMove(e) {
    if (!active) return;
    const blocked = (e.target.closest && e.target.closest(BLOCKERS)) || overOrb(e);
    const found = blocked ? null : pick(e.clientX, e.clientY);
    if (found !== hovered) {
      hovered = found;
      draw();
    }
    if (!found) {
      tip.classList.remove("show");
      return;
    }
    const info = describe(found);
    tip.replaceChildren();
    const add = (cls, text) => {
      if (!text) return;
      const d = document.createElement("div");
      d.className = cls;
      d.textContent = text;
      tip.appendChild(d);
    };
    add("t-name", info.name);
    add("t-sub", info.sub);
    add("t-fact", info.fact);
    add("t-meta", info.meta);
    const pad = 18;
    const rect = tip.getBoundingClientRect();
    let x = e.clientX + pad, y = e.clientY + pad;
    if (x + rect.width > window.innerWidth - 10) x = e.clientX - rect.width - pad;
    if (y + rect.height > window.innerHeight - 10) y = e.clientY - rect.height - pad;
    tip.style.left = `${x}px`;
    tip.style.top = `${y}px`;
    tip.classList.add("show");
  }

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth;
    H = window.innerHeight;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (active) { build(); draw(); }
  }

  async function ensureCatalog() {
    if (catalog) return;
    const r = await fetch("/ui/sky.json");
    catalog = await r.json();
  }

  window.Sky = {
    setLocation(l) {
      if (l && typeof l.lat === "number") loc = { ...loc, ...l };
      if (active) { build(); draw(); }
    },
    async setActive(on) {
      active = on;
      clearInterval(timer);
      if (!on) {
        tip.classList.remove("show");
        hovered = null;
        return;
      }
      await ensureCatalog();
      resize();
      // The sky turns 0.25° a minute; redrawing every 30 s keeps it accurate and light on the CPU.
      timer = setInterval(() => { build(); draw(); }, 30000);
    },
    // Exposed for testing.
    _debug: { planets, moon, altAz, siderealDeg, julian, scene: () => scene },
  };

  window.addEventListener("resize", resize);
  window.addEventListener("mousemove", onMove);
  window.addEventListener("mouseleave", () => tip.classList.remove("show"));
})();
