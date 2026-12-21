import { ProceduralMusicEngine } from './music';
import type { AmbientMode, MusicTrack } from './music';
import { ProceduralSynth, createNoiseBank, createReverbImpulse } from './synth';
import type { SfxCueId, SfxPlayOptions } from './synth';

export type { AmbientMode, MusicTrack } from './music';
export type { SfxCueId, SfxPlayOptions } from './synth';

export interface AudioMixSettings {
  masterVolume: number;
  musicVolume: number;
  sfxVolume: number;
  ambientVolume: number;
  muted: boolean;
}

export const DEFAULT_AUDIO_MIX: AudioMixSettings = {
  masterVolume: 0.8,
  musicVolume: 0.55,
  sfxVolume: 0.75,
  ambientVolume: 0.45,
  muted: false,
};

const STORAGE_KEY = 'sota_audio_mix_v1';

type AudioContextCtor = typeof AudioContext;
type SettingsListener = (settings: AudioMixSettings) => void;

function getAudioContextCtor(): AudioContextCtor | null {
  if (typeof window === 'undefined') return null;
  const win = window as Window & { webkitAudioContext?: AudioContextCtor };
  return win.AudioContext ?? win.webkitAudioContext ?? null;
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}

function rampGain(param: AudioParam, value: number, now: number, tc = 0.03): void {
  try {
    param.cancelScheduledValues(now);
    param.setTargetAtTime(value, now, tc);
  } catch {
    param.value = value;
  }
}

export class ArcaneAudioEngine {
  private ctx: AudioContext | null = null;
  private masterBus: GainNode | null = null;
  private musicBus: GainNode | null = null;
  private sfxBus: GainNode | null = null;
  private ambientBus: GainNode | null = null;
  private synth: ProceduralSynth | null = null;
  private music: ProceduralMusicEngine | null = null;

  private settings: AudioMixSettings;
  private desiredTrack: MusicTrack = 'none';
  private desiredAmbient: AmbientMode = 'none';
  private desiredIntensity = 0.25;
  private unlocked = false;
  private listenersInstalled = false;
  private readonly listeners = new Set<SettingsListener>();

  private readonly boundUnlockHandler = (): void => {
    void this.unlock();
  };

  constructor() {
    this.settings = this.loadPersistedSettings();
    this.installAutoUnlockListeners();
  }

  public isUnlocked(): boolean {
    return this.unlocked && this.ctx !== null && this.ctx.state === 'running';
  }

  public getSettings(): AudioMixSettings {
    return { ...this.settings };
  }

  public subscribe(listener: SettingsListener): () => void {
    this.listeners.add(listener);
    listener(this.getSettings());
    return () => {
      this.listeners.delete(listener);
    };
  }

  public applySettings(partial: Partial<AudioMixSettings>): void {
    if (typeof partial.masterVolume === 'number') {
      this.settings.masterVolume = clamp01(partial.masterVolume);
    }
    if (typeof partial.musicVolume === 'number') {
      this.settings.musicVolume = clamp01(partial.musicVolume);
    }
    if (typeof partial.sfxVolume === 'number') {
      this.settings.sfxVolume = clamp01(partial.sfxVolume);
    }
    if (typeof partial.ambientVolume === 'number') {
      this.settings.ambientVolume = clamp01(partial.ambientVolume);
    }
    if (typeof partial.muted === 'boolean') {
      this.settings.muted = partial.muted;
    }
    this.syncBusGains();
    this.persistSettings();
    this.notifyListeners();
  }

  public setMasterVolume(volume: number): void {
    this.applySettings({ masterVolume: volume });
  }

  public setMusicVolume(volume: number): void {
    this.applySettings({ musicVolume: volume });
  }

  public setSfxVolume(volume: number): void {
    this.applySettings({ sfxVolume: volume });
  }

  public setAmbientVolume(volume: number): void {
    this.applySettings({ ambientVolume: volume });
  }

