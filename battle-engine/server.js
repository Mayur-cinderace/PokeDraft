// Internal HTTP service for the Python backend. It has no auth, so it only listens on localhost.
const http = require("node:http");
const { FORMAT, options, autofill, validate, simulate } = require("./engine");

const { play } = require("./live");
const { randomTeams } = require("./random");

const PORT = Number(process.env.BATTLE_ENGINE_PORT || 8100);

http
  .createServer((req, res) => {
    const reply = (status, body) => {
      res.writeHead(status, { "Content-Type": "application/json" });
      res.end(JSON.stringify(body));
    };
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 100_000) req.destroy();
    });
    req.on("end", async () => {
      try {
        if (req.url === "/health") return reply(200, { format: FORMAT });
        const body = JSON.parse(raw);
        if (req.url === "/options") return reply(200, options(body.pokemon_ids));
        if (req.url === "/autofill") return reply(200, { sets: autofill(body.pokemon_ids) });
        if (req.url === "/validate") {
          const errors = validate(body.sets);
          return errors.length ? reply(422, { error: errors.join("\n") }) : reply(200, { ok: true });
        }
        if (req.url === "/simulate") return reply(200, await simulate(body.sides, body.seed));
        if (req.url === "/random") return reply(200, { teams: randomTeams(body.seed) });
        if (req.url === "/play") return reply(200, play(body));
        reply(404, { error: "Not found" });
      } catch (error) {
        reply(422, { error: String(error.message || error) });
      }
    });
  })
  .listen(PORT, "127.0.0.1", () => console.log(`Battle engine (${FORMAT}) on :${PORT}`));
