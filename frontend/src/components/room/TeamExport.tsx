import { useState } from "react";
import { Check, Copy, Download } from "lucide-react";
import { Button } from "../../design-system/components/Button";
import { EXPORT_FORMATS, exportTeams, type ExportFormat } from "../../lib/teamExport";
import type { AuctionSnapshot } from "../../types/auction";

export function TeamExport({ snapshot }: { snapshot: AuctionSnapshot }) {
  const [format, setFormat] = useState<ExportFormat>("showdown");
  const [teamId, setTeamId] = useState("all");
  const [status, setStatus] = useState<"idle" | "copied" | "failed">("idle");
  const teams = snapshot.participants.filter(
    (p) => p.roster.length > 0 && (teamId === "all" || p.player_id === teamId),
  );
  const output = exportTeams(snapshot, format, teams);
  const extension = EXPORT_FORMATS.find((item) => item.id === format)!.extension;

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(output);
      setStatus("copied");
    } catch {
      setStatus("failed");
    }
    window.setTimeout(() => setStatus("idle"), 2500);
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([output], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `pokedraft-${snapshot.room_code}-${format}.${extension}`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section aria-label="Export teams" className="panel space-y-3 p-4">
      <h3 className="text-lg font-bold">Export teams</h3>
      <div className="flex flex-wrap gap-2">
        <select
          className="field"
          aria-label="Export format"
          value={format}
          onChange={(event) => setFormat(event.target.value as ExportFormat)}
        >
          {EXPORT_FORMATS.map((item) => (
            <option key={item.id} value={item.id}>
              {item.label}
            </option>
          ))}
        </select>
        <select
          className="field"
          aria-label="Team to export"
          value={teamId}
          onChange={(event) => setTeamId(event.target.value)}
        >
          <option value="all">All teams</option>
          {snapshot.participants
            .filter((p) => p.roster.length > 0)
            .map((p) => (
              <option key={p.player_id} value={p.player_id}>
                {p.display_name}
              </option>
            ))}
        </select>
        <Button onClick={() => void copy()}>
          {status === "copied" ? (
            <Check className="mr-1.5 inline h-4 w-4" aria-hidden="true" />
          ) : (
            <Copy className="mr-1.5 inline h-4 w-4" aria-hidden="true" />
          )}
          {status === "copied" ? "Copied" : "Copy"}
        </Button>
        <Button variant="secondary" onClick={download}>
          <Download className="mr-1.5 inline h-4 w-4" aria-hidden="true" />
          Download
        </Button>
      </div>
      {status === "failed" && (
        <p role="alert" className="text-xs text-rose-300">
          Copying is blocked in this browser. Select the text below instead.
        </p>
      )}
      <textarea
        readOnly
        aria-label="Export preview"
        value={output}
        rows={8}
        className="field w-full font-mono text-xs"
      />
      {format === "showdown" && (
        <p className="text-xs text-[var(--text-muted)]">
          Paste into Showdown’s teambuilder import. Sets contain species only, and a Showdown team
          holds six, so trim before battling.
        </p>
      )}
    </section>
  );
}
