import {
  $,
  root,
  dialog,
  el,
  stack,
  row,
  split,
  api,
  post,
  run,
  notice,
  open,
  icon,
  button,
  input,
  select,
  label,
  form,
  copy,
  count,
  dateText,
  statusNames,
  badge,
  spark,
} from "./common.js";

import { linkDialogs, linkTitle } from "./link-dialogs.js";
import { showTraffic } from "./traffic.js";
import { printDesk } from "./qr-sheet.js";

let account, items, dialogs, activeLoad, searchTimer, statusTimer;
const pageSize = 12;
const query = { q: "", status: "all", tag: "", order: "recent", offset: 0, limit: pageSize };
const password = (name = "password", existing = false) =>
  input(name, "password", "", {
    minLength: 12,
    maxLength: 128,
    placeholder: existing ? "운영자 비밀번호" : "12자 이상",
    autocomplete: existing ? "current-password" : "new-password",
  });
function welcome() {
  document.title = "liinc · 링크 관리";
  const setup = account.setup;
  const box = el("section", "sheet entry");
  if (!setup && !account.initialized) {
    box.append(
      el("h1", "", "운영자 설정이 필요합니다"),
      el("p", "muted", "이 서버의 운영자가 초기 설정을 마치면 로그인할 수 있습니다."),
      button("다시 확인", () => location.reload()),
    );
  } else {
    box.append(
      el("h1", "", setup ? "첫 비밀번호 설정" : "링크 관리 로그인"),
      el(
        "p",
        "muted",
        setup
          ? "이 설치에서 링크를 관리할 운영자 비밀번호를 정하세요."
          : "운영자 비밀번호로 내 링크를 관리하세요.",
      ),
    );
    box.append(
      form(
        setup ? "링크 관리 시작" : "로그인",
        async (values) => {
          if (setup && values.repeat !== values.password)
            throw Error("비밀번호가 일치하지 않습니다.");
          await post("account/" + (setup ? "setup" : "login"), { password: values.password });
          location.replace("/");
        },
        label("비밀번호", password("password", !setup)),
        setup ? label("비밀번호 확인", password("repeat")) : null,
      ),
    );
  }
  const hero = el(
    "section",
    "intro",
    el("p", "kicker", "liinc / URL shortener"),
    el("h2", "", "긴 주소를 줄이고,", el("br"), "필요할 때 바꾸세요."),
    el("p", "", "짧은 주소와 QR 코드는 그대로 두고,\n연결할 페이지와 만료 시각을 관리하세요."),
    el("div", "sample", icon("link"), el("span", "", "example.org/hello"), icon("arrow")),
  );
  root.replaceChildren(el("div", "signin", hero, box));
}
function reset(archive = false) {
  Object.assign(query, {
    q: "",
    status: archive ? "archived" : "all",
    tag: "",
    offset: 0,
    order: "recent",
  });
  $("#search").value = "";
  $("#order").value = "recent";
}
function filter(patch) {
  Object.assign(query, { offset: 0, ...patch });
  return load();
}
function linkRow(b) {
  const block = el("article", "link-row");
  const label = linkTitle(b);
  const main = button("", () => dialogs.details(b), "link-title", "", label + " 상세");
  const meta = el(
    "div",
    "link-meta",
    el("strong", "", label),
    el("small", "", b.url.replace(/^https?:\/\//, "")),
  );
  main.append(el("span", "tile shade" + (b.code.charCodeAt(0) % 4), icon("link")), meta);
  const tag = el("span", b.tag ? "tag" : "hint", b.tag ? "#" + b.tag : "—");
  const visits = button("", () => dialogs.details(b), "minimal visits", "", label + " 이동 통계");
  visits.append(icon("chart"), count(b.clicks), el("span", "unit", "회"));
  const state = el(
    "div",
    "state",
    badge(b.status),
    b.status === "scheduled"
      ? el(
          "small",
          "hint",
          new Date(b.starts).toLocaleString("ko-KR", {
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            hourCycle: "h23",
          }),
        )
      : b.expires
        ? el("small", "hint", dateText(b.expires) + " 만료")
        : null,
  );
  const controls = row(
    button("복사", () => copy(b.url), "copy", "copy", label + " 링크 복사"),
    button("", () => open("링크 공유", dialogs.share(b)), "minimal", "qr", label + " QR 코드"),
    button("", () => dialogs.details(b), "minimal", "next", label + " 관리"),
  );
  block.append(main, tag, visits, state, controls);
  return block;
}
function draw() {
  const archived = query.status === "archived";
  const { counts, days } = items;
  $("#heading").textContent = archived ? "보관함" : "내 링크";
  document.title = "liinc · " + $("#heading").textContent;
  $("#home").setAttribute("aria-current", archived ? "false" : "page");
  $("#archive").setAttribute("aria-current", archived ? "page" : "false");
  const card = (title, value, symbol, extra) =>
    el(
      "section",
      "metric",
      el(
        "div",
        "numbers",
        el("h2", "", icon(symbol), title),
        el("strong", "", count(value)),
        extra,
      ),
    );
  const week = days.reduce((a, d) => a + d.clicks, 0);
  const trending = card("최근 7일 이동", week, "chart", el("small", "", "오늘 포함 · UTC"));
  trending.append(spark(days));
  $("#overview").replaceChildren(
    card(
      "사용 중인 링크",
      counts.active,
      "link",
      el("small", "", "전체 " + count(counts.all) + "개 중"),
    ),
    card("누적 이동", items.total_clicks, "cursor", el("small", "", "보관 링크 포함")),
    trending,
  );
  $("#overview").hidden = archived;
  const pills = $("#filters");
  pills.hidden = archived;
  pills.replaceChildren(
    ...["all", "active", "scheduled", "paused", "expired"].map((s) => {
      const n = button(
        (s === "all" ? "전체" : statusNames[s]) + " " + count(counts[s]),
        () => filter({ status: s }),
        "pill",
      );
      n.setAttribute("aria-pressed", String(query.status === s));
      return n;
    }),
  );
  const tag = $("#tag");
  tag.replaceChildren(
    new Option("모든 태그", ""),
    ...items.tags.map((t) => new Option("#" + t, t)),
  );
  if (query.tag && !items.tags.includes(query.tag)) tag.add(new Option("#" + query.tag, query.tag));
  tag.value = query.tag;
  $("#results").textContent = "링크 " + count(items.count) + "개";
  const list = $("#list");
  list.replaceChildren();
  if (items.items.length) {
    list.append(
      el(
        "div",
        "list-head",
        ...["이름 / 짧은 주소", "태그", "이동", "상태", ""].map((t) => el("span", "", t)),
      ),
      ...items.items.map(linkRow),
    );
  } else {
    const filtered = query.tag || query.q || (!archived && query.status !== "all");
    const title = filtered
      ? "조건에 맞는 링크가 없습니다"
      : archived
        ? "보관한 링크가 없습니다"
        : "첫 링크를 만들어 보세요";
    const text = filtered
      ? "다른 단어나 태그를 사용해 보세요."
      : archived
        ? "보관한 링크는 다시 복원할 수 있습니다."
        : "긴 웹 주소를 입력해 짧은 링크와 QR 코드를 한 번에 만드세요.";
    list.append(
      el(
        "div",
        "empty",
        icon(filtered ? "search" : archived ? "archive" : "link"),
        el("h3", "", title),
        el("p", "muted", text),
        filtered
          ? button("조건 초기화", () => {
              reset(archived);
              return load();
            })
          : archived
            ? null
            : button("새 링크 만들기", () => dialogs.editor(), "primary", "add"),
      ),
    );
  }
  const pager = $("#pager");
  pager.hidden = items.count <= pageSize;
  if (!pager.hidden) {
    const turn = (direction) => {
      query.offset += direction * pageSize;
      return load().then(() => $("#board").scrollIntoView({ block: "start" }));
    };
    const prev = button("", () => turn(-1), "minimal", "prev", "이전 페이지"),
      next = button("", () => turn(1), "minimal", "next", "다음 페이지");
    prev.disabled = query.offset === 0;
    next.disabled = query.offset + pageSize >= items.count;
    pager.replaceChildren(
      prev,
      el(
        "span",
        "",
        Math.floor(query.offset / pageSize) + 1 + " / " + Math.ceil(items.count / pageSize),
      ),
      next,
    );
  }
}
async function load() {
  clearTimeout(statusTimer);
  clearTimeout(searchTimer);
  activeLoad?.abort();
  const current = new AbortController();
  activeLoad = current;
  $("#list").setAttribute("aria-busy", "true");
  try {
    const results = await api("links?" + new URLSearchParams(query), { signal: current.signal });
    if (current.signal.aborted) return;
    if (!results.items.length && query.offset) {
      query.offset = 0;
      return load();
    }
    items = results;
    draw();
    // Compare against server time. The redirect handler always enforces the actual boundary.
    if (items.refresh_after != null)
      statusTimer = setTimeout(
        () =>
          load().catch((error) => {
            if (!dialog.open) notice(error.message, true);
          }),
        Math.min(2147483647, items.refresh_after * 1000 + 100),
      );
  } catch (e) {
    if (!current.signal.aborted) throw e;
  } finally {
    if (activeLoad === current) $("#list").removeAttribute("aria-busy");
  }
}
function settings() {
  const body = form(
    "비밀번호 변경",
    async (values) => {
      if (values.password !== values.repeat) throw Error("비밀번호가 일치하지 않습니다.");
      await post("account/password", { current: values.current, password: values.password });
      dialog.close();
      notice("비밀번호를 변경하고 다른 기기에서 로그아웃했습니다.");
    },
    label("현재 비밀번호", password("current", true)),
    label("새 비밀번호", password()),
    label("새 비밀번호 확인", password("repeat")),
    el("small", "hint", "변경하면 다른 모든 세션이 종료됩니다."),
  );
  open("계정 설정", body);
}
function workspace() {
  dialogs = linkDialogs({ account, tags: () => items?.tags ?? [], reset, load });
  $("nav").hidden = false;
  $("#account").hidden = false;
  $("#home").onclick = () =>
    run(null, () => {
      reset();
      return load();
    });
  $("#archive").onclick = () =>
    run(null, () => {
      reset(true);
      return load();
    });
  $("#settings").onclick = settings;
  $("#logout").onclick = () =>
    run($("#logout"), async () => {
      await post("account/logout");
      location.replace("/");
    });
  const heading = el("h1");
  heading.id = "heading";
  const intro = el("div", "heading", heading, el("span", "host", new URL(account.base).host));
  const overview = el("div", "sheet overview");
  overview.id = "overview";
  const search = input("q", "search", "", {
    required: false,
    placeholder: "이름, 주소, 태그 검색",
    maxLength: 140,
    autocomplete: "off",
  });
  search.setAttribute("aria-label", "링크 검색");
  search.id = "search";
  search.oninput = () => {
    clearTimeout(statusTimer);
    clearTimeout(searchTimer);
    activeLoad?.abort();
    query.q = search.value;
    query.offset = 0;
    searchTimer = setTimeout(() => run(null, load), 220);
  };
  const tag = select("tag", [["", "모든 태그"]], "", "태그 필터");
  tag.id = "tag";
  tag.onchange = () => run(null, () => filter({ tag: tag.value }));
  const order = select(
    "order",
    [
      ["recent", "최신순"],
      ["popular", "이동 많은 순"],
      ["starts", "공개 예정순"],
      ["expires", "만료 임박순"],
    ],
    "recent",
    "정렬",
  );
  order.id = "order";
  order.onchange = () => run(null, () => filter({ order: order.value }));
  const widgets = el(
    "div",
    "tools",
    el("div", "search", icon("search"), search),
    tag,
    order,
    button("", () => load(), "minimal", "refresh", "새로고침"),
  );
  const filters = el("div", "pills");
  filters.id = "filters";
  const list = el("div");
  list.id = "list";
  const results = el("span", "hint");
  results.id = "results";
  results.setAttribute("aria-live", "polite");
  const pager = el("div", "pager");
  pager.id = "pager";
  pager.hidden = true;
  const traffic = button("이동 비교", () => showTraffic(query), "minimal", "chart");
  const board = el("section", "sheet board", widgets, split(filters, row(results, traffic)), list, pager);
  board.id = "board";
  board.setAttribute("aria-label", "링크 목록");
  root.replaceChildren(
    split(
      intro,
      row(printDesk(account, () => items?.items || []), button("새 링크", () => dialogs.editor(), "primary", "add")),
    ),
    overview,
    board,
  );
  if (account.local)
    root.append(el("p", "local", "로컬 모드 · 이 주소는 현재 서버를 실행 중인 PC에서만 열립니다."));
  return load();
}
async function start() {
  account = await api("account");
  if (account.signed_in) await workspace();
  else welcome();
  if (location.search.includes("expired")) {
    history.replaceState(null, "", "/");
    notice("로그인이 만료됐습니다. 다시 로그인하세요.", true);
  }
  root.removeAttribute("aria-busy");
}
window.addEventListener("pageshow", (e) => {
  if (e.persisted) location.reload();
});
start().catch((e) => {
  root.removeAttribute("aria-busy");
  root.replaceChildren(
    stack(
      el("p", "", e.message),
      button("다시 시도", () => location.reload()),
    ),
  );
});
