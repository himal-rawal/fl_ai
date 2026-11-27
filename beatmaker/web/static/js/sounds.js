/**
 * Beatmaker sound engine.
 *
 * - Drum kits chosen from the beat's genre (trap 808s, punchy house kicks,
 *   distorted techno, dusty boom bap / lo-fi).
 * - Melodic voices chosen per track from `suggested_sound`, then `role`,
 *   then genre defaults (808 sub, acid, pads, EP, plucks, bells, FM, ...).
 *
 * Every play function takes (engine, time, ...) where `engine` is the
 * BeatPlayer exposing audioCtx, noiseBuffer, the busses and helpers below.
 */

// ---------------------------------------------------------------------------
// Drum kits
// ---------------------------------------------------------------------------

const DRUM_KITS = {
  trap: {
    kick:  { f0: 170, f1: 40, pitchTime: 0.07, decay: 0.85, click: 0.2, drive: 3 },
    snare: { tone: 190, toneMix: 0.3, noiseHP: 1800, noiseMix: 0.75, decay: 0.15 },
    clap:  { freq: 1400, decay: 0.16, reverb: 0.25 },
    hat:   { metallic: true, hp: 8500, decay: 0.03, open: 0.3, level: 0.3 },
    bus:   { lowpass: 20000 },
  },
  house: {
    kick:  { f0: 130, f1: 50, pitchTime: 0.045, decay: 0.32, click: 0.5, drive: 1.5 },
    snare: { tone: 210, toneMix: 0.35, noiseHP: 2000, noiseMix: 0.6, decay: 0.14 },
    clap:  { freq: 1200, decay: 0.22, reverb: 0.4 },
    hat:   { metallic: true, hp: 9000, decay: 0.055, open: 0.22, level: 0.32 },
    bus:   { lowpass: 20000 },
  },
  techno: {
    kick:  { f0: 220, f1: 46, pitchTime: 0.035, decay: 0.45, click: 0.6, drive: 6 },
    snare: { tone: 240, toneMix: 0.25, noiseHP: 2500, noiseMix: 0.6, decay: 0.12 },
    clap:  { freq: 1600, decay: 0.2, reverb: 0.5 },
    hat:   { metallic: true, hp: 10000, decay: 0.04, open: 0.25, level: 0.3 },
    bus:   { lowpass: 20000 },
  },
  boombap: {
    kick:  { f0: 115, f1: 52, pitchTime: 0.05, decay: 0.3, click: 0.35, drive: 1.5 },
    snare: { tone: 220, toneMix: 0.5, noiseHP: 1100, noiseMix: 0.7, decay: 0.22 },
    clap:  { freq: 1000, decay: 0.18, reverb: 0.2 },
    hat:   { metallic: false, hp: 6500, decay: 0.05, open: 0.25, level: 0.28 },
    bus:   { lowpass: 9000 },
  },
  lofi: {
    kick:  { f0: 100, f1: 50, pitchTime: 0.05, decay: 0.28, click: 0.1, drive: 1 },
    snare: { tone: 200, toneMix: 0.45, noiseHP: 900, noiseMix: 0.55, decay: 0.2 },
    clap:  { freq: 900, decay: 0.16, reverb: 0.3 },
    hat:   { metallic: false, hp: 5000, decay: 0.04, open: 0.2, level: 0.22 },
    bus:   { lowpass: 4500 },
  },
  default: {
    kick:  { f0: 150, f1: 45, pitchTime: 0.08, decay: 0.38, click: 0.3, drive: 1.5 },
    snare: { tone: 200, toneMix: 0.4, noiseHP: 1200, noiseMix: 0.6, decay: 0.17 },
    clap:  { freq: 1200, decay: 0.18, reverb: 0.3 },
    hat:   { metallic: true, hp: 8000, decay: 0.045, open: 0.3, level: 0.3 },
    bus:   { lowpass: 20000 },
  },
};

