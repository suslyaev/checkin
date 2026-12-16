(() => {
  const table = document.querySelector(
    ".field-audit_log_table .readonly table",
  );
  if (!table) return;
  table.setAttribute("aria-label", "История изменения статуса");
  const titles = [...table.tHead.rows[0].cells];
  titles.forEach((th) => (th.scope = "col"));
  titles[0].textContent = "Дата и время";
  const tones = {
    Заявлен: "base",
    Приглашён: "invite",
    Зарегистрирован: "confirmed",
    Отменён: "cancel",
    Зачекинен: "arrived",
    Посетил: "arrived",
  };
  for (const row of table.tBodies[0].rows) {
    const cells = row.cells;
    if (cells.length !== 4) continue;
    const date = cells[0].textContent.trim().split(/\s+/);
    if (date.length === 2) {
      const time = document.createElement("span");
      time.textContent = date[1];
      cells[0].replaceChildren(date[0] + " ", time);
    }
    for (const i of [2, 3]) {
      const label = cells[i].textContent.trim();
      const badge = document.createElement("span");
      badge.className = "log-status";
      badge.dataset.tone = tones[label] || "base";
      badge.textContent = label || "—";
      cells[i].replaceChildren(badge);
      cells[i].dataset.label = titles[i].textContent.trim();
    }
  }
})();
