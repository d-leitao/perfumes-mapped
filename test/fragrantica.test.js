import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const D = JSON.parse(readFileSync(new URL("../data/fragrantica.json", import.meta.url)));
const [sLo, sHi] = D.source.scales.sillage;
const [lLo, lHi] = D.source.scales.longevity;

test("source credits Fragrantica and the Kaggle dataset with its licence", () => {
  assert.match(D.source.url, /^https:\/\/www\.fragrantica\.com/);
  assert.match(D.source.datasetUrl, /^https:\/\/www\.kaggle\.com\//);
  assert.equal(D.source.license, "CC BY-NC-SA 4.0");
});

test("ids are unique and every perfume passes the filter", () => {
  const ids = D.perfumes.map(p => p.id);
  assert.equal(new Set(ids).size, ids.length);
  for (const p of D.perfumes) {
    assert.ok(D.source.filter.gender.includes(p.gender), `${p.id}: gender ${p.gender}`);
    assert.ok(p.sillage?.votes >= D.source.filter.minSillageVotes, `${p.id}: ${p.sillage?.votes} sillage votes`);
    assert.ok(p.longevity?.votes >= D.source.filter.minLongevityVotes, `${p.id}: ${p.longevity?.votes} longevity votes`);
    assert.ok(p.brand && p.name && p.slug, `${p.id}: name`);
  }
});

test("accords and note weights are on 0–100", () => {
  for (const p of D.perfumes) {
    assert.ok(p.accords.length > 0, `${p.id}: no accords`);
    for (const [name, v] of p.accords) assert.ok(name && v >= 0 && v <= 100, `${p.id}.accords.${name} = ${v}`);
    const layers = Object.values(p.notes);
    assert.ok(layers.some(l => l.length), `${p.id}: no notes`);
    for (const l of layers) for (const [name, w] of l) assert.ok(name && w >= 0 && w <= 100, `${p.id}.notes.${name} = ${w}`);
  }
});

test("sillage and longevity are vote averages on Fragrantica's scales", () => {
  for (const p of D.perfumes) {
    for (const [k, lo, hi] of [["sillage", sLo, sHi], ["longevity", lLo, lHi]]) {
      const v = p[k];
      if (!v) continue;
      assert.ok(v.avg >= lo && v.avg <= hi, `${p.id}.${k}.avg = ${v.avg}`);
      assert.ok(Number.isInteger(v.votes) && v.votes > 0, `${p.id}.${k}.votes`);
    }
  }
});

test("similar perfumes resolve, have net positive votes and come most-agreed first", () => {
  const ids = new Set(D.perfumes.map(p => p.id));
  for (const p of D.perfumes) {
    let prev = Infinity;
    for (const s of p.similar) {
      assert.ok(ids.has(s.id) || D.others[s.id], `${p.id}: unknown similar ${s.id}`);
      const net = s.up - s.down;
      assert.ok(net > 0 && net <= prev, `${p.id}: similar ${s.id} out of order`);
      prev = net;
    }
  }
});

test("Fierce and Legend are each other's closest match", () => {
  const byId = new Map(D.perfumes.map(p => [p.id, p]));
  assert.equal(byId.get(3508).similar[0].id, 11784);
  assert.equal(byId.get(11784).similar[0].id, 3508);
});
