document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form[data-contact-choice]").forEach((form) => {
    const radios = form.querySelectorAll('input[name="contact_method"]');
    const phone = form.querySelector('[name="phone"]');
    const telegram = form.querySelector('[name="telegram_username"]');
    if (!radios.length || !phone || !telegram) return;

    const addInlineError = (input, className) => {
      const error = document.createElement("span");
      error.className = className;
      error.hidden = true;
      error.setAttribute("aria-live", "polite");
      input.closest("p")?.append(error);
      return error;
    };
    const name = form.querySelector('[name="name"]');
    const email = form.querySelector('[name="email"]');
    const nameError = name && addInlineError(name, "contact-validation-error");
    const emailError = email && addInlineError(email, "contact-validation-error");
    const telegramError = addInlineError(telegram, "contact-validation-error");

    const setError = (input, node, message) => {
      input.setCustomValidity(message);
      input.setAttribute("aria-invalid", message ? "true" : "false");
      node.textContent = message;
      node.hidden = !message;
    };
    const namePattern = /^[A-Za-zА-Яа-яЁё ]*$/;
    const validateName = () => {
      const valid = namePattern.test(name.value) && /[A-Za-zА-Яа-яЁё]/.test(name.value.trim());
      setError(name, nameError, name.value.trim() && !valid
        ? "Имя может содержать только русские и английские буквы и пробелы."
        : "");
    };
    if (name) {
      name.addEventListener("beforeinput", (event) => {
        if (event.data && !/^[A-Za-zА-Яа-яЁё ]+$/.test(event.data)) event.preventDefault();
      });
      name.addEventListener("input", () => {
        const oldValue = name.value;
        const oldPosition = name.selectionStart ?? oldValue.length;
        name.value = oldValue.replace(/[^A-Za-zА-Яа-яЁё ]/g, "");
        const position = Math.max(0, Math.min(name.value.length, oldPosition + name.value.length - oldValue.length));
        name.setSelectionRange(position, position);
        validateName();
      });
      name.addEventListener("blur", validateName);
    }
    const validateEmail = () => {
      const value = email.value.trim();
      const invalid = value && (email.validity.typeMismatch || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value));
      setError(email, emailError, invalid ? "Введите корректный email, например name@example.com." : "");
    };
    if (email) {
      email.addEventListener("input", validateEmail);
      email.addEventListener("blur", validateEmail);
    }

    const phoneRow = phone.closest("p");
    const telegramRow = telegram.closest("p");
    const phoneError = document.createElement("span");
    phoneError.className = "phone-validation-error";
    phoneError.hidden = true;
    phoneError.setAttribute("aria-live", "polite");
    phoneRow?.append(phoneError);
    const normalizePhone = (value) => {
      let normalized = value.replace(/[^\d+().\s-]/g, "");
      const startsWithPlus = normalized.trimStart().startsWith("+");
      const digits = normalized.replace(/\D/g, "");
      if (!startsWithPlus && digits) {
        normalized = digits.startsWith("8") && digits.length <= 11
          ? "+7" + digits.slice(1)
          : "+" + normalized.trimStart();
      } else if (startsWithPlus) {
        normalized = "+" + normalized.trimStart().slice(1).replace(/\+/g, "");
      }
      return normalized;
    };
    const validatePhone = () => {
      const compact = phone.value.replace(/[\s().-]/g, "");
      let error = "";
      if (compact && !/^\+375\d{9}$/.test(compact) && !/^\+7[3-9]\d{9}$/.test(compact)) {
        if (!/^\+/.test(compact)) {
          error = "Номер должен начинаться с кода страны: +375 для Беларуси или +7 для России.";
        } else if (compact.startsWith("+375")) {
          error = "Для Беларуси после +375 должно быть 9 цифр.";
        } else if (compact.startsWith("+7")) {
          error = "Для России после +7 должно быть 10 цифр; первая цифра — от 3 до 9.";
        } else {
          error = "Поддерживаются коды Беларуси +375 и России +7.";
        }
      }
      phone.setCustomValidity(error);
      phone.setAttribute("aria-invalid", error ? "true" : "false");
      phoneError.textContent = error;
      phoneError.hidden = !error;
    };
    const normalizeTelegram = (value) => {
      let username = value.replace(/[^A-Za-z0-9_@]/g, "").replace(/@/g, "");
      return username ? `@${username}` : "";
    };
    const validateTelegram = () => {
      if (telegram.disabled || !telegram.value) {
        setError(telegram, telegramError, "");
        return;
      }
      const username = telegram.value.slice(1);
      const valid = /^[A-Za-z][A-Za-z0-9_]{4,31}$/.test(username);
      setError(telegram, telegramError, valid ? "" : "Username должен содержать 5–32 символа: латинские буквы, цифры и _; первый символ — буква.");
    };
    telegram.addEventListener("beforeinput", (event) => {
      if (event.data && /[^A-Za-z0-9_@]/.test(event.data)) event.preventDefault();
    });
    telegram.addEventListener("input", () => {
      const oldValue = telegram.value;
      const oldPosition = telegram.selectionStart ?? oldValue.length;
      telegram.value = normalizeTelegram(oldValue);
      const position = Math.max(1, Math.min(telegram.value.length, oldPosition + telegram.value.length - oldValue.length));
      telegram.setSelectionRange(position, position);
      validateTelegram();
    });
    telegram.addEventListener("blur", validateTelegram);
    phone.addEventListener("beforeinput", (event) => {
      if (event.data && /[^\d+().\s-]/.test(event.data)) event.preventDefault();
    });
    phone.addEventListener("input", () => {
      const oldValue = phone.value;
      const oldPosition = phone.selectionStart ?? oldValue.length;
      phone.value = normalizePhone(oldValue);
      const position = Math.max(0, Math.min(phone.value.length, oldPosition + phone.value.length - oldValue.length));
      phone.setSelectionRange(position, position);
      validatePhone();
    });
    phone.addEventListener("blur", validatePhone);
    const update = () => {
      const method = form.querySelector('input[name="contact_method"]:checked')?.value || "phone";
      const useTelegram = method === "telegram";
      if (phoneRow) phoneRow.hidden = useTelegram;
      if (telegramRow) telegramRow.hidden = !useTelegram;
      phone.disabled = useTelegram;
      phone.required = !useTelegram;
      if (useTelegram) {
        phone.setCustomValidity("");
        phoneError.hidden = true;
      } else {
        validatePhone();
      }
      telegram.disabled = !useTelegram;
      telegram.required = useTelegram;
      validateTelegram();
    };

    radios.forEach((radio) => radio.addEventListener("change", update));
    update();
  });
});
