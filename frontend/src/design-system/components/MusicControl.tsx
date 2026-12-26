import { Volume2, VolumeX } from "lucide-react";
import { AUTO, TRACKS, setMusic, useMusic } from "../../lib/music";

export function MusicControl() {
  const { trackId, volume, muted } = useMusic();
  return (
    <div className="flex items-center gap-1.5">
      <button
        type="button"
        aria-label={muted ? "Unmute music" : "Mute music"}
        onClick={() => setMusic({ muted: !muted })}
        className="field inline-flex w-10 cursor-pointer items-center justify-center !px-0"
      >
        {muted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
      </button>
      <select
        aria-label="Music track"
        className="field max-w-36 cursor-pointer text-xs"
        value={trackId}
        onChange={(event) => setMusic({ trackId: event.target.value, muted: false })}
      >
        <option value={AUTO}>Auto music</option>
        {TRACKS.map((track) => (
          <option key={track.id} value={track.id}>
            {track.name}
          </option>
        ))}
      </select>
      <input
        type="range"
        aria-label="Music volume"
        className="hidden w-20 accent-[var(--accent-gold)] md:block"
        min={0}
        max={1}
        step={0.05}
        value={volume}
        onChange={(event) => setMusic({ volume: Number(event.target.value) })}
      />
    </div>
  );
}