/** Map free-text genre/title to a kit key. */
function detectGenre(beat) {
  const text = `${beat.genre || ''} ${beat.title || ''}`.toLowerCase();
  if (/trap|drill|rage|808|phonk/.test(text)) return 'trap';
  if (/techno|industrial|minimal|acid|rave/.test(text)) return 'techno';
  if (/house|garage|disco|edm|dance|club/.test(text)) return 'house';
  if (/lo-?fi|chill|jazz|soul|study|vapor/.test(text)) return 'lofi';
  if (/boom ?bap|hip ?hop|rap|90s|old ?school/.test(text)) return 'boombap';
  return 'default';
}

// 808-style metallic hat partials (Hz)
const HAT_PARTIALS = [205.3, 304.4, 369.6, 522.7, 540.0, 800.0];

function envOut(engine, time, peak, attack, decay, dest) {
  const g = engine.audioCtx.createGain();
  g.gain.setValueAtTime(0.0001, time);
  g.gain.exponentialRampToValueAtTime(Math.max(0.0002, peak), time + attack);
  g.gain.exponentialRampToValueAtTime(0.0001, time + attack + decay);
  g.connect(dest);
  return g;
}

function noiseSource(engine, time, dur) {
  const src = engine.audioCtx.createBufferSource();
  src.buffer = engine.noiseBuffer;
  // random offset so consecutive hits are not sample-identical
  const offset = Math.random() * Math.max(0, engine.noiseBuffer.duration - dur - 0.01);
  src.start(time, offset);
  src.stop(time + dur);
  return src;
}

function filter(ctx, type, freq, q = 0.7) {
  const f = ctx.createBiquadFilter();
  f.type = type;
  f.frequency.value = freq;
  f.Q.value = q;
  return f;
}

