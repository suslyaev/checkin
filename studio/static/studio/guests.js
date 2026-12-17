(() => {
  "use strict";
  const $ = (id) => document.getElementById(id),
    root = $("roster"),
    cfg = root.dataset;
  const statuses = {
    announced: "Заявлены",
    invited: "Приглашены",
    registered: "Подтвердили",
    visited: "На месте",
    cancelled: "Отменены",
  };
  const status = {
    announced: "Заявлен",
    invited: "Приглашён",
    registered: "Подтверждён",
    visited: "На месте",
    cancelled: "Отменён",
  };
  const labels = {
    last_name: "Фамилия",
    first_name: "Имя",
    middle_name: "Отчество",
    nickname: "Никнейм",
    company: "Компания",
    category: "Категория",
    type_guest: "Тип гостя",
    producer: "Продюсер",
    action_type: "Статус",
    comment: "Комментарий",
  };
  const refs = ["company", "category", "type_guest", "producer"],
    keys = Object.keys(labels),
    identity = keys.slice(0, 8);
  const fields = {},
    filters = {},
    headers = {},
    editor = $("editor"),
    card = $("card"),
    canEdit = cfg.change === "1";
  const api = cfg.base.replace(/change\/$/, "");
  let rows = [],
    filtered = [],
    page = 1,
    active = "",
    sort = "last_name",
    direction = 1,
    current = null,
    busy = false,
    loaded = false,
    inline = null;
  function el(tag, txt, cls) {
    const node = document.createElement(tag);
    if (txt != null) node.textContent = txt;
    if (cls) node.className = cls;
    return node;
  }
  function btn(txt, fn, cls) {
    const b = el("button", txt, cls);
    b.type = "button";
    b.onclick = fn;
    return b;
  }
  function options(select, dict) {
    for (const [k, v] of Object.entries(dict)) select.add(new Option(v, k));
  }
  function selectStatus(select, value) {
    select.querySelector("[data-legacy]")?.remove();
    if (!Object.hasOwn(status, value)) {
      const option = new Option(value || "Не указан", value);
      option.dataset.legacy = "true";
      select.add(option);
    }
    select.value = value;
  }
  function person(r) {
    return [r.last_name, r.first_name, r.middle_name].filter(Boolean).join(" ");
  }
  function norm(s) {
    return String(s || "")
      .toLocaleLowerCase("ru")
      .replaceAll("ё", "е")
      .trim();
  }
  function notify(msg, fail = false) {
    $("feedback").textContent = msg;
    $("feedback").classList.toggle("bad", fail);
  }
  function slot(target, label, control) {
    const l = el("label", label);
    l.append(control);
    target.append(l);
  }
  function link(r) {
    return "/studio/admin/event/contact/" + Number(r.contact_id) + "/change/";
  }
  async function json(url, opts) {
    const response = await fetch(url, opts);
    if (!response.headers.get("content-type")?.includes("application/json"))
      throw Error("Проверьте вход и обновите страницу.");
    const data = await response.json();
    if (!response.ok || data.error)
      throw Error(data.error || "Не удалось выполнить запрос.");
    return data;
  }
  function waiting(on) {
    busy = on;
    root.setAttribute("aria-busy", String(on));
    $("refresh").disabled = on;
    $("csv").disabled = on || !loaded;
    $("commit").disabled = on;
    $("remove").disabled = on;
    if ($("new")) $("new").disabled = on || !loaded;
  }
  function debounce(fn) {
    let timer;
    return () => {
      clearTimeout(timer);
      timer = setTimeout(fn, 220);
    };
  }
  function suggest(k, input) {
    const list = el("datalist");
    list.id = "choices-" + k;
    input.setAttribute("list", list.id);
    input.autocomplete = "off";
    $("contact-fields").append(list);
    const update = async () => {
      const term = input.value;
      try {
        const data = await json(
          api + "autocomplete/" + k + "/?term=" + encodeURIComponent(term),
        );
        if (input.value === term)
          list.replaceChildren(
            ...data.results.map((o) => new Option(o.name, o.name)),
          );
      } catch {
        $("failure").textContent = "Подсказки справочника недоступны.";
      }
    };
    input.addEventListener("focus", update);
    input.addEventListener("input", debounce(update));
  }
  for (const k of ["action_type", "comment", ...identity]) {
    const input = el(
      k === "action_type" ? "select" : k === "comment" ? "textarea" : "input",
    );
    fields[k] = input;
    input.name = k;
    if (k === "action_type") options(input, status);
    if (["last_name", "first_name"].includes(k)) input.required = true;
    if (refs.includes(k)) suggest(k, input);
    if (input.tagName === "INPUT")
      input.maxLength = refs.includes(k) && k !== "producer" ? 100 : 300;
    slot(
      $(identity.includes(k) ? "contact-fields" : "event-fields"),
      labels[k],
      input,
    );
  }
  for (const k of [
    ...refs,
    "last_name",
    "first_name",
    "middle_name",
    "nickname",
  ]) {
    const f = el(refs.includes(k) ? "select" : "input");
    filters[k] = f;
    slot($("selectors"), labels[k], f);
    f.oninput = () => {
      page = 1;
      render();
    };
  }
  function dictionaries() {
    for (const k of refs) {
      const f = filters[k],
        val = f.value;
      const names = [...new Set(rows.map((r) => r[k]).filter(Boolean))].sort(
        (a, b) => a.localeCompare(b, "ru"),
      );
      f.replaceChildren(
        new Option("Все", ""),
        new Option("Не указано", "__empty"),
        ...names.map((x) => new Option(x, x)),
      );
      f.value = val;
      if (f.selectedIndex < 0) f.value = "";
    }
  }
  const cols = {
    last_name: "Гость",
    company: "Компания",
    category: "Категория",
    type_guest: "Тип гостя",
    producer: "Продюсер",
    action_type: "Статус",
    comment: "Комментарий",
  };
  for (const [k, title] of Object.entries(cols)) {
    const th = el("th");
    th.scope = "col";
    headers[k] = th;
    th.append(
      btn(title, () => {
        direction = sort === k ? -direction : 1;
        sort = k;
        page = 1;
        render();
      }),
    );
    $("grid").tHead.rows[0].append(th);
  }
  const editHead = el("th", "");
  editHead.setAttribute("aria-label", "Редактирование");
  $("grid").tHead.rows[0].append(editHead);
  function focusField(r, k) {
    open(r);
    if (fields[k] && !fields[k].disabled) fields[k].focus();
  }
  function makeRow(r) {
    const tr = el("tr");
    for (const [k, title] of Object.entries(cols)) {
      const td = el("td");
      td.dataset.label = title;
      td.className = "c-" + k;
      if (k === "last_name") {
        const b = btn(person(r), () => open(r), "guest-name");
        td.append(b);
        if (r.nickname) td.append(el("small", r.nickname));
      } else if (k === "action_type") {
        const s = el("select", null, "state");
        options(s, status);
        selectStatus(s, r[k] || "");
        s.dataset.state = r[k];
        s.disabled = !canEdit;
        s.setAttribute("aria-label", "Статус — " + person(r));
        s.onchange = async () => {
          if (inline || busy) {
            s.value = r[k];
            return;
          }
          const next = s.value;
          s.disabled = true;
          try {
            await write(r, { action_type: next });
            render();
          } catch (e) {
            s.value = r[k];
            s.disabled = false;
            notify(e.message, true);
          }
        };
        td.append(s);
      } else if (k === "comment") {
        const b = btn(
          r[k] || "Добавить",
          () => editComment(td, r),
          r[k] ? "cell" : "cell muted",
        );
        b.title = r[k] || "Добавить комментарий";
        b.disabled = !canEdit;
        td.append(b);
      } else {
        const b = btn(r[k] || "—", () => focusField(r, k), "cell");
        b.title = r[k] || title;
        td.append(b);
      }
      tr.append(td);
    }
    const action = el("td");
    action.className = "c-edit";
    const b = btn(canEdit ? "Изменить" : "Открыть", () => open(r));
    action.append(b);
    tr.append(action);
    return tr;
  }
  function render() {
    const scroll = $("grid").closest(".g-scroll"),
      keep = scroll.scrollTop;
    if (inline) {
      if (
        inline.input.value !== (inline.r.comment || "") &&
        !confirm("Отменить правку комментария?")
      )
        return;
      inline = null;
    }
    const q = norm($("query").value).split(/\s+/).filter(Boolean);
    const conditions = Object.entries(filters).filter(([, f]) => f.value);
    $("advanced").textContent =
      "Фильтры" + (conditions.length ? " · " + conditions.length : "");
    const base = rows.filter(
      (r) =>
        conditions.every(([k, f]) =>
          refs.includes(k)
            ? f.value === "__empty"
              ? !r[k]
              : r[k] === f.value
            : norm(r[k]).includes(norm(f.value)),
        ) &&
        (!q.length || q.every((t) => r._search.includes(t))),
    );
    $("states").replaceChildren();
    for (const [k, title] of Object.entries({ "": "Все", ...statuses })) {
      const n = k
        ? base.filter((r) => r.action_type === k).length
        : base.length;
      const b = btn(title, () => {
        active = k;
        page = 1;
        render();
      });
      b.append(el("span", n));
      b.setAttribute("aria-pressed", String(active === k));
      $("states").append(b);
    }
    filtered = base.filter((r) => !active || r.action_type === active);
    const collator = new Intl.Collator("ru", {
      numeric: true,
      sensitivity: "base",
    });
    const v = (r) =>
      sort === "last_name"
        ? person(r)
        : sort === "action_type"
          ? status[r[sort]] || r[sort]
          : r[sort];
    filtered.sort(
      (a, b) =>
        direction * collator.compare(v(a) || "", v(b) || "") || a.id - b.id,
    );
    for (const [k, th] of Object.entries(headers))
      th.setAttribute(
        "aria-sort",
        k !== sort ? "none" : direction === 1 ? "ascending" : "descending",
      );
    const size = +$("limit").value,
      count = filtered.length,
      pages = Math.max(1, Math.ceil(count / size));
    page = Math.min(page, pages);
    const start = (page - 1) * size,
      body = $("grid").tBodies[0];
    body.replaceChildren(...filtered.slice(start, start + size).map(makeRow));
    if (!count) {
      const cell = el(
        "td",
        rows.length
          ? "По этим условиям гостей нет."
          : "В списке пока нет гостей.",
        "empty",
      );
      cell.colSpan = 8;
      body.insertRow().append(cell);
    }
    $("range").textContent =
      (count ? start + 1 : 0) +
      "–" +
      Math.min(count, start + size) +
      " из " +
      count;
    const pager = $("pager");
    pager.replaceChildren();
    function go(i) {
      page = i;
      render();
      const sc = $("grid").closest(".g-scroll");
      sc.scrollTop = 0;
      if (innerWidth <= 950) sc.scrollIntoView({ block: "start" });
    }
    const prev = btn("‹", () => go(page - 1)),
      next = btn("›", () => go(page + 1));
    prev.disabled = page === 1;
    next.disabled = page === pages;
    prev.setAttribute("aria-label", "Предыдущая страница");
    next.setAttribute("aria-label", "Следующая страница");
    pager.append(prev);
    let last = 0;
    for (let i = 1; i <= pages; i++)
      if (i === 1 || i === pages || Math.abs(i - page) <= 1) {
        if (last && last < i - 1) pager.append(el("span", "…"));
        const b = btn(i, () => go(i));
        if (i === page) b.setAttribute("aria-current", "page");
        pager.append(b);
        last = i;
      }
    pager.append(next);
    $("csv").disabled = busy || !count;
    scroll.scrollTop = keep;
  }
  function index(r) {
    r._search = norm(keys.map((k) => r[k]).join(" "));
    return r;
  }
  async function load() {
    if (busy) return;
    waiting(true);
    notify("Загрузка…");
    try {
      const data = await json(cfg.source);
      rows = data.data.map(index);
      loaded = true;
      dictionaries();
      render();
      notify("");
    } catch (e) {
      notify(e.message, true);
    } finally {
      waiting(false);
      $("csv").disabled = !filtered.length;
    }
  }
  async function write(r, changes, remove = false) {
    if (busy) throw Error("Дождитесь завершения сохранения.");
    const before = Object.fromEntries(
      Object.keys(changes).map((k) => [k, r[k] || ""]),
    );
    waiting(true);
    notify("Сохранение…");
    card.inert = true;
    try {
      const res = await json(cfg.save, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": card.elements.csrfmiddlewaretoken.value,
        },
        body: JSON.stringify({
          id: r.id,
          contact_id: r.contact_id,
          before,
          changes,
          remove,
          new_person: !r.id && $("new-person").checked,
        }),
      });
      if (!res.success) throw Error("Не удалось сохранить.");
      if (remove) rows = rows.filter((x) => x.id !== r.id);
      else {
        const updated = res.row;
        if (!r.id) rows.push(index(updated));
        for (const x of rows)
          if (x.contact_id === updated.contact_id) {
            for (const k of identity) x[k] = updated[k];
            if (x.id === updated.id) Object.assign(x, updated);
            index(x);
          }
      }
      if (remove || !r.id || identity.some((k) => k in changes)) dictionaries();
      notify(
        remove ? "Запись удалена" : !r.id ? "Гость добавлен" : "Сохранено",
      );
    } catch (e) {
      notify(e.message, true);
      throw e;
    } finally {
      card.inert = false;
      waiting(false);
    }
  }
  root.addEventListener(
    "click",
    (e) => {
      if (
        (inline && !inline.input.closest("td").contains(e.target)) ||
        (busy && loaded && !editor.open)
      ) {
        e.preventDefault();
        e.stopPropagation();
        if (inline) {
          notify("Сохраните комментарий или нажмите «Отмена».");
          inline.input.focus();
        }
      }
    },
    true,
  );
  root.addEventListener("focusin", (e) => {
    if (inline && !inline.input.closest("td").contains(e.target) && !busy)
      inline.input.focus();
  });
  function editComment(td, r) {
    if (busy || inline) return;
    const input = el("textarea");
    input.value = r.comment || "";
    input.setAttribute("aria-label", "Комментарий");
    inline = { input, r };
    const cancel = () => {
      inline = null;
      render();
    };
    const save = async () => {
      if (input.value === (r.comment || "")) return cancel();
      input.disabled = true;
      ok.disabled = no.disabled = true;
      try {
        await write(r, { comment: input.value });
        inline = null;
        render();
      } catch {
        input.disabled = false;
        ok.disabled = no.disabled = false;
        input.focus();
      }
    };
    const ok = btn("Сохранить", save, "primary"),
      no = btn("Отмена", cancel);
    td.replaceChildren(input, ok, no);
    input.focus();
    input.onkeydown = (e) => {
      if (e.key === "Escape") cancel();
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save();
    };
  }
  let baseline = "",
    pick = 0;
  function snapshot() {
    return JSON.stringify(keys.map((k) => fields[k].value));
  }
  function fill(r) {
    current = r;
    for (const k of keys) {
      if (k === "action_type")
        selectStatus(fields[k], r[k] || (r.id ? "" : "announced"));
      else fields[k].value = r[k] || "";
      fields[k].disabled = r.id
        ? !canEdit || (identity.includes(k) && cfg.contact !== "1")
        : !!r.contact_id && identity.includes(k);
    }
    $("unlink").hidden = !!r.id || !r.contact_id;
    $("distinct").hidden = !!r.contact_id;
    $("new-person").checked = false;
    $("scope-hint").textContent = r.id
      ? "Изменения этих полей будут видны во всех мероприятиях."
      : r.contact_id
        ? "Используется существующая карточка без изменений."
        : "Будет создан новый человек. Чтобы использовать существующего, найдите его выше.";
    $("profile").hidden = !r.contact_id;
    if (r.contact_id) $("profile").href = link(r);
    $("failure").textContent = "";
    $("matches").replaceChildren();
    $("person").readOnly = !!r.contact_id;
    baseline = snapshot();
  }
  function open(r) {
    if (busy || inline) return;
    pick++;
    $("lookup-person").hidden = !!r.id;
    $("person").value = "";
    $("remove").hidden = !r.id || cfg.delete !== "1";
    $("commit").hidden = !!r.id && !canEdit;
    card.querySelector("h2").textContent = r.id
      ? "Гость мероприятия"
      : "Добавить гостя";
    fill(r);
    editor.showModal();
    card.querySelector(".sheet-body").scrollTop = 0;
    if (!r.id) $("person").focus();
    else if (canEdit) fields.action_type.focus();
  }
  function close() {
    if (
      !busy &&
      (baseline === snapshot() || confirm("Закрыть без сохранения изменений?"))
    ) {
      pick++;
      editor.close();
    }
  }
  $("close").onclick = $("dismiss-card").onclick = close;
  editor.oncancel = (e) => {
    e.preventDefault();
    close();
  };
  $("unlink").onclick = () => {
    $("person").value = "";
    fill({
      action_type: fields.action_type.value,
      comment: fields.comment.value,
    });
    fields.last_name.focus();
  };
  $("person").oninput = debounce(async () => {
    if (current?.contact_id) return;
    const query = $("person").value.trim(),
      id = ++pick;
    $("matches").replaceChildren();
    if (query.length < 2) return;
    try {
      const data = await json(
        api + "search-contacts/?term=" + encodeURIComponent(query),
      );
      if (id !== pick || $("person").value.trim() !== query || !editor.open)
        return;
      for (const m of data.results)
        $("matches").append(
          btn(m.name, () => {
            if (
              !current.contact_id &&
              identity.some((k) => fields[k].value) &&
              !confirm("Заменить введённые данные выбранным контактом?")
            )
              return;
            fill({
              ...m.contact,
              id: null,
              contact_id: m.id,
              action_type: fields.action_type.value,
              comment: fields.comment.value,
            });
            $("person").value = m.name;
          }),
        );
      if (!data.results.length)
        $("matches").textContent =
          "Совпадений нет. Заполните данные нового человека ниже.";
    } catch (e) {
      $("failure").textContent = e.message;
    }
  });
  card.onsubmit = async (e) => {
    e.preventDefault();
    if (busy || (current.id && !canEdit)) return;
    const changes = {};
    const original = JSON.parse(baseline);
    for (const [index, k] of keys.entries())
      if (
        !fields[k].disabled &&
        (!current.id || fields[k].value !== original[index])
      )
        changes[k] = fields[k].value;
    if (!current.id && !current.contact_id && !fields.last_name.value.trim()) {
      fields.last_name.focus();
      return;
    }
    if (current.id && !Object.keys(changes).length) {
      editor.close();
      return;
    }
    if (
      current.id &&
      Object.keys(changes).some((k) => identity.includes(k)) &&
      !confirm("Обновить общую карточку человека во всех мероприятиях?")
    )
      return;
    try {
      await write(current, changes);
      editor.close();
      render();
    } catch (e) {
      $("failure").textContent = e.message;
    }
  };
  $("remove").onclick = async () => {
    if (
      !current.id ||
      busy ||
      !confirm(
        "Убрать из списка мероприятия: " +
          person(current) +
          "? Карточка человека сохранится.",
      )
    )
      return;
    try {
      await write(current, {}, true);
      editor.close();
      render();
    } catch (e) {
      $("failure").textContent = e.message;
    }
  };
  if ($("new")) $("new").onclick = () => open({});
  $("advanced").onclick = () => {
    $("selectors").hidden = !$("selectors").hidden;
    $("advanced").setAttribute("aria-expanded", String(!$("selectors").hidden));
  };
  $("query").oninput = () => {
    page = 1;
    render();
  };
  $("limit").onchange = () => {
    page = 1;
    render();
  };
  $("reset").onclick = () => {
    active = "";
    $("query").value = "";
    for (const f of Object.values(filters)) f.value = "";
    page = 1;
    render();
  };
  $("refresh").onclick = load;
  $("csv").onclick = () => {
    function quote(x) {
      let s = String(x ?? "");
      if (/^[\s]*[=+@-]/.test(s)) s = "'" + s;
      return '"' + s.replaceAll('"', '""') + '"';
    }
    const csv = [
      keys.map((k) => labels[k]),
      ...filtered.map((r) =>
        keys.map((k) => (k === "action_type" ? status[r[k]] || r[k] : r[k])),
      ),
    ]
      .map((line) => line.map(quote).join(";"))
      .join("\r\n");
    const url = URL.createObjectURL(
      new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" }),
    );
    const a = el("a");
    a.href = url;
    a.download = "guests-" + cfg.event + ".csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  window.addEventListener("beforeunload", (e) => {
    if (
      (busy && loaded) ||
      (editor.open && baseline !== snapshot()) ||
      (inline && inline.input.value !== inline.r.comment)
    ) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  load();
})();
