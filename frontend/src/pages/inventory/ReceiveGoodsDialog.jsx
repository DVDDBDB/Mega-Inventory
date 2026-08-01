import React, { useEffect, useState } from "react";
import { FileUp, Loader2, PackageCheck, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg } from "@/lib/api";
import { fdate, money } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { StatusBadge } from "@/components/common/StatusBadge";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Field } from "@/pages/crm/LeadForm";

export const ReceiveGoodsDialog = ({ open, onOpenChange, onDone, presetPoId }) => {
  const [pos, setPos] = useState([]);
  const [cats, setCats] = useState([]);
  const [poId, setPoId] = useState("");
  const [items, setItems] = useState([]);
  const [invNo, setInvNo] = useState("");
  const [file, setFile] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setInvNo(""); setFile(""); setItems([]); setPoId(presetPoId || "");
    api.get("/purchase-orders/open").then((r) => setPos(r.data)).catch(() => {});
    api.get("/categories").then((r) => setCats(r.data)).catch(() => {});
  }, [open, presetPoId]);

  const po = pos.find((p) => p.id === poId);

  // Auto-detect the products from the purchase order the goods came against
  useEffect(() => {
    if (!po) { setItems([]); return; }
    setItems(po.items.filter((i) => i.pending_qty > 0).map((i) => ({
      product_id: i.product_id || "", name: i.name, qty: i.pending_qty,
      price: i.price, tax_rate: i.tax_rate ?? 18, category: "", uom: "Nos", isNew: false,
    })));
  }, [poId, pos]); // eslint-disable-line

  const setItem = (idx, patch) => setItems((s) => s.map((it, i) => (i === idx ? { ...it, ...patch } : it)));

  const readFile = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    setFile(f.name);
    if (!invNo) setInvNo(f.name.replace(/\.[^.]+$/, ""));
    toast.success(`${f.name} attached to this stock entry`);
  };

  const submit = async () => {
    const valid = items.filter((i) => i.name && Number(i.qty) > 0);
    if (!valid.length) return toast.error("Add at least one product with a quantity.");
    setBusy(true);
    try {
      const { data } = await api.post("/inventory/receive", {
        po_id: poId, supplier_name: po?.supplier_name || "",
        supplier_invoice_no: invNo, supplier_invoice_file: file,
        items: valid.map((i) => ({
          product_id: i.product_id || "", name: i.name, qty: Number(i.qty),
          price: Number(i.price || 0), tax_rate: Number(i.tax_rate || 0),
          category: i.category || "", uom: i.uom || "Nos",
        })),
      });
      toast.success(
        `${data.received} product line${data.received > 1 ? "s" : ""} added to stock` +
        (data.po_status ? ` . PO marked ${data.po_status}` : "")
      );
      if (data.created_products?.length) {
        toast.info(`New product${data.created_products.length > 1 ? "s" : ""} created: ${data.created_products.join(", ")}`);
      }
      onDone?.();
      onOpenChange(false);
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92vh] max-w-3xl overflow-y-auto scroll-slim">
        <DialogHeader>
          <DialogTitle className="font-display text-xl">Receive goods from supplier</DialogTitle>
          <DialogDescription>
            Pick the purchase order and we fill in the pending products for you. Edit anything, attach the
            supplier invoice, and stock is added automatically.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Against purchase order">
              <Select value={poId} onValueChange={setPoId}>
                <SelectTrigger data-testid="receive-po"><SelectValue placeholder="Select a purchase order" /></SelectTrigger>
                <SelectContent>
                  {pos.length === 0 && <SelectItem value="none" disabled>No open purchase orders</SelectItem>}
                  {pos.map((p) => (
                    <SelectItem key={p.id} value={p.id}>
                      {p.number} . {p.supplier_name} . {fdate(p.date)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Supplier invoice number">
              <Input value={invNo} onChange={(e) => setInvNo(e.target.value)} data-testid="receive-invno" placeholder="e.g. SP/2026/1184" />
            </Field>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-border bg-card px-4 py-2 text-sm font-medium transition-colors hover:border-primary/40">
              <FileUp className="h-4 w-4 text-primary" /> Upload supplier invoice
              <input type="file" hidden accept="image/*,application/pdf" onChange={readFile} data-testid="receive-file" />
            </label>
            {file && <StatusBadge status={file} tone="success" dot={false} />}
          </div>

          {po && (
            <div className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
              <p className="font-medium">{po.supplier_name} . {po.number}</p>
              <p className="text-xs text-muted-foreground">
                Ordered value {money(po.total)} . expected {fdate(po.expected_delivery)} . current status{" "}
                <b className="text-foreground">{po.status}</b>
              </p>
            </div>
          )}

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Products received {items.length > 0 && `(${items.length})`}
              </p>
              <Button type="button" size="sm" variant="soft" data-testid="receive-add-line"
                onClick={() => setItems([...items, { product_id: "", name: "", qty: 1, price: 0, tax_rate: 18, category: "", isNew: true }])}>
                <Plus className="h-3.5 w-3.5" /> Add a product not on the PO
              </Button>
            </div>

            {items.length === 0 ? (
              <p className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-sm text-muted-foreground">
                Select a purchase order above, or add the products from the supplier bill manually.
              </p>
            ) : items.map((it, idx) => (
              <div key={idx} className="grid gap-3 rounded-xl border border-border bg-muted/30 p-3 sm:grid-cols-12">
                <div className="sm:col-span-5">
                  <Field label="Product">
                    <Input value={it.name} onChange={(e) => setItem(idx, { name: e.target.value })}
                      data-testid={`receive-name-${idx}`} placeholder="Product name from the bill" />
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label="Qty received">
                    <Input type="number" min="0" value={it.qty} data-testid={`receive-qty-${idx}`}
                      onChange={(e) => setItem(idx, { qty: e.target.value })} />
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label="Cost">
                    <Input type="number" min="0" value={it.price} onChange={(e) => setItem(idx, { price: e.target.value })} />
                  </Field>
                </div>
                <div className="sm:col-span-2">
                  <Field label={it.product_id ? "Existing item" : "Category (new item)"}>
                    {it.product_id ? (
                      <Input value="Matched" disabled />
                    ) : (
                      <Select value={it.category} onValueChange={(v) => setItem(idx, { category: v })}>
                        <SelectTrigger><SelectValue placeholder="Auto" /></SelectTrigger>
                        <SelectContent>
                          {cats.map((c) => <SelectItem key={c.id} value={c.name}>{c.name}</SelectItem>)}
                          <SelectItem value="Other Products">Other Products</SelectItem>
                        </SelectContent>
                      </Select>
                    )}
                  </Field>
                </div>
                <div className="flex items-end sm:col-span-1">
                  <Button type="button" variant="ghost" size="iconSm" className="text-destructive"
                    onClick={() => setItems(items.filter((_, i) => i !== idx))}>
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            ))}
            <p className="text-[11px] text-muted-foreground">
              Products that are not already in your catalogue are created automatically, along with a new
              category if needed. The purchase order is marked <b>Fully Received</b> once every line is in,
              otherwise it stays <b>Partially Received</b>.
            </p>
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="success" onClick={submit} disabled={busy || items.length === 0} data-testid="receive-save">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <PackageCheck className="h-4 w-4" />}
            Receive and add to stock
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
