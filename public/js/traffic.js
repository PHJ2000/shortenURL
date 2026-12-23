import {
  button,
  count,
  dailyTable,
  dialog,
  el,
  link,
  open,
  post,
  select,
  spark,
  split,
  statusNames,
} from "./common.js";

function exportTraffic(before, recent) {
  const lines = [["기간", "날짜(UTC)", "이동 수"]];
  for (const [period, days] of [
    ["직전", before],
    ["최근", recent],
  ])
    for (const day of days) lines.push([period, day.date, day.clicks]);
  const csv = "\ufeff" + lines.map((line) => line.join(",")).join("\r\n") + "\r\n";
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const file = link("", url, "", `liinc-${recent.length}days-${recent.at(-1).date}.csv`);
  file.hidden = true;
  document.body.append(file);
  file.click();
  file.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

const sum = (days) => days.reduce((total, day) => total + day.clicks, 0);
function period(title, days, total) {
  return el(
    "section",
    "traffic-period",
    el("h3", "", title),
    el("strong", "", count(total) + "회"),
    el("small", "hint", days[0].date + " ~ " + days.at(-1).date),
  );
}

export async function showTraffic({ q, status, tag }) {
  const content = el("div", "stack traffic", "이동 수를 불러오는 중입니다.");
  open("이동 비교", content);
  let report;
  try {
    report = await post("traffic", { q, status, tag });
  } catch (e) {
    if (content.isConnected && dialog.open) {
      content.replaceChildren();
      throw e;
    }
    return;
  }
  if (!dialog.open || !content.isConnected) return;
  const days = select(
    "period",
    [
      ["7", "최근 7일"],
      ["30", "최근 30일"],
      ["90", "최근 90일"],
    ],
    "7",
    "비교 기간",
  );
  const description = [
    statusNames[status] || "전체 · 보관 제외",
    tag && "#" + tag,
    q.trim() && "검색 적용",
  ]
    .filter(Boolean)
    .join(" · ");
  const results = el("div", "stack");
  content.replaceChildren(
    split(el("b", "", "조회한 링크 " + count(report.count) + "개"), days),
    el("p", "hint", description + " · 모든 페이지의 링크를 현재 태그와 상태 기준으로 비교합니다."),
    results,
  );
  function render() {
    const n = Number(days.value);
    const recent = report.days.slice(-n);
    const before = report.days.slice(-2 * n, -n);
    const now = sum(recent),
      then = sum(before);
    const change = el(
      "b",
      "",
      then === now
        ? "이동 수 동일"
        : "직전보다 " + count(Math.abs(now - then)) + "회 " + (now > then ? "증가" : "감소"),
    );
    change.setAttribute("role", "status");
    const chart = el("div", "chart-box", change, spark(recent), dailyTable(recent));
    results.replaceChildren(
      el(
        "div",
        "traffic-pair",
        period("최근 " + n + "일", recent, now),
        period("직전 " + n + "일", before, then),
      ),
      chart,
      el(
        "p",
        "hint",
        "그래프는 최근 기간입니다. UTC 기준 오늘은 집계 중이며, 같은 사람의 반복 이동도 포함합니다.",
      ),
      button("두 기간 CSV", () => exportTraffic(before, recent), "primary", "download"),
    );
  }
  days.onchange = render;
  render();
}
