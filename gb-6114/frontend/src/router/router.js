const routes = ["overview", "cases", "runs", "evidence"];
const extras = ["shifts"];

export function activeRoute() {
  const [name, id] = (location.hash.slice(1) || "overview").split("/");
  if (extras.includes(name)) return {name, key: id ? decodeURIComponent(id) : null, id: null};
  return {name: routes.includes(name) ? name : "overview", id: /^\d+$/.test(id || "") ? Number(id) : null};
}

export function navigate(route) {
  location.hash = route;
}

export { routes, extras };
