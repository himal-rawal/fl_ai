/**
 * Beatmaker Web Audio API Synthesizer & Scheduler
 * 
 * Provides real-time playback directly in the browser by synthesizing
 * drum patterns and melodic tracks defined in the Beat schema.
 */

class BeatPlayer {
  constructor() {
    this.audioCtx = null;
    this.masterGain = null;
    this.noiseBuffer = null;

    this.currentBeat = null;
    this.isPlaying = false;
    this.isLooping = true;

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
    this.audioCtx = new AudioContextClass();
    
    this.masterGain = this.audioCtx.createGain();
    this.masterGain.gain.setValueAtTime(0.8, this.audioCtx.currentTime);
    this.masterGain.connect(this.audioCtx.destination);

    // Pre-create 1-second white noise buffer for snares & hats
    const bufferSize = this.audioCtx.sampleRate;
    this.noiseBuffer = this.audioCtx.createBuffer(1, bufferSize, this.audioCtx.sampleRate);
    const output = this.noiseBuffer.getChannelData(0);
    for (let i = 0; i < bufferSize; i++) {
      output[i] = Math.random() * 2 - 1;
    }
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
    this.isPlaying = false;
    if (this.timerId) {
      clearInterval(this.timerId);
      this.timerId = null;
    }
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
      this.scheduleStep(this.currentStep, this.nextStepTime);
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

  scheduleStep(stepIndex, time) {
    const totalBars = this.currentBeat.bars || 8;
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

    // 1. Play Drums
    this.scheduleDrums(bar, stepInBar, time);

    // 2. Play Melodic Notes starting at this step
    this.scheduleMelodicNotes(stepIndex, time);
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

      this.triggerDrumSound(drumName.toLowerCase(), time, velocity);
    }
  }

  triggerDrumSound(drum, time, velocity) {
    const ctx = this.audioCtx;

    if (drum.includes('kick') || drum.includes('808')) {
      // Sub Sine Kick with Pitch Drop
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      
      osc.type = 'sine';
      osc.frequency.setValueAtTime(150, time);
      osc.frequency.exponentialRampToValueAtTime(45, time + 0.12);

      gain.gain.setValueAtTime(velocity * 0.9, time);
      gain.gain.exponentialRampToValueAtTime(0.001, time + 0.38);

      osc.connect(gain);
      gain.connect(this.masterGain);

      osc.start(time);
      osc.stop(time + 0.4);
    } 
    else if (drum.includes('snare')) {
      // Snare: Tone drop + Noise snap
      const osc = ctx.createOscillator();
      const oscGain = ctx.createGain();
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(200, time);
      osc.frequency.exponentialRampToValueAtTime(90, time + 0.08);
      oscGain.gain.setValueAtTime(velocity * 0.5, time);
      oscGain.gain.exponentialRampToValueAtTime(0.001, time + 0.12);
      osc.connect(oscGain);
      oscGain.connect(this.masterGain);
      osc.start(time);
      osc.stop(time + 0.15);

      const noise = ctx.createBufferSource();
      noise.buffer = this.noiseBuffer;
      const filter = ctx.createBiquadFilter();
      filter.type = 'highpass';
      filter.frequency.setValueAtTime(1000, time);
      const noiseGain = ctx.createGain();
      noiseGain.gain.setValueAtTime(velocity * 0.6, time);
      noiseGain.gain.exponentialRampToValueAtTime(0.001, time + 0.18);
      noise.connect(filter);
      filter.connect(noiseGain);
      noiseGain.connect(this.masterGain);
      noise.start(time);
      noise.stop(time + 0.2);
    }
    else if (drum.includes('clap')) {
      // Handclap: Triple short bursts
      for (let burst = 0; burst < 3; burst++) {
        const bTime = time + (burst * 0.012);
        const noise = ctx.createBufferSource();
        noise.buffer = this.noiseBuffer;
        const filter = ctx.createBiquadFilter();
        filter.type = 'bandpass';
        filter.frequency.setValueAtTime(1200, bTime);
        const gain = ctx.createGain();
        gain.gain.setValueAtTime(velocity * 0.5, bTime);
        gain.gain.exponentialRampToValueAtTime(0.001, bTime + 0.08);
        noise.connect(filter);
        filter.connect(gain);
        gain.connect(this.masterGain);
        noise.start(bTime);
        noise.stop(bTime + 0.1);
      }
    }
    else if (drum.includes('closed_hat') || drum.includes('hat') || drum.includes('hihat')) {
      if (drum.includes('open')) {
        // Open Hat
        const noise = ctx.createBufferSource();
        noise.buffer = this.noiseBuffer;
        const filter = ctx.createBiquadFilter();
        filter.type = 'highpass';
        filter.frequency.setValueAtTime(7000, time);
        const gain = ctx.createGain();
        gain.gain.setValueAtTime(velocity * 0.45, time);
        gain.gain.exponentialRampToValueAtTime(0.001, time + 0.35);
        noise.connect(filter);
        filter.connect(gain);
        gain.connect(this.masterGain);
        noise.start(time);
        noise.stop(time + 0.4);
      } else {
        // Closed Hat: Crisp metallic click
        const noise = ctx.createBufferSource();
        noise.buffer = this.noiseBuffer;
        const filter = ctx.createBiquadFilter();
        filter.type = 'highpass';
        filter.frequency.setValueAtTime(8000, time);
        const gain = ctx.createGain();
        gain.gain.setValueAtTime(velocity * 0.4, time);
        gain.gain.exponentialRampToValueAtTime(0.001, time + 0.045);
        noise.connect(filter);
        filter.connect(gain);
        gain.connect(this.masterGain);
        noise.start(time);
        noise.stop(time + 0.06);
      }
    }
    else {
      // Generic Tom / Percussion
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(260, time);
      osc.frequency.exponentialRampToValueAtTime(80, time + 0.15);
      gain.gain.setValueAtTime(velocity * 0.5, time);
      gain.gain.exponentialRampToValueAtTime(0.001, time + 0.2);
      osc.connect(gain);
      gain.connect(this.masterGain);
      osc.start(time);
      osc.stop(time + 0.22);
    }
  }