const Drums = {
  kick(engine, time, vel, p, dest = engine.kickBus) {
    const ctx = engine.audioCtx;
    const osc = ctx.createOscillator();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(p.f0, time);
    osc.frequency.exponentialRampToValueAtTime(p.f1, time + p.pitchTime);
    const out = envOut(engine, time, vel, 0.002, p.decay, dest);
    osc.connect(out);
    osc.start(time);
    osc.stop(time + p.decay + 0.05);

    if (p.click > 0) {
      const n = noiseSource(engine, time, 0.02);
      const hp = filter(ctx, 'highpass', 3000);
      n.connect(hp);
      hp.connect(envOut(engine, time, vel * p.click, 0.001, 0.012, dest));
    }
  },

  snare(engine, time, vel, p) {
    const ctx = engine.audioCtx;
    const osc = ctx.createOscillator();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(p.tone * 1.4, time);
    osc.frequency.exponentialRampToValueAtTime(p.tone, time + 0.03);
    osc.connect(envOut(engine, time, vel * p.toneMix, 0.001, 0.1, engine.drumBus));
    osc.start(time);
    osc.stop(time + 0.15);

    const n = noiseSource(engine, time, p.decay + 0.05);
    const hp = filter(ctx, 'highpass', p.noiseHP);
    n.connect(hp);
    hp.connect(envOut(engine, time, vel * p.noiseMix, 0.001, p.decay, engine.drumBus));
    hp.connect(envOut(engine, time, vel * 0.08, 0.001, p.decay, engine.reverbSend));
  },

  clap(engine, time, vel, p) {
    const ctx = engine.audioCtx;
    for (let i = 0; i < 4; i++) {
      const t = time + i * 0.011;
      const last = i === 3;
      const n = noiseSource(engine, t, last ? p.decay + 0.05 : 0.03);
      const bp = filter(ctx, 'bandpass', p.freq, 1.2);
      n.connect(bp);
      bp.connect(envOut(engine, t, vel * 0.55, 0.001, last ? p.decay : 0.012, engine.drumBus));
      if (last) bp.connect(envOut(engine, t, vel * p.reverb, 0.001, p.decay, engine.reverbSend));
    }
  },

  hat(engine, time, vel, p, open = false) {
    const ctx = engine.audioCtx;
    const decay = open ? p.open : p.decay;
    const hp = filter(ctx, 'highpass', p.hp);
    hp.connect(envOut(engine, time, vel * p.level, 0.001, decay, engine.drumBus));

    if (p.metallic) {
      const bp = filter(ctx, 'bandpass', 10000, 0.8);
      bp.connect(hp);
      for (const f of HAT_PARTIALS) {
        const o = ctx.createOscillator();
        o.type = 'square';
        o.frequency.value = f * 2;
        o.connect(bp);
        o.start(time);
        o.stop(time + decay + 0.05);
      }
    } else {
      noiseSource(engine, time, decay + 0.05).connect(hp);
    }
  },

  cymbal(engine, time, vel, p, ride = false) {
    const ctx = engine.audioCtx;
    const decay = ride ? 0.9 : 1.6;
    const hp = filter(ctx, 'highpass', ride ? 5000 : 4000);
    hp.connect(envOut(engine, time, vel * (ride ? 0.18 : 0.25), 0.002, decay, engine.drumBus));
    hp.connect(envOut(engine, time, vel * 0.08, 0.002, decay, engine.reverbSend));
    for (const f of HAT_PARTIALS) {
      const o = ctx.createOscillator();
      o.type = 'square';
      o.frequency.value = f * (ride ? 2.6 : 1.7);
      o.connect(hp);
      o.start(time);
      o.stop(time + decay + 0.05);
    }
    if (!ride) noiseSource(engine, time, decay).connect(hp);
  },

  tom(engine, time, vel, freq) {
    const ctx = engine.audioCtx;
    const osc = ctx.createOscillator();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(freq * 1.6, time);
    osc.frequency.exponentialRampToValueAtTime(freq, time + 0.06);
    osc.connect(envOut(engine, time, vel * 0.7, 0.002, 0.35, engine.drumBus));
    osc.start(time);
    osc.stop(time + 0.4);
  },

  rim(engine, time, vel) {
    const ctx = engine.audioCtx;
    const osc = ctx.createOscillator();
    osc.type = 'triangle';
    osc.frequency.value = 1700;
    const bp = filter(ctx, 'bandpass', 1700, 4);
    osc.connect(bp);
    bp.connect(envOut(engine, time, vel * 0.6, 0.001, 0.03, engine.drumBus));
    osc.start(time);
    osc.stop(time + 0.05);
  },

  perc(engine, time, vel) {
    // cowbell-ish: two detuned squares through a bandpass
    const ctx = engine.audioCtx;
    const bp = filter(ctx, 'bandpass', 2600, 3);
    bp.connect(envOut(engine, time, vel * 0.35, 0.001, 0.12, engine.drumBus));
    for (const f of [540, 800]) {
      const o = ctx.createOscillator();
      o.type = 'square';
      o.frequency.value = f;
      o.connect(bp);
      o.start(time);
      o.stop(time + 0.15);
    }
  },

  metal(engine, time, vel) {
    // inharmonic FM clank
    const ctx = engine.audioCtx;
    const car = ctx.createOscillator();
    const mod = ctx.createOscillator();
    const modGain = ctx.createGain();
    car.frequency.value = 420;
    mod.frequency.value = 420 * 2.76;
    modGain.gain.setValueAtTime(1800, time);
    modGain.gain.exponentialRampToValueAtTime(50, time + 0.2);
    mod.connect(modGain);
    modGain.connect(car.frequency);
    const hp = filter(ctx, 'highpass', 600);
    car.connect(hp);
    hp.connect(envOut(engine, time, vel * 0.3, 0.001, 0.22, engine.drumBus));
    hp.connect(envOut(engine, time, vel * 0.12, 0.001, 0.22, engine.reverbSend));
    car.start(time); mod.start(time);
    car.stop(time + 0.3); mod.stop(time + 0.3);
  },
};

