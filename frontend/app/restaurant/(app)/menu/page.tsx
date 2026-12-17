"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { MenuOut } from "@/lib/types";
import { cents } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input, Textarea } from "@/components/ui";

export default function MenuPage() {
  const [menu, setMenu] = useState<MenuOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [categoryName, setCategoryName] = useState("");
  const [categoryOrder, setCategoryOrder] = useState("0");
  const [itemName, setItemName] = useState("");
  const [itemCategory, setItemCategory] = useState("");
  const [itemDescription, setItemDescription] = useState("");
  const [itemPrice, setItemPrice] = useState("");
  const [priceInputs, setPriceInputs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.get<MenuOut>("/restaurants/me/menu").then(setMenu).catch(() => setMenu({ restaurant_id: "", categories: [], items: [] }));
  }, []);

  useEffect(load, [load]);

  async function createCategory() {
    setError(null);
    setBusy(true);
    try {
      await api.post("/restaurants/me/menu/categories", {
        name: categoryName,
        display_order: parseInt(categoryOrder || "0", 10),
      });
      setCategoryName("");
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create category");
    } finally {
      setBusy(false);
    }
  }

  async function createItem() {
    setError(null);
    setBusy(true);
    try {
      const item = await api.post<{ id: string }>("/restaurants/me/menu/items", {
        name: itemName,
        category_id: itemCategory || null,
        description: itemDescription || null,
      });
      const paisa = Math.round(parseFloat(itemPrice || "0") * 100);
      if (paisa > 0) {
        await api.post(`/restaurants/me/menu/items/${item.id}/prices`, {
          price_cents: paisa,
          note: "Initial price",
        });
      }
      setItemName("");
      setItemDescription("");
      setItemPrice("");
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create menu item");
    } finally {
      setBusy(false);
    }
  }

  async function addPrice(itemId: string) {
    setError(null);
    const paisa = Math.round(parseFloat(priceInputs[itemId] || "0") * 100);
    if (!Number.isFinite(paisa) || paisa <= 0) {
      setError("Enter a valid price in NPR");
      return;
    }
    setBusy(true);
    try {
      await api.post(`/restaurants/me/menu/items/${itemId}/prices`, {
        price_cents: paisa,
        note: "Price update",
      });
      setPriceInputs((p) => ({ ...p, [itemId]: "" }));
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't add price version");
    } finally {
      setBusy(false);
    }
  }

  async function toggleItem(itemId: string, isActive: boolean) {
    setError(null);
    setBusy(true);
    try {
      await api.patch(`/restaurants/me/menu/items/${itemId}`, { is_active: isActive });
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update item");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-3xl mb-1">Menu &amp; prices</h1>
        <p className="text-sm text-ink/60">
          Prices are append-only versions. A new price never changes past quotes.
        </p>
      </div>

      {error && <ErrorBanner message={error} />}

      <div className="grid md:grid-cols-2 gap-4">
        <Card className="flex flex-col gap-3">
          <p className="font-medium">Add category</p>
          <Input label="Category name" value={categoryName} onChange={(e) => setCategoryName(e.target.value)} />
          <Input label="Display order" type="number" value={categoryOrder} onChange={(e) => setCategoryOrder(e.target.value)} />
          <Button onClick={createCategory} disabled={busy || !categoryName}>Add category</Button>
        </Card>

        <Card className="flex flex-col gap-3">
          <p className="font-medium">Add menu item</p>
          <Input label="Item name" value={itemName} onChange={(e) => setItemName(e.target.value)} />
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="text-ink/70">Category</span>
            <select
              value={itemCategory}
              onChange={(e) => setItemCategory(e.target.value)}
              className="px-4 py-2.5 rounded-xl border border-line bg-paper"
            >
              <option value="">Uncategorised</option>
              {menu?.categories.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </label>
          <Input label="Initial price (NPR)" type="number" step="0.01" value={itemPrice} onChange={(e) => setItemPrice(e.target.value)} />
          <Textarea label="Description" rows={2} value={itemDescription} onChange={(e) => setItemDescription(e.target.value)} />
          <Button onClick={createItem} disabled={busy || !itemName}>Add item</Button>
        </Card>
      </div>

      {menu && menu.items.length === 0 && (
        <EmptyState title="No menu items yet" body="Add categories, items and initial prices to start quoting offers against them." />
      )}

      <div className="flex flex-col gap-3">
        {menu?.items.map((item) => {
          const category = menu.categories.find((c) => c.id === item.category_id);
          return (
            <Card key={item.id} className="flex flex-col gap-3">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2">
                    <p className="font-medium">{item.name}</p>
                    {item.is_active ? <Badge tone="success">ACTIVE</Badge> : <Badge>INACTIVE</Badge>}
                    {category && <Badge>{category.name}</Badge>}
                  </div>
                  {item.description && <p className="text-sm text-ink/50">{item.description}</p>}
                  <p className="text-sm mt-1">
                    Current price:{" "}
                    <span className="font-semibold">
                      {item.current_price_cents != null ? cents(item.current_price_cents) : "Not priced"}
                    </span>
                  </p>
                </div>
                <Button variant="ghost" disabled={busy} onClick={() => toggleItem(item.id, !item.is_active)}>
                  {item.is_active ? "Deactivate" : "Activate"}
                </Button>
              </div>

              <div className="flex gap-2 items-end">
                <Input
                  label="New price (NPR)"
                  type="number"
                  step="0.01"
                  value={priceInputs[item.id] || ""}
                  onChange={(e) => setPriceInputs((p) => ({ ...p, [item.id]: e.target.value }))}
                />
                <Button variant="secondary" disabled={busy || !priceInputs[item.id]} onClick={() => addPrice(item.id)}>
                  Add price version
                </Button>
              </div>

              {item.price_versions.length > 0 && (
                <div className="border-t border-line pt-2">
                  <p className="text-xs font-medium text-ink/60 mb-1">Price history (immutable)</p>
                  <div className="flex flex-col gap-1">
                    {item.price_versions.map((v) => (
                      <div key={v.id} className="flex justify-between text-xs text-ink/60">
                        <span>
                          v{v.version_no} · {cents(v.price_cents)} · from {new Date(v.effective_from).toLocaleString()}
                          {v.effective_to ? ` → ${new Date(v.effective_to).toLocaleString()}` : ""}
                          {v.note ? ` · ${v.note}` : ""}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Card>
          );
        })}
      </div>
    </div>
  );
}
