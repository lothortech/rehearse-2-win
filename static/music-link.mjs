export function musicLink(id) {
  const link = document.getElementById("musicLink");
  link.hidden = true;
  fetch("/private-music/catalog.json", {cache: "no-store"})
    .then(response => response.ok ? response.json() : {})
    .then(catalog => {
      if (document.getElementById("show").value !== id || !catalog[id]) return;
      link.href = "/music.html?script=" + encodeURIComponent(id);
      link.hidden = false;
    }).catch(() => {}); // Music is optional on script-only installations.
}
