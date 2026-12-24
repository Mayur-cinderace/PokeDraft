import { useEffect } from "react";

// An original, calm four-chord loop synthesised in the browser, so no audio files.
const CHORDS = [
  [261.63, 329.63, 392.0, 493.88], // Cmaj7
  [220.0, 261.63, 329.63, 392.0], // Am7
  [174.61, 220.0, 261.63, 329.63], // Fmaj7
  [196.0, 246.94, 293.66, 329.63], // G6
];
const STEP = 0.4; // seconds per note

export function useBackgroundMusic(muted: boolean) {
  useEffect(() => {
    if (muted || typeof window.AudioContext === "undefined") return;
    const context = new AudioContext();
    const master = context.createGain();
    master.gain.value = 0.06;
    master.connect(context.destination);

    const play = (freq: number, at: number, length: number, type: OscillatorType, level: number) => {
      const osc = context.createOscillator();
      const gain = context.createGain();
      osc.type = type;
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0, at);
      gain.gain.linearRampToValueAtTime(level, at + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.001, at + length);
      osc.connect(gain).connect(master);
      osc.start(at);
      osc.stop(at + length);
    };

    let step = 0;
    let next = 0;
    const timer = window.setInterval(() => {
      if (context.state !== "running") return;
      next = Math.max(next, context.currentTime + 0.05);
      while (next < context.currentTime + 1) {
        const chord = CHORDS[Math.floor(step / 8) % CHORDS.length];
        const beat = step % 8;
        if (beat === 0) play(chord[0] / 2, next, STEP * 8, "sine", 0.9);
        play(chord[[0, 1, 2, 3, 2, 1, 2, 1][beat]] * 2, next, STEP * 2, "triangle", 0.35);
        step += 1;
        next += STEP;
      }
    }, 200);

    // Browsers block audio until the person interacts with the page.
    const unlock = () => void context.resume();
    unlock();
    window.addEventListener("pointerdown", unlock);
    window.addEventListener("keydown", unlock);

    return () => {
      window.clearInterval(timer);
      window.removeEventListener("pointerdown", unlock);
      window.removeEventListener("keydown", unlock);
      void context.close();
    };
  }, [muted]);
}
