import { useCallback, useEffect, useState } from "react";
import { Candidate, Game, Settings, apiGet, apiJson, fmtMoney, CONDITIONS } from "../api";

interface WatchItem {
  id: number; game: Game; name: string; set_code: string | null;
  collector_number: string | null; external_id: string | null;
  image_url: string | null; target_price: number | null;
  min_condition: string; notes: string | null;
}

interface Listing {
  item_id: string; title: string; price: number; shipping: number | null;
  total: number; condition: string | null; condition_guess: string | null;
  seller: string | null; seller_feedback_pct: string | null;
  seller_feedback_score: number | null; image_url: string | null; url: string;
  market: number | null; pct_below_market: number | null;
  is_deal: boolean; under_target: boolean | null;
}

interface DealGroup { watchlist_id: number; query: string; market: number | null; listings: Listing[]; }
interface DealResponse { results: DealGroup[]; errors: string[]; threshold_pct: number; }

type SortKey = "pct" | "total" | "seller";

export default function Deals() {
  const [watchlist, setWatchlist] = useState<WatchItem[]>([]);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [deals, setDeals] = useState<DealResponse | null>(null);
  const [searching, setSearching] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [sortKey, setSortKey] = useState<SortKey>("pct");
  const [onlyDeals, setOnlyDeals] = useState(false);

  const load = useCallback(() => {
    apiGet<WatchItem[]>("/api/watchlist").then(setWatchlist).catch(() => {});
  }, []);

  useEffect(() => {
    load();
    apiGet<Settings>("/api/settings").then(setSettings).catch(() => {});
  }, [load]);

  const findDeals = async () => {
    setSearching(true);
    setErr(null);
    try {
      setDeals(await apiGet<DealResponse>("/api/deals"));
    } catch (e) {
      setErr(String(e));
    } finally {
      setSearching(false);
    }
  };

  const sortListings = (listings: Listing[]): Listing[] => {
    const arr = [...listings];
    if (sortKey === "pct") arr.sort((a, b) => (b.pct_below_market ?? -999) - (a.pct_below_market ?? -999));
    if (sortKey === "total") arr.sort((a, b) => a.total - b.total);
    if (sortKey === "seller") arr.sort((a, b) =>
      (Number(b.seller_feedback_pct) || 0) - (Number(a.seller_feedback_pct) || 0));
    return onlyDeals ? arr.filter((l) => l.is_deal) : arr;
  };

  return (
    <div>
      <h1>Watchlist &amp; deals</h1>

      {settings && !settings.has_ebay_keys && (
        <div className="panel" style={{ borderColor: "var(--amber)", marginBottom: 12 }}>
          <b>Deal search is not configured yet.</b>
          <p className="small muted" style={{ margin: "6px 0 0" }}>
            The deal finder uses the official eBay Browse API. Create a free developer
            account at <a href="https://developer.ebay.com" target="_blank" rel="noreferrer">developer.ebay.com</a>,
            create an application (production keyset — approval can take a few days), then put
            <code> EBAY_CLIENT_ID</code> and <code>EBAY_CLIENT_SECRET</code> in <code>.env</code> and
            restart. Your watchlist below works either way.
          </p>
        </div>
      )}

      <div className="row" style={{ marginBottom: 12, justifyContent: "space-between" }}>
        <button className="primary" onClick={() => setShowAdd(true)}>+ Add to watchlist</button>
        <span className="row">
          {deals && (
            <>
              <label className="small muted row" style={{ gap: 4 }}>
                <input type="checkbox" checked={onlyDeals} onChange={(e) => setOnlyDeals(e.target.checked)} />
                deals only
              </label>
              <select value={sortKey} onChange={(e) => setSortKey(e.target.value as SortKey)}>
                <option value="pct">% below market</option>
                <option value="total">Total price</option>
                <option value="seller">Seller rating</option>
              </select>
            </>
          )}
          <button onClick={findDeals} disabled={searching || watchlist.length === 0
            || !settings?.has_ebay_keys}>
            {searching ? "Searching…" : "Find deals"}
          </button>
        </span>
      </div>

      {err && <p className="small" style={{ color: "var(--red)" }}>{err}</p>}
      {deals?.errors.map((e) => (
        <p key={e} className="small" style={{ color: "var(--amber)" }}>⚠ {e}</p>
      ))}

      {watchlist.length === 0 && (
        <p className="muted">Your watchlist is empty. Add cards you want to buy and set a target price.</p>
      )}

      {watchlist.map((w) => {
        const group = deals?.results.find((g) => g.watchlist_id === w.id);
        return (
          <div key={w.id} className="panel" style={{ marginBottom: 12 }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div className="row">
                {w.image_url && <img src={w.image_url} alt="" style={{ width: 40, borderRadius: 4 }} />}
                <div>
                  <b>{w.name}</b>{" "}
                  <span className="muted small">
                    {w.game === "mtg" ? "Magic" : "Pokémon"} · {w.set_code?.toUpperCase()}
                    {w.collector_number ? ` #${w.collector_number}` : ""} · min {w.min_condition}
                  </span>
                  <div className="muted small">
                    target {w.target_price != null ? fmtMoney(w.target_price) : "—"}
                    {group?.market != null && <> · market {fmtMoney(group.market)}</>}
                  </div>
                </div>
              </div>
              <span className="row">
                <TargetEditor item={w} onSaved={load} />
                <button className="danger" onClick={async () => {
                  await apiJson("DELETE", `/api/watchlist/${w.id}`); load();
                }}>Remove</button>
              </span>
            </div>

            {group && (
              <div style={{ overflowX: "auto", marginTop: 10 }}>
                {group.listings.length === 0 ? (
                  <p className="muted small">No matching listings found.</p>
                ) : (
                  <table className="list">
                    <thead>
                      <tr>
                        <th>Listing</th><th>Price</th><th>Ship</th><th>Total</th>
                        <th>vs market</th><th>Cond</th><th>Seller</th><th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {sortListings(group.listings).map((l) => (
                        <tr key={l.item_id} style={l.is_deal ? { background: "rgba(62,207,142,0.07)" } : undefined}>
                          <td style={{ maxWidth: 320, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                            {l.is_deal && "🔥 "}{l.title}
                          </td>
                          <td>{fmtMoney(l.price)}</td>
                          <td>{l.shipping === null ? "?" : l.shipping === 0 ? "free" : fmtMoney(l.shipping)}</td>
                          <td><b>{fmtMoney(l.total)}</b></td>
                          <td className={l.pct_below_market != null && l.pct_below_market > 0 ? "pos" : "neg"}>
                            {l.pct_below_market != null ? `${l.pct_below_market > 0 ? "−" : "+"}${Math.abs(l.pct_below_market)}%` : "—"}
                          </td>
                          <td>{l.condition_guess ?? l.condition ?? "?"}</td>
                          <td className="small">
                            {l.seller} {l.seller_feedback_pct && `(${l.seller_feedback_pct}%)`}
                          </td>
                          <td><a href={l.url} target="_blank" rel="noreferrer">View →</a></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
          </div>
        );
      })}

      {showAdd && <AddModal onClose={(added) => { setShowAdd(false); if (added) load(); }} />}
    </div>
  );
}

function TargetEditor({ item, onSaved }: { item: WatchItem; onSaved: () => void }) {
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState(item.target_price ?? ("" as number | ""));
  const [cond, setCond] = useState(item.min_condition);
  if (!open) return <button onClick={() => setOpen(true)}>Edit</button>;
  return (
    <span className="row">
      <input type="number" step="0.01" placeholder="target $" value={target} style={{ width: 90 }}
        onChange={(e) => setTarget(e.target.value === "" ? "" : Number(e.target.value))} />
      <select value={cond} onChange={(e) => setCond(e.target.value)}>
        {CONDITIONS.map((c) => <option key={c}>{c}</option>)}
      </select>
      <button className="primary" onClick={async () => {
        await apiJson("PUT", `/api/watchlist/${item.id}`, {
          target_price: target === "" ? null : target,
          min_condition: cond,
        });
        setOpen(false);
        onSaved();
      }}>Save</button>
    </span>
  );
}

function AddModal({ onClose }: { onClose: (added: boolean) => void }) {
  const [game, setGame] = useState<Game>("mtg");
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Candidate[]>([]);
  const [target, setTarget] = useState<number | "">("");
  const [cond, setCond] = useState("LP");

  const search = async () => {
    if (!query.trim()) return;
    setResults(await apiGet<Candidate[]>(
      `/api/catalog/search?game=${game}&q=${encodeURIComponent(query)}`,
    ));
  };

  const add = async (c: Candidate) => {
    await apiJson("POST", "/api/watchlist", {
      game: c.game, name: c.name, set_code: c.set_code,
      collector_number: c.collector_number, external_id: c.external_id,
      image_url: c.image_url,
      target_price: target === "" ? null : target, min_condition: cond,
    });
    onClose(true);
  };

  return (
    <div className="modal-backdrop" onClick={() => onClose(false)}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>Add to watchlist</h2>
        <div className="row">
          <select value={game} onChange={(e) => setGame(e.target.value as Game)}>
            <option value="mtg">Magic</option>
            <option value="pokemon">Pokémon</option>
          </select>
          <input value={query} placeholder="Card name…" style={{ flex: 1 }}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search()} />
          <button className="primary" onClick={search}>Search</button>
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <label className="small muted">Target $</label>
          <input type="number" step="0.01" value={target} style={{ width: 90 }}
            onChange={(e) => setTarget(e.target.value === "" ? "" : Number(e.target.value))} />
          <label className="small muted">Min condition</label>
          <select value={cond} onChange={(e) => setCond(e.target.value)}>
            {CONDITIONS.map((c) => <option key={c}>{c}</option>)}
          </select>
        </div>
        <div className="cand-list" style={{ marginTop: 10 }}>
          {results.map((c) => (
            <button key={c.external_id} className="cand" onClick={() => add(c)}>
              {c.image_url && <img src={c.image_url} alt="" loading="lazy" />}
              <div>
                <div><b>{c.name}</b></div>
                <div className="muted small">
                  {c.set_name ?? c.set_code} · #{c.collector_number}
                </div>
              </div>
            </button>
          ))}
          {results.length === 0 && (
            <p className="muted small">
              Search the local card database, then tap a printing to watch it.
            </p>
          )}
        </div>
        <div className="row" style={{ marginTop: 12, justifyContent: "flex-end" }}>
          <button onClick={() => onClose(false)}>Close</button>
        </div>
      </div>
    </div>
  );
}