  scheduleMelodicNotes(stepIndex, time) {
    if (!this.currentBeat.tracks) return;

    const bpm = this.currentBeat.bpm || 120;
    const secondsPerBeat = 60.0 / bpm;
    // Step index to beat (each step is 0.25 beat)
    const currentBeatPos = stepIndex * 0.25;

    for (const track of this.currentBeat.tracks) {
      if (!track.notes) continue;
      const isBass = track.name.toLowerCase().includes('bass') || track.name.includes('808');

      for (const note of track.notes) {
        // Check if note starts approximately at this step (+/- tolerance of 0.05 beats)
        if (Math.abs(note.start_beat - currentBeatPos) < 0.12) {
          const freq = 440 * Math.pow(2, (note.pitch - 69) / 12);
          const durSec = Math.max(0.08, note.dur_beat * secondsPerBeat * 0.95);
          const vel = (note.vel || 90) / 127.0;

          this.triggerMelodicNote(freq, durSec, vel, isBass, time);
        }
      }
    }
  }

  triggerMelodicNote(freq, duration, velocity, isBass, time) {
    const ctx = this.audioCtx;
    const osc = ctx.createOscillator();
    const filter = ctx.createBiquadFilter();
    const gain = ctx.createGain();

    if (isBass) {
      osc.type = 'sawtooth';
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(450, time);
      filter.frequency.exponentialRampToValueAtTime(150, time + duration);
    } else {
      osc.type = 'triangle';
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(2200, time);
    }

    osc.frequency.setValueAtTime(freq, time);

    // Envelope
    gain.gain.setValueAtTime(0.001, time);
    gain.gain.linearRampToValueAtTime(velocity * 0.4, time + 0.015);
    gain.gain.setValueAtTime(velocity * 0.35, time + duration - 0.02);
    gain.gain.linearRampToValueAtTime(0.001, time + duration);

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);

    osc.start(time);
    osc.stop(time + duration + 0.05);
  }
}

window.beatPlayer = new BeatPlayer();
