(() => {
  const form = document.querySelector("body.change-form #content-main > form");
  if (!form) return;
  const bar = form.querySelector(".submit-row");
  const tools = document.querySelector("#content-main > .object-tools");
  const title = document.querySelector("#content > h1");
  if (title) {
    const header = document.createElement("div"),
      label = document.createElement("div");
    header.className = "record-heading";
    title.before(header);
    header.append(label);
    const subtitle = title.nextElementSibling?.matches("h2")
      ? title.nextElementSibling
      : null;
    label.append(title);
    if (subtitle) label.append(subtitle);
    if (tools) header.append(tools);
  }
  for (const a of form.querySelectorAll(
    ".field-add_person_button .readonly a.button",
  ))
    a.textContent = "＋ Добавить участника";
  for (const a of form.querySelectorAll(
    ".field-get_buttons_action button[data-url]",
  )) {
    if (a.textContent.trim() === "Чекин") a.textContent = "Отметить приход";
    if (a.textContent.trim() === "Отменить чекин")
      a.textContent = "Отменить отметку";
  }
  if (!bar) return;
  const save = bar.querySelector('[name="_save"]');
  const extra = [
    ...bar.querySelectorAll(
      '[name="_continue"],[name="_saveasnew"],[name="_addanother"]',
    ),
  ];
  const del = bar.querySelector(".deletelink");
  if (del) del.textContent = "Удалить";
  bar.classList.add("record-bar");
  if (save && extra.length) {
    const options = document.createElement("details"),
      trigger = document.createElement("summary"),
      items = document.createElement("div");
    options.className = "record-options";
    trigger.textContent = "Ещё";
    trigger.setAttribute("aria-label", "Другие варианты сохранения");
    items.className = "record-choices";
    options.append(trigger, items);
    extra.sort(
      (a, b) => Number(b.name === "_continue") - Number(a.name === "_continue"),
    );
    for (const item of extra) {
      if (item.name === "_addanother") item.value = "Сохранить и добавить ещё";
      if (
        item.name === "_continue" &&
        item.value.toLowerCase().includes("редактир")
      )
        item.value = "Сохранить и продолжить";
      items.append(item);
    }
    bar.append(options);
    document.addEventListener("click", (e) => {
      if (!options.contains(e.target)) options.open = false;
    });
    options.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        options.open = false;
        trigger.focus();
      }
    });
    options.addEventListener("focusout", (e) => {
      if (e.relatedTarget && !options.contains(e.relatedTarget))
        options.open = false;
    });
  }
  if (save) {
    const note = document.createElement("span");
    note.className = "record-note";
    note.setAttribute("role", "status");
    bar.append(note);
    const initial = new WeakMap(),
      changed = new Set();
    const value = (el) =>
      el.type === "checkbox" || el.type === "radio"
        ? el.checked
        : el.multiple && el.options
          ? JSON.stringify([...el.selectedOptions].map((o) => o.value))
          : el.value;
    function start() {
      for (const el of form.elements) initial.set(el, value(el));
      function dirty(e) {
        const el = e.target;
        if (
          !el?.name ||
          ["hidden", "submit", "button"].includes(el.type) ||
          el.name.includes("__prefix__")
        )
          return;
        if (initial.get(el) === value(el)) changed.delete(el);
        else changed.add(el);
        for (const field of changed)
          if (!form.contains(field)) changed.delete(field);
        note.textContent = changed.size ? "Есть несохранённые изменения" : "";
      }
      form.addEventListener("change", dirty);
      form.addEventListener("input", dirty);
      window.django?.jQuery?.(form).on("change", "select", dirty);
    }
    if (document.readyState === "loading")
      document.addEventListener(
        "DOMContentLoaded",
        () => setTimeout(start, 0),
        { once: true },
      );
    else setTimeout(start, 0);
  }
})();
