(() => {
  const copyButton = document.querySelector("[data-copy-recovery-link]");
  const linkInput = document.querySelector("[data-recovery-link]");
  const feedback = document.querySelector("[data-copy-feedback]");
  if (!copyButton || !linkInput) return;

  copyButton.addEventListener("click", async () => {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(linkInput.value);
      } else {
        linkInput.focus();
        linkInput.select();
        if (!document.execCommand("copy")) throw new Error("copy_failed");
        linkInput.setSelectionRange(0, 0);
      }
      if (feedback) feedback.textContent = "Ссылка скопирована.";
      copyButton.textContent = "Скопировано";
    } catch {
      if (feedback) feedback.textContent = "Не удалось скопировать. Выделите ссылку и скопируйте её вручную.";
      linkInput.focus();
      linkInput.select();
    }
  });
})();
