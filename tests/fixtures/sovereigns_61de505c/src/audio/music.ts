import type { NoiseBufferBank } from './synth';

export type MusicTrack = 'none' | 'menu' | 'battlefield' | 'combat' | 'victory' | 'defeat';
export type AmbientMode = 'none' | 'sanctum' | 'battlefield' | 'volcanic' | 'arcane';

interface TrackPattern {
  bpm: number;
  bass: readonly (number | null)[];
  harp: readonly (number | null)[];
  pad: readonly (number | null)[];
  lead: readonly (number | null)[];
  perc: readonly number[];
  loop: boolean;
}

const TRACK_PATTERNS: Record<Exclude<MusicTrack, 'none'>, TrackPattern> = {
  menu: {
    bpm: 76,
    bass: [73.42, null, null, null, 73.42, null, null, null, 87.31, null, null, null, 65.41, null, 82.41, null],
    harp: [293.66, 349.23, 440, 523.25, 587.33, 440, 349.23, 329.63, 261.63, 329.63, 392, 440, 523.25, 440, 392, 329.63],
    pad: [146.83, null, null, null, null, null, null, null, 174.61, null, null, null, 164.81, null, null, null],
    lead: [null, null, null, null, 587.33, null, 523.25, null, 440, null, null, null, 392, null, 440, null],
    perc: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    loop: true,
  },
  battlefield: {
    bpm: 104,
    bass: [73.42, null, 73.42, null, 87.31, null, 82.41, null, 73.42, null, 65.41, null, 82.41, null, 110, null],
    harp: [293.66, 440, 349.23, 440, 329.63, 440, 392, 349.23, 293.66, 440, 523.25, 440, 392, 349.23, 329.63, 293.66],
    pad: [146.83, null, null, null, 174.61, null, null, null, 130.81, null, null, null, 164.81, null, null, null],
    lead: [440, null, null, 523.25, 587.33, null, 523.25, null, 440, null, 392, null, 440, null, null, null],
    perc: [1, 0, 0, 0, 0.6, 0, 0.4, 0, 1, 0, 0, 0.4, 0.7, 0, 0.5, 0],
    loop: true,
  },
  combat: {
    bpm: 128,
    bass: [73.42, 73.42, null, 73.42, 77.78, null, 73.42, 65.41, 73.42, 73.42, null, 87.31, 82.41, null, 110, 82.41],
    harp: [293.66, 349.23, 440, 587.33, 440, 349.23, 311.13, 293.66, 293.66, 349.23, 440, 523.25, 587.33, 523.25, 440, 329.63],
    pad: [146.83, null, null, null, 155.56, null, null, null, 174.61, null, null, null, 164.81, null, null, null],
    lead: [587.33, null, 622.25, 587.33, 523.25, null, 440, null, 587.33, null, 698.46, 659.25, 587.33, null, 440, null],
    perc: [1, 0.4, 0.7, 0.4, 1, 0.5, 0.8, 0.4, 1, 0.4, 0.7, 0.5, 1, 0.6, 0.8, 0.6],
    loop: true,
  },
  victory: {
    bpm: 112,
    bass: [73.42, null, 110, null, 146.83, null, 110, null, 98, null, 110, null, 146.83, null, null, null],
    harp: [293.66, 369.99, 440, 587.33, 739.99, 587.33, 440, 369.99, 392, 493.88, 587.33, 739.99, 880, 739.99, 587.33, 440],
    pad: [146.83, null, null, null, 185.0, null, null, null, 196.0, null, null, null, 220.0, null, null, null],
    lead: [587.33, null, 659.25, 739.99, 880, null, 739.99, null, 783.99, null, 739.99, 659.25, 587.33, null, null, null],
    perc: [1, 0, 0, 0, 0.7, 0, 0, 0, 0.8, 0, 0, 0, 1, 0, 0, 0],
    loop: true,
  },
  defeat: {
    bpm: 64,
    bass: [73.42, null, null, null, 65.41, null, null, null, 58.27, null, null, null, 55.0, null, null, null],
    harp: [293.66, null, 261.63, null, 220, null, 174.61, null, 233.08, null, 220, null, 174.61, null, 146.83, null],
    pad: [146.83, null, null, null, 130.81, null, null, null, 116.54, null, null, null, 110.0, null, null, null],
    lead: [440, null, null, null, 392, null, null, null, 349.23, null, null, null, 293.66, null, null, null],
    perc: [0.5, 0, 0, 0, 0, 0, 0, 0, 0.4, 0, 0, 0, 0, 0, 0, 0],
    loop: true,
  },
};

interface AmbientNodes {
  noiseSrc: AudioBufferSourceNode;
  filter: BiquadFilterNode;
  lfo: OscillatorNode;
  lfoGain: GainNode;
  drone: OscillatorNode;
  droneGain: GainNode;
  masterGain: GainNode;
}

export class ProceduralMusicEngine {
  private readonly ctx: AudioContext;
  private readonly musicBus: AudioNode;
  private readonly ambientBus: AudioNode;
  private readonly noise: NoiseBufferBank;

