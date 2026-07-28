import { useEffect, useState } from "react";
import { Settings, apiGet, apiJson } from "../api";

interface CatalogStatus {
  meta: Record<string, string>;
  counts: Record<string, number>;
}

export default function SettingsPage() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [catalog, setCatalog] = useState<CatalogStatus | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    apiGet<Settings>("/api/settings").then(setSettings).catch(() => {});
    apiGet<CatalogStatus>("/api/catalog/status").then(setCatalog).catch(() => {});
  }, []);

  if (!settings) return <p className="muted">Loading…</p>;

  const save = async () => {
    const updated = await apiJson<Settings>("PUT", "/api/settings", {
      auto_confirm_threshold: settings.auto_confirm_threshold,
      deal_threshold_pct: settings.deal_threshold_pct,
    });
    setSettings(updated);
    setSaved(true);
    setTimeout(() => setSaved(false), 1500);
  };

  return (
    <div>
      <h1>Settings</h1>
      <div className="panel">
        <h2>Identification</h2>
        <div className="row">
          <label style={{ flex: 1 }}>
            Auto-confirm threshold: <b>{Math.round(settings.auto_confirm_threshold * 100)}%</b>
            <input type="range" min={0.5} max={1} step={0.01} style={{ width: "100%" }}
              value={settings.auto_confirm_threshold}
              onChange={(e) => setSettings({ ...settings, auto_confirm_threshold: Number(e.target.value) })} />
            <span className="muted small">
              Cards identified at or above this confidence are added without asking.
              Set to 100% to always confirm manually.
            </span>
          </label>
        </div>
        <div className="row" style={{ marginTop: 10 }}>
          <label style={{ flex: 1 }}>
            Deal alert threshold: <b>{settings.deal_threshold_pct}% below market</b>
            <input type="range" min={0} max={50} step={1} style={{ width: "100%" }}
              value={settings.deal_threshold_pct}
              onChange={(e) => setSettings({ ...settings, deal_threshold_pct: Number(e.target.value) })} />
          </label>
        </div>
        <button className="primary" onClick={save} style={{ marginTop: 8 }}>
          {saved ? "Saved ✓" : "Save"}
        </button>
      </div>

      <div className="panel" style={{ marginTop: 12 }}>
        <h2>API keys (.env)</h2>
        <table className="list">
          <tbody>
            <tr><td>Anthropic (identification)</td><td>{settings.has_anthropic_key ? "✅ set" : "❌ missing"}</td></tr>
            <tr><td>Pokémon TCG API</td><td>{settings.has_pokemontcg_key ? "✅ set" : "⚠️ missing (rate-limited without it)"}</td></tr>
            <tr><td>eBay (deal finder)</td><td>{settings.has_ebay_keys ? "✅ set" : "❌ missing — deals disabled"}</td></tr>
          </tbody>
        </table>
        <p className="muted small">Keys live in <code>.env</code> in the project root. Restart after changing them. See the README for where to get each key.</p>
      </div>

      <div className="panel" style={{ marginTop: 12 }}>
        <h2>Local card database</h2>
        {catalog ? (
          <table className="list">
            <tbody>
              <tr>
                <td>Magic (Scryfall)</td>
                <td>{catalog.counts.mtg ? `${catalog.counts.mtg.toLocaleString()} cards` : "not ingested"}</td>
                <td className="muted small">{catalog.meta.mtg_ingested_at ?? ""}</td>
              </tr>
              <tr>
                <td>Pokémon (pokemontcg.io)</td>
                <td>{catalog.counts.pokemon ? `${catalog.counts.pokemon.toLocaleString()} cards` : "not ingested"}</td>
                <td className="muted small">{catalog.meta.pokemon_ingested_at ?? ""}</td>
              </tr>
            </tbody>
          </table>
        ) : <p className="muted">Loading…</p>}
        <p className="muted small">
          Refresh with <code>python backend/cli.py ingest-mtg</code> /{" "}
          <code>ingest-pokemon</code> (run monthly or when new sets release).
        </p>
      </div>
    </div>
  );
}
