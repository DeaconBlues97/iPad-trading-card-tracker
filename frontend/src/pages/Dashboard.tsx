import { useCallback, useEffect, useRef, useState } from "react";
import {
  CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { apiGet, apiJson, fmtMoney } from "../api";

interface Mover {
  id: number; name: string; game: string; set_name: string | null;
  set_code: string | null; collector_number: string | null;
  image_url: string | null; price: number; prev_price: number;
  delta: number; delta_pct: number;
}

interface DashboardData {
  total_usd: number; total_eur: number;
  by_game: { mtg: number; pokemon: number };
  cost_basis: number; value_of_costed: number;
  card_count: number; priced_count: number; unpriced_count: number;
  last_refresh: string | null;
  gainers: Mover[]; losers: Mover[];
  value_over_time: { date: string; value: number }[];
}

interface RefreshStatus {
  running: boolean; total: number; done: number; updated: number;
  skipped: number; errors: string[]; finished_at: string | null;
}

export default function Dashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [status, setStatus] = useState<RefreshStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const pollRef = useRef<number | null>(null);

  const load = useCallback(() => {
    apiGet<DashboardData>("/api/dashboard").then(setData).catch((e) => setErr(String(e)));
  }, []);

  const poll = useCallback(() => {
    apiGet<RefreshStatus>("/api/prices/refresh/status").then((s) => {
      setStatus(s);
      if (s.running) {
        pollRef.current = window.setTimeout(poll, 1200);
      } else {
        load();
      }
    });
  }, [load]);

  useEffect(() => {
    load();
    poll();
    return () => { if (pollRef.current) window.clearTimeout(pollRef.current); };
  }, [load, poll]);

  const startRefresh = async () => {
    setErr(null);
    try {
      await apiJson("POST", "/api/prices/refresh");
      poll();
    } catch (e) {
      setErr(String(e));
    }
  };

  if (!data) return <p className="muted">Loading…</p>;

  const gain = data.value_of_costed - data.cost_basis;

  return (
    <div>
      <h1>Collection value</h1>

      <div className="stat-row">
        <div className="stat">
          <div className="muted small">Total value</div>
          <div className="v">{fmtMoney(data.total_usd)}</div>
          {data.total_eur > 0 && <div className="muted small">+ €{data.total_eur.toFixed(2)} (Cardmarket)</div>}
        </div>
        <div className="stat">
          <div className="muted small">Magic</div>
          <div className="v">{fmtMoney(data.by_game.mtg)}</div>
        </div>
        <div className="stat">
          <div className="muted small">Pokémon</div>
          <div className="v">{fmtMoney(data.by_game.pokemon)}</div>
        </div>
        {data.cost_basis > 0 && (
          <div className="stat">
            <div className="muted small">Cost basis → value</div>
            <div className="v">
              {fmtMoney(data.cost_basis)} → {fmtMoney(data.value_of_costed)}
            </div>
            <div className={`small ${gain >= 0 ? "pos" : "neg"}`}>
              {gain >= 0 ? "▲" : "▼"} {fmtMoney(Math.abs(gain))}
            </div>
          </div>
        )}
      </div>

      <div className="panel" style={{ marginBottom: 12 }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <b>Prices</b>
            <div className="muted small">
              {data.priced_count}/{data.card_count} cards priced
              {data.unpriced_count > 0 && ` · ${data.unpriced_count} without a price yet`}
              {data.last_refresh && ` · last updated ${data.last_refresh} UTC`}
            </div>
          </div>
          <button className="primary" onClick={startRefresh} disabled={status?.running}>
            {status?.running ? "Refreshing…" : "Refresh prices"}
          </button>
        </div>
        {status?.running && (
          <div style={{ marginTop: 10 }}>
            <div className="progress-bar">
              <div style={{ width: `${status.total ? (100 * status.done) / status.total : 5}%` }} />
            </div>
            <div className="muted small" style={{ marginTop: 4 }}>
              {status.done}/{status.total} cards · {status.updated} updated
            </div>
          </div>
        )}
        {status && !status.running && status.errors.length > 0 && (
          <p className="small" style={{ color: "var(--amber)" }}>
            Some sources failed (showing stale prices): {status.errors.join("; ")}
          </p>
        )}
        {err && <p className="small" style={{ color: "var(--red)" }}>{err}</p>}
      </div>

      {data.value_over_time.length > 1 && (
        <div className="panel" style={{ marginBottom: 12 }}>
          <h2>Value over time</h2>
          <div style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer>
              <LineChart data={data.value_over_time}>
                <CartesianGrid stroke="#2c3641" strokeDasharray="3 3" />
                <XAxis dataKey="date" stroke="#94a3b3" fontSize={11} />
                <YAxis stroke="#94a3b3" fontSize={11} width={60}
                  tickFormatter={(v: number) => `$${v}`} />
                <Tooltip
                  contentStyle={{ background: "#1a2027", border: "1px solid #2c3641", borderRadius: 8 }}
                  formatter={(v) => [`$${Number(v).toFixed(2)}`, "Value"]} />
                <Line type="monotone" dataKey="value" stroke="#4da3ff" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="row" style={{ alignItems: "flex-start" }}>
        <MoverList title="Biggest gainers" movers={data.gainers} positive />
        <MoverList title="Biggest losers" movers={data.losers} />
      </div>

      {data.value_over_time.length <= 1 && (
        <p className="muted small">
          Run “Refresh prices” a few times over the coming days and the value chart,
          gainers, and losers will fill in.
        </p>
      )}
    </div>
  );
}

function MoverList({ title, movers, positive }: { title: string; movers: Mover[]; positive?: boolean }) {
  return (
    <div className="panel" style={{ flex: 1, minWidth: 260 }}>
      <h2>{title}</h2>
      {movers.length === 0 && <p className="muted small">No changes since last refresh.</p>}
      {movers.map((m) => (
        <div key={m.id} className="row" style={{ justifyContent: "space-between", padding: "5px 0" }}>
          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: "60%" }}>
            {m.name} <span className="muted small">{m.set_code?.toUpperCase()} #{m.collector_number}</span>
          </span>
          <span className={positive ? "pos" : "neg"}>
            {fmtMoney(m.price)} ({m.delta >= 0 ? "+" : ""}{m.delta_pct}%)
          </span>
        </div>
      ))}
    </div>
  );
}