  private currentTrack: MusicTrack = 'none';
  private intensity = 0.25;
  private stepIndex = 0;
  private nextNoteTime = 0;
  private schedulerTimer: ReturnType<typeof setInterval> | null = null;

  private currentAmbient: AmbientMode = 'none';
  private ambientNodes: AmbientNodes | null = null;

  private readonly lookaheadMs = 25;
  private readonly scheduleAheadSec = 0.12;

  constructor(
    ctx: AudioContext,
    musicBus: AudioNode,
    ambientBus: AudioNode,
    noise: NoiseBufferBank,
  ) {
    this.ctx = ctx;
    this.musicBus = musicBus;
    this.ambientBus = ambientBus;
    this.noise = noise;
  }

  public getTrack(): MusicTrack {
    return this.currentTrack;
  }

  public setTrack(track: MusicTrack): void {
    if (track === this.currentTrack && this.schedulerTimer !== null) {
      return;
    }
    this.currentTrack = track;
    this.stepIndex = 0;

    if (track === 'none') {
      this.stopMusic();
      return;
    }

    this.nextNoteTime = this.ctx.currentTime + 0.04;
    if (this.schedulerTimer === null) {
      this.schedulerTimer = setInterval(() => this.schedulerTick(), this.lookaheadMs);
    }
  }

  public setIntensity(level: number): void {
    this.intensity = Math.max(0, Math.min(1, level));
  }

  public stopMusic(): void {
    if (this.schedulerTimer !== null) {
      clearInterval(this.schedulerTimer);
      this.schedulerTimer = null;
    }
    this.currentTrack = 'none';
  }

  public startAmbient(mode: AmbientMode): void {
    if (mode === 'none') {
      this.stopAmbient();
      return;
    }
    if (mode === this.currentAmbient && this.ambientNodes !== null) {
      return;
    }
    this.stopAmbient();
    this.currentAmbient = mode;

    const now = this.ctx.currentTime;
    const noiseSrc = this.ctx.createBufferSource();
    noiseSrc.buffer = mode === 'volcanic' ? this.noise.brown : this.noise.pink;
    noiseSrc.loop = true;

    const filter = this.ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.Q.value = mode === 'arcane' ? 3.2 : 1.6;
    const baseCutoff = mode === 'volcanic' ? 240 : mode === 'arcane' ? 680 : 420;
    filter.frequency.setValueAtTime(baseCutoff, now);

    const lfo = this.ctx.createOscillator();
    const lfoGain = this.ctx.createGain();
    lfo.type = 'sine';
    lfo.frequency.value = mode === 'arcane' ? 0.14 : 0.09;
    lfoGain.gain.value = mode === 'volcanic' ? 95 : 180;
    lfo.connect(lfoGain);
    lfoGain.connect(filter.frequency);

    const drone = this.ctx.createOscillator();
    const droneGain = this.ctx.createGain();
    drone.type = 'sine';
    drone.frequency.value = mode === 'volcanic' ? 55 : mode === 'arcane' ? 110 : 73.42;
    droneGain.gain.value = mode === 'sanctum' ? 0.06 : 0.045;

    const masterGain = this.ctx.createGain();
    masterGain.gain.setValueAtTime(0.0001, now);
    masterGain.gain.linearRampToValueAtTime(0.24, now + 1.2);

    noiseSrc.connect(filter);
    filter.connect(masterGain);
    drone.connect(droneGain);
    droneGain.connect(masterGain);
    masterGain.connect(this.ambientBus);

    noiseSrc.start(now);
    lfo.start(now);
    drone.start(now);

    this.ambientNodes = { noiseSrc, filter, lfo, lfoGain, drone, droneGain, masterGain };
  }

  public stopAmbient(): void {
    if (this.ambientNodes) {
      const now = this.ctx.currentTime;
      const nodes = this.ambientNodes;
      this.ambientNodes = null;
      try {
        nodes.masterGain.gain.cancelScheduledValues(now);
        nodes.masterGain.gain.setTargetAtTime(0.0001, now, 0.08);
        nodes.noiseSrc.stop(now + 0.35);
        nodes.lfo.stop(now + 0.35);
        nodes.drone.stop(now + 0.35);
      } catch {
        // Ignore already-stopped audio nodes
      }
    }
    this.currentAmbient = 'none';
  }

  public dispose(): void {
    this.stopMusic();
    this.stopAmbient();
  }

  private schedulerTick(): void {
    if (this.currentTrack === 'none' || this.ctx.state !== 'running') {
      return;
    }
    const pattern = TRACK_PATTERNS[this.currentTrack];
    const stepDur = 60 / pattern.bpm / 2; // Eighth-note grid

    while (this.nextNoteTime < this.ctx.currentTime + this.scheduleAheadSec) {
      this.scheduleStep(pattern, this.stepIndex, this.nextNoteTime, stepDur);
      this.nextNoteTime += stepDur;
      this.stepIndex = (this.stepIndex + 1) % 16;
    }
  }

