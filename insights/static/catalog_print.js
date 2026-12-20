// The catalog page's one button: print (or save as PDF).
document.addEventListener("DOMContentLoaded", () => {
  const b = document.getElementById("catPrint");
  if (b) b.addEventListener("click", () => window.print());
});
