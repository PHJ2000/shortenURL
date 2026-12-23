import {
  badge,
  button,
  dialog,
  el,
  input,
  label,
  notice,
  open,
  post,
  row,
  split,
  stack,
} from "./common.js";
import { artwork, download, print } from "./qr-artwork.js";

export function printDesk(account, page) {
  const entries = new Map();
  const launch = button("QR 인쇄", edit, "", "qr");
  const total = () => Array.from(entries.values()).reduce((sum, item) => sum + item.copies, 0);
  function edit() {
    const list = el("div", "qr-picks");
    const meter = el("strong");
    meter.setAttribute("role", "status");
    const review = button("인쇄 미리보기", () => request(list, show), "primary");
    const clear = button(
      "선택 해제",
      () => {
        entries.clear();
        edit();
      },
      "minimal",
    );
    function count() {
      const n = total();
      const invalid = list.querySelector("input:enabled:invalid");
      meter.textContent = invalid
        ? "장수는 1~12 사이의 정수입니다."
        : n > 12
          ? n - 12 + "칸 초과 · 장수를 줄이세요."
          : n + " / 12칸";
      clear.disabled = !entries.size;
      review.disabled = !n || n > 12 || Boolean(invalid);
      launch.lastChild.textContent = "QR 인쇄" + (n ? " (" + n + ")" : "");
    }
    function enable(item) {
      const line = el("div", "qr-pick");
      const toggle = input("print-code", "checkbox", item.code, {
        checked: entries.has(item.code),
        required: false,
      });
      const info = el(
        "span",
        "qr-alias",
        el("b", "", "/" + item.code),
        el("small", "hint", item.title),
      );
      const top = el("label", "qr-toggle", toggle, info, badge(item.status));
      const amount = input("copies", "number", "1", { min: 1, max: 12, step: 1 });
      const text = input("caption", "text", "", {
        maxLength: 16,
        required: false,
        placeholder: "선택 입력",
        autocomplete: "off",
      });
      const fields = el("div", "qr-fields", label("인쇄 문구", text), label("장수", amount));
      amount.setAttribute("aria-label", "/" + item.code + " 장수");
      text.setAttribute("aria-label", "/" + item.code + " 인쇄 문구");
      function bind() {
        const current = entries.get(item.code);
        fields.hidden = !current;
        text.disabled = amount.disabled = !current;
        if (current) {
          amount.value = current.copies;
          text.value = current.caption;
        }
        count();
      }
      toggle.onchange = () => {
        notice();
        if (toggle.checked) {
          if (total() >= 12 || entries.size >= 12) {
            toggle.checked = false;
            return notice("한 장에 12칸까지 담을 수 있습니다. 장수를 줄여 주세요.", true);
          }
          entries.set(item.code, { ...item, copies: 1, caption: "" });
        } else entries.delete(item.code);
        bind();
      };
      amount.oninput = text.oninput = () => {
        const current = entries.get(item.code);
        current.copies =
          Number.isInteger(amount.valueAsNumber) && amount.validity.valid ? amount.valueAsNumber : 0;
        current.caption = text.value.replace(/[\u0000-\u001f\u007f\ufffe\uffff]/g, "");
        count();
      };
      line.append(top, fields);
      list.append(line);
      bind();
    }

    const eligible = page().filter((item) => ["active", "scheduled"].includes(item.status));
    const before = entries.size;
    for (const item of page()) {
      if (item.status !== "active" && item.status !== "scheduled") entries.delete(item.code);
    }
    const choices = new Map(entries);
    for (const { code, version, title, status } of eligible) {
      const previous = choices.get(code);
      if (!previous || previous.version !== version) {
        if (previous) entries.delete(code);
        choices.set(code, { code, version, title, status });
      } else previous.status = status;
    }
    for (const item of choices.values()) enable(item);
    count();
    open(
      "QR 인쇄",
      stack(
        el(
          "p",
          "hint",
          "현재 목록에서 링크를 고르세요. 창을 닫고 다른 페이지에서 더 담을 수 있습니다. 브라우저를 새로고침하면 선택이 사라집니다.",
        ),
        before !== entries.size
          ? el(
              "p",
              "qr-warning",
              "변경되었거나 더 이상 쓸 수 없는 링크를 선택에서 뺐습니다. 다시 확인하세요.",
            )
          : null,
        split(meter, clear),
        list.childElementCount
          ? list
          : el("p", "hint", "이 페이지에는 사용 중이거나 공개 예정인 링크가 없습니다."),
        el(
          "p",
          "hint",
          "별칭과 직접 쓴 문구만 출력합니다. 링크 이름과 목적지는 인쇄물에 표시되지 않습니다.",
        ),
        split(
          button("목록으로", () => dialog.close()),
          review,
        ),
      ),
    );
  }

  async function request(section, action) {
    const view = section.parentElement;
    if (view.inert) return;
    view.inert = true;
    try {
      const links = Array.from(entries.values(), ({ code, version }) => ({ code, version }));
      const { cards } = await post("print-sheet", { base: account.base, links });
      if (!section.isConnected || !dialog.open) return;
      action(artwork(cards, entries, account.local), cards);
    } catch (e) {
      if (section.isConnected && dialog.open) {
        notice(e.message, true);
        dialog.scrollTop = 0;
      }
    } finally {
      view.inert = false;
    }
  }

  function show(sheet, cards) {
    const preview = el("div", "qr-preview", sheet);
    const scheduled = cards
      .filter((c) => c.status === "scheduled")
      .reduce((sum, c) => sum + entries.get(c.code).copies, 0);
    open(
      "A4 인쇄 미리보기",
      stack(
        split(
          el("b", "", total() + "칸 · 공개 예정 " + scheduled + "칸"),
          button("선택 수정", edit, "minimal"),
        ),
        account.local
          ? el(
              "p",
              "qr-warning",
              "로컬 주소입니다. 이 PC에서만 열리므로 배포 전에 공개 도메인에서 다시 만드세요.",
            )
          : null,
        preview,
        el(
          "p",
          "hint",
          "A4 세로, 실제 크기, 머리글과 바닥글 끄기를 권장합니다. 사용 전에 한 장을 시험 스캔하세요.",
        ),
        row(
          button("SVG 저장", () => request(preview, download), "", "download"),
          button("인쇄하기", () => request(preview, print), "primary"),
        ),
      ),
    );
  }
  return launch;
}