  private scheduleStep(
    pattern: TrackPattern,
    step: number,
    time: number,
    stepDur: number,
  ): void {
    const bassFreq = pattern.bass[step];
    if (bassFreq !== null) {
      this.playDroneBass(bassFreq, time, stepDur * 1.9);
    }

    const harpFreq = pattern.harp[step];
    if (harpFreq !== null) {
      this.playArcaneHarp(harpFreq, time, Math.min(0.42, stepDur * 1.4));
    }

    const padFreq = pattern.pad[step];
    if (padFreq !== null) {
      this.playEtherealPad(padFreq, time, stepDur * 4.2);
    }

    const leadFreq = pattern.lead[step];
    const leadActive =
      this.currentTrack === 'combat' ||
      this.currentTrack === 'victory' ||
      this.currentTrack === 'defeat' ||
      this.intensity >= 0.35;
    if (leadFreq !== null && leadActive) {
      const leadGain = this.currentTrack === 'combat' ? 0.075 : 0.055 * (0.5 + this.intensity * 0.5);
      this.playBrassLead(leadFreq, time, stepDur * 1.6, leadGain);
    }

    const percVel = pattern.perc[step];
    if (percVel > 0) {
      const scaledVel = this.currentTrack === 'battlefield' ? percVel * (0.45 + this.intensity * 0.55) : percVel;
      this.playPercussion(time, scaledVel, step % 4 === 0);
    }
  }

  private playDroneBass(freq: number, time: number, dur: number): void {
    const sine = this.ctx.createOscillator();
    const tri = this.ctx.createOscillator();
    const env = this.ctx.createGain();

    sine.type = 'sine';
    sine.frequency.setValueAtTime(freq, time);
    tri.type = 'triangle';
    tri.frequency.setValueAtTime(freq * 2, time);

    const triGain = this.ctx.createGain();
    triGain.gain.value = 0.25;

    env.gain.setValueAtTime(0.0001, time);
    env.gain.linearRampToValueAtTime(0.16, time + 0.04);
    env.gain.exponentialRampToValueAtTime(0.0001, time + dur);

    sine.connect(env);
    tri.connect(triGain);
    triGain.connect(env);
    env.connect(this.musicBus);

    sine.start(time);
    tri.start(time);
    sine.stop(time + dur + 0.02);
    tri.stop(time + dur + 0.02);
  }

  private playArcaneHarp(freq: number, time: number, dur: number): void {
    const osc = this.ctx.createOscillator();
    const filter = this.ctx.createBiquadFilter();
    const env = this.ctx.createGain();

    osc.type = 'triangle';
    osc.frequency.setValueAtTime(freq, time);

    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(2600 + this.intensity * 900, time);
    filter.frequency.exponentialRampToValueAtTime(520, time + 0.18);

    env.gain.setValueAtTime(0.0001, time);
    env.gain.linearRampToValueAtTime(0.095, time + 0.008);
    env.gain.exponentialRampToValueAtTime(0.0001, time + dur);

    osc.connect(filter);
    filter.connect(env);
    env.connect(this.musicBus);

    osc.start(time);
    osc.stop(time + dur + 0.02);
  }

  private playEtherealPad(freq: number, time: number, dur: number): void {
    const filter = this.ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(720 + this.intensity * 360, time);
    filter.connect(this.musicBus);

    [-5, 5].forEach((detune) => {
      const osc = this.ctx.createOscillator();
      const env = this.ctx.createGain();
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(freq, time);
      osc.detune.value = detune;

      env.gain.setValueAtTime(0.0001, time);
      env.gain.linearRampToValueAtTime(0.035, time + dur * 0.35);
      env.gain.exponentialRampToValueAtTime(0.0001, time + dur);

      osc.connect(env);
      env.connect(filter);
      osc.start(time);
      osc.stop(time + dur + 0.02);
    });
  }

  private playBrassLead(freq: number, time: number, dur: number, peakGain: number): void {
    const osc = this.ctx.createOscillator();
    const filter = this.ctx.createBiquadFilter();
    const env = this.ctx.createGain();

    osc.type = 'sawtooth';
    osc.frequency.setValueAtTime(freq, time);
    filter.type = 'lowpass';
    filter.Q.value = 1.8;
    filter.frequency.setValueAtTime(520, time);
    filter.frequency.exponentialRampToValueAtTime(1850 + this.intensity * 650, time + 0.14);

    env.gain.setValueAtTime(0.0001, time);
    env.gain.linearRampToValueAtTime(peakGain, time + 0.045);
    env.gain.exponentialRampToValueAtTime(0.0001, time + dur);

    osc.connect(filter);
    filter.connect(env);
    env.connect(this.musicBus);

    osc.start(time);
    osc.stop(time + dur + 0.02);
  }

  private playPercussion(time: number, velocity: number, accent: boolean): void {
    const osc = this.ctx.createOscillator();
    const env = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(accent ? 118 : 165, time);
    osc.frequency.exponentialRampToValueAtTime(accent ? 44 : 72, time + 0.11);

    env.gain.setValueAtTime(0.0001, time);
    env.gain.linearRampToValueAtTime(0.14 * velocity, time + 0.005);
    env.gain.exponentialRampToValueAtTime(0.0001, time + 0.13);

    osc.connect(env);
    env.connect(this.musicBus);
    osc.start(time);
    osc.stop(time + 0.15);
  }
}

