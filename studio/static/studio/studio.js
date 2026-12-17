(() => {
  const $ = (s) => document.querySelector(s),
    all = (s) => [...document.querySelectorAll(s)];
  const menu = $("#launcher"),
    find = $("#locate");
  if (menu) {
    const open = () => {
      menu.showModal();
      find.focus();
      find.select();
    };
    $("#sections").onclick = open;
    $("#dismiss").onclick = () => menu.close();
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.code === "KeyK") {
        e.preventDefault();
        open();
      }
    });
    find.oninput = () => {
      for (const a of all(".dest a"))
        a.hidden = !a.textContent
          .toLowerCase()
          .includes(find.value.toLowerCase().trim());
      for (const section of all("#launcher section"))
        section.hidden = !section.querySelector("a:not([hidden])");
    };
    find.onkeydown = (e) => {
      if (e.key === "Enter") $(".dest a:not([hidden])")?.click();
    };
    for (const a of all(".sbar nav a"))
      if (
        location.pathname === a.pathname ||
        (a.pathname != "/studio/" && location.pathname.startsWith(a.pathname))
      )
        a.setAttribute("aria-current", "page");
  }
  if ($("#agenda")) {
    let seq = 0,
      timer;
    async function load(url, push = true, typing = false) {
      const id = ++seq;
      $("#agenda").setAttribute("aria-busy", "true");
      try {
        const res = await fetch(url);
        if (!res.ok) throw Error();
        const doc = new DOMParser().parseFromString(
          await res.text(),
          "text/html",
        );
        if (id !== seq) return;
        if (!doc.querySelector("#agenda")) return location.assign(url);
        $("#agenda").replaceWith(doc.querySelector("#agenda"));
        if (!typing) $("#scope").replaceWith(doc.querySelector("#scope"));
        else
          for (const a of all("#scope a")) {
            const u = new URL(a.href);
            u.searchParams.set("q", $("#scope input[type=search]").value);
            a.href = u;
          }
        if (push) history.pushState({}, "", url);
        else history.replaceState({}, "", url);
        if (!typing) $("#agenda").scrollIntoView({ block: "nearest" });
      } catch {
        if (id === seq) location.assign(url);
      }
    }
    const search = () =>
      load("?" + new URLSearchParams(new FormData($("#scope"))), false, true);
    document.addEventListener("input", (e) => {
      if (e.target.matches("#scope input[type=search]")) {
        clearTimeout(timer);
        seq++;
        timer = setTimeout(search, 320);
      }
    });
    document.addEventListener("submit", (e) => {
      if (e.target.id === "scope") {
        e.preventDefault();
        clearTimeout(timer);
        search();
      }
    });
    document.addEventListener("click", (e) => {
      const a = e.target.closest("[data-load]");
      if (a && !e.metaKey && !e.ctrlKey) {
        e.preventDefault();
        clearTimeout(timer);
        load(a.href);
        return;
      }
      const b = e.target.closest(".show");
      if (!b) return;
      for (const x of all(".show"))
        x.setAttribute("aria-expanded", String(x === b));
      const card = document.getElementById(b.getAttribute("aria-controls"));
      for (const x of all(".previews article")) x.hidden = x !== card;
      if (matchMedia("(max-width:760px)").matches)
        card.scrollIntoView({ block: "nearest" });
    });
    window.onpopstate = () => {
      clearTimeout(timer);
      load(location.href, false);
    };
  }
  for (const form of all(".check"))
    form.onclick = async (e) => {
      const b = e.target.closest("[data-post]");
      if (!b) return;
      const buttons = [...form.querySelectorAll("button")];
      buttons.forEach((x) => (x.disabled = true));
      try {
        const res = await fetch(b.dataset.post, {
          method: "POST",
          headers: {
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRFToken": form.elements.csrfmiddlewaretoken.value,
          },
        });
        if (!res.ok || (await res.json()).status !== "success") throw Error();
        location.reload();
      } catch {
        buttons.forEach((x) => (x.disabled = false));
        form.querySelector("output").textContent =
          "Не удалось обновить статус. Проверьте список.";
      }
    };
  const filter = $("#changelist-filter"),
    ft = $("#filtering");
  if (filter && ft) {
    const toggle = (on) => {
      filter.hidden = !on;
      ft.setAttribute("aria-expanded", String(on));
      $("#changelist").classList.toggle("filtered", on);
    };
    toggle(!!$("#changelist-filter-clear") && innerWidth > 960);
    ft.onclick = () => toggle(filter.hidden);
  }
  const table = $("#result_list"),
    view = $("#view");
  if (table && view) {
    const labels = [...table.tHead.rows[0].cells].map((c) =>
      (c.querySelector(".text") || c).textContent.trim(),
    );
    for (const row of table.tBodies[0].rows)
      for (const cell of row.cells)
        cell.dataset.label = labels[cell.cellIndex] || "";
    const compactRows = [];
    const clean = (s) => s?.replace(/\s+/g, " ").trim() || "";
    for (const row of table.tBodies[0].rows) {
      const th = row.querySelector("th"),
        link = th?.querySelector("a[href]");
      if (
        !link ||
        row.cells.length < 4 ||
        row.querySelector(".errorlist") ||
        row.querySelector(".field-merge_link")
      )
        continue;
      const field = (name) => row.querySelector(".field-" + name);
      const value = (name) => {
        const cell = field(name);
        if (!cell) return "";
        const input = cell.querySelector(
          "select,input:not([type=hidden]),textarea",
        );
        const raw =
          input?.tagName === "SELECT"
            ? input.value
              ? input.selectedOptions[0]?.text
              : ""
            : input
              ? input.value
              : cell.textContent;
        const text = clean(raw);
        return /^[-—]+$/.test(text) ? "" : text;
      };
      const person = !!field("get_fio"),
        action = !!field("get_buttons_action"),
        event = !!field("date_start"),
        dictionary = !!field("id") && !!field("name"),
        account = !!field("phone");
      if (!person && !event && !action && !dictionary && !account) continue;
      const summary = document.createElement("td");
      summary.className = "brief";
      const icon = document.createElement("span");
      icon.className = "avatar";
      icon.setAttribute("aria-hidden", "true");
      const text = document.createElement("div");
      text.className = "identity";
      const name = document.createElement("a");
      name.href = link.href;
      name.onclick = (e) => {
        if (!e.metaKey && !e.ctrlKey && !e.shiftKey) {
          e.preventDefault();
          link.click();
        }
      };
      const sub = document.createElement("span"),
        more = document.createElement("button");
      more.type = "button";
      more.className = "reveal";
      const photo = row.querySelector(
        ".field-photo_preview img,.field-photo_contact img",
      );
      if (photo) {
        const img = new Image();
        img.alt = "";
        img.loading = "lazy";
        img.src = photo.src;
        img.onerror = () => img.remove();
        icon.append(img);
      }
      text.append(name, sub);
      summary.append(icon, text, more);
      row.append(summary);
      row.classList.add("condensed");
      if (action) row.classList.add("with-status");
      const join = (parts) => parts.filter(Boolean).join(" · ");
      const update = () => {
        let label = clean(link.textContent),
          note = "";
        if (person)
          note =
            join([value("company"), value("category"), value("type_guest")]) ||
            value("producer");
        if (action) note = value("event");
        if (event)
          note = join([
            value("date_start"),
            "На месте: " + value("checkins_count"),
            "Согласовано: " + value("registered_count"),
          ]);
        if (dictionary) {
          label = value("name") || label;
          note = join([
            field("contacts_count_link")
              ? "Контактов: " + value("contacts_count_link")
              : "",
            value("comment"),
          ]);
        }
        if (account) {
          note = join([label, value("get_group")]);
          label =
            [value("last_name"), value("first_name")]
              .filter(Boolean)
              .join(" ") || label;
        }
        name.textContent = label;
        name.title = label;
        sub.textContent = note;
        sub.title = note;
        const initials = label
          .split(/\s+/)
          .slice(0, 2)
          .map((w) => w[0])
          .join("")
          .toUpperCase();
        icon.firstChild?.nodeType === 3 && icon.firstChild.remove();
        icon.prepend(document.createTextNode(event ? "◷" : initials));
        const color = value("color");
        if (dictionary && /^#[a-f0-9]{6}$/i.test(color)) {
          icon.style.background = color;
          icon.textContent = "";
        }
      };
      const set = (open) => {
        row.classList.toggle("unfolded", open);
        more.setAttribute("aria-expanded", String(open));
        more.textContent = open ? "Свернуть" : "Подробнее";
        if (!open) update();
      };
      more.onclick = () => set(!row.classList.contains("unfolded"));
      row.addEventListener("input", update);
      row.addEventListener("change", update);
      row.addEventListener("invalid", () => set(true), true);
      row.addEventListener("keydown", (e) => {
        if (
          e.key === "Escape" &&
          row.classList.contains("unfolded") &&
          !document.querySelector(".select2-container--open")
        ) {
          set(false);
          more.focus();
        }
      });
      set(false);
      row.classList.remove("preview");
      compactRows.push({ row, set });
    }
    const expand = document.createElement("button");
    expand.type = "button";
    expand.textContent = "Развернуть все";
    expand.onclick = () => {
      const open = compactRows.some(
        (x) => !x.row.classList.contains("unfolded"),
      );
      for (const x of compactRows) x.set(open);
      expand.textContent = open ? "Свернуть все" : "Развернуть все";
    };
    if (compactRows.length) view.before(expand);
    function mode(cards) {
      expand.hidden = !cards;
      table.classList.toggle("cards", cards);
      view.textContent = cards ? "Таблица" : "Карточки";
      view.setAttribute("aria-label", "Показать: " + view.textContent);
    }
    mode(table.classList.contains("cards"));
    view.onclick = () => mode(!table.classList.contains("cards"));
  } else if (view) view.hidden = true;
  const form = $("#changelist-form");
  if (form) {
    const sync = () => {
      for (const a of all("#changelist-form .actions"))
        a.hidden = !form.querySelector(".action-select:checked");
    };
    form.addEventListener("click", () => queueMicrotask(sync));
    form.addEventListener("change", sync);
    sync();
    let dirty = false;
    const save = form.querySelector("[name=_save]");
    if (save) {
      const quick = document.createElement("button");
      quick.type = "button";
      quick.className = "quick-save";
      quick.textContent = "Сохранить изменения";
      quick.hidden = true;
      quick.onclick = () => save.click();
      document.querySelector(".board .chips")?.prepend(quick);
      // Select2 emits change during setup, even when the selection is identical.
      const value = (field) => {
        if (field.type === "checkbox" || field.type === "radio")
          return field.checked;
        if (field.multiple)
          return JSON.stringify(
            [...field.selectedOptions].map((o) => o.value).sort(),
          );
        return field.value;
      };
      const initial = new Map();
      for (const field of form.querySelectorAll(
        "#result_list :is(input, select, textarea)[name^='form-']",
      )) {
        if (field.type !== "hidden") initial.set(field, value(field));
      }
      const modified = new Set();
      const changed = ({ target }) => {
        if (!initial.has(target)) return;
        if (value(target) === initial.get(target)) modified.delete(target);
        else modified.add(target);
        dirty = modified.size > 0;
        quick.hidden = !dirty;
      };
      form.addEventListener("input", changed);
      form.addEventListener("change", changed);
      window.django?.jQuery?.(form).on("change", "select", changed);
    }
    form.addEventListener("submit", () => (dirty = false));
    window.addEventListener("beforeunload", (e) => {
      if (dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    });
  }
  for (const a of all('a[href^="/admin/"]'))
    a.pathname = "/studio" + a.pathname;
})();
(() => {
  const lookup = document.querySelector("#lookup");
  if (!lookup) return;
  let last = 0,
    timer;
  async function refresh(url) {
    const id = ++last;
    try {
      const response = await fetch(url);
      if (!response.ok) throw Error();
      const next = new DOMParser()
        .parseFromString(await response.text(), "text/html")
        .querySelector("#arrivals");
      if (id !== last) return;
      if (!next) throw Error();
      document.querySelector("#arrivals").replaceWith(next);
      history.replaceState({}, "", url);
    } catch {
      if (id === last) location.assign(url);
    }
  }
  function search() {
    refresh("?" + new URLSearchParams(new FormData(lookup)));
  }
  lookup.oninput = () => {
    last++;
    clearTimeout(timer);
    timer = setTimeout(search, 300);
  };
  lookup.onsubmit = (e) => {
    e.preventDefault();
    clearTimeout(timer);
    search();
  };
  document.addEventListener("submit", async (e) => {
    const f = e.target;
    if (!f.matches(".mark")) return;
    e.preventDefault();
    const b = e.submitter;
    if (!b || b.disabled) return;
    b.disabled = true;
    try {
      const r = await fetch("/studio/actions/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": f.elements.csrfmiddlewaretoken.value,
        },
        body: JSON.stringify({
          action_id: Number(f.elements.action_id.value),
          action_type: b.value,
        }),
      });
      if (!r.ok) throw Error();
      await refresh(location.href);
    } catch {
      f.querySelector("output").textContent =
        "Не удалось подтвердить результат. Обновите страницу.";
    }
  });
})();