/** Trigger a drum by its grid name using the given kit. */
function playDrum(engine, kit, name, time, vel) {
  const d = name.toLowerCase();
  if (/kick|808|bd/.test(d)) return Drums.kick(engine, time, vel, kit.kick);
  if (/snare|sd/.test(d)) return Drums.snare(engine, time, vel, kit.snare);
  if (/clap/.test(d)) return Drums.clap(engine, time, vel, kit.clap);
  if (/rim|stick/.test(d)) return Drums.rim(engine, time, vel);
  if (/hat|hh/.test(d)) return Drums.hat(engine, time, vel, kit.hat, /open|oh/.test(d));
  if (/crash|cymbal/.test(d)) return Drums.cymbal(engine, time, vel, kit, false);
  if (/ride/.test(d)) return Drums.cymbal(engine, time, vel, kit, true);
  if (/tom/.test(d)) {
    const freq = /low|floor/.test(d) ? 90 : /high/.test(d) ? 190 : 130;
    return Drums.tom(engine, time, vel, freq);
  }
  if (/metal|clank|anvil/.test(d)) return Drums.metal(engine, time, vel);
  if (/shaker|shake/.test(d)) return Drums.hat(engine, time, vel * 0.7, { ...kit.hat, metallic: false, hp: 6000, decay: 0.06 });
  return Drums.perc(engine, time, vel);
}

// ---------------------------------------------------------------------------
// Melodic voices
// ---------------------------------------------------------------------------

const CURVE_CACHE = new Map();
function driveCurve(amount) {
  if (CURVE_CACHE.has(amount)) return CURVE_CACHE.get(amount);
  const n = 1024;
  const curve = new Float32Array(n);
  const norm = Math.tanh(amount);
  for (let i = 0; i < n; i++) {
    const x = (i / (n - 1)) * 2 - 1;
    curve[i] = Math.tanh(amount * x) / norm;
  }
  CURVE_CACHE.set(amount, curve);
  return curve;
}

/** Create an oscillator wired to the global lo-fi wobble LFO. */
function osc(engine, type, freq, time, detuneCents = 0) {
  const o = engine.audioCtx.createOscillator();
  o.type = type;
  o.frequency.setValueAtTime(freq, time);
  o.detune.value = detuneCents;
  if (engine.wobbleOn) {
    engine.wobble.connect(o.detune);
    o.onended = () => {
      try { engine.wobble.disconnect(o.detune); } catch (_) { /* already gone */ }
    };
  }
  return o;
}

/**
 * ADSR amp envelope into `dest`. Returns the gain node and the time the
 * voice is fully silent (so oscillators can be stopped).
 */
function ampEnv(engine, time, dur, peak, { a = 0.01, d = 0.1, s = 0.7, r = 0.1 } = {}, dest) {
  const g = engine.audioCtx.createGain();
  const attack = Math.min(a, dur * 0.9);
  const g0 = g.gain;
  g0.setValueAtTime(0.0001, time);
  g0.linearRampToValueAtTime(peak, time + attack);
  g0.setTargetAtTime(Math.max(0.0001, peak * s), time + attack, Math.max(0.005, d / 3));
  g0.setTargetAtTime(0.0001, time + dur, Math.max(0.005, r / 4));
  g.connect(dest);
  return { node: g, end: time + dur + r + 0.05 };
}

function sendReverb(engine, node, amount) {
  if (amount <= 0) return;
  const s = engine.audioCtx.createGain();
  s.gain.value = amount;
  node.connect(s);
  s.connect(engine.reverbSend);
}

function startStop(nodes, time, end) {
  for (const n of nodes) { n.start(time); n.stop(end); }
}

