/**
 * Beatmaker Web Audio API Synthesizer & Scheduler
 *
 * Real-time browser playback of the Beat schema. Sound design lives in
 * sounds.js (genre drum kits + per-track voices); this file owns the
 * audio graph, transport and step scheduling (including swing).
 *
 * Graph:
 *   kickBus -> kickDrive -> drumBus -> drumFilter -+
 *   track busses -> synthBus -> synthFilter -------+-> liveBus -> masterGain -> compressor -> out
 *   reverbSend -> convolver -----------------------+
 */

class BeatPlayer {
  constructor() {
    this.audioCtx = null;
    this.masterGain = null;
    this.noiseBuffer = null;

    this.currentBeat = null;
    this.isPlaying = false;
    this.isLooping = true;

    // Per-beat sound config (resolved on load)
    this.genre = 'default';
    this.kit = null;
    this.trackVoices = [];   // [{ play, level }] aligned with beat.tracks
    this.notesByStep = new Map(); // stepIndex -> [{ trackIdx, note }]

    // Scheduler state
    this.currentStep = 0;       // 0 to (totalSteps - 1)
    this.nextStepTime = 0.0;    // when the next step is due in AudioContext time
    this.scheduleAheadTime = 0.1; // schedule 100ms in advance
    this.timerInterval = 25;    // check scheduler every 25ms
    this.timerId = null;

    // Callbacks
    this.onStepChange = null;   // callback(stepIndex, bar, beat, subStep)
    this.onStateChange = null;  // callback(isPlaying)
  }

  initAudio() {
    if (this.audioCtx) return;
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioContextClass();
    this.audioCtx = ctx;

    // Master: volume -> glue compressor -> speakers
    this.masterGain = ctx.createGain();
    this.masterGain.gain.value = 0.8;
    const comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -12;
    comp.knee.value = 8;
    comp.ratio.value = 4;
    comp.attack.value = 0.005;
    comp.release.value = 0.15;
    this.masterGain.connect(comp);
    comp.connect(ctx.destination);

    // Drums
    this.drumFilter = ctx.createBiquadFilter();
    this.drumFilter.type = 'lowpass';
    this.drumFilter.frequency.value = 20000;
    this.drumBus = ctx.createGain();
    this.drumBus.connect(this.drumFilter);

    this.kickDrive = ctx.createWaveShaper();
    this.kickDrive.oversample = '2x';
    this.kickBus = ctx.createGain();
    this.kickBus.connect(this.kickDrive);
    this.kickDrive.connect(this.drumBus);

    // Melodic
    this.synthFilter = ctx.createBiquadFilter();
    this.synthFilter.type = 'lowpass';
    this.synthFilter.frequency.value = 20000;
    this.synthBus = ctx.createGain();
    this.synthBus.connect(this.synthFilter);

    // Shared reverb
    this.reverb = ctx.createConvolver();
    this.reverb.buffer = this._makeImpulse(2.2, 3);
    this.reverbSend = ctx.createGain();
    this.reverbSend.gain.value = 0.6;
    this.reverbSend.connect(this.reverb);

    // Lo-fi pitch wobble (only connected to oscillators when wobbleOn)
    this.wobbleOn = false;
    const lfo = ctx.createOscillator();
    lfo.frequency.value = 0.6;
    this.wobble = ctx.createGain();
    this.wobble.gain.value = 0;
    lfo.connect(this.wobble);
    lfo.start();

    this._buildLiveBus();

    // 2-second white noise buffer for snares, hats, risers
    const bufferSize = ctx.sampleRate * 2;
    this.noiseBuffer = ctx.createBuffer(1, bufferSize, ctx.sampleRate);
    const output = this.noiseBuffer.getChannelData(0);
    for (let i = 0; i < bufferSize; i++) {
      output[i] = Math.random() * 2 - 1;
    }

    this.trackBusses = [];
    this._applyBeatSettings();
  }

