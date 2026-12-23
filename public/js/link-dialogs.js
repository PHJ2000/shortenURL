import {
  dialog,
  el,
  stack,
  row,
  split,
  api,
  post,
  notice,
  open,
  button,
  input,
  label,
  form,
  link,
  copy,
  count,
  fullDate,
  badge,
  spark,
} from "./common.js";

const codeUrl = (code) => "links/" + encodeURIComponent(code);
const preview = (b) => link("목적지 미리보기", b.url + "+", "subtle");
const trusted = (b) => b.status === "active";
export const linkTitle = (b) => b.title || new URL(b.target).hostname;

export function linkDialogs({ account, tags, reset, load }) {
  function localTime(iso) {
    if (!iso) return "";
    const local = new Date(iso);
    return new Date(local.getTime() - local.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
  }
  function timeField(title, field, hint) {
    const clear = button(
      title + " 지우기",
      () => {
        // WebKit may keep the old segmented date invalid until blur.
        field.type = "text";
        field.value = "";
        field.type = "datetime-local";
        clear.hidden = true;
      },
      "subtle",
    );
    const sync = () => {
      clear.hidden = !field.value && !field.validity.badInput;
    };
    field.addEventListener("input", sync);
    sync();
    return el("div", "time-field", label(title + " · 선택", field, hint), clear);
  }
  function editor(item = null) {
    const target = input("target", "url", item?.target || "", {
      placeholder: "https://example.com/…",
      maxLength: 4096,
      spellcheck: false,
    });
    const code = input("code", "text", "", {
      required: false,
      maxLength: 48,
      minLength: 3,
      pattern: "[A-Za-z0-9_\\-]{3,48}",
      placeholder: "비우면 자동 생성",
      autocomplete: "off",
      spellcheck: false,
    });
    const alias = el("span", "prefix", el("span", "", new URL(account.base).host + "/"), code);
    const title = input("title", "text", item?.title || "", {
      required: false,
      maxLength: 100,
      placeholder: "예) 봄 전시 관람 안내",
    });
    const tag = input("tag", "text", item?.tag || "", {
      required: false,
      maxLength: 32,
      placeholder: "예) 전시",
    });
    const choices = el("datalist");
    choices.id = "tags";
    for (const text of tags()) choices.append(new Option(text, text));
    tag.setAttribute("list", "tags");
    const start = input("starts", "datetime-local", localTime(item?.starts), { required: false });
    const expiry = input("expires", "datetime-local", localTime(item?.expires), {
      required: false,
    });
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    let latest, key;
    const body = form(
      item ? "변경 저장" : "링크 만들기",
      async (data) => {
        for (const key of ["starts", "expires"]) {
          if (item && data[key] === localTime(item[key])) {
            delete data[key];
            continue;
          }
          const value = data[key] ? new Date(data[key]).toISOString() : null;
          if (value && localTime(value) !== data[key])
            throw Error("존재하지 않는 현지 시각입니다. 시간을 다시 선택하세요.");
          data[key] = value;
        }
        const snap = JSON.stringify(data);
        if (latest !== snap) {
          key = crypto.randomUUID();
          latest = snap;
        }
        const saved = item
          ? await api(codeUrl(item.code), {
              method: "PATCH",
              data: { ...data, version: item.version },
            })
          : await post("links", data, key);
        if (!item) reset();
        open(item ? "변경을 저장했습니다" : "짧은 링크를 만들었습니다", share(saved));
        await load();
      },
      label(
        "원래 주소",
        target,
        account.domains.length
          ? "허용 도메인 · " + account.domains.join(", ")
          : "공유해도 되는 공개 페이지 주소를 입력하세요.",
      ),
      item
        ? el("p", "short-line", item.url)
        : label("짧은 주소 · 선택", alias, "영문 대소문자, 숫자, - 또는 _를 사용한 3~48자"),
      el("div", "fields", label("이름 · 선택", title), label("태그 · 선택", tag)),
      choices,
      el(
        "div",
        "fields",
        timeField("공개 시각", start, "비우면 즉시 공개"),
        timeField("만료 시각", expiry, "비우면 기한 없음"),
      ),
      el(
        "small",
        "hint",
        "기기 시간대 · " +
          zone +
          " · 공개 전에는 방문자에게 공개 예정 시각만 보입니다." +
          (item?.paused ? " 중지 상태에서는 직접 재개해야 합니다." : ""),
      ),
    );
    open(item ? "링크 수정" : "새 링크", body);
  }
  function share(b) {
    const picture = el("img", "qr");
    picture.src = "/api/" + codeUrl(b.code) + "/qr.svg";
    picture.alt = "단축 주소 QR 코드";
    const note =
      b.status === "scheduled"
        ? fullDate(b.starts) +
          "부터 연결됩니다. " +
          (account.local ? "현재는 이 PC 전용 QR입니다." : "지금 QR을 저장할 수 있습니다.")
        : trusted(b)
          ? account.local
            ? "로컬 주소입니다. 이 주소와 QR 코드는 서버를 실행 중인 PC에서만 열립니다."
            : "공유 전에 미리보기로 목적지를 확인하세요."
          : "사용 중인 링크만 열 수 있습니다. 상태와 만료 시각을 확인하세요.";
    return stack(
      el("p", "short-line", b.url),
      row(
        button("링크 복사", () => copy(b.url), "primary", "copy"),
        trusted(b) ? preview(b) : badge(b.status),
      ),
      el(
        "div",
        "qr-box",
        picture,
        stack(
          el("b", "", "QR 코드"),
          el("p", "hint", "인쇄용 SVG로 저장할 수 있습니다."),
          link("SVG 저장", picture.src, "button", "liinc-" + b.code + ".svg"),
        ),
      ),
      el("small", "hint", note),
      button("목록으로", () => dialog.close(), "wide"),
    );
  }
  async function modify(b, change) {
    const saved = await api(codeUrl(b.code), {
      method: "PATCH",
      data: { version: b.version, ...change },
    });
    dialog.close();
    await load();
    notice(
      change.archived
        ? "보관함으로 옮겼습니다."
        : change.archived === false
          ? "중지 상태로 복원했습니다."
          : change.paused
            ? "이동을 일시 중지했습니다."
            : saved.status === "scheduled"
              ? fullDate(saved.starts) + "에 공개할 예정입니다."
              : saved.status === "expired"
                ? "이미 만료되었습니다."
                : "이동을 다시 시작했습니다.",
    );
  }
  function confirmChange(b, action) {
    const [title, help, change] = {
      archive: [
        "보관함으로 이동",
        "이 주소와 QR 코드의 이동을 중지합니다. 별칭은 계속 보관되며 복원할 수 있습니다.",
        { archived: true },
      ],
      restore: [
        "보관함에서 복원",
        "중지 상태로 복원합니다. 목적지를 확인하고 이동을 재개하세요.",
        { archived: false },
      ],
      pause: [
        "링크 중지",
        "지금부터 이 링크와 QR 코드로 이동할 수 없습니다. 언제든 다시 시작할 수 있습니다.",
        { paused: true },
      ],
    }[action];
    open(
      title,
      stack(
        el("p", "short-line", b.url),
        el("p", "muted", help),
        row(
          button("돌아가기", () => details(b)),
          button(title, () => modify(b, change), "primary"),
        ),
      ),
    );
  }
  async function details(item) {
    const b = await api(codeUrl(item.code));
    const last30 = b.days.reduce((a, d) => a + d.clicks, 0);
    const daily = el("details", "daily", el("summary", "", "일자별 이동 수 · UTC"));
    for (const d of [...b.days].reverse())
      daily.append(split(el("span", "", d.date), el("b", "", count(d.clicks) + "회")));
    const controls = row();
    if (b.archived)
      controls.append(button("복원", () => confirmChange(b, "restore"), "primary", "restore"));
    else {
      controls.append(button("수정", () => editor(b), "primary", "edit"));
      if (b.status !== "expired")
        controls.append(
          button(
            b.paused ? "재개" : "중지",
            () => (b.paused ? modify(b, { paused: false }) : confirmChange(b, "pause")),
            "",
            b.paused ? "play" : "pause",
          ),
        );
      controls.append(button("보관", () => confirmChange(b, "archive"), "", "archive"));
    }
    open(
      "링크 상세",
      stack(
        split(el("h3", "", linkTitle(b)), badge(b.status)),
        el("p", "short-line", b.url),
        el("p", "destination", b.target),
        row(
          button("복사", () => copy(b.url), "", "copy"),
          button("QR 코드", () => open("링크 공유", share(b)), "", "qr"),
          trusted(b) ? preview(b) : null,
        ),
        el(
          "p",
          "hint",
          "생성 " +
            fullDate(b.created) +
            " · " +
            (b.starts ? fullDate(b.starts) + " 공개 · " : "") +
            (b.expires ? fullDate(b.expires) + " 만료" : "만료 없음") +
            (b.tag ? " · #" + b.tag : ""),
        ),
        el(
          "div",
          "chart-box",
          split(
            el("b", "", "최근 30일 · " + count(last30) + "회"),
            el("small", "hint", "누적 " + count(b.clicks) + "회"),
          ),
          spark(b.days),
          daily,
        ),
        controls,
      ),
    );
  }
  return { editor, share, details };
}