const Voices = {
  sub808(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const o = osc(engine, 'sine', f * 1.15, time);
    o.frequency.exponentialRampToValueAtTime(f, time + 0.05);
    const shaper = ctx.createWaveShaper();
    shaper.curve = driveCurve(2.5);
    const len = Math.max(dur, 0.25);
    const env = ampEnv(engine, time, len, vel * 0.75, { a: 0.004, d: len * 1.5, s: 0.35, r: 0.12 }, out);
    o.connect(shaper); shaper.connect(env.node);
    startStop([o], time, env.end);
  },

  acid(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const o = osc(engine, 'sawtooth', f, time);
    const lp = filter(ctx, 'lowpass', f * 2, 14);
    lp.frequency.setValueAtTime(Math.min(f * 14, 9000), time);
    lp.frequency.exponentialRampToValueAtTime(Math.max(f * 1.5, 80), time + 0.18);
    const shaper = ctx.createWaveShaper();
    shaper.curve = driveCurve(1.8);
    const env = ampEnv(engine, time, dur, vel * 0.32, { a: 0.003, d: 0.15, s: 0.6, r: 0.04 }, out);
    o.connect(lp); lp.connect(shaper); shaper.connect(env.node);
    startStop([o], time, env.end);
  },

  sawBass(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const a = osc(engine, 'sawtooth', f, time, -7);
    const b = osc(engine, 'square', f, time, 7);
    const lp = filter(ctx, 'lowpass', 700, 2);
    lp.frequency.setValueAtTime(900, time);
    lp.frequency.exponentialRampToValueAtTime(220, time + Math.max(0.1, dur));
    const env = ampEnv(engine, time, dur, vel * 0.3, { a: 0.005, d: 0.2, s: 0.7, r: 0.06 }, out);
    a.connect(lp); b.connect(lp); lp.connect(env.node);
    startStop([a, b], time, env.end);
  },

  pad(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const oscs = [-14, -4, 6, 15].map((c) => osc(engine, 'sawtooth', f, time, c));
    const lp = filter(ctx, 'lowpass', Math.min(f * 5, 2400), 0.8);
    const env = ampEnv(engine, time, dur, vel * 0.07,
      { a: Math.min(0.35, dur * 0.4), d: 0.4, s: 0.85, r: 0.7 }, out);
    oscs.forEach((o) => o.connect(lp));
    lp.connect(env.node);
    sendReverb(engine, env.node, 0.5);
    startStop(oscs, time, env.end);
  },

  ep(engine, f, dur, vel, time, out) {
    // 2-op FM electric piano
    const ctx = engine.audioCtx;
    const car = osc(engine, 'sine', f, time);
    const mod = osc(engine, 'sine', f, time);
    const idx = ctx.createGain();
    idx.gain.setValueAtTime(f * 2.5 * vel, time);
    idx.gain.exponentialRampToValueAtTime(Math.max(1, f * 0.2), time + 0.6);
    mod.connect(idx); idx.connect(car.frequency);
    const env = ampEnv(engine, time, dur, vel * 0.18, { a: 0.003, d: 1.2, s: 0.25, r: 0.35 }, out);
    car.connect(env.node);
    sendReverb(engine, env.node, 0.25);
    startStop([car, mod], time, env.end);
  },

  organ(engine, f, dur, vel, time, out) {
    const oscs = [1, 2, 3, 4].map((h) => osc(engine, 'sine', f * h, time));
    const levels = [1, 0.6, 0.35, 0.2];
    const env = ampEnv(engine, time, dur, vel * 0.08, { a: 0.008, d: 0.05, s: 1, r: 0.08 }, out);
    oscs.forEach((o, i) => {
      const g = engine.audioCtx.createGain();
      g.gain.value = levels[i];
      o.connect(g); g.connect(env.node);
    });
    sendReverb(engine, env.node, 0.2);
    startStop(oscs, time, env.end);
  },

  pluck(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const a = osc(engine, 'sawtooth', f, time, -5);
    const b = osc(engine, 'square', f * 2, time, 5);
    const bGain = ctx.createGain();
    bGain.gain.value = 0.3;
    const lp = filter(ctx, 'lowpass', f * 8, 3);
    lp.frequency.setValueAtTime(Math.min(f * 10, 12000), time);
    lp.frequency.exponentialRampToValueAtTime(Math.max(f * 1.2, 100), time + 0.2);
    const env = ampEnv(engine, time, Math.min(dur, 0.6), vel * 0.22, { a: 0.002, d: 0.35, s: 0.0001, r: 0.15 }, out);
    a.connect(lp); b.connect(bGain); bGain.connect(lp); lp.connect(env.node);
    sendReverb(engine, env.node, 0.3);
    startStop([a, b], time, env.end);
  },

  bell(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const car = osc(engine, 'sine', f, time);
    const mod = osc(engine, 'sine', f * 3.5, time);
    const idx = ctx.createGain();
    idx.gain.setValueAtTime(f * 3, time);
    idx.gain.exponentialRampToValueAtTime(Math.max(1, f * 0.1), time + 1.0);
    mod.connect(idx); idx.connect(car.frequency);
    const len = Math.max(dur, 0.4);
    const env = ampEnv(engine, time, len, vel * 0.2, { a: 0.002, d: 1.5, s: 0.15, r: 0.8 }, out);
    car.connect(env.node);
    sendReverb(engine, env.node, 0.45);
    startStop([car, mod], time, env.end);
  },

  fm(engine, f, dur, vel, time, out, opts = {}) {
    const ctx = engine.audioCtx;
    const car = osc(engine, 'sine', f, time);
    const mod = osc(engine, 'sine', f * 2, time);
    const idx = ctx.createGain();
    idx.gain.setValueAtTime(f * 6, time);
    idx.gain.exponentialRampToValueAtTime(Math.max(1, f * 1.5), time + 0.25);
    mod.connect(idx); idx.connect(car.frequency);
    const env = ampEnv(engine, time, dur, vel * 0.2, { a: 0.002, d: 0.2, s: 0.5, r: 0.1 }, out);
    if (opts.distort) {
      const sh = ctx.createWaveShaper();
      sh.curve = driveCurve(4);
      car.connect(sh); sh.connect(env.node);
    } else {
      car.connect(env.node);
    }
    sendReverb(engine, env.node, 0.3);
    startStop([car, mod], time, env.end);
  },

  lead(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const a = osc(engine, 'sawtooth', f, time, -8);
    const b = osc(engine, 'sawtooth', f, time, 8);
    // delayed vibrato
    const lfo = ctx.createOscillator();
    lfo.frequency.value = 5.5;
    const depth = ctx.createGain();
    depth.gain.setValueAtTime(0, time);
    depth.gain.linearRampToValueAtTime(12, time + Math.min(0.4, dur));
    lfo.connect(depth); depth.connect(a.detune); depth.connect(b.detune);
    const lp = filter(ctx, 'lowpass', Math.min(f * 6, 5000), 1.5);
    const env = ampEnv(engine, time, dur, vel * 0.14, { a: 0.01, d: 0.15, s: 0.75, r: 0.12 }, out);
    a.connect(lp); b.connect(lp); lp.connect(env.node);
    sendReverb(engine, env.node, 0.25);
    startStop([a, b, lfo], time, env.end);
  },

  flute(engine, f, dur, vel, time, out) {
    // Airy tone: sine + quiet triangle overtone, breath noise, delayed vibrato
    const ctx = engine.audioCtx;
    const a = osc(engine, 'sine', f, time);
    const b = osc(engine, 'triangle', f * 2, time);
    const bGain = ctx.createGain();
    bGain.gain.value = 0.12;

    // slight pitch scoop into the note, like a breath attack
    a.frequency.setValueAtTime(f * 0.985, time);
    a.frequency.linearRampToValueAtTime(f, time + 0.06);

    const lfo = ctx.createOscillator();
    lfo.frequency.value = 5;
    const depth = ctx.createGain();
    depth.gain.setValueAtTime(0, time);
    depth.gain.linearRampToValueAtTime(14, time + Math.min(0.35, dur * 0.8));
    lfo.connect(depth); depth.connect(a.detune); depth.connect(b.detune);

    const env = ampEnv(engine, time, dur, vel * 0.22, { a: 0.06, d: 0.2, s: 0.85, r: 0.15 }, out);
    a.connect(env.node);
    b.connect(bGain); bGain.connect(env.node);

    // breath: noise band-passed around the note, louder on the attack
    const n = noiseSource(engine, time, dur + 0.2);
    const bp = filter(ctx, 'bandpass', Math.min(f * 2, 8000), 2);
    const breath = ctx.createGain();
    breath.gain.setValueAtTime(0.0001, time);
    breath.gain.linearRampToValueAtTime(0.5, time + 0.03);
    breath.gain.setTargetAtTime(0.12, time + 0.05, 0.08);
    n.connect(bp); bp.connect(breath); breath.connect(env.node);

    sendReverb(engine, env.node, 0.35);
    startStop([a, b, lfo], time, env.end);
  },

  square(engine, f, dur, vel, time, out) {
    const o = osc(engine, 'square', f, time);
    const lp = filter(engine.audioCtx, 'lowpass', 3500);
    const env = ampEnv(engine, time, dur, vel * 0.12, { a: 0.002, d: 0.08, s: 0.7, r: 0.04 }, out);
    o.connect(lp); lp.connect(env.node);
    startStop([o], time, env.end);
  },

  noiseFx(engine, f, dur, vel, time, out) {
    const ctx = engine.audioCtx;
    const len = Math.max(dur, 0.3);
    const n = noiseSource(engine, time, len + 0.3);
    const bp = filter(ctx, 'bandpass', 400, 3);
    bp.frequency.setValueAtTime(300, time);
    bp.frequency.exponentialRampToValueAtTime(6000, time + len);
    const env = ampEnv(engine, time, len, vel * 0.25, { a: len * 0.8, d: 0.1, s: 1, r: 0.2 }, out);
    n.connect(bp); bp.connect(env.node);
    sendReverb(engine, env.node, 0.5);
  },
};

