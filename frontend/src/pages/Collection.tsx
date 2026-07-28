import { useCallback, useEffect, useRef, useState } from "react";
import { CollectionCard, apiGet, apiJson, fmtMoney, CONDITIONS, FINISHES } from "../api";

interface Facets {
  sets: { game: string; set_code: string; set_name: string }[];
  rarities: string[];
  conditions: string[];
  finishes: string[];
}

export default function Collection() {
  const [cards, setCards] = useState<CollectionCard[]>([]);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [view, setView] = useState<"grid" | "table">("grid");
  const [game, setGame] = useState("");
  const [setCode, setSetCode] = useState("");
  const [rarity, setRarity] = useState("");
  const [condition, setCondition] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("added");
  const [dir, setDir] = useState<"asc" | "desc">("desc");
  const [editing, setEditing] = useState<CollectionCard | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const importRef = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    const params = new URLSearchParams();
    if (game) params.set("game", game);
    if (setCode) params.set("set_code", setCode);
    if (rarity) params.set("rarity", rarity);
    if (condition) params.set("condition", condition);
    if (search) params.set("search", search);
    params.set("sort", sort);
    params.set("dir", dir);
    apiGet<CollectionCard[]>(`/api/cards?${params}`).then(setCards).catch((e) => setMsg(String(e)));
  }, [game, setCode, rarity, condition, search, sort, dir]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { apiGet<Facets>("/api/cards/facets").then(setFacets).catch(() => {}); }, [cards.length]);

  const totalValue = cards.reduce((s, c) => s + (c.latest_price ?? 0) * c.quantity, 0);
  const totalQty = cards.reduce((s, c) => s + c.quantity, 0);

  const headerSort = (key: string) => {
    if (sort === key) setDir(dir === "asc" ? "desc" : "asc");
    else { setSort(key); setDir("desc"); }
  };

  const onImport = async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const resp = await fetch("/api/cards/import", { method: "POST", body: form });
    const body = await resp.json();
    if (!resp.ok) setMsg(body.detail ?? "Import failed");
    else setMsg(`Imported ${body.created} cards${body.errors.length ? `, ${body.errors.length} skipped` : ""}`);
    load();
  };

  return (
    <div>
      <h1>Collection</h1>
      <div className="toolbar">
        <select value={game} onChange={(e) => { setGame(e.target.value); setSetCode(""); }}>
          <option value="">All games</option>
          <option value="mtg">Magic</option>
          <option value="pokemon">Pokémon</option>
        </select>
        <select value={setCode} onChange={(e) => setSetCode(e.target.value)}>
          <option value="">All sets</option>
          {facets?.sets
            .filter((s) => !game || s.game === game)
            .map((s) => (
              <option key={`${s.game}-${s.set_code}`} value={s.set_code}>
                {s.set_name ?? s.set_code}
              </option>
            ))}
        </select>
        <select value={rarity} onChange={(e) => setRarity(e.target.value)}>
          <option value="">All rarities</option>
          {facets?.rarities.map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
        <select value={condition} onChange={(e) => setCondition(e.target.value)}>
          <option value="">All conditions</option>
          {CONDITIONS.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <input placeholder="Search…" value={search} onChange={(e) => setSearch(e.target.value)}
          style={{ flex: 1, minWidth: 120 }} />
        <select value={`${sort}:${dir}`} onChange={(e) => {
          const [s, d] = e.target.value.split(":");
          setSort(s); setDir(d as "asc" | "desc");
        }}>
          <option value="added:desc">Newest first</option>
          <option value="value:desc">Highest value</option>
          <option value="price:desc">Highest price</option>
          <option value="name:asc">Name A–Z</option>
          <option value="set:asc">By set</option>
        </select>
        <button onClick={() => setView(view === "grid" ? "table" : "grid")}>
          {view === "grid" ? "☰ Table" : "▦ Grid"}
        </button>
      </div>

      <div className="row muted small" style={{ marginBottom: 10, justifyContent: "space-between" }}>
        <span>{cards.length} entries · {totalQty} cards · value {fmtMoney(totalValue)}</span>
        <span className="row">
          <a href="/api/cards/export.csv" download>Export CSV</a>
          <button onClick={() => importRef.current?.click()}>Import CSV</button>
          <input ref={importRef} type="file" accept=".csv,text/csv" hidden
            onChange={(e) => { const f = e.target.files?.[0]; if (f) onImport(f); e.target.value = ""; }} />
        </span>
      </div>

      {cards.length === 0 && <p className="muted">Nothing here yet — go capture some cards.</p>}

      {view === "grid" ? (
        <div className="card-grid">
          {cards.map((c) => (
            <div key={c.id} className="gcard" onClick={() => setEditing(c)} style={{ cursor: "pointer" }}>
              {c.image_url || c.photo_path ? (
                <img src={c.image_url ?? `/${c.photo_path}`} alt={c.name} loading="lazy" />
              ) : (
                <div style={{ aspectRatio: "63/88", background: "#0a0d10" }} />
              )}
              <div className="meta">
                <div className="name">{c.name}</div>
                <div className="muted small">
                  {c.set_code?.toUpperCase()} #{c.collector_number} · {c.condition}
                  {c.finish !== "normal" ? ` · ${c.finish}` : ""}
                  {c.quantity > 1 ? ` · ×${c.quantity}` : ""}
                </div>
                <div className="small">{fmtMoney(c.latest_price)}</div>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table className="list">
            <thead>
              <tr>
                <th onClick={() => headerSort("name")}>Name</th>
                <th onClick={() => headerSort("set")}>Set</th>
                <th>#</th>
                <th onClick={() => headerSort("condition")}>Cond</th>
                <th>Finish</th>
                <th onClick={() => headerSort("quantity")}>Qty</th>
                <th onClick={() => headerSort("price")}>Price</th>
                <th onClick={() => headerSort("value")}>Value</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {cards.map((c) => (
                <tr key={c.id}>
                  <td>{c.name}</td>
                  <td>{c.set_name ?? c.set_code}</td>
                  <td>{c.collector_number}</td>
                  <td>{c.condition}</td>
                  <td>{c.finish}</td>
                  <td>{c.quantity}</td>
                  <td>{fmtMoney(c.latest_price)}</td>
                  <td>{fmtMoney((c.latest_price ?? 0) * c.quantity)}</td>
                  <td><button onClick={() => setEditing(c)}>Edit</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {editing && (
        <EditModal card={editing}
          onClose={(changed) => { setEditing(null); if (changed) load(); }} />
      )}
      {msg && <div className="toast" onClick={() => setMsg(null)}>{msg}</div>}
    </div>
  );
}

function EditModal({ card, onClose }: { card: CollectionCard; onClose: (changed: boolean) => void }) {
  const [form, setForm] = useState({
    name: card.name,
    set_name: card.set_name ?? "",
    set_code: card.set_code ?? "",
    collector_number: card.collector_number ?? "",
    rarity: card.rarity ?? "",
    finish: card.finish,
    condition: card.condition,
    language: card.language,
    quantity: card.quantity,
    purchase_price: card.purchase_price ?? ("" as number | ""),
    purchase_date: card.purchase_date ?? "",
    notes: card.notes ?? "",
  });
  const [err, setErr] = useState<string | null>(null);

  const save = async () => {
    try {
      await apiJson("PUT", `/api/cards/${card.id}`, {
        ...form,
        purchase_price: form.purchase_price === "" ? null : Number(form.purchase_price),
        purchase_date: form.purchase_date || null,
        notes: form.notes || null,
        set_name: form.set_name || null,
        set_code: form.set_code || null,
        collector_number: form.collector_number || null,
        rarity: form.rarity || null,
      });
      onClose(true);
    } catch (e) {
      setErr(String(e));
    }
  };

  const remove = async () => {
    if (!window.confirm(`Delete ${card.name} from your collection?`)) return;
    await apiJson("DELETE", `/api/cards/${card.id}`);
    onClose(true);
  };

  const set = (k: string, v: unknown) => setForm((f) => ({ ...f, [k]: v }));

  return (
    <div className="modal-backdrop" onClick={() => onClose(false)}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>{card.name}</h2>
        <div className="form-grid">
          <label>Name</label>
          <input value={form.name} onChange={(e) => set("name", e.target.value)} />
          <label>Set name</label>
          <input value={form.set_name} onChange={(e) => set("set_name", e.target.value)} />
          <label>Set code</label>
          <input value={form.set_code} onChange={(e) => set("set_code", e.target.value)} />
          <label>Number</label>
          <input value={form.collector_number} onChange={(e) => set("collector_number", e.target.value)} />
          <label>Rarity</label>
          <input value={form.rarity} onChange={(e) => set("rarity", e.target.value)} />
          <label>Condition</label>
          <select value={form.condition} onChange={(e) => set("condition", e.target.value)}>
            {CONDITIONS.map((c) => <option key={c}>{c}</option>)}
          </select>
          <label>Finish</label>
          <select value={form.finish} onChange={(e) => set("finish", e.target.value)}>
            {FINISHES.map((f) => <option key={f}>{f}</option>)}
          </select>
          <label>Language</label>
          <input value={form.language} onChange={(e) => set("language", e.target.value)} />
          <label>Quantity</label>
          <input type="number" min={0} value={form.quantity}
            onChange={(e) => set("quantity", Number(e.target.value))} />
          <label>Paid ($)</label>
          <input type="number" step="0.01" value={form.purchase_price}
            onChange={(e) => set("purchase_price", e.target.value === "" ? "" : Number(e.target.value))} />
          <label>Bought on</label>
          <input type="date" value={form.purchase_date}
            onChange={(e) => set("purchase_date", e.target.value)} />
          <label>Notes</label>
          <textarea rows={2} value={form.notes} onChange={(e) => set("notes", e.target.value)} />
        </div>
        {err && <p className="small" style={{ color: "var(--red)" }}>{err}</p>}
        <div className="row" style={{ marginTop: 14, justifyContent: "space-between" }}>
          <button className="danger" onClick={remove}>Delete</button>
          <span className="row">
            <button onClick={() => onClose(false)}>Cancel</button>
            <button className="primary" onClick={save}>Save</button>
          </span>
        </div>
      </div>
    </div>
  );
}
