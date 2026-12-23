// A4 in tenths of a millimetre. Each cell is 62 × 69 mm including cut margins.
const ns = "http://www.w3.org/2000/svg";
function svg(tag, attrs, text) {
  const node = document.createElementNS(ns, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text) node.textContent = text;
  return node;
}

function symbol(rows) {
  let path = "";
  rows.forEach((line, y) => {
    for (const run of line.matchAll(/1+/g))
      path += "M" + run.index + " " + y + "h" + run[0].length + "v1H" + run.index + "z";
  });
  // The server includes all four quiet margins in the matrix.
  return svg("path", { d: path, transform: "translate(90 88) scale(" + 440 / rows.length + ")" });
}

export function artwork(cards, entries, local) {
  const sheet = svg("svg", {
    width: "210mm",
    height: "297mm",
    viewBox: "0 0 2100 2970",
    fill: "#000",
    stroke: "none",
    role: "img",
    "aria-label": "QR 인쇄용 A4 한 장",
    "text-anchor": "middle",
  });
  sheet.append(svg("rect", { width: 2100, height: 2970, fill: "#fff" }));
  let index = 0;
  for (const card of cards) {
    const entry = entries.get(card.code);
    const qr = symbol(card.rows);
    const code = "/" + card.code;
    for (let n = 0; n < entry.copies; n++) {
      const group = svg("g", {
        transform:
          "translate(" + (120 + (index % 3) * 620) + " " + (105 + Math.floor(index / 3) * 690) + ")",
      });
      group.append(
        svg("rect", {
          width: 620,
          height: 690,
          fill: "#fff",
          stroke: "#a2a2a2",
          "stroke-width": 1,
          "stroke-dasharray": "7 6",
        }),
        qr.cloneNode(true),
        svg(
          "text",
          { x: 310, y: 66, "font-family": "sans-serif", "font-size": 32, "font-weight": 700 },
          entry.caption.trim(),
        ),
      );
      const text = { x: 310, "font-family": "monospace", "font-size": 28 };
      group.append(svg("text", { ...text, y: 570 }, code.slice(0, 25)));
      if (code.length > 25) group.append(svg("text", { ...text, y: 609 }, code.slice(25)));
      if (local)
        group.append(
          svg(
            "text",
            { x: 310, y: 656, "font-size": 23, "font-family": "sans-serif" },
            "테스트 · 이 PC 전용",
          ),
        );
      sheet.append(group);
      index++;
    }
  }
  return sheet;
}

export function download(sheet) {
  const file = new Blob([new XMLSerializer().serializeToString(sheet)], {
    type: "image/svg+xml;charset=utf-8",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = "liinc-A4.svg";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

export function print(sheet) {
  document.querySelector("#qr-output")?.remove();
  const target = document.createElement("div");
  target.id = "qr-output";
  target.append(sheet);
  document.body.append(target);
  window.addEventListener("afterprint", () => target.remove(), { once: true });
  try {
    window.print();
  } catch (error) {
    target.remove();
    throw error;
  }
}
