import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { fieldError, useAction, useLoad } from "../hooks";
import { useAuthed } from "../auth/session";
import type { Product } from "../api/types";
import {
  Badge,
  Button,
  CheckField,
  Dialog,
  Empty,
  ErrorNotice,
  Loading,
  LoadMore,
  PageHeader,
  SelectField,
  TextAreaField,
  TextField,
} from "../components/ui";
import { href } from "../router";

export function ProductDialog({
  product,
  onClose,
  onSaved,
}: {
  product?: Product;
  onClose(): void;
  onSaved(saved: Product): void;
}) {
  const { api } = useAuthed();
  const action = useAction();
  const [name, setName] = useState(product?.name ?? "");
  const [category, setCategory] = useState(product?.category ?? "");
  const [description, setDescription] = useState(product?.description ?? "");
  const [metaId, setMetaId] = useState(product?.meta_catalogue_item_id ?? "");
  const [active, setActive] = useState(product?.active ?? true);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const body = {
      name: name.trim(),
      category: category.trim() || null,
      description: description.trim() || null,
      meta_catalogue_item_id: metaId.trim() || null,
      active,
    };
    const saved = await action.run(() =>
      product ? api.catalogue.updateProduct(product.id, body) : api.catalogue.createProduct(body),
    );
    if (saved) {
      onSaved(saved);
      onClose();
    }
  };

  return (
    <Dialog title={product ? "Edit product" : "Add a product"} onClose={onClose}>
      <form className="form" onSubmit={(e) => void submit(e)} noValidate>
        <ErrorNotice error={action.error} />
        <TextField label="Product name" value={name} required maxLength={200} onChange={(e) => setName(e.target.value)}
          error={fieldError(action.error, "name")} />
        <TextField label="Category" value={category} maxLength={100} hint="For example: Tops, Jeans, Shoes."
          onChange={(e) => setCategory(e.target.value)} />
        <TextAreaField label="Description" value={description} maxLength={2000}
          onChange={(e) => setDescription(e.target.value)} />
        <TextField label="WhatsApp catalogue item ID (optional)" value={metaId} maxLength={100}
          hint="Links this product to your Meta catalogue. It never changes stock or price."
          onChange={(e) => setMetaId(e.target.value)} />
        <CheckField label="Active (shown to customers)" checked={active} onChange={(e) => setActive(e.target.checked)} />
        <div className="row">
          <Button type="submit" busy={action.pending}>{product ? "Save changes" : "Add product"}</Button>
          <Button variant="link" onClick={onClose}>Cancel</Button>
        </div>
      </form>
    </Dialog>
  );
}

type ActiveFilter = "active" | "inactive" | "all";

export function CataloguePage() {
  const { api, can, profile } = useAuthed();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<ActiveFilter>("active");
  const [extra, setExtra] = useState<Product[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const more = useAction();

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [search]);

  const activeParam = filter === "all" ? undefined : filter === "active";
  const first = useLoad(
    () => api.catalogue.products({ q: query || undefined, active: activeParam, limit: 25 }),
    [api, query, filter],
  );
  useEffect(() => {
    setExtra([]);
    setCursor(first.data?.next_cursor ?? null);
  }, [first.data]);

  const loadMore = async () => {
    const page = await more.run(() =>
      api.catalogue.products({ q: query || undefined, active: activeParam, limit: 25, cursor }),
    );
    if (page) {
      setExtra((current) => [...current, ...page.items]);
      setCursor(page.next_cursor);
    }
  };

  const items = [...(first.data?.items ?? []), ...extra];

  return (
    <>
      <PageHeader
        title="Catalogue"
        intro="Products with their size and colour variants, price and stock."
        actions={can.writeCatalogue ? <Button onClick={() => setAdding(true)}>Add product</Button> : null}
      />
      <div className="toolbar">
        <TextField label="Search products" type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
        <SelectField label="Show" value={filter} onChange={(e) => setFilter(e.target.value as ActiveFilter)}>
          <option value="active">Active products</option>
          <option value="inactive">Inactive products</option>
          <option value="all">All products</option>
        </SelectField>
      </div>
      <ErrorNotice error={first.error ?? more.error} />
      {first.loading && items.length === 0 ? <Loading /> : null}
      {!first.loading && !first.error && items.length === 0 ? (
        <Empty title={query ? "No products match your search" : "No products yet"}>
          {can.writeCatalogue && !query ? "Add your first product to start building your catalogue." : null}
        </Empty>
      ) : null}
      {items.length > 0 ? (
        <ul className="list">
          {items.map((product) => {
            const available = product.variants.reduce((sum, v) => sum + v.available_qty, 0);
            return (
              <li key={product.id} className="list-item">
                <div>
                  <a className="item-title" href={href(`catalogue/${product.id}`)}>{product.name}</a>
                  <small className="block">
                    {product.category ?? "Uncategorised"} · {product.variants.length} variant
                    {product.variants.length === 1 ? "" : "s"} · {available} available
                  </small>
                </div>
                {product.active ? <Badge tone="good">Active</Badge> : <Badge tone="off">Inactive</Badge>}
              </li>
            );
          })}
        </ul>
      ) : null}
      <LoadMore next={cursor} busy={more.pending} onClick={() => void loadMore()} />
      {adding ? (
        <ProductDialog
          onClose={() => setAdding(false)}
          onSaved={(saved) => {
            window.location.hash = `/catalogue/${saved.id}`;
          }}
        />
      ) : null}
      <p className="hint">Prices are shown in {profile.tenant.currency}.</p>
    </>
  );
}
