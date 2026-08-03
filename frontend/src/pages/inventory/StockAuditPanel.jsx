import React, { useMemo, useState } from "react";
import { CheckCircle2, ClipboardList, Loader2, Search, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api, errMsg } from "@/lib/api";
import { fdatetime, money } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { DataTable } from "@/components/common/DataTable";
import { EmptyState } from "@/components/common/EmptyState";
import { StatusBadge } from "@/components/common/StatusBadge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Field } from "@/pages/crm/LeadForm";
import { cn } from "@/lib/utils";

const TONE = { "Pending Approval": "warning", Approved: "success", Rejected: "danger" };

const Variance = ({ v }) => (
  <span className={cn("num text-sm font-bold", v === 0 ? "text-muted-foreground" : v > 0 ? "text-success" : "text-destructive")}>
    {v > 0 ? "+" : ""}{v}
  </span>
);

export const StockAuditPanel = ({ stock, audits, onDone }) => {
  const { isAdmin, can } = useAuth();
  const [countOpen, setCountOpen] = useState(false);
  const [q, setQ] = useState("");
  const [counts, setCounts] = useState({});
  const [lineRemarks, setLineRemarks] = useState({});
  const [remarks, setRemarks] = useState("");
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState(null);
  const [decisionRemarks, setDecisionRemarks] = useState("");

  const filtered = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!t) return stock;
    return stock.filter((r) => `${r.product_name} ${r.sku} ${r.category}`.toLowerCase().includes(t));
  }, [stock, q]);

  const entered = Object.entries(counts).filter(([, v]) => v !== "" && v !== undefined);

  const submitCount = async () => {
    if (!entered.length) return toast.error("Enter the counted quantity for at least one product.");
    setBusy(true);
    try {
      await api.post("/stock-audits", {
        remarks,
        items: entered.map(([product_id, physical_qty]) => ({
          product_id, physical_qty: Number(physical_qty), remarks: lineRemarks[product_id] || "",
        })),
      });
      toast.success("Stock count submitted for approval");
      setCountOpen(false); setCounts({}); setLineRemarks({}); setRemarks("");
      onDone?.();
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };

  const decide = async (approve) => {
    if (!approve && !decisionRemarks.trim()) return toast.error("Please add a remark before rejecting.");
    setBusy(true);
    try {
      await api.post(`/stock-audits/${detail.id}/${approve ? "approve" : "reject"}`,
        { remarks: decisionRemarks, adjust_stock: true });
      toast.success(`Audit ${approve ? "approved and stock corrected" : "rejected"}`);
      setDetail(null); setDecisionRemarks("");
      onDone?.();
    } catch (e) { toast.error(errMsg(e)); } finally { setBusy(false); }
  };

  const columns = [
    { key: "number", label: "Audit", render: (r) => <span className="num text-sm font-semibold">{r.number}</span> },
    { key: "created_by_name", label: "Counted by", render: (r) => <span className="text-sm">{r.created_by_name}</span> },
    { key: "counted_lines", label: "Products", align: "right", render: (r) => <span className="num text-sm">{r.counted_lines}</span> },
    {
      key: "variance_lines", label: "Mismatches", align: "right",
      render: (r) => <span className={cn("num text-sm font-bold", r.variance_lines ? "text-destructive" : "text-muted-foreground")}>{r.variance_lines}</span>,
    },
    { key: "value_impact", label: "Value impact", align: "right", render: (r) => <span className="num text-sm">{money(r.value_impact)}</span>, hideMobile: true },
    { key: "status", label: "Status", render: (r) => <StatusBadge status={r.status} tone={TONE[r.status]} /> },
    { key: "created_at", label: "Submitted", align: "right", render: (r) => <span className="text-xs text-muted-foreground">{fdatetime(r.created_at)}</span>, hideMobile: true },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 rounded-xl border border-primary/25 bg-primary-soft/40 px-4 py-3 sm:flex-row sm:items-center">
        <ClipboardList className="h-5 w-5 shrink-0 text-primary" />
        <p className="flex-1 text-sm text-foreground/80">
          Count the shelf, enter what you actually found, and the system compares it with the book stock.
          An administrator approves or rejects the count, and only then is the stock corrected.
        </p>
        {can("inventory", "edit") && (
          <Button onClick={() => setCountOpen(true)} data-testid="start-audit-btn">
            <ClipboardList className="h-4 w-4" /> Start a stock count
          </Button>
        )}
      </div>

      <DataTable columns={columns} rows={audits} onRowClick={(r) => { setDetail(r); setDecisionRemarks(""); }}
        empty={<EmptyState icon={ClipboardList} title="No stock audits yet"
          description="Start a physical count and it will appear here for approval." />} />

      {/* Count sheet */}
      <Dialog open={countOpen} onOpenChange={setCountOpen}>
        <DialogContent className="max-h-[92vh] max-w-3xl overflow-y-auto scroll-slim">
          <DialogHeader>
            <DialogTitle className="font-display text-xl">Physical stock count</DialogTitle>
            <DialogDescription>
              Leave a product blank if you did not count it. Anything you fill in is compared with the
              system stock and sent to an administrator for approval.
            </DialogDescription>
          </DialogHeader>

          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} className="pl-9"
              placeholder="Search the product you are counting" data-testid="audit-search" />
          </div>

          <div className="scroll-slim max-h-[46vh] space-y-2 overflow-y-auto pr-1">
            {filtered.map((r) => {
              const v = counts[r.product_id];
              const variance = v === "" || v === undefined ? null : Number(v) - Number(r.qty);
              return (
                <div key={r.product_id} className="grid items-end gap-3 rounded-xl border border-border bg-muted/30 p-3 sm:grid-cols-12">
                  <div className="min-w-0 sm:col-span-5">
                    <p className="truncate text-sm font-semibold">{r.product_name}</p>
                    <p className="num truncate text-xs text-muted-foreground">{r.sku} &middot; {r.category}</p>
                  </div>
                  <div className="sm:col-span-2">
                    <p className="text-[10px] uppercase tracking-wider text-muted-foreground">System</p>
                    <p className={cn("num text-sm font-bold", r.qty < 0 && "text-destructive")}>{r.qty}</p>
                  </div>
                  <div className="sm:col-span-2">
                    <Field label="Counted">
                      <Input type="number" value={v ?? ""} data-testid={`audit-qty-${r.sku}`}
                        onChange={(e) => setCounts({ ...counts, [r.product_id]: e.target.value })} />
                    </Field>
                  </div>
                  <div className="sm:col-span-2">
                    <Field label="Remarks">
                      <Input value={lineRemarks[r.product_id] || ""}
                        onChange={(e) => setLineRemarks({ ...lineRemarks, [r.product_id]: e.target.value })} />
                    </Field>
                  </div>
                  <div className="sm:col-span-1">
                    {variance !== null && <Variance v={variance} />}
                  </div>
                </div>
              );
            })}
            {filtered.length === 0 && (
              <p className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-sm text-muted-foreground">
                No product matches that search.
              </p>
            )}
          </div>

          <Field label="Overall remarks">
            <Textarea rows={2} value={remarks} onChange={(e) => setRemarks(e.target.value)}
              data-testid="audit-remarks" placeholder="Where was the count done, who was present, anything unusual" />
          </Field>

          <DialogFooter>
            <span className="num mr-auto text-xs text-muted-foreground">{entered.length} product(s) counted</span>
            <Button variant="outline" onClick={() => setCountOpen(false)}>Cancel</Button>
            <Button onClick={submitCount} disabled={busy || !entered.length} data-testid="audit-submit">
              {busy && <Loader2 className="h-4 w-4 animate-spin" />} Submit for approval
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Audit detail + decision */}
      <Dialog open={!!detail} onOpenChange={(v) => { if (!v) setDetail(null); }}>
        <DialogContent className="max-h-[92vh] max-w-2xl overflow-y-auto scroll-slim">
          {detail && (
            <>
              <DialogHeader>
                <DialogTitle className="font-display text-xl">{detail.number}</DialogTitle>
                <DialogDescription>
                  Counted by {detail.created_by_name} on {fdatetime(detail.created_at)} &middot;{" "}
                  {detail.variance_lines} mismatch(es) worth {money(detail.value_impact)}
                </DialogDescription>
              </DialogHeader>

              <div className="flex items-center gap-3">
                <StatusBadge status={detail.status} tone={TONE[detail.status]} />
                {detail.stock_adjusted && <StatusBadge status="Stock corrected" tone="success" dot={false} />}
              </div>

              {detail.remarks && <p className="rounded-lg border border-border bg-muted/40 px-3 py-2 text-sm">{detail.remarks}</p>}

              <div className="space-y-2">
                {detail.items.map((l) => (
                  <div key={l.product_id} className={cn("flex items-center gap-3 rounded-lg border p-3",
                    l.variance ? "border-destructive/30 bg-destructive-soft/40" : "border-border bg-muted/30")}>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-semibold">{l.product_name}</p>
                      <p className="num truncate text-xs text-muted-foreground">{l.sku}{l.remarks ? ` \u00b7 ${l.remarks}` : ""}</p>
                    </div>
                    <span className="num text-xs text-muted-foreground">system {l.system_qty}</span>
                    <span className="num text-xs text-muted-foreground">counted {l.physical_qty}</span>
                    <Variance v={l.variance} />
                  </div>
                ))}
              </div>

              {detail.decision_by_name && (
                <p className="rounded-lg border border-border bg-muted/40 px-3 py-2 text-sm">
                  <b>{detail.decision_by_name}</b> {detail.status.toLowerCase()} this audit on {fdatetime(detail.decided_at)}.
                  {detail.decision_remarks ? ` ${detail.decision_remarks}` : ""}
                </p>
              )}

              {isAdmin && detail.status === "Pending Approval" && (
                <>
                  <Field label="Your remarks" hint="Required when rejecting a count.">
                    <Textarea rows={2} value={decisionRemarks} data-testid="decision-remarks"
                      onChange={(e) => setDecisionRemarks(e.target.value)} />
                  </Field>
                  <DialogFooter>
                    <Button variant="outline" className="text-destructive" disabled={busy}
                      onClick={() => decide(false)} data-testid="audit-reject">
                      <XCircle className="h-4 w-4" /> Reject
                    </Button>
                    <Button variant="success" disabled={busy} onClick={() => decide(true)} data-testid="audit-approve">
                      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                      Approve and correct stock
                    </Button>
                  </DialogFooter>
                </>
              )}
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
};
