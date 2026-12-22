// Keep the original line and audio identity even when several performers share a turn.
const key = name => name.trim().replace(/\s+/g, " ").toUpperCase();
export function makeRoles(data, config = {}) {
  const groups = new Map(Object.entries(config.groups || {}).map(([k,v]) => [key(k),v]));
  const aliases = new Map(Object.entries(config.labels || {}).map(([k,v]) => [key(k),v]));
  const names = new Map();
  const assignments = new Map();
  const present = new Map();
  const lines = data.lines.filter(l => l.kind === "dialogue");
  function parts(label) {
    if (aliases.has(key(label))) return aliases.get(key(label));
    if (groups.has(key(label))) return [label];
    return label.split(/\s*(?:,|&|\+|\.(?=\s))\s*|\s+AND\s+/i).filter(Boolean);
  }
  const girls = /^(?:THE |ALL (?:THE )?)?GIRLS$/;
  const boys = /^(?:THE |ALL (?:THE )?)?BOYS$/;
  const everyone = /^(?:ALL|EVERYONE|COMPANY|FULL CAST)(?: BUT (.+))?$/;
  const general = [];
  for (const line of lines) {
    const cast = new Set();
    assignments.set(line,cast);
    if (!present.has(line.scene_id)) present.set(line.scene_id,new Set());
    for (const part of parts(line.character)) {
      const group = key(part);
      const all = group.match(everyone);
      if (all) {
        general.push([line,all[1]]);
        continue;
      }
      const members = groups.get(group) ||
        (girls.test(group) ? ["FEMALE ENSEMBLE"] : boys.test(group) ? ["MALE ENSEMBLE"] : [part]);
      for (const member of members) {
        const name = key(member);
        if (!name) continue;
        names.set(name,member.trim());
        cast.add(name);
        present.get(line.scene_id).add(name);
      }
    }
  }
  for (const [line,except] of general) {
    const cast = assignments.get(line);
    const scene = present.get(line.scene_id);
    const participants = config.all === "show" ? names.keys() :
      config.all === "ensemble" ? [] : scene;
    for (const name of participants) if (name !== except) cast.add(name);
    for (const member of config.ensemble || []) {
      names.set(key(member),member);
      cast.add(key(member));
    }
    if (!cast.size) {
      names.set("ENSEMBLE","ENSEMBLE");
      cast.add("ENSEMBLE");
    }
  }
  return {
    names:[...names.values()].sort((a,b)=>a.localeCompare(b)),
    has:(line,role)=>Boolean(role && assignments.get(line)?.has(key(role))),
  };
}
export async function rolesFor(data) {
  const response = await fetch("/role-groups.json",{cache:"no-store"});
  if (response.status === 404) return makeRoles(data);
  if (!response.ok) throw Error("Could not load role assignments.");
  const config = (await response.json())[data.script.id];
  return makeRoles(data,config);
}
