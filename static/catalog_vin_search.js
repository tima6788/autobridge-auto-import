document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form[data-vin-search]").forEach((form) => {
    const input = form.querySelector('[name="q"]');
    const error = form.querySelector("#vin-search-error");
    if (!input || !error) return;

    const validate = () => {
      const value = input.value;
      const valid = !value || /^[A-HJ-NPR-Z0-9]{17}$/.test(value);
      const message = valid ? "" : "Введите VIN из 17 символов. Буквы I, O и Q не используются.";
      input.setCustomValidity(message);
      input.setAttribute("aria-invalid", message ? "true" : "false");
      error.textContent = message;
    };

    input.addEventListener("input", () => {
      const position = input.selectionStart ?? input.value.length;
      input.value = input.value.toUpperCase().replace(/[^A-HJ-NPR-Z0-9]/g, "").slice(0, 17);
      const nextPosition = Math.min(input.value.length, position);
      input.setSelectionRange(nextPosition, nextPosition);
      validate();
    });
    input.addEventListener("blur", validate);
    validate();
  });
});
