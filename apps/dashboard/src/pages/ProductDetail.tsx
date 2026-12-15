import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { StockMovement, StockReason, Variant } from "../api/types";
import {
  Badge,
  Button,
  CheckField,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  LoadMore,
  Notice,
  PageHeader,
  SelectField,
  TextField,
} from "../components/ui";
import { formatDateTime, formatMoney, isMoneyInput, titleCase } from "../format";
import { href } from "../router";
import { ProductDialog } from "./Catalogue";

function blank(value: string): string | null {
  const v = value.trim();
  return v === "" ? null : v;
}

function VariantDialog({
  productId,
  variant,
  onClose,
  onSaved,
}: {
  productId: string;
  variant?: Variant;
  onClose(): void;
  onSaved(): void;
}) {
  const { api, profile } = useAuthed();
  const action = useAction();
  const [sku, setSku] = useState(variant?.sku ?? "");
  const [size, setSize] = useState(variant?.size ?? "");
  const [colour, setColour] = useState(variant?.colour ?? "");
  const [style, setStyle] = useState(variant?.style ?? "");
  const [price, setPrice] = useState(variant?.price ?? "");
  const [stock, setStock] = useState("0");
  const [active, setActive] = useState(variant?.active ?? true);
  const [priceProblem, setPriceProblem] = useState<string | undefined>();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!isMoneyInput(price)) {
      setPriceProblem("Enter an amount like 2500 or 2500.50 (up to 2 decimals).");
      return;
    }
    setPriceProblem(undefined);
    const common = { sku: blank(sku), size: blank(size), colour: blank(colour), style: blank(style), price: price.trim(), active };
    const saved = await action.run(() =>
      variant
        ? api.catalogue.updateVariant(productId, variant.id, common)
        : api.catalogue.createVariant(productId, { ...common, initial_stock: Number.parseInt(stock, 10) || 0 }),
    );
    if (saved) {
      onSaved();
      onClose();
    }
  };

  return (
    <Dialog title={variant ? "Edit variant" : "Add a variant"} onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <div className="grid-2">
          <TextField label="Size" value={size} maxLength={30} onChange={(e) => setSize(e.target.value)} />
          <TextField label="Colour" value={colour} maxLength={50} onChange={(e) => setColour(e.target.value)} />
        </div>
        <div className="grid-2">
          <TextField label="Style / fit" value={style} maxLength={50} onChange={(e) => setStyle(e.target.value)} />
          <TextField label="SKU / barcode" value={sku} maxLength={64} onChange={(e) => setSku(e.target.value)}
            error={fieldError(action.error, "sku")} />
        </div>
        <TextField label={`Price (${profile.tenant.currency})`} inputMode="decimal" value={price} required
          onChange={(e) => setPrice(e.target.value)} error={priceProblem ?? fieldError(action.error, "price")} />
        {variant ? null : (
          <TextField label="Opening stock" type="number" min={0} value={stock} onChange={(e) => setStock(e.target.value)}
            hint="How many you have on the shelf now. Change stock later with “Adjust stock”." />
        )}
        <CheckField label="Active (can be ordered)" checked={active} onChange={(e) => setActive(e.target.checked)} />
        <div className="row">
          <Button type="submit" busy={action.pending}>{variant ? "Save changes" : "Add variant"}</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

function StockDialog({ productId, variant, onClose, onSaved }: {
  productId: string; variant: Variant; onClose(): void; onSaved(): void;
}) {
  const { api } = useAuthed();
  const action = useAction();
  const [direction, setDirection] = useState<"add" | "remove">("add");
  const [quantity, setQuantity] = useState("1");
  const [reason, setReason] = useState<StockReason>("restock");
  const [note, setNote] = useState("");
  const [qtyProblem, setQtyProblem] = useState<string | undefined>();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const n = Number.parseInt(quantity, 10);
    if (!Number.isInteger(n) || n < 1) {
      setQtyProblem("Enter a whole number of 1 or more.");
      return;
    }
    setQtyProblem(undefined);
    const saved = await action.run(() =>
      api.catalogue.adjustStock(productId, variant.id, {
        delta: direction === "add" ? n : -n,
        reason,
        note: blank(note),
      }),
    );
    if (saved) {
      onSaved();
      onClose();
    }
  };

  const label = [variant.size, variant.colour, variant.style].filter(Boolean).join(" / ") || "this variant";
  return (
    <Dialog title="Adjust stock" onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <p>
          <strong>{label}</strong>: {variant.stock_qty} on hand, {variant.reserved_qty} reserved,{" "}
          {variant.available_qty} available.
        </p>
        <ErrorNotice error={action.error} />
        <SelectField label="What happened?" value={reason} onChange={(e) => {
          const next = e.target.value as StockReason;
          setReason(next);
          if (next === "restock" || next === "return") setDirection("add");
          if (next === "damage") setDirection("remove");
        }}>
          <option value="restock">New stock received</option>
          <option value="return">Customer return</option>
          <option value="damage">Damaged or lost</option>
          <option value="adjustment">Stock count correction</option>
        </SelectField>
        <fieldset className="radio-row">
          <legend>Change</legend>
          <label><input type="radio" name="direction" checked={direction === "add"} onChange={() => setDirection("add")} /> Add</label>
          <label><input type="radio" name="direction" checked={direction === "remove"} onChange={() => setDirection("remove")} /> Remove</label>
        </fieldset>
        <TextField label="Quantity" type="number" min={1} value={quantity} onChange={(e) => setQuantity(e.target.value)}
          error={qtyProblem ?? fieldError(action.error, "delta")} />
        <TextField label="Note (optional)" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
        <div className="row">
          <Button type="submit" busy={action.pending}>Save stock change</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

function MovementsDialog({ productId, variant, onClose }: { productId: string; variant: Variant; onClose(): void }) {
  const { api } = useAuthed();
  const first = useLoad(() => api.catalogue.movements(productId, variant.id, { limit: 20 }), [api, productId, variant.id]);
  const [extra, setExtra] = useState<StockMovement[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const more = useAction();
  useEffect(() => {
    setExtra([]);
    setCursor(first.data?.next_cursor ?? null);
  }, [first.data]);
  const loadMore = async () => {
    const page = await more.run(() => api.catalogue.movements(productId, variant.id, { limit: 20, cursor }));
    if (page) {
      setExtra((c) => [...c, ...page.items]);
      setCursor(page.next_cursor);
    }
  };
  const rows = [...(first.data?.items ?? []), ...extra];
  return (
    <Dialog title="Stock history" onClose={onClose}>
      <ErrorNotice error={first.error ?? more.error} />
      {first.loading ? <Loading /> : null}
      {!first.loading && rows.length === 0 ? <Empty title="No stock changes yet" /> : null}
      {rows.length > 0 ? (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Stock movements, newest first</caption>
            <thead><tr><th scope="col">When</th><th scope="col">Change</th><th scope="col">Now</th><th scope="col">Why</th></tr></thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.id}>
                  <td>{formatDateTime(m.created_at)}</td>
                  <td>{m.delta > 0 ? `+${m.delta}` : m.delta}</td>
                  <td>{m.quantity_after}</td>
                  <td>{titleCase(m.reason)}{m.note ? <small className="block">{m.note}</small> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <LoadMore next={cursor} busy={more.pending} onClick={() => void loadMore()} />
    </Dialog>
  );
}

type Modal =
  | { kind: "edit-product" }
  | { kind: "add-variant" }
  | { kind: "edit-variant"; variant: Variant }
  | { kind: "stock"; variant: Variant }
  | { kind: "history"; variant: Variant }
  | null;

export function ProductDetailPage({ id }: { id: string }) {
  const { api, can, profile } = useAuthed();
  const load = useLoad(() => api.catalogue.product(id), [api, id]);
  const toggle = useAction();
  const [modal, setModal] = useState<Modal>(null);

  if (load.loading && !load.data) return <Loading />;
  if (load.error || !load.data) {
    return (
      <>
        <ErrorNotice error={load.error} />
        <p><a href={href("catalogue")}>Back to catalogue</a></p>
      </>
    );
  }
  const product = load.data;
  const writable = can.writeCatalogue;

  const setActive = async (active: boolean) => {
    const updated = await toggle.run(() => api.catalogue.updateProduct(product.id, { active }));
    if (updated) load.setData(updated);
  };

  return (
    <>
      <p><a href={href("catalogue")}>← Catalogue</a></p>
      <PageHeader
        title={product.name}
        intro={[product.category, product.description].filter(Boolean).join(" · ") || undefined}
        actions={
          writable ? (
            <>
              <Button variant="secondary" onClick={() => setModal({ kind: "edit-product" })}>Edit product</Button>
              {product.active ? (
                <Button variant="danger" busy={toggle.pending} onClick={() => void setActive(false)}>Deactivate</Button>
              ) : (
                <Button variant="secondary" busy={toggle.pending} onClick={() => void setActive(true)}>Reactivate</Button>
              )}
            </>
          ) : null
        }
      />
      <ErrorNotice error={toggle.error} />
      {!product.active ? <Notice kind="warning">This product is inactive and is not offered to customers.</Notice> : null}

      <div className="section-bar">
        <h2 className="section-title">Variants</h2>
        {writable ? <Button onClick={() => setModal({ kind: "add-variant" })}>Add variant</Button> : null}
      </div>
      {product.variants.length === 0 ? (
        <Empty title="No variants yet">Add a size and colour with its price and stock so customers can order it.</Empty>
      ) : (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Variants of {product.name}</caption>
            <thead>
              <tr>
                <th scope="col">Variant</th>
                <th scope="col">Price</th>
                <th scope="col">On hand</th>
                <th scope="col">Reserved</th>
                <th scope="col">Available</th>
                <th scope="col">Status</th>
                <th scope="col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {product.variants.map((v) => (
                <tr key={v.id}>
                  <th scope="row">
                    {[v.size, v.colour, v.style].filter(Boolean).join(" / ") || "Standard"}
                    {v.sku ? <small className="block">SKU {v.sku}</small> : null}
                  </th>
                  <td>{formatMoney(v.price, profile.tenant.currency)}</td>
                  <td>{v.stock_qty}</td>
                  <td>{v.reserved_qty}</td>
                  <td><strong>{v.available_qty}</strong></td>
                  <td>{v.active ? <Badge tone="good">Active</Badge> : <Badge tone="off">Inactive</Badge>}</td>
                  <td className="actions">
                    {writable ? (
                      <>
                        <Button variant="secondary" onClick={() => setModal({ kind: "stock", variant: v })}>Adjust stock</Button>
                        <Button variant="secondary" onClick={() => setModal({ kind: "edit-variant", variant: v })}>Edit</Button>
                      </>
                    ) : null}
                    <Button variant="link" onClick={() => setModal({ kind: "history", variant: v })}>History</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {modal?.kind === "edit-product" ? (
        <ProductDialog product={product} onClose={() => setModal(null)} onSaved={() => load.reload()} />
      ) : null}
      {modal?.kind === "add-variant" ? (
        <VariantDialog productId={product.id} onClose={() => setModal(null)} onSaved={() => load.reload()} />
      ) : null}
      {modal?.kind === "edit-variant" ? (
        <VariantDialog productId={product.id} variant={modal.variant} onClose={() => setModal(null)} onSaved={() => load.reload()} />
      ) : null}
      {modal?.kind === "stock" ? (
        <StockDialog productId={product.id} variant={modal.variant} onClose={() => setModal(null)} onSaved={() => load.reload()} />
      ) : null}
      {modal?.kind === "history" ? (
        <MovementsDialog productId={product.id} variant={modal.variant} onClose={() => setModal(null)} />
      ) : null}
    </>
  );
}
