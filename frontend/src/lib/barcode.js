import JsBarcode from "jsbarcode";
import { toast } from "sonner";

const svgFor = (code) => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  try {
    JsBarcode(svg, String(code), {
      format: "CODE128", width: 2, height: 52, displayValue: true,
      fontSize: 13, margin: 6, font: "Manrope, sans-serif",
    });
  } catch {
    return null;
  }
  return svg.outerHTML;
};

/** Opens a print-ready sheet of barcode labels for the given products. */
export const printBarcodes = (products, company = "Megatronix Vision", copies = 1) => {
  const list = (Array.isArray(products) ? products : [products]).filter((p) => p?.barcode);
  if (!list.length) return toast.error("These products do not have a barcode yet.");
  const labels = [];
  list.forEach((p) => {
    const svg = svgFor(p.barcode);
    if (!svg) return;
    for (let i = 0; i < copies; i++) {
      labels.push(`<div class="label">
        <p class="co">${company}</p>
        <p class="nm">${(p.name || p.product_name || "").replace(/</g, "")}</p>
        <p class="sku">SKU ${p.sku || "-"}</p>
        ${svg}
      </div>`);
    }
  });
  const w = window.open("", "_blank", "width=900,height=700");
  if (!w) return toast.error("Please allow pop-ups to print barcode labels.");
  w.document.write(`<!doctype html><html><head><title>Barcode labels</title>
  <style>
    @page { margin: 10mm; }
    body { font-family: Manrope, system-ui, sans-serif; margin: 0; padding: 12px;
           display: flex; flex-wrap: wrap; gap: 8px; color: #1f1a16; }
    .label { width: 58mm; border: 1px solid #d9cfc4; border-radius: 6px; padding: 8px 8px 4px;
             text-align: center; page-break-inside: avoid; }
    .co { font-size: 8px; letter-spacing: .09em; text-transform: uppercase; color: #8a7f74; margin: 0 0 2px; }
    .nm { font-size: 11px; font-weight: 700; margin: 0; line-height: 1.2; }
    .sku { font-size: 9px; color: #6f645a; margin: 2px 0 4px; }
    svg { max-width: 100%; height: auto; }
    @media print { .label { border-color: #bbb; } }
  </style></head><body>${labels.join("")}
  <script>window.onload = function(){ setTimeout(function(){ window.print(); }, 250); };<\/script>
  </body></html>`);
  w.document.close();
};

/** Downloads a single barcode as an SVG file. */
export const downloadBarcode = (product) => {
  const svg = svgFor(product?.barcode);
  if (!svg) return toast.error("This product does not have a valid barcode yet.");
  const blob = new Blob([svg], { type: "image/svg+xml" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${product.sku || product.barcode}-barcode.svg`;
  a.click();
  URL.revokeObjectURL(a.href);
  toast.success("Barcode downloaded");
};