  public setMuted(muted: boolean): void {
    this.applySettings({ muted });
  }

  public toggleMute(): boolean {
    const next = !this.settings.muted;
    this.applySettings({ muted: next });
    return next;
  }

  public async unlock(): Promise<boolean> {
    const Ctor = getAudioContextCtor();
    if (!Ctor) return false;

    try {
      if (!this.ctx) {
        this.initializeGraph(new Ctor());
      }
      if (this.ctx && this.ctx.state === 'suspended') {
        await this.ctx.resume();
      }
      if (this.ctx && this.ctx.state === 'running') {
        this.unlocked = true;
        this.removeAutoUnlockListeners();
        this.syncBusGains();
        if (this.music) {
          this.music.setIntensity(this.desiredIntensity);
          if (this.desiredTrack !== 'none') {
            this.music.setTrack(this.desiredTrack);
          }
          if (this.desiredAmbient !== 'none') {
            this.music.startAmbient(this.desiredAmbient);
          }
        }
        return true;
      }
    } catch {
      return false;
    }
    return false;
  }

  public playSfx(cue: SfxCueId, options?: SfxPlayOptions): void {
    if (this.settings.muted || !this.synth || !this.ctx || this.ctx.state !== 'running') {
      return;
    }
    try {
      this.synth.play(cue, options);
    } catch {
      // Never disrupt gameplay if Web Audio throws
    }
  }

  public playSummonForFaction(factionId: string): void {
    switch (factionId) {
      case 'ember_dominion':
        this.playSfx('vfx_summon_ember');
        break;
      case 'verdant_covenant':
        this.playSfx('vfx_summon_verdant');
        break;
      case 'astral_conclave':
        this.playSfx('vfx_summon_astral');
        break;
      case 'umbral_dynasty':
        this.playSfx('vfx_summon_umbral');
        break;
      default:
        this.playSfx('vfx_summon_ember');
        break;
    }
  }

  public getMusicTrack(): MusicTrack {
    return this.desiredTrack;
  }

  public setMusicTrack(track: MusicTrack): void {
    this.desiredTrack = track;
    if (this.music && this.ctx && this.ctx.state === 'running') {
      this.music.setTrack(track);
    }
  }

  public setCombatIntensity(intensity: number): void {
    this.desiredIntensity = clamp01(intensity);
    if (this.music) {
      this.music.setIntensity(this.desiredIntensity);
    }
  }

  public startAmbient(mode: AmbientMode = 'battlefield'): void {
    this.desiredAmbient = mode;
    if (this.music && this.ctx && this.ctx.state === 'running') {
      this.music.startAmbient(mode);
    }
  }

  public stopAmbient(): void {
    this.desiredAmbient = 'none';
    if (this.music) {
      this.music.stopAmbient();
    }
  }

  public dispose(): void {
    this.removeAutoUnlockListeners();
    if (this.music) {
      this.music.dispose();
      this.music = null;
    }
    this.synth = null;
    if (this.ctx) {
      const ctxToClose = this.ctx;
      this.ctx = null;
      void ctxToClose.close().catch(() => undefined);
    }
    this.masterBus = null;
    this.musicBus = null;
    this.sfxBus = null;
    this.ambientBus = null;
    this.unlocked = false;
  }

