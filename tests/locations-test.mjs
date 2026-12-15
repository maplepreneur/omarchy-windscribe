// Run with node tests/locations-test.mjs. No CLI, account or network required.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import test from "node:test"

const read = path => readFileSync(new URL(path, import.meta.url), "utf8")
const source = read("../Model.js")
const { destinationIndex, destinations, fold, parseStatics, results, savedDestination } = new Function(
  source + "\nreturn { destinationIndex, destinations, fold, parseStatics, results, savedDestination }"
)()
const catalog = destinations(read("fixtures/locations.txt"), parseStatics(read("fixtures/static.txt")))
const [all, favourites, statics, profiles] = [0, 1, 2, 3]
const toronto = catalog.find(row => row.kind === "city" && row.title === "Toronto")
const fixed = catalog.find(row => row.kind === "static")
const work = { ...fixed, id: "p1", name: "Work", backup: { title: "Montréal", args: ["Montréal"] } }

const icons = new Function(read("../LocationIcons.js").replace(/^\.pragma library/, "")
  + "\nreturn { pathFor, servers, home, rack, pin, flag, layers, bolt }")()

test("artwork follows the selector across lists, search and offline favourites", () => {
  const six = catalog.find(r => r.args[0] === "The 6")
  const cub = catalog.find(r => r.args[0] === "Cub")
  const stars = [fixed, six, cub]
  const expected = [icons.home, icons.servers["The 6"], icons.servers.Cub]
  assert.equal(new Set(expected).size, 3)
  for (const places of [catalog, []]) {
    const rows = results(places, { stars }, favourites, "")
    assert.deepEqual(rows.map(r => icons.pathFor(r.row)), expected)
  }
  assert.equal(icons.pathFor(results(catalog, {}, all, "the six")[0].row), expected[1])
  assert.equal(icons.pathFor({ args: ["static", "203.0.113.90"] }), icons.home)
  assert.equal(icons.pathFor({ kind: "server", args: ["THE SIX"] }), expected[1])
})

test("location types and future nicknames have safe built-in artwork", () => {
  assert.equal(icons.pathFor(null), "")
  assert.equal(icons.pathFor(catalog[0]), icons.bolt)
  assert.equal(icons.pathFor(toronto), icons.pin)
  assert.equal(icons.pathFor(catalog.find(r => r.kind === "region")), icons.flag)
  assert.equal(icons.pathFor(results(catalog, { profiles: [work] }, profiles, "")[0].row), icons.layers)
  for (const key of ["New server", "static", "best", "__proto__", "constructor", "<svg/>"]) {
    assert.equal(icons.pathFor({ kind: "server", args: [key] }), icons.rack)
  }
})

test("all named icons resolve to distinct vector paths and cover the fixture catalogue", () => {
  const paths = Object.values(icons.servers)
  assert.equal(new Set(paths).size, paths.length)
  for (const [name, path] of Object.entries(icons.servers)) {
    assert.match(path, /^M[MLHVQCTAZ0-9. -]+$/, name)
    assert.equal(icons.pathFor({ kind: "server", args: [name] }), path)
  }
  for (const server of catalog.filter(r => r.kind === "server"))
    assert.notEqual(icons.pathFor(server), icons.rack, server.title)
})

test("catalog offers a single best location and separates cities, regions and servers", () => {
  assert.deepEqual(catalog.filter(r => r.kind === "best").map(r => r.args), [["best"]])
  assert.deepEqual(catalog.filter(r => r.kind === "city" && r.title === "Toronto"), [toronto])
  assert.deepEqual(toronto.args, ["Toronto"])
  assert.deepEqual(fixed.args, ["static", "203.0.113.24"])
  assert.deepEqual(results(catalog, {}, all, "region canada").map(r => r.args), [["Canada East"]])
  assert.deepEqual(results(catalog, {}, all, "comfort zone").map(r => r.args), [["Comfort Zone"]])
})

