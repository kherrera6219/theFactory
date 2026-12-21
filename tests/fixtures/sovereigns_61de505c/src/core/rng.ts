export interface SeededRngState {
  readonly seed: number;
  readonly a: number;
  readonly b: number;
  readonly c: number;
  readonly d: number;
  readonly calls: number;
}

/**
 * Deterministic 32-bit FNV-1a hash converting any string or number seed into an unsigned 32-bit integer.
 */
export function hashSeed(input: string | number): number {
  if (typeof input === 'number' && Number.isFinite(input)) {
    let x = Math.trunc(input) >>> 0;
    x ^= x >>> 16;
    x = Math.imul(x, 0x7feb352d) >>> 0;
    x ^= x >>> 15;
    x = Math.imul(x, 0x846ca68b) >>> 0;
    x ^= x >>> 16;
    return x >>> 0;
  }

  const str = String(input);
  let hash = 0x811c9dc5;
  for (let i = 0; i < str.length; i += 1) {
    hash ^= str.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash >>> 0;
}

function splitMix32(state: number): () => number {
  let s = state >>> 0;
  return () => {
    s = (s + 0x9e3779b9) >>> 0;
    let t = s ^ (s >>> 16);
    t = Math.imul(t, 0x21f0aaad) >>> 0;
    t ^= t >>> 15;
    t = Math.imul(t, 0x735a2d97) >>> 0;
    t ^= t >>> 15;
    return t >>> 0;
  };
}

/**
 * Deterministic, serializable Small Fast Counter (SFC32) PRNG.
 * Zero external dependencies; identical outputs across Node, Vitest, and browsers.
 */
export class SeededRng {
  private readonly seed: number;
  private a: number;
  private b: number;
  private c: number;
  private d: number;
  private calls: number;

  constructor(seed: number | string) {
    const normalized = hashSeed(seed);
    this.seed = normalized;
    const init = splitMix32(normalized);
    this.a = init();
    this.b = init();
    this.c = init();
    this.d = init();
    this.calls = 0;

    // Warm up the generator to thoroughly diffuse low-entropy seeds.
    for (let i = 0; i < 12; i += 1) {
      this.stepUint32();
    }
    this.calls = 0;
  }

  static fromState(state: SeededRngState): SeededRng {
    const rng = new SeededRng(state.seed);
    rng.a = state.a >>> 0;
    rng.b = state.b >>> 0;
    rng.c = state.c >>> 0;
    rng.d = state.d >>> 0;
    rng.calls = Math.max(0, Math.trunc(state.calls));
    return rng;
  }

  getState(): SeededRngState {
    return {
      seed: this.seed,
      a: this.a,
      b: this.b,
      c: this.c,
      d: this.d,
      calls: this.calls,
    };
  }

  clone(): SeededRng {
    return SeededRng.fromState(this.getState());
  }

  private stepUint32(): number {
    const t = (this.a + this.b + this.d) >>> 0;
    this.d = (this.d + 1) >>> 0;
    this.a = (this.b ^ (this.b >>> 9)) >>> 0;
    this.b = (this.c + (this.c << 3)) >>> 0;
    this.c = (((this.c << 21) | (this.c >>> 11)) + t) >>> 0;
    this.calls += 1;
    return t >>> 0;
  }

  /**
   * Returns an unsigned 32-bit integer in [0, 4294967295].
   */
  nextUint32(): number {
    return this.stepUint32();
  }

  /**
   * Returns a floating-point number in [0, 1).
   */
  next(): number {
    return this.stepUint32() / 4294967296;
  }

  /**
   * Returns an integer in [min, max] inclusive.
   */
  nextInt(min: number, max: number): number {
    const lo = Math.ceil(Math.min(min, max));
    const hi = Math.floor(Math.max(min, max));
    if (lo === hi) {
      return lo;
    }
    const span = hi - lo + 1;
    return lo + Math.floor(this.next() * span);
  }

  /**
   * Returns a floating-point number in [min, max).
   */
  nextFloat(min: number, max: number): number {
    const lo = Math.min(min, max);
    const hi = Math.max(min, max);
    return lo + this.next() * (hi - lo);
  }

  /**
   * Returns true with the given probability in [0, 1].
   */
  chance(probability: number): boolean {
    if (probability <= 0) {
      return false;
    }
    if (probability >= 1) {
      return true;
    }
    return this.next() < probability;
  }

  /**
   * Deterministically selects one element from a non-empty array.
   */
  pick<T>(items: readonly T[]): T {
    if (items.length === 0) {
      throw new Error('Cannot pick from an empty array.');
    }
    const idx = this.nextInt(0, items.length - 1);
    return items[idx];
  }

  /**
   * Returns a new deterministically shuffled copy of the input array.
   */
  shuffle<T>(items: readonly T[]): T[] {
    const copy = items.slice();
    for (let i = copy.length - 1; i > 0; i -= 1) {
      const j = this.nextInt(0, i);
      const tmp = copy[i];
      copy[i] = copy[j];
      copy[j] = tmp;
    }
    return copy;
  }

  /**
   * Derives an independent deterministic child PRNG without advancing the parent meaningfully.
   */
  fork(salt: string | number): SeededRng {
    const combined = hashSeed(`${this.seed}:${this.calls}:${String(salt)}`);
    return new SeededRng(combined);
  }
}

export function createRng(seed: number | string): SeededRng {
  return new SeededRng(seed);
}

