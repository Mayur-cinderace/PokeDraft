import { useEffect, useRef } from "react";
import { resolveTrack, useMusic, type Track } from "../lib/music";

const frequency = (midi: number) => 440 * 2 ** ((midi - 69) / 12);

export function useBackgroundMusic() {
  const music = useMusic();
  const track = resolveTrack(music);
  const trackRef = useRef<Track>(track);
  const masterRef = useRef<GainNode | null>(null);
  const volumeRef = useRef(music.volume);
  trackRef.current = track;
  volumeRef.current = music.volume;

  useEffect(() => {
    if (masterRef.current) masterRef.current.gain.value = 0.1 * music.volume;
  }, [music.volume]);

  useEffect(() => {
    if (music.muted || typeof window.AudioContext === "undefined") return;
    const context = new AudioContext();
    const master = context.createGain();
    master.gain.value = 0.1 * volumeRef.current;
    master.connect(context.destination);
    masterRef.current = master;

    const noise = context.createBuffer(1, context.sampleRate * 0.2, context.sampleRate);
    const samples = noise.getChannelData(0);
    for (let i = 0; i < samples.length; i += 1) samples[i] = Math.random() * 2 - 1;

    const envelope = (at: number, length: number, level: number) => {
      const gain = context.createGain();
      gain.gain.setValueAtTime(0, at);
      gain.gain.linearRampToValueAtTime(level, at + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.001, at + length);
      gain.connect(master);
      return gain;
    };
    const tone = (midi: number, at: number, length: number, type: OscillatorType, level: number) => {
      const osc = context.createOscillator();
      osc.type = type;
      osc.frequency.value = frequency(midi);
      osc.connect(envelope(at, length, level));
      osc.start(at);
      osc.stop(at + length);
    };
    const kick = (at: number) => {
      const osc = context.createOscillator();
      osc.frequency.setValueAtTime(130, at);
      osc.frequency.exponentialRampToValueAtTime(40, at + 0.12);
      osc.connect(envelope(at, 0.16, 0.9));
      osc.start(at);
      osc.stop(at + 0.16);
    };
    const hiss = (at: number, length: number, cutoff: number, level: number) => {
      const source = context.createBufferSource();
      const filter = context.createBiquadFilter();
      source.buffer = noise;
      filter.type = "highpass";
      filter.frequency.value = cutoff;
      source.connect(filter).connect(envelope(at, length, level));
      source.start(at);
      source.stop(at + length);
    };

    let step = 0;
    let next = 0;
    let playing = trackRef.current.id;
    const timer = window.setInterval(() => {
      if (context.state !== "running") return;
      next = Math.max(next, context.currentTime + 0.05);
      while (next < context.currentTime + 0.4) {
        const current = trackRef.current;
        if (current.id !== playing) {
          playing = current.id;
          step = 0;
        }
        const eighth = 30 / current.bpm;
        const beat = step % 8;
        const chord = current.chords[Math.floor(step / 8) % current.chords.length];
        // Sharp waves sound much louder than soft ones at the same level.
        const soft = current.lead === "sine" || current.lead === "triangle";
        if (beat === 0) chord.forEach((note) => tone(note, next, eighth * 8, "sine", 0.1));
        const note = current.melody[beat];
        if (note !== null) tone(chord[note] + 12, next, eighth * 1.8, current.lead, soft ? 0.35 : 0.12);
        const low = current.bass[beat];
        if (low !== null) tone(chord[low] - 12, next, eighth * 1.5, "triangle", 0.6);
        if (current.kick.includes(beat)) kick(next);
        if (current.snare.includes(beat)) hiss(next, 0.14, 1500, 0.3);
        if (current.hat.includes(beat)) hiss(next, 0.04, 7000, 0.15);
        step += 1;
        next += eighth;
      }
    }, 100);

    // Browsers block audio until the person interacts with the page.
    const unlock = () => void context.resume().catch(() => {});
    unlock();
    window.addEventListener("pointerdown", unlock);
    window.addEventListener("keydown", unlock);

    return () => {
      masterRef.current = null;
      window.clearInterval(timer);
      window.removeEventListener("pointerdown", unlock);
      window.removeEventListener("keydown", unlock);
      void context.close();
    };
  }, [music.muted]);
}