test("Toronto's server list selects The 6 by nickname and preserves it as a favourite and profile", () => {
  assert.equal(toronto.serverCount, 2)
  const rows = results(catalog, { profiles:[work], stars:[fixed] }, all, "", toronto)
  assert.deepEqual(rows.map(r => r.args), [["Comfort Zone"], ["The 6"]])
  const [six] = results(catalog, {}, all, "Toronto the SIX", toronto)
  assert.deepEqual(results(catalog, {}, all, "The 6").map(r=>r.args), [["The 6"]])
  assert.deepEqual(results(catalog, {}, all, "The Six").map(r=>r.args), [["The 6"]])
  assert.equal(six.reason, "")
  assert.equal(six.title, "Toronto · The 6")
  assert.equal(six.row.city, "Toronto")
  const target = savedDestination(destinationIndex(catalog), six.row)
  assert.deepEqual(target.args, ["The 6"])
  assert.equal(target.kind, "server")
  assert.equal(target.region, "Canada East")
  const data = { stars:[target], profiles:[{ ...target, id:"six", name:"Toronto VPN" }] }
  const list = results(catalog, data, favourites, "", toronto)
  assert.deepEqual(list.map(r => r.starred), [false, true])
  assert.equal(list[1].reason, "")
  assert.deepEqual(results(catalog, data, favourites, "the six")[0].args, target.args)
  const [profile] = results(catalog, data, profiles, "the six")
  assert.equal(profile.reason, "")
  assert.deepEqual(profile.args, target.args)
})

test("browsing identical city names isolates the selected region and keeps blocked servers visible", () => {
  const places = destinations("East - Springfield - One\nWest - Springfield - Two\nEast - Springfield - Closed (Disabled)\nEast - Springfield - One", [])
  const [east, west] = places.filter(r => r.kind === "city")
  assert.equal(east.serverCount, 2)
  assert.equal(west.serverCount, 1)
  const servers = results(places, {}, all, "", east)
  assert.deepEqual(servers.map(r => r.args), [["One"], ["Closed"]])
  assert.ok(servers[1].reason)
  assert.deepEqual(results(places, {}, all, "", west).map(r => r.args), [["Two"]])
  assert.deepEqual(results(places, {}, all, "Two", east), [])
})

test("a favourite cannot silently move to another city in the same region", () => {
  const old = results(catalog, {}, all, "the six")[0].row
  const updated = destinations("Canada East - Ottawa - The 6", [])
  const data = { stars:[old], profiles:[{ ...old, id:"six", name:"Saved" }] }
  const rows = results(updated, data, all, "the six")
  assert.ok(rows.find(r => r.profile).reason)
  assert.ok(rows.find(r => r.starred).reason)
  assert.equal(rows.find(r => r.title === "Ottawa · The 6").starred, false)
  assert.deepEqual(results(updated, data, all, "", toronto), [])
})

test("a nickname matching a country code, protocol or command is never dispatched as a server", () => {
  const risky = ["CA","best","static","fav","WireGuard","IKEv2","udp","TCP","Stealth","WSTunnel"]
  const places = destinations(risky.map(n => "Canada East - Toronto - " + n).join("\n"), [])
  const servers = results(places, {}, all, "", toronto)
  assert.equal(servers.length, risky.length)
  assert.ok(servers.every(r => r.reason && r.row.ambiguous))
  assert.equal(results(places, {}, all, "").find(r => r.kind === "best").reason, "")
})

test("Pro-only servers are labelled and cannot silently trigger a profile backup", () => {
  const places = destinations("Canada East - Toronto - The 6 (Pro)\nCanada East - Toronto - Other", [])
  const [restricted, open] = results(places, {}, all, "", toronto)
  assert.equal(restricted.reason, "Pro required")
  assert.ok(restricted.row.disabled)
  assert.equal(open.reason, "")
  assert.equal(results(places, {}, all, "Toronto").find(r => r.kind === "city").reason, "")
  const p = { ...restricted.row, id:"p", name:"Saved", backup:open.row }
  assert.equal(results(places, {profiles:[p]}, profiles, "")[0].reason, "Pro required")
})

test("accent folding, case, extra spaces and word order do not change the selected server", () => {
  assert.equal(fold("MONTRE\u0301AL"), "montreal")
  assert.equal(fold("Montréal"), "montreal")
  const data = destinations("Canada East - Montréal - Café", [])
  const rows = results(data, {}, all, "  CaFE    EAST   montreal ")
  assert.deepEqual(rows.map(r => r.args), [["Café"]])
  assert.equal(results(data, {}, all, "cafe toronto").length, 0)
  assert.deepEqual(results(data, {}, all, "  "), results(data, {}, all, ""))
})

