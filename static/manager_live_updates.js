(() => {
  const leadsTable = document.querySelector("[data-manager-leads]");
  const leadsControls = document.querySelector("[data-manager-leads-controls]");
  const openLeadsButton = document.querySelector("[data-open-all-leads]");
  const collapseLeadsButton = document.querySelector("[data-collapse-leads]");
  function updateLeadControls() {
    if (!leadsTable || !leadsControls) return;
    const mobileView = window.matchMedia("(max-width: 700px)").matches;
    const limit = mobileView ? 2 : 5;
    const hasMoreThanLimit = leadsTable.querySelectorAll("tr[data-lead-id]").length > limit;
    const expanded = leadsTable.classList.contains("manager-leads-expanded");
    leadsControls.hidden = !hasMoreThanLimit;
    if (openLeadsButton) {
      openLeadsButton.hidden = !hasMoreThanLimit || expanded;
      openLeadsButton.textContent = mobileView ? "Развернуть заявки" : "Открыть все заявки";
    }
    if (collapseLeadsButton) collapseLeadsButton.hidden = !hasMoreThanLimit || !expanded;
  }
  openLeadsButton?.addEventListener("click", () => {
    leadsTable?.classList.replace("manager-leads-collapsed", "manager-leads-expanded");
    updateLeadControls();
  });
  collapseLeadsButton?.addEventListener("click", () => {
    leadsTable?.classList.replace("manager-leads-expanded", "manager-leads-collapsed");
    updateLeadControls();
  });
  updateLeadControls();
  window.addEventListener("resize", updateLeadControls);

  const grid = document.querySelector("[data-telegram-live]");
  if (!grid) return;

  const status = document.querySelector("[data-live-status]");
  let cursor = Number.parseInt(grid.dataset.cursor || "0", 10) || 0;
  let inFlight = false;

  function scrollMessagesToBottom(root = grid) {
    root.querySelectorAll(".messages").forEach((messages) => {
      messages.scrollTop = messages.scrollHeight;
      messages.querySelectorAll("img").forEach((image) => {
        if (!image.complete) image.addEventListener("load", () => { messages.scrollTop = messages.scrollHeight; }, { once: true });
      });
    });
  }

  scrollMessagesToBottom();
  requestAnimationFrame(() => scrollMessagesToBottom());

  function replaceConversation(update) {
    const template = document.createElement("template");
    template.innerHTML = update.html.trim();
    const fresh = template.content.firstElementChild;
    if (!fresh) return;

    const current = grid.querySelector(`[data-conversation-id="${update.id}"]`);
    if (!current) {
      grid.querySelector(".empty-state")?.remove();
      const previousScrollY = window.scrollY;
      grid.prepend(fresh);
      window.scrollTo(0, previousScrollY);
      fresh.classList.add("is-new-message");
      return;
    }

    const oldMessages = current.querySelector(".messages");
    const newMessages = fresh.querySelector(".messages");
    const oldInput = current.querySelector(".reply-form input[name='text']");
    const newInput = fresh.querySelector(".reply-form input[name='text']");
    const oldPhotoInput = current.querySelector(".reply-form input[name='photo']");
    const newPhotoInput = fresh.querySelector(".reply-form input[name='photo']");
    const selectedPhoto = oldPhotoInput?.files?.[0];
    const shouldRestoreFocus = oldInput && document.activeElement === oldInput;
    const selectionStart = oldInput?.selectionStart;
    const selectionEnd = oldInput?.selectionEnd;

    if (oldInput && newInput) newInput.value = update.clearReply ? "" : oldInput.value;
    if (selectedPhoto && !update.clearReply && newPhotoInput) {
      const transfer = new DataTransfer();
      transfer.items.add(selectedPhoto);
      newPhotoInput.files = transfer.files;
    }
    current.replaceWith(fresh);
    if (selectedPhoto && !update.clearReply) {
      fresh.querySelector(".photo-selected-indicator")?.removeAttribute("hidden");
    }
    if (newMessages) scrollMessagesToBottom(fresh);
    if (shouldRestoreFocus && newInput) {
      newInput.focus({ preventScroll: true });
      if (selectionStart !== null && selectionEnd !== null) newInput.setSelectionRange(selectionStart, selectionEnd);
    }
    fresh.classList.add("is-new-message");
    window.setTimeout(() => fresh.classList.remove("is-new-message"), 1800);
  }

  async function poll() {
    if (!inFlight && !document.hidden) {
      inFlight = true;
      try {
        const url = new URL(grid.dataset.updatesUrl, window.location.origin);
        url.searchParams.set("after", String(cursor));
        const response = await fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" });
        if (!response.ok) throw new Error("poll_failed");
        const payload = await response.json();
        for (const conversation of payload.conversations || []) replaceConversation(conversation);
        cursor = Math.max(cursor, Number.parseInt(payload.cursor || cursor, 10) || cursor);
        grid.dataset.cursor = String(cursor);
        if (status) {
          status.textContent = "Автообновление включено · " + new Date().toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
          status.classList.remove("is-offline");
        }
      } catch (_error) {
        if (status) {
          status.textContent = "Нет связи с обновлениями · повторяем подключение";
          status.classList.add("is-offline");
        }
      } finally {
        inFlight = false;
      }
    }
    window.setTimeout(poll, 3000);
  }

  grid.addEventListener("submit", async (event) => {
    const form = event.target.closest(".reply-form");
    if (!form) return;
    event.preventDefault();
    const button = form.querySelector("button[type='submit'], button:not([type])");
    if (button) {
      button.disabled = true;
      button.textContent = "Отправляем…";
    }
    if (status) status.textContent = "Отправляем сообщение…";

    try {
      const response = await fetch(form.action, {
        method: "POST",
        body: new FormData(form),
        headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
        credentials: "same-origin",
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "send_failed");
      replaceConversation({ id: payload.id, html: payload.html, clearReply: payload.ok });
      if (status) {
        status.textContent = payload.ok ? "Сообщение отправлено" : "Не удалось отправить · ошибка показана в диалоге";
        status.classList.toggle("is-offline", !payload.ok);
      }
    } catch (_error) {
      if (status) {
        status.textContent = "Не удалось отправить · текст сохранён в поле ответа";
        status.classList.add("is-offline");
      }
      if (button) {
        button.disabled = false;
        button.textContent = "Отправить";
      }
    }
  });

  grid.addEventListener("change", (event) => {
    const photoInput = event.target.closest(".reply-form input[name='photo']");
    if (!photoInput) return;
    const indicator = photoInput.closest(".photo-picker")?.querySelector(".photo-selected-indicator");
    const clearButton = photoInput.closest(".photo-picker")?.querySelector("[data-clear-photo]");
    const selected = Boolean(photoInput.files?.length);
    if (indicator) indicator.hidden = !selected;
    if (clearButton) clearButton.hidden = !selected;
  });

  grid.addEventListener("click", async (event) => {
    const clearButton = event.target.closest("[data-clear-photo]");
    if (clearButton) {
      event.preventDefault();
      const picker = clearButton.closest(".photo-picker");
      const photoInput = picker?.querySelector("input[name='photo']");
      if (photoInput) photoInput.value = "";
      picker?.querySelector(".photo-selected-indicator")?.setAttribute("hidden", "");
      clearButton.hidden = true;
      return;
    }
    const button = event.target.closest("[data-copy-link]");
    if (!button) return;
    try {
      await navigator.clipboard.writeText(button.dataset.copyLink);
      const oldText = button.textContent;
      button.textContent = "Ссылка скопирована";
      window.setTimeout(() => { button.textContent = oldText; }, 1800);
    } catch (_error) {
      window.prompt("Скопируйте ссылку подключения клиента:", button.dataset.copyLink);
    }
  });

  poll();
})();
