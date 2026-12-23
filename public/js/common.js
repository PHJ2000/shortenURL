export const $ = (text) => document.querySelector(text);
export const root = $("#root"),
  dialog = $("dialog");
export const count = (n) => new Intl.NumberFormat("ko-KR").format(n);
export const dateText = (iso) =>
  iso
    ? new Intl.DateTimeFormat("ko-KR", { year: "numeric", month: "short", day: "numeric" }).format(
        new Date(iso),
      )
    : "";
export const fullDate = (iso) =>
  new Date(iso).toLocaleString("ko-KR", { dateStyle: "long", timeStyle: "short" });
export const statusNames = {
  active: "사용 중",
  scheduled: "공개 예정",
  paused: "중지",
  expired: "만료",
  archived: "보관",
};
const symbols = {
  add: "M12 5v14M5 12h14",
  x: "M6 6l12 12M6 18L18 6",
  link: "M10 13a5 5 0 0 0 7.1 0l3-3A5 5 0 0 0 13 3l-1.8 1.8M14 11a5 5 0 0 0-7.1 0l-3 3A5 5 0 0 0 11 21l1.8-1.8",
  search: "M17 17l4 4M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0",
  copy: "M9 9h11v12H9zM15 5V3H3v12h2",
  qr: "M3 3h6v6H3zM15 3h6v6h-6zM3 15h6v6H3zM14 14h3v3h-3zM21 14v4M17 21h4M13 21h.5",
  next: "M9 5l7 7-7 7",
  prev: "M15 5l-7 7 7 7",
  edit: "M3 21l2-6L17 3l4 4L9 19zM14 6l4 4M14 21h7",
  pause: "M8 5v14M16 5v14",
  play: "M6 4v16l13-8z",
  archive: "M3 4h18v4H3zM5 8v12h14V8M10 12h4",
  restore: "M4 10a8 8 0 1 1 2 8M4 4v6h6",
  chart: "M4 20v-5M12 20V4M20 20V9",
  refresh: "M3 11a9 9 0 0 1 16-5l2 3V3m0 6h-6M21 13a9 9 0 0 1-16 5l-2-3v6m0-6h6",
  download: "M12 3v12M7 10l5 5 5-5M4 16v4h16v-4",
  arrow: "M5 19L19 5M6 5h13v13",
  cursor: "M4 4l16 7-7 2-2 7zM14 14l6 6",
  check: "M5 12l5 5L20 6",
};
export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("viewBox", "0 0 24 24");
  path.setAttribute("d", symbols[name]);
  svg.append(path);
  return svg;
}
export function el(tag, cls = "", ...items) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.append(...items.filter((n) => n != null));
  return node;
}
export const stack = (...kids) => el("div", "stack", ...kids);
export const row = (...kids) => el("div", "row", ...kids);
export const split = (...kids) => el("div", "split", ...kids);
export const badge = (status) => el("span", "badge " + status, statusNames[status]);
export function link(title, url, style = "button", download = "") {
  const a = el("a", style, title);
  a.href = url;
  if (download) a.download = download;
  else {
    a.target = "_blank";
    a.rel = "noreferrer noopener";
  }
  return a;
}
export function button(text, handler, cls = "", symbol = "", hint = "") {
  const node = el("button", cls, symbol ? icon(symbol) : null, text);
  node.type = "button";
  node.onclick = () => run(node, handler);
  if (hint) {
    node.title = hint;
    node.setAttribute("aria-label", hint);
  }
  return node;
}
export function input(name, type = "text", value = "", options = {}) {
  const node = el("input");
  Object.assign(node, { name, type, value, required: true }, options);
  return node;
}
export function select(name, items, current, label) {
  const node = el("select");
  node.name = name;
  node.setAttribute("aria-label", label);
  for (const [v, text] of items) node.add(new Option(text, v, false, v === current));
  return node;
}
export const label = (text, field, help = "") =>
  el("label", "field", text, field, help ? el("small", "hint", help) : null);
export function form(submit, handler, ...children) {
  const ok = el("button", "primary wide", submit);
  ok.type = "submit";
  const node = el("form", "stack", ...children, ok);
  node.onsubmit = (e) => {
    e.preventDefault();
    if (!ok.disabled) run(ok, () => handler(Object.fromEntries(new FormData(node))));
  };
  return node;
}
let timer;
export function notice(text = "", error = false) {
  clearTimeout(timer);
  const target = $(dialog.open ? "#error" : "#notice");
  target.hidden = !text;
  target.className = error ? "alert" : "success";
  target.textContent = text;
  if (!error && text)
    timer = setTimeout(() => {
      target.hidden = true;
    }, 3500);
}
export async function run(node, handler) {
  if (node) node.disabled = true;
  try {
    notice();
    return await handler();
  } catch (e) {
    notice(e.message, true);
  } finally {
    if (node) node.disabled = false;
  }
}
export function open(title, ...children) {
  $("#modal-title").textContent = title;
  $("#body").replaceChildren(...children);
  $("#error").hidden = true;
  $("#notice").hidden = true;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  ($("#body input:not([readonly])") || $("#close")).focus({ preventScroll: true });
}
$("#close").append(icon("x"));
$("#close").onclick = () => dialog.close();
dialog.addEventListener("close", () => {
  if (!dialog.open) $("#body").replaceChildren();
});
export async function api(route, { method = "GET", data, key, signal } = {}) {
  const headers = { Accept: "application/json" };
  if (data) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  let response;
  try {
    response = await fetch("/api/" + route, {
      method,
      headers,
      signal,
      cache: "no-store",
      body: data ? JSON.stringify(data) : undefined,
    });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw Error("서버 연결이 끊어졌습니다. 연결을 확인하고 다시 시도하세요.");
  }
  const result = await response.json().catch(() => null);
  if (response.status === 401 && route !== "account/login") location.replace("/?expired");
  if (!response.ok || !result)
    throw Error(result?.detail || "요청을 처리할 수 없습니다. 다시 시도하세요.");
  return result;
}
export const post = (path, data = {}, key) => api(path, { method: "POST", data, key });
export async function copy(url) {
  try {
    await navigator.clipboard.writeText(url);
    notice("링크를 복사했습니다.");
  } catch {
    const field = input("manual", "text", url, { readOnly: true });
    open("링크 직접 복사", label("주소를 선택하고 복사해 주세요.", field));
    field.focus();
    field.select();
  }
}
export function dailyTable(days) {
  const daily = el("details", "daily", el("summary", "", "일자별 이동 수 · UTC"));
  for (const d of [...days].reverse())
    daily.append(split(el("span", "", d.date), el("b", "", count(d.clicks) + "회")));
  return daily;
}

export function spark(days) {
  const top = Math.max(...days.map((d) => d.clicks), 1);
  const chart = el("div", "spark");
  chart.setAttribute("role", "img");
  chart.setAttribute("aria-label", days.map((d) => d.date + " " + d.clicks + "회").join(", "));
  for (const d of days) {
    const bar = el("div", "bar");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 12 54");
    svg.setAttribute("preserveAspectRatio", "none");
    const rect = document.createElementNS(svg.namespaceURI, "rect");
    const height = 4 + (50 * d.clicks) / top;
    for (const [attr, v] of Object.entries({ x: 0, y: 54 - height, width: 12, height, rx: 3 }))
      rect.setAttribute(attr, String(v));
    svg.append(rect);
    bar.append(svg);
    bar.title = d.date + " · " + count(d.clicks) + "회";
    if (d.clicks) bar.classList.add("positive");
    chart.append(bar);
  }
  return chart;
}