test("static IP, two named profiles and ordinary city remain distinct", () => {
  const home = { ...work, id: "p2", name: "Home" }
  const saved = { profiles: [work, home], stars: [fixed], recents: [fixed, toronto] }
  const rows = results(catalog, saved, all, "tor")
  assert.deepEqual(rows.filter(r => r.profile).map(r => r.profile.id), ["p1", "p2"])
  assert.equal(rows.filter(r => r.kind === "static").length, 1)
  assert.equal(rows.filter(r => r.kind === "city").length, 1)
  assert.deepEqual(results(catalog, saved, profiles, "work montreal").map(r => r.profile), [work])
  assert.deepEqual(results(catalog, saved, statics, "203.0.113.24").map(r => r.args), [fixed.args])
  assert.deepEqual(results(catalog, saved, profiles, "work 203.0.113.24").map(r => r.profile), [work])
})

test("favourites deduplicate against recents and the current catalog without mutating either", () => {
  const saved = { profiles: [work], stars: [fixed, fixed, toronto], recents: [toronto, fixed] }
  const before = structuredClone({ catalog, saved })
  const stars = results(catalog, saved, favourites, "")
  assert.deepEqual(stars.map(r => r.args), [fixed.args, toronto.args])
  const rows = results(catalog, saved, all, "tor")
  assert.deepEqual(rows.filter(r => r.starred).map(r => r.args), [fixed.args, toronto.args])
  assert.ok(rows.every(r => !r.profile || !r.starred))
  assert.deepEqual(results(catalog, saved, statics, "").map(r => r.starred), [true])
  assert.deepEqual({ catalog, saved }, before)
})

test("missing favourites stay visible, and another address in the same city is never starred", () => {
  const changed = destinations("Canada - Toronto - Bay", [{ city: "Toronto", ip: "203.0.113.99" }])
  const saved = { stars: [fixed] }
  const [missing] = results(changed, saved, favourites, "")
  assert.ok(missing.reason)
  assert.deepEqual(missing.args, fixed.args)
  const available = results(changed, saved, statics, "")
  assert.deepEqual(available.map(r => r.args), [["static", "203.0.113.99"]])
  assert.equal(available[0].starred, false)
})

test("disabled venues are flagged while the remaining city and region stay usable", () => {
  const rows = results(catalog, {}, all, "new york")
  assert.ok(rows.find(r => r.args[0] === "Empire").reason)
  assert.equal(rows.find(r => r.args[0] === "New York").reason, "")
  assert.equal(results(catalog, {}, all, "region us east")[0].reason, "")
})

test("ambiguous names across regions are never presented as safe CLI selectors", () => {
  const places = destinations("East - Springfield - North\nWest - Springfield - South", [])
  const cities = results(places, {}, all, "springfield").filter(row => row.kind === "city")
  assert.deepEqual(cities.map(row => row.row.region), ["East", "West"])
  assert.ok(cities.every(row => row.reason))
  assert.equal(results(places, {}, all, "north")[0].reason, "")
})

test("a favourite and a recent retain their region when a city name is reused", () => {
  const changed = destinations("Canada West - Toronto - Bay", [])
  const other = changed.find(row => row.kind === "city")
  const saved = { stars: [toronto], recents: [toronto, other] }
  const rows = results(changed, saved, all, "Toronto").filter(r => r.kind === "city")
  assert.deepEqual(rows.map(r => r.row.region), ["Canada East", "Canada West"])
  assert.ok(rows[0].reason && rows[0].starred)
  assert.equal(rows[1].reason, "")
  assert.equal(rows[1].starred, false)
  assert.deepEqual(results(changed, saved, favourites, "east").map(r => r.row), [toronto])
  assert.deepEqual(results(changed, saved, favourites, "west"), [])
})

