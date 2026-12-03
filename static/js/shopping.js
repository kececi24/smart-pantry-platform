// Show only the units that fit the chosen ingredient. The server checks again.
const ingredient = document.querySelector("[data-ingredient]");
const unit = document.querySelector("[data-unit-select]");
if (ingredient && unit) {
  const sync = () => {
    const chosen = ingredient.selectedOptions[0];
    if (!chosen) return;
    for (const option of unit.options) {
      option.hidden = option.disabled = option.dataset.type !== chosen.dataset.type;
    }
    unit.value = chosen.dataset.unit;
  };
  ingredient.addEventListener("change", sync);
  sync();
}
