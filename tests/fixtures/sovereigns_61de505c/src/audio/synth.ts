export type SfxCueId =
  | 'ui_grimoire_open'
  | 'ui_hex_select'
  | 'ui_summon_drawer'
  | 'ui_target_hover'
  | 'ui_spellbook_focus'
  | 'ui_click'
  | 'ui_error'
  | 'match_horn_commence'
  | 'vfx_summon_ember'
  | 'vfx_summon_verdant'
  | 'vfx_summon_astral'
  | 'vfx_summon_umbral'
  | 'vfx_conduit_capture'
  | 'unit_select_chime'
  | 'unit_move_step'
  | 'combat_melee_strike'
  | 'combat_ranged_shot'
  | 'combat_magic_cast'
  | 'combat_hit_elemental'
  | 'combat_crit'
  | 'combat_heal'
  | 'unit_defeat'
  | 'vfx_creature_evolve'
  | 'vfx_spell_detonate_fatal'
  | 'turn_start'
  | 'turn_end'
  | 'fanfare_victory_arcane'
  | 'fanfare_defeat_arcane';

export interface SfxPlayOptions {
  volume?: number;
  pitchShift?: number;
  pan?: number;
}

export interface NoiseBufferBank {
  white: AudioBuffer;
  pink: AudioBuffer;
  brown: AudioBuffer;
}

