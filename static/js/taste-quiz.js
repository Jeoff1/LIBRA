// The "Can't decide?" quiz: allow 1 to 3 genres, and show that it's working
// after "Find my book". The server checks the answers again.
document.querySelectorAll("form[data-taste-quiz]").forEach((form) => {
  const maxGenres = Number(form.dataset.maxGenres);
  const genres = [...form.querySelectorAll('input[name="genres"]')];
  const submit = form.querySelector('button[type="submit"]');
  const submitHtml = submit.innerHTML;
  const submitDisabled = submit.disabled; // the model isn't trained yet
  const error = document.createElement("div");
  error.className = "text-danger small mt-2";
  error.hidden = true;
  genres[0].closest("fieldset").append(error);

  const checkedCount = () => genres.filter((genre) => genre.checked).length;
  const update = () => {
    const full = checkedCount() >= maxGenres;
    genres.forEach((genre) => { genre.disabled = full && !genre.checked; });
    if (checkedCount()) error.hidden = true;
  };
  genres.forEach((genre) => genre.addEventListener("change", update));
  update();

  form.addEventListener("submit", (event) => {
    if (!checkedCount()) {
      event.preventDefault();
      error.innerHTML = '<i class="bi bi-exclamation-circle me-1"></i>Pick at least one genre.';
      error.hidden = false;
      error.closest("fieldset").scrollIntoView({ block: "nearest", behavior: "smooth" });
      return;
    }
    submit.disabled = true;
    submit.innerHTML = '<span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Finding books…';
  });

  // Coming back with the browser's Back button: make the button usable again.
  window.addEventListener("pageshow", () => {
    submit.disabled = submitDisabled;
    submit.innerHTML = submitHtml;
    update();
  });
});