/**
 * Pick a voice for a track. `suggested_sound` and the track name win,
 * then role defaults, flavoured by genre.
 * Returns { play(engine, freq, dur, vel, time, out), level }.
 */
function resolveVoice(track, genre, kit) {
  const text = `${track.suggested_sound || ''} ${track.name || ''}`.toLowerCase();
  const role = track.role || 'lead';
  const v = (fn, level = 1, opts) => ({
    play: (e, f, d, vel, t, out) => fn(e, f, d, vel, t, out, opts),
    level,
  });

  if (/kick|drum/.test(text)) {
    return { play: (e, f, d, vel, t, out) => Drums.kick(e, t, vel, kit.kick, out), level: 1 };
  }
  if (/808|sub/.test(text)) return v(Voices.sub808);
  if (/acid|303|resonant|squelch/.test(text)) return v(Voices.acid);
  if (/reese|saw bass|wobble|growl/.test(text)) return v(Voices.sawBass);
  if (/flute|pan ?pipe|piccolo|recorder|ocarina|woodwind|whistle/.test(text)) return v(Voices.flute);
  if (/pluck|harp|guitar|marimba|kalimba|koto/.test(text)) return v(Voices.pluck);
  if (/bell|chime|glock|music ?box|celesta/.test(text)) return v(Voices.bell);
  if (/piano|keys|rhodes|\bep\b|electric piano|wurli/.test(text)) return v(Voices.ep);
  if (/organ/.test(text)) return v(Voices.organ);
  if (/pad|string|choir|warm|ambient|atmos|lush/.test(text)) return v(Voices.pad);
  if (/fm|metallic|distort|stab|industrial|grit/.test(text)) {
    return v(Voices.fm, 1, { distort: /distort|grit|industrial/.test(text) });
  }
  if (/square|chip|8-?bit|retro/.test(text)) return v(Voices.square);
  if (/riser|sweep|noise|white|whoosh/.test(text)) return v(Voices.noiseFx);
  if (/saw|supersaw|synth lead|lead/.test(text)) return v(Voices.lead);

  const byRole = {
    bass:   { trap: Voices.sub808, techno: Voices.acid, house: Voices.sawBass, default: Voices.sawBass },
    chords: { lofi: Voices.ep, boombap: Voices.ep, house: Voices.organ, techno: Voices.fm, default: Voices.pad },
    pad:    { default: Voices.pad },
    lead:   { trap: Voices.bell, lofi: Voices.ep, boombap: Voices.pluck, techno: Voices.fm, default: Voices.lead },
    arp:    { techno: Voices.acid, default: Voices.pluck },
    fx:     { default: Voices.noiseFx },
  };
  const table = byRole[role] || byRole.lead;
  return v(table[genre] || table.default);
}

window.BeatSounds = { DRUM_KITS, detectGenre, playDrum, resolveVoice, driveCurve };
