(() => {
  const board = document.querySelector(".board"),
    button = document.querySelector("#filtering"),
    panel = document.querySelector("#changelist-filter");
  const search = document.querySelector("#searchbar");
  if (search) {
    search.placeholder = document.body.classList.contains("model-contact")
      ? "ФИО или никнейм"
      : "Поиск по списку";
    search.setAttribute("aria-label", search.placeholder);
  }
  if (!board || !button || !panel) return;
  const fields = document.createElement("div");
  fields.className = "filter-fields";
  const head = document.createElement("div");
  head.className = "filter-top";
  const caption = document.createElement("strong");
  caption.textContent = "Фильтры";
  const reset = panel.querySelector("#changelist-filter-clear a");
  const close = document.createElement("button");
  close.type = "button";
  close.textContent = "Свернуть";
  close.className = "fold";
  head.append(caption);
  if (reset) {
    reset.textContent = "Сбросить все";
    head.append(reset);
  }
  head.append(close);
  let group;
  for (const child of [...panel.children]) {
    if (child.matches("h2,#changelist-filter-clear")) {
      child.remove();
      continue;
    }
    if (child.matches("h3,details") || !group) {
      group = document.createElement("section");
      fields.append(group);
    }
    group.append(child);
    if (child.matches("details")) group = null;
  }
  for (const details of fields.querySelectorAll("details[data-filter-title]")) {
    const links = [...details.querySelectorAll("li>a[href]")];
    if (!links.length || details.querySelector("input,select,button")) continue;
    const title = document.createElement("h3"),
      select = document.createElement("select");
    title.textContent = details.dataset.filterTitle;
    select.className = "simple-filter";
    for (const a of links) {
      const url = new URL(a.href);
      url.searchParams.delete("p");
      select.add(
        new Option(
          a.textContent.trim(),
          url.href,
          false,
          a.parentElement.classList.contains("selected"),
        ),
      );
    }
    select.onchange = () => location.assign(select.value);
    details.replaceWith(title, select);
  }
  panel.append(head, fields);
  board.after(panel);
  const key = "studio.filters." + location.pathname;
  const toggle = (on) => {
    panel.hidden = !on;
    button.setAttribute("aria-expanded", String(on));
    document.querySelector("#changelist").classList.remove("filtered");
  };
  toggle(
    sessionStorage.getItem(key) === "open" ||
      (!!reset && sessionStorage.getItem(key) !== "closed" && innerWidth > 850),
  );
  function set(on) {
    toggle(on);
    sessionStorage.setItem(key, on ? "open" : "closed");
    if (!on) button.focus();
  }
  button.onclick = () => set(panel.hidden);
  close.onclick = () => set(false);
  panel.addEventListener("keydown", (e) => {
    if (
      e.key === "Escape" &&
      !document.querySelector(".select2-container--open")
    )
      set(false);
  });
  for (const select of fields.querySelectorAll("select")) {
    const label =
      select.closest("section")?.querySelector("h3")?.textContent.trim() ||
      "Значение";
    select.setAttribute("aria-label", label);
    select.dataset.placeholder = "Выберите значение";
  }
})();
