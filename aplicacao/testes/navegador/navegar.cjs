// Somente o endereço efêmero e as rotas de consulta/coleta sintética são permitidos.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const endereco = new URL(process.argv[2]),
  width = Number(process.argv[3]);
assert.equal(endereco.hostname, "127.0.0.1");
assert.ok(endereco.port);
(async () => {
  const browser = await chromium.launch({
    executablePath:
      process.env.CHROME_PATH ||
      "C:/Program Files/Google/Chrome/Application/chrome.exe",
    headless: true,
    args: [
      "--disable-background-networking",
      "--disable-component-update",
      "--disable-sync",
      "--disable-extensions",
      "--no-proxy-server",
      "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
    ],
  });
  const page = await browser.newPage({
    viewport: { width, height: 920 },
    reducedMotion: "reduce",
    serviceWorkers: "block",
  });
  page.setDefaultTimeout(6500);
  const erros = [],
    estados = [],
    posts = [];
  let documentos = 0;
  page.on("pageerror", (e) => erros.push(e.stack));
  page.on("console", (m) => {
    if (m.type() === "error") erros.push(m.text());
  });
  await page.route("**/*", (route) => {
    const req = route.request(),
      u = new URL(req.url());
    if (u.origin === endereco.origin) {
      if (
        req.method() === "GET" &&
        ["/", "/favicon.ico", "/estado", "/demo-estado"].includes(u.pathname)
      ) {
        if (req.isNavigationRequest()) documentos++;
        return route.continue();
      }
      if (req.method() === "POST" && u.pathname === "/rodada") {
        const body = req.postDataJSON();
        if (
          body.modo === "coleta" &&
          body.amplo === (posts.length === 1) &&
          posts.length < 2 &&
          Object.keys(body).length === 2
        ) {
          posts.push(body);
          return route.continue();
        }
      }
    }
    erros.push("Requisição não permitida " + req.method() + " " + u.pathname);
    return route.abort();
  });
  page.on("response", async (res) => {
    if (res.status() >= 400)
      erros.push([res.status(), new URL(res.url()).pathname]);
    if (new URL(res.url()).pathname === "/estado") {
      try {
        const { geracao, progresso, ocupado, erro } = await res.json();
        if (erro) erros.push(erro);
        estados.push({ geracao, progresso, ocupado });
      } catch (e) {
        erros.push(e.message);
      }
    }
  });
  const pronto = () =>
    page.waitForFunction(
      () =>
        document.querySelector("#conexao")?.textContent.trim() ===
          "Servidor local" &&
        document.querySelector("#acoes [data-modo=coleta]")?.disabled === false,
    );
  const saudavel = async () => {
    assert.deepEqual(erros, []);
    assert.equal(await page.locator("#reabrir8").count(), 0);
    assert.equal((await page.locator("#erro").textContent()).trim(), "");
    assert.equal(
      (await page.locator("#conexao").textContent()).trim(),
      "Servidor local",
    );
  };
  try {
    await page.goto(endereco.href);
    await pronto();
    await saudavel();
    for (const n of [1, 2]) {
      await page.locator("#acoes [data-modo=coleta]").click();
      assert.equal(
        await page.locator("#tituloConfig").innerText(),
        "Coletar sem IA",
      );
      if (n === 2) await page.locator("#config input[value=amplo]").check();
      const recebido = page.waitForResponse(
        (r) => new URL(r.url()).pathname === "/rodada",
      );
      const recarregou = page.waitForEvent("load");
      await page.locator("#confirmar").click();
      assert.equal((await recebido).status(), 202);
      // O layout estreito oculta o texto da conexão e preserva o botão de coleta.
      await page
        .locator("#conexao")
        .filter({ hasText: "Em atividade" })
        .waitFor({ state: width > 900 ? "visible" : "attached" });
      await recarregou;
      await pronto();
      await saudavel();
      assert.equal(documentos, n + 1);
      assert.equal(await page.evaluate(() => rodadas.length), n);
      assert.equal(
        await page.locator("#resumo h1").innerText(),
        "Triagem de mercado",
      );
      assert.match(
        await page.locator("#resumo").innerText(),
        /Analistas de IA não acionados/,
      );
      const centro = page.locator("[data-aba=central]");
      const cobertura = centro.locator(".cob8 summary").first();
      await cobertura.waitFor();
      const titulo = await cobertura.innerText();
      assert.ok(titulo.length > 10);
      await page.locator("#abas [data-page=demo7]").click();
      await page
        .locator("#seloW7")
        .filter({ hasText: "Última rodada" })
        .waitFor();
      await page.locator(".navW7 [data-carteira7=carteira]").click();
      assert.match(await page.locator("#corpoW7").innerText(), /Saldo/i);
      await page.locator(".navW7 [data-carteira7=agentes]").click();
      assert.equal(await page.locator("[data-perfilw7]").count(), 10);
      await saudavel();
      await page.locator("#abas [data-page=central]").click();
      assert.equal(await cobertura.innerText(), titulo);
      await saudavel();
      assert.ok(
        estados.some(
          (e) => e.geracao === n - 1 && e.ocupado && e.progresso === 42,
        ),
      );
      assert.ok(
        estados.filter(
          (e) => e.geracao === n && !e.ocupado && e.progresso === 100,
        ).length >= 2,
      );
      console.log({
        width,
        geracao: n,
        documentos,
        conexao: await page.locator("#conexao").innerText(),
        cobertura: titulo.replace(/\s+/g, " "),
        agentes: 10,
        erros,
      });
    }
    assert.equal(posts.length, 2);
  } catch (e) {
    console.error({
      erros,
      estados,
      posts,
      documentos,
      trecho: await page
        .locator("body")
        .innerText()
        .then((s) => s.slice(0, 850)),
    });
    throw e;
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
