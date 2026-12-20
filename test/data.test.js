import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const D = JSON.parse(readFileSync(new URL("../data/perfumes.json", import.meta.url)));
const LANGS = ["pt", "en"];
const bilingual = (o, where) => {
  for (const l of LANGS) assert.ok(typeof o?.[l] === "string" && o[l].length, `${where}: missing ${l}`);
};

test("ids are unique", () => {
  const ids = D.perfumes.map(p => p.id);
  assert.equal(new Set(ids).size, ids.length);
});

test("each view's defaults point at perfumes in that view", () => {
  const byId = new Map(D.perfumes.map(p => [p.id, p]));
  for (const aud of ["him", "her"]) {
    const d = D.defaults[aud];
    for (const id of [...d.selected, d.focus, d.compareA, d.compareB]) {
      const p = byId.get(id);
      assert.ok(p, `${aud}: unknown default ${id}`);
      assert.ok(p.for === aud || p.for === "both", `${aud}: default ${id} is for ${p.for}`);
    }
    assert.ok(d.selected.includes(d.focus));
  }
});

test("every perfume is for him, her or both, with voted lean counts", () => {
  for (const p of D.perfumes) {
    assert.ok(["him", "her", "both"].includes(p.for), `${p.id}: for ${p.for}`);
    assert.ok(p.voted.length === 3 && p.voted.every(n => Number.isInteger(n) && n >= 0), `${p.id}: voted ${p.voted}`);
    assert.ok(p.seasons.length === 4 && p.daypart.length === 2 && [...p.seasons, ...p.daypart].every(n => Number.isInteger(n) && n >= 0), `${p.id}: season votes`);
  }
});

test("every perfume has all dimensions, and named accords on a 0–10 scale", () => {
  for (const p of D.perfumes) {
    for (const d of D.dims.filter(d => !d.community)) {
      const v = p.dims[d.key];
      assert.ok(Number.isFinite(v) && v >= 0 && v <= 10, `${p.id}.dims.${d.key} = ${v}`);
    }
    for (const [k, v] of Object.entries(p.accords)) {
      assert.ok(D.accords[k], `${p.id}: unknown accord ${k}`);
      assert.ok(Number.isFinite(v) && v > 0 && v <= 10, `${p.id}.accords.${k} = ${v}`);
    }
    assert.equal(Math.max(...Object.values(p.accords)), 10, `${p.id}: strongest accord is not 10`);
    assert.deepEqual(Object.keys(p.dims).sort(), D.dims.filter(d => !d.community).map(d => d.key).sort(), `${p.id}: extra dims`);
  }
});

test("families, concentrations and notes resolve", () => {
  const concs = new Set(["EDC", "EDT", "EDP", "Parfum"]);
  for (const p of D.perfumes) {
    assert.ok(D.families[p.family], `${p.id}: unknown family ${p.family}`);
    if (p.group) for (const w of p.group.split(" ")) assert.ok(D.groupWords[w], `${p.id}: no name for group word ${w}`);
    assert.ok(p.conc === null || concs.has(p.conc), `${p.id}: unknown concentration ${p.conc}`);
    assert.ok(p.year === null || (Number.isInteger(p.year) && p.year > 1500 && p.year < 2100), `${p.id}: year`);
    const layers = p.flat ? ["flat"] : ["top", "heart", "base"];
    assert.ok(layers.some(l => p[l].length), `${p.id}: no notes`);
    for (const layer of layers) for (const n of p[layer]) assert.ok(D.notes[n], `${p.id}.${layer}: unknown note ${n}`);
  }
});

test("similar perfumes point at perfumes in the data, most net votes first", () => {
  const ids = new Set(D.perfumes.map(p => p.id));
  for (const p of D.perfumes) {
    let prev = Infinity;
    for (const [id, up, down] of p.similar) {
      assert.ok(ids.has(id) && id !== p.id, `${p.id}: similar ${id}`);
      assert.ok(up - down > 0 && up - down <= prev, `${p.id}: similar ${id} out of order`);
      prev = up - down;
    }
  }
});

test("all user-facing text exists in Portuguese and English", () => {
  for (const d of D.dims) for (const k of ["name", "lo", "hi", "tip"]) bilingual(d[k], `dims.${d.key}.${k}`);
  for (const d of D.dims.filter(d => d.community)) {
    const [lo, hi] = D.community.scales[d.community];
    assert.equal(d.levels.length, hi - lo + 1, `dims.${d.key}.levels: one per step of ${lo}–${hi}`);
    d.levels.forEach((l, i) => bilingual(l, `dims.${d.key}.levels.${i}`));
  }
  for (const [k, a] of Object.entries(D.accords)) {
    bilingual(a.name, `accords.${k}.name`);
    assert.ok(D.families[a.family], `accords.${k}: unknown family ${a.family}`);
    if (a.tip) bilingual(a.tip, `accords.${k}.tip`);
  }
  for (const [k, w] of Object.entries(D.groupWords)) bilingual(w, `groupWords.${k}`);
  for (const [id, f] of Object.entries(D.families)) for (const k of ["name", "tip"]) bilingual(f[k], `families.${id}.${k}`);
  for (const e of D.eras) for (const aud of ["him", "her"]) for (const k of ["name", "text"]) bilingual(e[aud][k], `eras.${e.from}.${aud}.${k}`);
  for (const [id, n] of Object.entries(D.notes)) {
    bilingual(n, `notes.${id}`);
    if (n.def) bilingual(n.def, `notes.${id}.def`);
  }
  for (const p of D.perfumes) {
    if (p.note) bilingual(p.note, `${p.id}.note`);
  }
});

test("every family has a distinct marker shape", () => {
  const shapes = Object.values(D.families).map(f => f.shape);
  assert.equal(new Set(shapes).size, shapes.length);
});

test("community votes are real-scale numbers with a source link", () => {
  assert.ok(D.community && D.community.minVotes > 0);
  for (const k of ["dataset", "datasetUrl", "license", "licenseUrl"]) assert.ok(D.community[k], `community.${k}: credit`);
  for (const p of D.perfumes) {
    const c = p.community;
    if (!c) continue;
    assert.match(c.url, /^https:\/\/www\.fragrantica\.com\//, `${p.id}: community url`);
    for (const k of ["longevity", "sillage"]) {
      const [lo, hi] = D.community.scales[k];
      assert.ok(c[k] >= lo && c[k] <= hi, `${p.id}.community.${k}`);
      assert.ok(Number.isInteger(c[k + "Votes"]) && c[k + "Votes"] > 0, `${p.id}.community.${k}Votes`);
    }
  }
});
