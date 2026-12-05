// Small helpers shared by every page.

// A select or switch with data-autosubmit applies its filter right away,
// so there's no need to press Search after changing the sort or genre.
document.querySelectorAll("[data-autosubmit]").forEach((field) => {
  field.addEventListener("change", () => field.form.requestSubmit());
});