  /** Everything that plays goes through liveBus so stop() can cut tails. */
  _buildLiveBus() {
    const ctx = this.audioCtx;
    const old = this.liveBus;
    this.liveBus = ctx.createGain();
    this.liveBus.connect(this.masterGain);
    for (const node of [this.drumFilter, this.synthFilter, this.reverb]) {
      if (old) node.disconnect(old);
      node.connect(this.liveBus);
    }
    if (old) {
      const t = ctx.currentTime;
      old.gain.setValueAtTime(old.gain.value, t);
      old.gain.linearRampToValueAtTime(0, t + 0.04);
      setTimeout(() => old.disconnect(), 100);
    }
  }

  _makeImpulse(seconds, decayPow) {
    const ctx = this.audioCtx;
    const len = Math.floor(ctx.sampleRate * seconds);
    const buf = ctx.createBuffer(2, len, ctx.sampleRate);
    for (let ch = 0; ch < 2; ch++) {
      const data = buf.getChannelData(ch);
      for (let i = 0; i < len; i++) {
        data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, decayPow);
      }
    }
    return buf;
  }

  /** Configure kit busses and per-track voices for the current beat. */
  _applyBeatSettings() {
    if (!this.audioCtx || !this.currentBeat) return;
    const ctx = this.audioCtx;
    const t = ctx.currentTime;
    const lofi = this.genre === 'lofi';

    this.kickDrive.curve = window.BeatSounds.driveCurve(this.kit.kick.drive || 1);
    this.drumFilter.frequency.setValueAtTime(this.kit.bus.lowpass, t);
    this.synthFilter.frequency.setValueAtTime(lofi ? 3200 : 20000, t);
    this.wobbleOn = lofi;
    this.wobble.gain.setValueAtTime(lofi ? 9 : 0, t);

    for (const bus of this.trackBusses) bus.disconnect();
    this.trackBusses = this.trackVoices.map((voice) => {
      const g = ctx.createGain();
      g.gain.value = voice.level;
      g.connect(this.synthBus);
      return g;
    });
  }

  setVolume(volumeFraction) {
    if (!this.masterGain || !this.audioCtx) return;
    const clamped = Math.max(0, Math.min(1, volumeFraction));
    this.masterGain.gain.setValueAtTime(clamped, this.audioCtx.currentTime);
  }

  loadBeat(beatData) {
    this.stop();
    this.currentBeat = beatData;
    this.currentStep = 0;

    const S = window.BeatSounds;
    this.genre = S.detectGenre(beatData);
    this.kit = S.DRUM_KITS[this.genre];
    const tracks = beatData.tracks || [];
    this.trackVoices = tracks.map((tr) => S.resolveVoice(tr, this.genre, this.kit));

    // Index melodic notes by the 16th step they fall in (keeps off-grid
    // timings such as triplets, which are scheduled at their exact offset).
    this.notesByStep = new Map();
    tracks.forEach((track, trackIdx) => {
      for (const note of track.notes || []) {
        const step = Math.floor(note.start_beat * 4 + 1e-6);
        if (!this.notesByStep.has(step)) this.notesByStep.set(step, []);
        this.notesByStep.get(step).push({ trackIdx, note });
      }
    });

    this._applyBeatSettings();
  }

  start() {
    this.initAudio();
    if (this.audioCtx.state === 'suspended') {
      this.audioCtx.resume();
    }
    if (!this.currentBeat) return;

    this.isPlaying = true;
    this.nextStepTime = this.audioCtx.currentTime + 0.05;
    this.scheduler();
    this.timerId = setInterval(() => this.scheduler(), this.timerInterval);

    if (this.onStateChange) this.onStateChange(true);
  }

  pause() {
    const wasPlaying = this.isPlaying;
    this.isPlaying = false;
    if (this.timerId) {
      clearInterval(this.timerId);
      this.timerId = null;
    }
    // Cut already-scheduled notes and long tails (pads, reverb, 808s)
    if (wasPlaying && this.audioCtx) this._buildLiveBus();
    if (this.onStateChange) this.onStateChange(false);
  }

  stop() {
    this.pause();
    this.currentStep = 0;
    if (this.onStepChange && this.currentBeat) {
      this.onStepChange(0, 1, 1, 1);
    }
  }

  togglePlay() {
    if (this.isPlaying) {
      this.pause();
    } else {
      this.start();
    }
  }

  scheduler() {
    if (!this.isPlaying || !this.currentBeat) return;

    const bpm = this.currentBeat.bpm || 120;
    const secondsPerBeat = 60.0 / bpm;
    const secondsPerStep = secondsPerBeat / 4.0; // 16th note step
    const totalBars = this.currentBeat.bars || 8;
    const totalSteps = totalBars * 16;

    while (this.nextStepTime < this.audioCtx.currentTime + this.scheduleAheadTime) {
      this.scheduleStep(this.currentStep, this.nextStepTime, secondsPerStep);
      this.nextStepTime += secondsPerStep;
      this.currentStep++;

      if (this.currentStep >= totalSteps) {
        if (this.isLooping) {
          this.currentStep = 0;
        } else {
          this.stop();
          break;
        }
      }
    }
  }

  scheduleStep(stepIndex, time, secondsPerStep) {
    const bar = Math.floor(stepIndex / 16);
    const stepInBar = stepIndex % 16;
    const beatInBar = Math.floor(stepInBar / 4);
    const subStep = stepInBar % 4;

    // Notify UI listener in sync
    const delay = Math.max(0, (time - this.audioCtx.currentTime) * 1000);
    setTimeout(() => {
      if (this.isPlaying && this.onStepChange) {
        this.onStepChange(stepIndex, bar + 1, beatInBar + 1, subStep + 1);
      }
    }, delay);

    // 1. Drums, with swing (same rule as midi_export._swing_tick: the second
    //    16th of each pair is delayed by swing * step, capped inside the pair)
    const swing = Math.max(0, Math.min(0.75, this.currentBeat.swing || 0));
    const swingOffset = stepInBar % 2 === 1
      ? Math.min(swing, 0.99) * secondsPerStep
      : 0;
    this.scheduleDrums(bar, stepInBar, time + swingOffset);

    // 2. Melodic notes starting within this step
    this.scheduleMelodicNotes(stepIndex, time, secondsPerStep);
  }

  scheduleDrums(barIndex, stepInBar, time) {
    const drums = this.currentBeat.drums;
    if (!drums || !drums.arrangement) return;

    const patternName = drums.arrangement[barIndex];
    if (!patternName || !drums.patterns || !drums.patterns[patternName]) return;

    const pattern = drums.patterns[patternName];

    for (const [drumName, grid] of Object.entries(pattern)) {
      if (typeof grid !== 'string' || stepInBar >= grid.length) continue;
      const char = grid[stepInBar];
      if (char === '.' || char === ' ') continue;

      let velocity = 0.7; // default 'x'
      if (char === 'X') velocity = 0.95; // accent
      if (char === 'g') velocity = 0.35; // ghost note
      // light humanize so repeated hits are not robotic
      velocity *= 0.94 + Math.random() * 0.06;

      window.BeatSounds.playDrum(this, this.kit, drumName, time, velocity);
    }
  }

  scheduleMelodicNotes(stepIndex, stepTime, secondsPerStep) {
    const entries = this.notesByStep.get(stepIndex);
    if (!entries) return;

    const secondsPerBeat = secondsPerStep * 4;
    const stepBeat = stepIndex * 0.25;

    for (const { trackIdx, note } of entries) {
      const voice = this.trackVoices[trackIdx];
      const out = this.trackBusses[trackIdx];
      if (!voice || !out) continue;

      const time = stepTime + (note.start_beat - stepBeat) * secondsPerBeat;
      const freq = 440 * Math.pow(2, (note.pitch - 69) / 12);
      const durSec = Math.max(0.06, note.dur_beat * secondsPerBeat * 0.95);
      const vel = (note.vel || 90) / 127.0;

      voice.play(this, freq, durSec, vel, time, out);
    }
  }
}

window.beatPlayer = new BeatPlayer();