export function createNoiseBuffer(
  ctx: AudioContext,
  type: 'white' | 'pink' | 'brown',
  durationSec = 1.5,
): AudioBuffer {
  const length = Math.max(1, Math.floor(ctx.sampleRate * durationSec));
  const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
  const data = buffer.getChannelData(0);

  if (type === 'white') {
    for (let i = 0; i < length; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    return buffer;
  }

  if (type === 'pink') {
    let b0 = 0;
    let b1 = 0;
    let b2 = 0;
    let b3 = 0;
    let b4 = 0;
    let b5 = 0;
    let b6 = 0;
    for (let i = 0; i < length; i++) {
      const white = Math.random() * 2 - 1;
      b0 = 0.99886 * b0 + white * 0.0555179;
      b1 = 0.99332 * b1 + white * 0.0750759;
      b2 = 0.96900 * b2 + white * 0.1538520;
      b3 = 0.86650 * b3 + white * 0.3104856;
      b4 = 0.55000 * b4 + white * 0.5329522;
      b5 = -0.7616 * b5 - white * 0.0168980;
      data[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.11;
      b6 = white * 0.115926;
    }
    return buffer;
  }

  let lastOut = 0;
  for (let i = 0; i < length; i++) {
    const white = Math.random() * 2 - 1;
    lastOut = (lastOut + 0.02 * white) / 1.02;
    data[i] = Math.max(-1, Math.min(1, lastOut * 3.5));
  }
  return buffer;
}

export function createReverbImpulse(
  ctx: AudioContext,
  durationSec = 1.4,
  decay = 2.6,
): AudioBuffer {
  const length = Math.max(1, Math.floor(ctx.sampleRate * durationSec));
  const impulse = ctx.createBuffer(2, length, ctx.sampleRate);
  for (let ch = 0; ch < 2; ch++) {
    const channelData = impulse.getChannelData(ch);
    for (let i = 0; i < length; i++) {
      const env = Math.pow(1 - i / length, decay);
      channelData[i] = (Math.random() * 2 - 1) * env;
    }
  }
  return impulse;
}

export function createNoiseBank(ctx: AudioContext): NoiseBufferBank {
  return {
    white: createNoiseBuffer(ctx, 'white', 1.5),
    pink: createNoiseBuffer(ctx, 'pink', 1.8),
    brown: createNoiseBuffer(ctx, 'brown', 1.8),
  };
}

export class ProceduralSynth {
  private readonly ctx: AudioContext;
  private readonly destination: AudioNode;
  private readonly reverbSend: AudioNode | null;
  private readonly noise: NoiseBufferBank;

  constructor(
    ctx: AudioContext,
    destination: AudioNode,
    noise: NoiseBufferBank,
    reverbSend: AudioNode | null = null,
  ) {
    this.ctx = ctx;
    this.destination = destination;
    this.noise = noise;
    this.reverbSend = reverbSend;
  }

  public play(cue: SfxCueId, options: SfxPlayOptions = {}): void {
    const now = this.ctx.currentTime;
    const vol = Math.max(0, Math.min(1.5, options.volume ?? 1));
    const pitch = Math.max(0.5, Math.min(2.0, options.pitchShift ?? 1));
    const out = this.createCueOutput(vol, options.pan ?? 0);

    switch (cue) {
      case 'ui_grimoire_open':
        this.playGrimoireOpen(now, out, pitch);
        break;
      case 'ui_hex_select':
      case 'ui_click':
        this.playHexSelect(now, out, pitch);
        break;
      case 'ui_summon_drawer':
        this.playSummonDrawer(now, out, pitch);
        break;
      case 'ui_target_hover':
        this.playTone(now, out, 'sine', 920 * pitch, 1080 * pitch, 0.045, 0.07);
        break;
      case 'ui_spellbook_focus':
        this.playNoiseSweep(now, out, 'pink', 'bandpass', 1200, 2800, 2.2, 0.14, 0.1);
        this.playArpeggio(now, out, 'triangle', [587.33, 880, 1174.66], 0.04, 0.14, 0.11, pitch);
        break;
      case 'ui_error':
        this.playTone(now, out, 'sawtooth', 165 * pitch, 110 * pitch, 0.14, 0.16);
        this.playTone(now + 0.07, out, 'triangle', 130 * pitch, 92 * pitch, 0.14, 0.14);
        break;
      case 'match_horn_commence':
        this.playMatchHorn(now, out, pitch);
        break;
      case 'vfx_summon_ember':
        this.playSummonEmber(now, out, pitch);
        break;
      case 'vfx_summon_verdant':
        this.playSummonVerdant(now, out, pitch);
        break;
      case 'vfx_summon_astral':
        this.playSummonAstral(now, out, pitch);
        break;
      case 'vfx_summon_umbral':
        this.playSummonUmbral(now, out, pitch);
        break;
      case 'vfx_conduit_capture':
        this.playConduitCapture(now, out, pitch);
        break;
      case 'unit_select_chime':
        this.playArpeggio(now, out, 'sine', [523.25, 659.25, 783.99], 0.03, 0.11, 0.12, pitch);
        break;
      case 'unit_move_step':
        this.playMoveStep(now, out, pitch);
        break;
      case 'combat_melee_strike':
        this.playMeleeStrike(now, out, pitch);
        break;
      case 'combat_ranged_shot':
        this.playRangedShot(now, out, pitch);
        break;
      case 'combat_magic_cast':
        this.playMagicCast(now, out, pitch);
        break;
      case 'combat_hit_elemental':
        this.playElementalHit(now, out, pitch);
        break;
      case 'combat_crit':
        this.playCriticalHit(now, out, pitch);
        break;
      case 'combat_heal':
        this.playArpeggio(now, out, 'sine', [440, 554.37, 659.25, 880], 0.055, 0.24, 0.14, pitch);
        break;
      case 'unit_defeat':
        this.playUnitDefeat(now, out, pitch);
        break;
      case 'vfx_creature_evolve':
        this.playCreatureEvolve(now, out, pitch);
        break;
      case 'vfx_spell_detonate_fatal':
        this.playFatalDetonation(now, out, pitch);
        break;
      case 'turn_start':
        this.playArpeggio(now, out, 'triangle', [293.66, 440, 587.33], 0.055, 0.18, 0.14, pitch);
        break;
      case 'turn_end':
        this.playTone(now, out, 'triangle', 440 * pitch, 293.66 * pitch, 0.16, 0.12);
        break;
      case 'fanfare_victory_arcane':
        this.playVictoryFanfare(now, out, pitch);
        break;
      case 'fanfare_defeat_arcane':
        this.playDefeatFanfare(now, out, pitch);
        break;
    }
  }

  private createCueOutput(volume: number, pan: number): AudioNode {
    const gain = this.ctx.createGain();
    gain.gain.value = volume;
    if (typeof this.ctx.createStereoPanner === 'function' && Math.abs(pan) > 0.01) {
      const panner = this.ctx.createStereoPanner();
      panner.pan.value = Math.max(-1, Math.min(1, pan));
      gain.connect(panner);
      panner.connect(this.destination);
      if (this.reverbSend) panner.connect(this.reverbSend);
    } else {
      gain.connect(this.destination);
      if (this.reverbSend) gain.connect(this.reverbSend);
    }
    return gain;
  }

  private playTone(
    startTime: number,
    out: AudioNode,
    type: OscillatorType,
    startFreq: number,
    endFreq: number,
    duration: number,
    peakGain: number,
    attack = 0.008,
  ): void {
    const osc = this.ctx.createOscillator();
    const env = this.ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(Math.max(20, startFreq), startTime);
    if (Math.abs(endFreq - startFreq) > 0.5) {
      osc.frequency.exponentialRampToValueAtTime(Math.max(20, endFreq), startTime + duration);
    }
    env.gain.setValueAtTime(0.0001, startTime);
    env.gain.linearRampToValueAtTime(peakGain, startTime + Math.min(attack, duration * 0.4));
    env.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);
    osc.connect(env);
    env.connect(out);
    osc.start(startTime);
    osc.stop(startTime + duration + 0.02);
  }

  private playNoiseSweep(
    startTime: number,
    out: AudioNode,
    bank: keyof NoiseBufferBank,
    filterType: BiquadFilterType,
    startFreq: number,
    endFreq: number,
    q: number,
    duration: number,
    peakGain: number,
  ): void {
    const src = this.ctx.createBufferSource();
    src.buffer = this.noise[bank];
    const filter = this.ctx.createBiquadFilter();
    filter.type = filterType;
    filter.Q.value = q;
    filter.frequency.setValueAtTime(Math.max(40, startFreq), startTime);
    filter.frequency.exponentialRampToValueAtTime(Math.max(40, endFreq), startTime + duration);

    const env = this.ctx.createGain();
    env.gain.setValueAtTime(0.0001, startTime);
    env.gain.linearRampToValueAtTime(peakGain, startTime + Math.min(0.02, duration * 0.25));
    env.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);

    src.connect(filter);
    filter.connect(env);
    env.connect(out);
    src.start(startTime);
    src.stop(startTime + duration + 0.02);
  }

  private playArpeggio(
    startTime: number,
    out: AudioNode,
    type: OscillatorType,
    notes: readonly number[],
    stepSec: number,
    noteDur: number,
    peakGain: number,
    pitch: number,
  ): void {
    notes.forEach((freq, idx) => {
      const t = startTime + idx * stepSec;
      this.playTone(t, out, type, freq * pitch, freq * pitch, noteDur, peakGain);
    });
  }

  private playFmClang(
    startTime: number,
    out: AudioNode,
    carrierFreq: number,
    modFreq: number,
    modIndex: number,
    duration: number,
    peakGain: number,
  ): void {
    const carrier = this.ctx.createOscillator();
    const mod = this.ctx.createOscillator();
    const modGain = this.ctx.createGain();
    const env = this.ctx.createGain();

    carrier.type = 'sine';
    carrier.frequency.setValueAtTime(carrierFreq, startTime);
    mod.type = 'sine';
    mod.frequency.setValueAtTime(modFreq, startTime);
    modGain.gain.setValueAtTime(modIndex, startTime);
    modGain.gain.exponentialRampToValueAtTime(1, startTime + duration);

    env.gain.setValueAtTime(0.0001, startTime);
    env.gain.linearRampToValueAtTime(peakGain, startTime + 0.006);
    env.gain.exponentialRampToValueAtTime(0.0001, startTime + duration);

    mod.connect(modGain);
    modGain.connect(carrier.frequency);
    carrier.connect(env);
    env.connect(out);

    mod.start(startTime);
    carrier.start(startTime);
    mod.stop(startTime + duration + 0.02);
    carrier.stop(startTime + duration + 0.02);
  }

  private playGrimoireOpen(now: number, out: AudioNode, pitch: number): void {
    this.playNoiseSweep(now, out, 'pink', 'bandpass', 600, 1800, 2.5, 0.18, 0.18);
    this.playTone(now + 0.03, out, 'triangle', 587.33 * pitch, 587.33 * pitch, 0.24, 0.12);
    this.playTone(now + 0.07, out, 'triangle', 880 * pitch, 880 * pitch, 0.28, 0.1);
  }

  private playHexSelect(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'triangle', 740 * pitch, 520 * pitch, 0.035, 0.14, 0.003);
    this.playNoiseSweep(now, out, 'white', 'highpass', 3200, 3200, 1, 0.014, 0.12);
  }

  private playSummonDrawer(now: number, out: AudioNode, pitch: number): void {
    this.playArpeggio(now, out, 'triangle', [293.66, 369.99, 440, 587.33], 0.035, 0.12, 0.11, pitch);
    this.playNoiseSweep(now, out, 'white', 'highpass', 2200, 3400, 1.2, 0.12, 0.08);
  }

  private playMatchHorn(now: number, out: AudioNode, pitch: number): void {
    const notes = [146.83, 220, 293.66];
    const durations = [0.22, 0.22, 0.56];
    const detunes = [-6, 0, 6];
    let offset = 0;

    notes.forEach((baseFreq, i) => {
      const dur = durations[i];
      const t = now + offset;
      const filter = this.ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.Q.value = 2.4;
      filter.frequency.setValueAtTime(320, t);
      filter.frequency.exponentialRampToValueAtTime(2400, t + Math.min(0.22, dur));
      filter.connect(out);

      detunes.forEach((cents) => {
        const osc = this.ctx.createOscillator();
        const env = this.ctx.createGain();
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(baseFreq * pitch, t);
        osc.detune.value = cents;
        env.gain.setValueAtTime(0.0001, t);
        env.gain.linearRampToValueAtTime(0.09, t + 0.04);
        env.gain.exponentialRampToValueAtTime(0.0001, t + dur);
        osc.connect(env);
        env.connect(filter);
        osc.start(t);
        osc.stop(t + dur + 0.02);
      });
      offset += dur * 0.85;
    });
  }

  private playSummonEmber(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'sine', 140 * pitch, 45 * pitch, 0.24, 0.28);
    this.playNoiseSweep(now, out, 'brown', 'bandpass', 250, 1400, 1.8, 0.35, 0.24);
    this.playNoiseSweep(now + 0.3, out, 'brown', 'bandpass', 1400, 400, 1.8, 0.35, 0.18);
    this.playFmClang(now + 0.08, out, 520 * pitch, 1180 * pitch, 240, 0.32, 0.12);
  }

  private playSummonVerdant(now: number, out: AudioNode, pitch: number): void {
    this.playNoiseSweep(now, out, 'pink', 'bandpass', 450, 1600, 2.0, 0.42, 0.16);
    this.playArpeggio(now + 0.04, out, 'sine', [293.66, 369.99, 440, 587.33, 739.99], 0.055, 0.28, 0.12, pitch);
  }

  private playSummonAstral(now: number, out: AudioNode, pitch: number): void {
    this.playArpeggio(now, out, 'triangle', [587.33, 880, 1174.66, 1760], 0.045, 0.34, 0.11, pitch);
    this.playFmClang(now + 0.05, out, 880 * pitch, 1760 * pitch, 180, 0.4, 0.1);
  }

  private playSummonUmbral(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'sawtooth', 130 * pitch, 55 * pitch, 0.48, 0.18);
    this.playNoiseSweep(now, out, 'brown', 'lowpass', 900, 220, 3.0, 0.5, 0.22);
    this.playTone(now + 0.1, out, 'triangle', 311.13 * pitch, 293.66 * pitch, 0.42, 0.11);
  }

  private playConduitCapture(now: number, out: AudioNode, pitch: number): void {
    const chord = [293.66, 440, 659.25, 739.99];
    chord.forEach((freq, idx) => {
      const t = now + idx * 0.045;
      const osc = this.ctx.createOscillator();
      const lfo = this.ctx.createOscillator();
      const lfoGain = this.ctx.createGain();
      const env = this.ctx.createGain();

      osc.type = idx % 2 === 0 ? 'sine' : 'triangle';
      osc.frequency.setValueAtTime(freq * pitch, t);
      lfo.frequency.value = 5;
      lfoGain.gain.value = 4;
      lfo.connect(lfoGain);
      lfoGain.connect(osc.detune);

      env.gain.setValueAtTime(0.0001, t);
      env.gain.linearRampToValueAtTime(0.11, t + 0.04);
      env.gain.exponentialRampToValueAtTime(0.0001, t + 0.65);

      osc.connect(env);
      env.connect(out);
      osc.start(t);
      lfo.start(t);
      osc.stop(t + 0.68);
      lfo.stop(t + 0.68);
    });
    this.playNoiseSweep(now + 0.06, out, 'pink', 'bandpass', 900, 3200, 3.2, 0.48, 0.1);
  }

  private playMoveStep(now: number, out: AudioNode, pitch: number): void {
    const jitter = 0.88 + Math.random() * 0.24;
    this.playNoiseSweep(now, out, 'brown', 'lowpass', 380 * jitter, 240 * jitter, 1.0, 0.065, 0.16);
    this.playTone(now, out, 'sine', 90 * pitch * jitter, 58 * pitch, 0.065, 0.14, 0.004);
  }

  private playMeleeStrike(now: number, out: AudioNode, pitch: number): void {
    this.playNoiseSweep(now, out, 'white', 'bandpass', 900, 3600, 3.0, 0.13, 0.2);
    this.playFmClang(now + 0.04, out, 620 * pitch, 1480 * pitch, 420, 0.16, 0.18);
  }

  private playRangedShot(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'triangle', 460 * pitch, 180 * pitch, 0.09, 0.14);
    this.playNoiseSweep(now + 0.02, out, 'white', 'bandpass', 1800, 4200, 2.8, 0.16, 0.14);
  }

  private playMagicCast(now: number, out: AudioNode, pitch: number): void {
    this.playNoiseSweep(now, out, 'pink', 'bandpass', 500, 2600, 3.2, 0.32, 0.15);
    this.playArpeggio(now, out, 'sine', [440, 587.33, 739.99, 1174.66], 0.04, 0.22, 0.11, pitch);
  }

  private playElementalHit(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'sine', 160 * pitch, 48 * pitch, 0.2, 0.26);
    this.playNoiseSweep(now, out, 'pink', 'bandpass', 1800, 420, 1.6, 0.24, 0.22);
    this.playFmClang(now + 0.02, out, 380 * pitch, 920 * pitch, 260, 0.18, 0.13);
  }

  private playCriticalHit(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'sine', 190 * pitch, 42 * pitch, 0.28, 0.32);
    this.playNoiseSweep(now, out, 'white', 'bandpass', 1200, 3800, 2.2, 0.22, 0.24);
    this.playFmClang(now + 0.02, out, 740 * pitch, 1960 * pitch, 520, 0.28, 0.2);
  }

  private playUnitDefeat(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'sawtooth', 220 * pitch, 72 * pitch, 0.42, 0.18);
    this.playNoiseSweep(now + 0.04, out, 'brown', 'lowpass', 950, 180, 1.5, 0.45, 0.2);
  }

  private playCreatureEvolve(now: number, out: AudioNode, pitch: number): void {
    this.playNoiseSweep(now, out, 'pink', 'bandpass', 400, 3400, 2.4, 0.65, 0.16);
    this.playArpeggio(
      now,
      out,
      'triangle',
      [293.66, 369.99, 440, 587.33, 739.99, 880, 1174.66],
      0.06,
      0.38,
      0.13,
      pitch,
    );
    this.playTone(now + 0.36, out, 'sine', 587.33 * pitch, 587.33 * pitch, 0.55, 0.16);
  }

  private playFatalDetonation(now: number, out: AudioNode, pitch: number): void {
    this.playTone(now, out, 'sine', 150 * pitch, 34 * pitch, 0.65, 0.36);
    this.playNoiseSweep(now, out, 'brown', 'lowpass', 1600, 160, 1.2, 0.72, 0.3);
    this.playFmClang(now + 0.03, out, 440 * pitch, 1120 * pitch, 600, 0.5, 0.2);
  }

  private playVictoryFanfare(now: number, out: AudioNode, pitch: number): void {
    const melody = [293.66, 369.99, 440, 587.33, 739.99, 880];
    melody.forEach((f, i) => {
      const t = now + i * 0.11;
      const dur = i === melody.length - 1 ? 0.75 : 0.22;
      this.playTone(t, out, 'sawtooth', f * pitch, f * pitch, dur, 0.11, 0.02);
      this.playTone(t, out, 'triangle', f * 0.5 * pitch, f * 0.5 * pitch, dur, 0.12, 0.02);
    });
  }

  private playDefeatFanfare(now: number, out: AudioNode, pitch: number): void {
    const melody = [293.66, 261.63, 220, 174.61];
    melody.forEach((f, i) => {
      const t = now + i * 0.22;
      const dur = i === melody.length - 1 ? 0.85 : 0.3;
      this.playTone(t, out, 'triangle', f * pitch, f * pitch, dur, 0.14, 0.03);
      this.playTone(t, out, 'sine', f * 0.5 * pitch, f * 0.5 * pitch, dur, 0.14, 0.03);
    });
  }
}