test("a city cannot become a server with the same name, even within one region", () => {
  const changed = destinations("Canada East - Ottawa - Toronto", [])
  const saved = { stars: [toronto], profiles: [{ ...toronto, id: "city", name: "Office", backup: changed[0] }] }
  const rows = results(changed, saved, all, "Toronto")
  assert.ok(rows.find(r => r.kind === "city").reason)
  assert.ok(rows.find(r => r.profile).reason)
  assert.equal(rows.find(r => r.kind === "server").starred, false)
  assert.equal(rows.find(r => r.kind === "server").reason, "")
})

test("an ambiguous name or region substitution blocks either end of a saved profile", () => {
  const places = destinations("Canada East - Toronto - Bay\nCanada West - Toronto - Pier", [])
  const changed = destinations("Canada West - Toronto - Pier", [])
  const items = [
    { ...toronto, id: "city", name: "Work", backup: places[0] },
    { ...places[0], id: "best", name: "Home", backup: toronto }
  ]
  for (const data of [places, changed]) {
    const rows = results(data, { profiles: items }, profiles, "east Toronto")
    assert.deepEqual(rows.map(r => r.profile), items)
    assert.ok(rows[0].reason)
    assert.match(rows[1].reason, /backup/i)
  }
  const legacy = { id: "old", name: "1.x", title: "Toronto", args: ["Toronto"] }
  assert.ok(results(places, { profiles: [legacy] }, profiles, "")[0].reason)
})

test("an unavailable primary can still use a valid backup but cannot silently substitute another IP", () => {
  const changed = destinations("Canada East - Toronto - Bay", [{ city:"Toronto", ip:"203.0.113.99" }])
  const profile = { ...work, backup: toronto }
  const [row] = results(changed, { profiles: [profile] }, profiles, "")
  assert.equal(row.reason, "")
  assert.match(row.subtitle, /unavailable/i)
  assert.deepEqual(row.profile.args, fixed.args)
  assert.deepEqual(row.profile.backup, toronto)
  assert.ok(results(changed, { profiles: [work] }, profiles, "")[0].reason)
})

test("saving a legacy profile fills in unique identities and keeps them through offline edits", () => {
  const index = destinationIndex(catalog)
  const prior = { ...work, backup: { title: "Toronto", args: ["Toronto"] } }
  delete prior.kind
  const before = structuredClone(prior)
  const primary = savedDestination(index, prior)
  const backup = savedDestination(index, prior.backup)
  assert.equal(primary.kind, "static")
  assert.deepEqual(primary.args, fixed.args)
  assert.equal(backup.kind, "city")
  assert.equal(backup.region, "Canada East")
  assert.deepEqual(prior, before)
  const offline = destinationIndex([])
  const reused = destinationIndex(destinations("Canada West - Toronto - Bay", []))
  assert.deepEqual(savedDestination(offline, primary), primary)
  assert.deepEqual(savedDestination(offline, backup), backup)
  assert.deepEqual(savedDestination(reused, backup), backup)
  assert.equal(savedDestination(index, null), null)
  const ambiguous = destinationIndex(destinations("East - Toronto - Bay\nWest - Toronto - Pier", []))
  assert.equal(savedDestination(ambiguous, prior.backup).region, "")
})

test("unresolved last-used and static-by-city profiles require an explicit replacement", () => {
  const legacy = [
    { id: "last", name: "Home", title: "Last used", kind: "unresolved", args: [] },
    { id: "static", name: "Office", title: "Toronto", kind: "unresolved", args: ["static", "Toronto"] }
  ]
  const items = legacy.map(p => ({ ...p, backup: catalog[0] }))
  const rows = results(catalog, { profiles: items }, profiles, "")
  assert.deepEqual(rows.map(r => r.profile), items)
  assert.ok(rows.every(r => r.reason))
  for (const item of items) {
    const saved = savedDestination(destinationIndex(catalog), item)
    assert.equal(saved.kind, "unresolved")
    assert.deepEqual(saved.args, item.args)
  }
})

test("empty or unavailable catalogs have a stable best row and no invented static addresses", () => {
  const places = destinations("", [])
  assert.deepEqual(results(places, {}, all, "").map(row => row.args), [["best"]])
  assert.deepEqual(results(places, {}, statics, ""), [])
  assert.deepEqual(results(places, {}, profiles, ""), [])
  assert.deepEqual(results(places, {}, favourites, ""), [])
})