  private initializeGraph(ctx: AudioContext): void {
    this.ctx = ctx;

    const compressor = ctx.createDynamicsCompressor();
    compressor.threshold.value = -10;
    compressor.knee.value = 18;
    compressor.ratio.value = 4;
    compressor.attack.value = 0.005;
    compressor.release.value = 0.15;

    const masterBus = ctx.createGain();
    const musicBus = ctx.createGain();
    const sfxBus = ctx.createGain();
    const ambientBus = ctx.createGain();

    const reverb = ctx.createConvolver();
    reverb.buffer = createReverbImpulse(ctx, 1.4, 2.6);
    const reverbWet = ctx.createGain();
    reverbWet.gain.value = 0.18;

    sfxBus.connect(masterBus);
    musicBus.connect(masterBus);
    ambientBus.connect(masterBus);

    const musicReverbSend = ctx.createGain();
    musicReverbSend.gain.value = 0.25;
    musicBus.connect(musicReverbSend);
    musicReverbSend.connect(reverb);

    reverb.connect(reverbWet);
    reverbWet.connect(masterBus);

    masterBus.connect(compressor);
    compressor.connect(ctx.destination);

    this.masterBus = masterBus;
    this.musicBus = musicBus;
    this.sfxBus = sfxBus;
    this.ambientBus = ambientBus;

    const noiseBank = createNoiseBank(ctx);
    this.synth = new ProceduralSynth(ctx, sfxBus, noiseBank, reverb);
    this.music = new ProceduralMusicEngine(ctx, musicBus, ambientBus, noiseBank);
    this.syncBusGains();
  }

  private syncBusGains(): void {
    if (!this.ctx || !this.masterBus || !this.musicBus || !this.sfxBus || !this.ambientBus) {
      return;
    }
    const now = this.ctx.currentTime;
    const masterTarget = this.settings.muted ? 0 : this.settings.masterVolume;
    rampGain(this.masterBus.gain, masterTarget, now);
    rampGain(this.musicBus.gain, this.settings.musicVolume, now);
    rampGain(this.sfxBus.gain, this.settings.sfxVolume, now);
    rampGain(this.ambientBus.gain, this.settings.ambientVolume, now);
  }

  private installAutoUnlockListeners(): void {
    if (typeof window === 'undefined' || this.listenersInstalled) return;
    this.listenersInstalled = true;
    window.addEventListener('pointerdown', this.boundUnlockHandler, { capture: true, passive: true });
    window.addEventListener('keydown', this.boundUnlockHandler, { capture: true, passive: true });
    window.addEventListener('touchstart', this.boundUnlockHandler, { capture: true, passive: true });
  }

  private removeAutoUnlockListeners(): void {
    if (typeof window === 'undefined' || !this.listenersInstalled) return;
    this.listenersInstalled = false;
    window.removeEventListener('pointerdown', this.boundUnlockHandler, { capture: true });
    window.removeEventListener('keydown', this.boundUnlockHandler, { capture: true });
    window.removeEventListener('touchstart', this.boundUnlockHandler, { capture: true });
  }

  private notifyListeners(): void {
    const snapshot = this.getSettings();
    this.listeners.forEach((fn) => fn(snapshot));
  }

  private loadPersistedSettings(): AudioMixSettings {
    if (typeof window === 'undefined') return { ...DEFAULT_AUDIO_MIX };
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return { ...DEFAULT_AUDIO_MIX };
      const parsed = JSON.parse(raw) as Partial<AudioMixSettings>;
      return {
        masterVolume: clamp01(parsed.masterVolume ?? DEFAULT_AUDIO_MIX.masterVolume),
        musicVolume: clamp01(parsed.musicVolume ?? DEFAULT_AUDIO_MIX.musicVolume),
        sfxVolume: clamp01(parsed.sfxVolume ?? DEFAULT_AUDIO_MIX.sfxVolume),
        ambientVolume: clamp01(parsed.ambientVolume ?? DEFAULT_AUDIO_MIX.ambientVolume),
        muted: typeof parsed.muted === 'boolean' ? parsed.muted : DEFAULT_AUDIO_MIX.muted,
      };
    } catch {
      return { ...DEFAULT_AUDIO_MIX };
    }
  }

  private persistSettings(): void {
    if (typeof window === 'undefined') return;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(this.settings));
    } catch {
      // Ignore storage quota or private browsing errors
    }
  }
}

export const audioManager = new ArcaneAudioEngine();

export function getAudioManager(): ArcaneAudioEngine {
  return audioManager;
}

