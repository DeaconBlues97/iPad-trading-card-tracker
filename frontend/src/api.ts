// Shared API client + types.

export type Game = "mtg" | "pokemon";

export interface Candidate {
  external_id: string;
  game: Game;
  name: string;
  set_code: string | null;
  set_name: string | null;
  collector_number: string | null;
  rarity: string | null;
  lang: string | null;
  image_url: string | null;
  released_at: string | null;
  score: number;
  match_route: string;
}

export interface Extraction {
  game: Game | null;
  name: string | null;
  set_code: string | null;
  collector_number: string | null;
  language: string | null;
  foil_guess: boolean | null;
  confidence: number;
}

export interface IdentifyResult {
  image_hash: string;
  photo_path: string;
  card_detected: boolean;
  from_cache: boolean;
  extraction: Extraction;
  game: Game;
  candidates: Candidate[];
  existing_card: {
    id: number;
    name: string;
    set_code: string | null;
    collector_number: string | null;
    quantity: number;
    finish: string;
    condition: string;
  } | null;
}

export interface CollectionCard {
  id: number;
  game: Game;
  name: string;
  set_name: string | null;
  set_code: string | null;
  collector_number: string | null;
  rarity: string | null;
  finish: string;
  condition: string;
  language: string;
  quantity: number;
  purchase_price: number | null;
  purchase_date: string | null;
  notes: string | null;
  external_id: string | null;
  image_url: string | null;
  photo_path: string | null;
  identified_confidence: number | null;
  latest_price: number | null;
  latest_price_at: string | null;
  price_source: string | null;
}

export interface Settings {
  auto_confirm_threshold: number;
  deal_threshold_pct: number;
  has_anthropic_key: boolean;
  has_pokemontcg_key: boolean;
  has_ebay_keys: boolean;
}

async function handle<T>(resp: Response): Promise<T> {
  if (!resp.ok) {
    let detail = resp.statusText;
    try {
      const body = await resp.json();
      detail = body.detail ?? JSON.stringify(body);
    } catch {
      /* keep statusText */
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export async function apiGet<T>(path: string): Promise<T> {
  return handle<T>(await fetch(path));
}

export async function apiJson<T>(
  method: "POST" | "PUT" | "DELETE",
  path: string,
  body?: unknown,
): Promise<T> {
  return handle<T>(
    await fetch(path, {
      method,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    }),
  );
}

export async function identifyPhoto(
  file: Blob,
  filename: string,
  gameHint?: Game,
): Promise<IdentifyResult> {
  const form = new FormData();
  form.append("file", file, filename);
  if (gameHint) form.append("game_hint", gameHint);
  return handle<IdentifyResult>(await fetch("/api/identify", { method: "POST", body: form }));
}

export interface ConfirmPayload {
  increment_card_id?: number;
  game?: Game;
  external_id?: string | null;
  name?: string;
  set_code?: string | null;
  set_name?: string | null;
  collector_number?: string | null;
  rarity?: string | null;
  image_url?: string | null;
  finish?: string;
  condition?: string;
  language?: string;
  quantity?: number;
  photo_path?: string | null;
  identified_confidence?: number | null;
}

export function confirmIdentify(payload: ConfirmPayload) {
  return apiJson<{ card_id: number; action: string; quantity: number }>(
    "POST",
    "/api/identify/confirm",
    payload,
  );
}

export const CONDITIONS = ["NM", "LP", "MP", "HP", "DMG"];
export const FINISHES = ["normal", "foil", "reverse", "etched"];

export function fmtMoney(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return `$${v.toFixed(2)}`;
}
