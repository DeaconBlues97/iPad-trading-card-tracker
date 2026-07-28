import { useCallback, useEffect, useRef, useState } from "react";
import {
  Candidate, ConfirmPayload, Game, IdentifyResult, Settings,
  apiGet, confirmIdentify, identifyPhoto, CONDITIONS, FINISHES,
} from "../api";

type Status = "queued" | "identifying" | "ready" | "confirming" | "confirmed" | "failed";

interface QueueItem {
  id: number;
  blob: Blob;
  filename: string;
  previewUrl: string;
  status: Status;
  result?: IdentifyResult;
  error?: string;
  note?: string;
}

let nextId = 1;
const MAX_PARALLEL = 2;

export default function Capture() {
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [gameHint, setGameHint] = useState<Game | "">("");
  const [settings, setSettings] = useState<Settings | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const inFlight = useRef(0);
  const queueRef = useRef<QueueItem[]>([]);
  queueRef.current = queue;

  useEffect(() => {
    apiGet<Settings>("/api/settings").then(setSettings).catch(() => {});
  }, []);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2500);
  }, []);

  const update = useCallback((id: number, patch: Partial<QueueItem>) => {
    setQueue((q) => q.map((it) => (it.id === id ? { ...it, ...patch } : it)));
  }, []);

  const pump = useCallback(() => {
    if (inFlight.current >= MAX_PARALLEL) return;
    const next = queueRef.current.find((it) => it.status === "queued");
    if (!next) return;
    inFlight.current += 1;
    update(next.id, { status: "identifying" });
    identifyPhoto(next.blob, next.filename, (gameHint || undefined) as Game | undefined)
      .then(async (result) => {
        const threshold = settings?.auto_confirm_threshold ?? 0.95;
        const top = result.candidates[0];
        const canAuto =
          !result.existing_card &&
          top !== undefined &&
          top.score >= threshold &&
          result.extraction.confidence >= threshold;
        if (canAuto) {
          update(next.id, { status: "confirming", result });
          try {
            await confirmIdentify(payloadFromCandidate(top, result, {
              finish: result.extraction.foil_guess ? "foil" : "normal",
              condition: "NM",
              quantity: 1,
            }));
            update(next.id, { status: "confirmed", result, note: "auto" });
            showToast(`Auto-added ${top.name}`);
          } catch (e) {
            update(next.id, { status: "ready", result, error: String(e) });
          }
        } else {
          update(next.id, { status: "ready", result });
        }
      })
      .catch((e) => update(next.id, { status: "failed", error: String(e) }))
      .finally(() => {
        inFlight.current -= 1;
        pump();
      });
  }, [gameHint, settings, update, showToast]);

  useEffect(() => {
    pump();
  }, [queue, pump]);

  const enqueue = useCallback((blob: Blob, filename: string) => {
    const item: QueueItem = {
      id: nextId++,
      blob,
      filename,
      previewUrl: URL.createObjectURL(blob),
      status: "queued",
    };
    setQueue((q) => [...q, item]);
  }, []);

  const current = queue.find((it) => it.status === "ready");
  const pendingCount = queue.filter((it) =>
    ["queued", "identifying", "confirming"].includes(it.status)).length;
  const readyCount = queue.filter((it) => it.status === "ready").length;

  return (
    <div>
      <h1>Capture</h1>
      {settings && !settings.has_anthropic_key && (
        <div className="panel" style={{ borderColor: "var(--amber)", marginBottom: 12 }}>
          ⚠️ <b>ANTHROPIC_API_KEY</b> is not set — identification will fail. Add it to{" "}
          <code>.env</code> and restart.
        </div>
      )}
      <div className="row" style={{ marginBottom: 10 }}>
        <span className="muted small">Game hint:</span>
        <div className="chip-row">
          {(["", "mtg", "pokemon"] as const).map((g) => (
            <button key={g || "auto"} className={`chip ${gameHint === g ? "on" : ""}`}
              onClick={() => setGameHint(g)}>
              {g === "" ? "Auto" : g === "mtg" ? "Magic" : "Pokémon"}
            </button>
          ))}
        </div>
      </div>

      <CameraPanel onShot={enqueue} />
      <DropZone onFiles={(files) => files.forEach((f) => enqueue(f, f.name))} />

      {queue.length > 0 && (
        <div className="panel" style={{ marginTop: 12 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 style={{ margin: 0 }}>Queue</h2>
            <span className="muted small">
              {pendingCount > 0 && `${pendingCount} processing · `}
              {readyCount > 0 && `${readyCount} to review · `}
              {queue.filter((i) => i.status === "confirmed").length} added
            </span>
          </div>
          <div className="queue-strip">
            {queue.map((it) => (
              <div key={it.id} className={`queue-item status-${it.status}`}
                title={it.error || it.status}>
                <img src={it.previewUrl} alt="" />
                <span className="badge">
                  {it.status === "confirmed" ? "✓" : it.status === "failed" ? "✕"
                    : it.status === "ready" ? "?" : "…"}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {current && current.result && (
        <ReviewPanel
          key={current.id}
          item={current}
          onDone={(status, note) => update(current.id, { status, note })}
          showToast={showToast}
        />
      )}
      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}

function payloadFromCandidate(
  c: Candidate,
  result: IdentifyResult,
  opts: { finish: string; condition: string; quantity: number },
): ConfirmPayload {
  return {
    game: c.game,
    external_id: c.external_id,
    name: c.name,
    set_code: c.set_code,
    set_name: c.set_name,
    collector_number: c.collector_number,
    rarity: c.rarity,
    image_url: c.image_url,
    language: result.extraction.language || "en",
    photo_path: result.photo_path,
    identified_confidence: c.score,
    ...opts,
  };
}

/* ---------------- camera ---------------- */

function CameraPanel({ onShot }: { onShot: (blob: Blob, filename: string) => void }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [active, setActive] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState(0);
  const supported =
    typeof navigator !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    window.isSecureContext;

  const start = useCallback(async () => {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment", width: { ideal: 2560 }, height: { ideal: 1440 } },
        audio: false,
      });
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
        setActive(true);
      }
    } catch (e) {
      setError(`Camera error: ${e}`);
    }
  }, []);

  useEffect(() => {
    return () => {
      const stream = videoRef.current?.srcObject as MediaStream | null;
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  const shoot = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d")!.drawImage(video, 0, 0);
    canvas.toBlob(
      (blob) => {
        if (blob) onShot(blob, `capture_${Date.now()}.jpg`);
      },
      "image/jpeg",
      0.92,
    );
    setFlash((f) => f + 1); // camera stays live — instantly re-armed for the next card
  }, [onShot]);

  if (!supported) {
    return (
      <div className="panel">
        <p className="muted small" style={{ marginTop: 0 }}>
          Live camera preview needs HTTPS (or localhost). Using the native camera instead —
          each tap opens the camera app.
        </p>
        <NativeCaptureButton onShot={onShot} />
      </div>
    );
  }

  return (
    <div>
      {!active ? (
        <div className="panel" style={{ textAlign: "center" }}>
          <button className="primary" onClick={start}>Start camera</button>
          {error && <p className="small" style={{ color: "var(--red)" }}>{error}</p>}
          <div style={{ marginTop: 10 }}>
            <NativeCaptureButton onShot={onShot} label="…or use the native camera" />
          </div>
        </div>
      ) : (
        <>
          <div className="camera-wrap">
            <video ref={videoRef} playsInline muted />
            <div className="card-guide" />
            <div key={flash} className={flash ? "flash-overlay flash" : "flash-overlay"} />
          </div>
          <div className="shutter-row">
            <button className="shutter" onClick={shoot} aria-label="Take photo" />
          </div>
          <p className="muted small" style={{ textAlign: "center", marginTop: -6 }}>
            Line the card up inside the guide and tap — it re-arms instantly for the next card.
          </p>
        </>
      )}
    </div>
  );
}

function NativeCaptureButton({
  onShot, label = "Take photo",
}: { onShot: (blob: Blob, filename: string) => void; label?: string }) {
  const ref = useRef<HTMLInputElement>(null);
  return (
    <>
      <input ref={ref} type="file" accept="image/*" capture="environment" hidden
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onShot(f, f.name);
          e.target.value = "";
        }} />
      <button onClick={() => ref.current?.click()}>{label}</button>
    </>
  );
}

/* ---------------- drag & drop / file picker ---------------- */

function DropZone({ onFiles }: { onFiles: (files: File[]) => void }) {
  const [drag, setDrag] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const walkEntry = async (entry: any, out: File[]): Promise<void> => {
    if (entry.isFile) {
      const file: File = await new Promise((res, rej) => entry.file(res, rej));
      if (file.type.startsWith("image/") || /\.(jpe?g|png|webp|heic)$/i.test(file.name)) {
        out.push(file);
      }
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      let batch: any[];
      do {
        batch = await new Promise((res, rej) => reader.readEntries(res, rej));
        for (const child of batch) await walkEntry(child, out);
      } while (batch.length > 0);
    }
  };

  return (
    <div
      className={`dropzone ${drag ? "drag" : ""}`}
      style={{ marginTop: 12 }}
      onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
      onDragLeave={() => setDrag(false)}
      onDrop={async (e) => {
        e.preventDefault();
        setDrag(false);
        const out: File[] = [];
        const items = Array.from(e.dataTransfer.items);
        const entries = items
          .map((it) => (it as any).webkitGetAsEntry?.())
          .filter(Boolean);
        if (entries.length > 0) {
          for (const entry of entries) await walkEntry(entry, out);
        } else {
          for (const f of Array.from(e.dataTransfer.files)) out.push(f);
        }
        out.sort((a, b) => a.name.localeCompare(b.name));
        onFiles(out);
      }}
      onClick={() => inputRef.current?.click()}
    >
      Drop a folder of card photos here, or tap to pick files
      <input ref={inputRef} type="file" accept="image/*" multiple hidden
        onChange={(e) => {
          onFiles(Array.from(e.target.files ?? []));
          e.target.value = "";
        }} />
    </div>
  );
}

/* ---------------- review / confirm ---------------- */

function ReviewPanel({
  item, onDone, showToast,
}: {
  item: QueueItem;
  onDone: (status: Status, note?: string) => void;
  showToast: (msg: string) => void;
}) {
  const result = item.result!;
  const [selected, setSelected] = useState(0);
  const [condition, setCondition] = useState("NM");
  const [finish, setFinish] = useState<string>("normal");
  const [quantity, setQuantity] = useState(1);
  const [manualMode, setManualMode] = useState(result.candidates.length === 0);
  const [manualGame, setManualGame] = useState<Game>(result.game);
  const [manualQuery, setManualQuery] = useState(result.extraction.name ?? "");
  const [manualResults, setManualResults] = useState<Candidate[]>([]);
  const [busy, setBusy] = useState(false);

  const candidates = manualMode ? manualResults : result.candidates;

  const doConfirm = useCallback(
    async (candidate: Candidate) => {
      if (busy) return;
      setBusy(true);
      try {
        await confirmIdentify(payloadFromCandidate(candidate, result, {
          finish, condition, quantity,
        }));
        showToast(`Added ${candidate.name} (${candidate.set_code ?? "?"})`);
        onDone("confirmed");
      } catch (e) {
        showToast(`Failed: ${e}`);
        setBusy(false);
      }
    },
    [busy, condition, finish, quantity, result, onDone, showToast],
  );

  const doIncrement = useCallback(async () => {
    if (busy || !result.existing_card) return;
    setBusy(true);
    try {
      const r = await confirmIdentify({
        increment_card_id: result.existing_card.id,
        quantity,
        photo_path: result.photo_path,
      });
      showToast(`Quantity → ${r.quantity} for ${result.existing_card.name}`);
      onDone("confirmed", "incremented");
    } catch (e) {
      showToast(`Failed: ${e}`);
      setBusy(false);
    }
  }, [busy, quantity, result, onDone, showToast]);

  // Keyboard shortcuts: 1/2/3 pick, Enter = selected (default top), S = skip
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      if (e.key >= "1" && e.key <= "3") {
        const idx = Number(e.key) - 1;
        if (candidates[idx]) doConfirm(candidates[idx]);
      } else if (e.key === "Enter") {
        if (candidates[selected]) doConfirm(candidates[selected]);
      } else if (e.key.toLowerCase() === "s") {
        onDone("failed", "skipped");
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [candidates, selected, doConfirm, onDone]);

  const search = useCallback(async () => {
    if (!manualQuery.trim()) return;
    const res = await apiGet<Candidate[]>(
      `/api/catalog/search?game=${manualGame}&q=${encodeURIComponent(manualQuery)}`,
    );
    setManualResults(res);
  }, [manualGame, manualQuery]);

  return (
    <div className="panel" style={{ marginTop: 12 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>Confirm match</h2>
        <span className="muted small">
          model read: {result.extraction.name ?? "?"}
          {result.extraction.collector_number ? ` · #${result.extraction.collector_number}` : ""}
          {result.extraction.set_code ? ` · ${result.extraction.set_code}` : ""}
          {" · "}conf {Math.round(result.extraction.confidence * 100)}%
          {!result.card_detected && " · ⚠ card edges not detected"}
        </span>
      </div>

      {result.existing_card && (
        <div className="panel" style={{ background: "var(--panel-2)", margin: "10px 0" }}>
          Already in collection: <b>{result.existing_card.name}</b> ×{result.existing_card.quantity}{" "}
          ({result.existing_card.condition}, {result.existing_card.finish}) —{" "}
          <button className="primary" onClick={doIncrement} disabled={busy}>
            + Add {quantity} to quantity
          </button>
        </div>
      )}

      <div className="review-grid" style={{ marginTop: 10 }}>
        <div className="review-photo">
          <img src={item.previewUrl} alt="your photo" />
        </div>
        <div>
          <div className="cand-list">
            {candidates.slice(0, manualMode ? 8 : 3).map((c, i) => (
              <button key={c.external_id} className={`cand ${i === selected ? "selected" : ""}`}
                onClick={() => { setSelected(i); doConfirm(c); }}>
                {!manualMode && <span className="key">{i + 1}</span>}
                {c.image_url ? <img src={c.image_url} alt="" loading="lazy" /> : <div style={{ width: 52 }} />}
                <div>
                  <div><b>{c.name}</b></div>
                  <div className="muted small">
                    {c.set_name ?? c.set_code} · #{c.collector_number} · {c.rarity ?? "?"}
                    {" · "}{Math.round(c.score * 100)}% · {c.match_route}
                  </div>
                </div>
              </button>
            ))}
            {candidates.length === 0 && (
              <p className="muted">No matches{manualMode ? " — try another search." : " found."}</p>
            )}
          </div>

          <div style={{ marginTop: 12 }}>
            <div className="row">
              <span className="muted small">Condition</span>
              <div className="chip-row">
                {CONDITIONS.map((c) => (
                  <button key={c} className={`chip ${condition === c ? "on" : ""}`}
                    onClick={() => setCondition(c)}>{c}</button>
                ))}
              </div>
            </div>
            <div className="row" style={{ marginTop: 8 }}>
              <span className="muted small">Finish</span>
              <div className="chip-row">
                {FINISHES.map((f) => (
                  <button key={f} className={`chip ${finish === f ? "on" : ""}`}
                    onClick={() => setFinish(f)}>
                    {f}{f === "foil" && result.extraction.foil_guess ? " ✨" : ""}
                  </button>
                ))}
              </div>
            </div>
            <div className="row" style={{ marginTop: 8 }}>
              <span className="muted small">Qty</span>
              <input type="number" min={1} value={quantity} style={{ width: 70 }}
                onChange={(e) => setQuantity(Math.max(1, Number(e.target.value)))} />
              <span className="muted small">Shortcuts: 1/2/3 pick · Enter = top · S skip</span>
            </div>
          </div>

          <div className="row" style={{ marginTop: 12 }}>
            <button onClick={() => setManualMode((m) => !m)}>
              {manualMode ? "Back to suggestions" : "Search manually"}
            </button>
            <button onClick={() => onDone("failed", "skipped")}>Skip</button>
          </div>

          {manualMode && (
            <div className="row" style={{ marginTop: 10 }}>
              <select value={manualGame} onChange={(e) => setManualGame(e.target.value as Game)}>
                <option value="mtg">Magic</option>
                <option value="pokemon">Pokémon</option>
              </select>
              <input value={manualQuery} placeholder="Card name…" style={{ flex: 1, minWidth: 140 }}
                onChange={(e) => setManualQuery(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && search()} />
              <button className="primary" onClick={search}>Search</button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
