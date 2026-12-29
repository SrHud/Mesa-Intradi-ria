// Playwright responde a todas as rotas em memória. Nenhum pedido chega a um servidor.
const { chromium } = require("playwright-core");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const assert = require("node:assert/strict");
const ler = (nome) => readFileSync(join(process.argv[2], nome), "utf8");
const indice = JSON.parse(ler("indice.json"));
const ORIGEM = "http://mesa-v8.invalid";
const ACAO = "Analisar esta coleta";
const nomeBotao = (box, name) => box.getByRole("button", { name, exact: true });

async function verificar(browser, modo, width) {
  const context = await browser.newContext({
    viewport: { width, height: 920 },
    reducedMotion: "reduce",
    locale: "pt-BR",
    serviceWorkers: "block",
  });
  const p = await context.newPage();
  p.setDefaultTimeout(4500);
  const erros = [],
    posts = [];
  let geracao = 0,
    navegacoes = 0;
  p.on("pageerror", (e) => erros.push(e.stack));
  p.on("console", (m) => {
    if (m.type() === "error") erros.push(m.text());
  });
  p.on("popup", async (pop) => {
    erros.push("Abriu outra origem");
    await pop.close();
  });
  await context.route("**/*", async (route) => {
    const req = route.request(),
      url = new URL(req.url());
    if (url.origin === ORIGEM && !url.search) {
      if (req.method() === "GET" && url.pathname === "/") {
        navegacoes++;
        return route.fulfill({
          status: 200,
          contentType: "text/html; charset=utf-8",
          body: ler(modo + geracao + ".html"),
        });
      }
      if (req.method() === "GET" && url.pathname === "/estado") {
        return route.fulfill({
          json: {
            geracao,
            ocupado: false,
            erro: "",
            progresso: geracao ? 100 : 0,
            modo: geracao === 3 ? "simulacao" : geracao ? "coleta" : "",
            eventos: [],
            agentes: {},
            mensagem: "Pronto",
          },
        });
      }
      if (req.method() === "POST" && url.pathname === "/rodada") {
        const body = req.postDataJSON();
        if (req.headers()["x-mesa"] !== "somente-teste-local")
          erros.push("Cabeçalho de autenticação ausente");
        posts.push(body);
        if (body.modo === "coleta" && geracao < 2) geracao++;
        return route.fulfill({ status: 202, json: {} });
      }
    }
    erros.push("Rota inesperada " + req.method() + " " + url.pathname);
    return route.abort();
  });
  const cabecalho = p.locator("#acoes"),
    centro = p.locator("#area");
  const dialog = p.locator("#config"),
    confirmar = dialog.locator("#confirmar");
  const pronto = async () => {
    await p.waitForFunction(
      () =>
        document.querySelector("#conexao")?.textContent.trim() ===
          "Servidor local" &&
        document.querySelector("#acoes [data-modo=coleta]")?.disabled === false,
    );
    assert.equal(await p.locator("#reabrir8").count(), 0);
    assert.equal((await p.locator("#erro").textContent()).trim(), "");
    assert.deepEqual(erros, []);
  };
  const abrir = async (box, i) => {
    const alvo = indice[i],
      n = posts.length;
    await nomeBotao(box, ACAO).click();
    await dialog.waitFor({ state: "visible" });
    assert.equal(
      await p.locator("#tituloConfig").innerText(),
      "Analisar esta coleta com os agentes",
    );
    assert.equal(await confirmar.innerText(), "Confirmar análise");
    const texto = await dialog.locator("#explica").innerText();
    for (const trecho of [
      alvo.amplo ? "Coleta ampla" : "Coleta rápida",
      alvo.hora,
      alvo.data,
      alvo.finalistas + " finalistas",
      "fontes públicas",
      "seis analistas",
      "XP",
      "21 sessões",
    ]) {
      assert.ok(texto.includes(trecho), trecho + " não aparece em " + texto);
    }
    assert.match(texto, /atualiza preços|recota/i);
    assert.ok(await dialog.locator("#universo").isHidden());
    assert.equal(await p.locator("#segundaVotacao").isChecked(), false);
    assert.equal(posts.length, n);
  };
  const cancelar = async (box, i) => {
    const n = posts.length;
    await abrir(box, i);
    await p.locator("#segundaVotacao").check();
    assert.match(await p.locator("#explica").innerText(), /28 sessões/);
    await p.locator("#cancelar").click();
    assert.ok(await dialog.isHidden());
    assert.equal(posts.length, n);
  };
  const aceitar = async (box, i) => {
    const n = posts.length,
      alvo = indice[i];
    await abrir(box, i);
    const aceito = p.waitForResponse((res) => res.url() === ORIGEM + "/rodada");
    await confirmar.click();
    assert.equal((await aceito).status(), 202);
    await pronto();
    assert.equal(posts.length, n + 1);
    assert.deepEqual(posts[n], {
      modo: "simulacao",
      amplo: alvo.amplo,
      coleta_id: alvo.id,
    });
    assert.ok(await dialog.isHidden());
  };
  const coletar = async (i) => {
    const n = posts.length;
    await nomeBotao(cabecalho, "Coletar sem IA").click();
    if (i) await dialog.locator("input[value=amplo]").check();
    assert.equal(await confirmar.innerText(), "Coletar sem IA");
    await Promise.all([p.waitForEvent("load"), confirmar.click()]);
    await pronto();
    assert.deepEqual(posts[n], { modo: "coleta", amplo: indice[i].amplo });
    assert.equal(await p.locator("#rodada").inputValue(), String(i));
    assert.equal(navegacoes, i + 2);
    for (const box of [centro, cabecalho])
      assert.ok(await nomeBotao(box, ACAO).isVisible());
    const dims = await p.evaluate(() => [
      document.documentElement.scrollWidth,
      innerWidth,
    ]);
    assert.ok(dims[0] <= dims[1] + 1, "Transbordamento " + dims);
  };
  try {
    await p.goto(ORIGEM + "/");
    await pronto();
    assert.equal(await nomeBotao(p, ACAO).count(), 0);
    assert.equal(
      await nomeBotao(p, "Simular com agentes").count(),
      modo === "xp" ? 0 : 1,
    );
    if (modo === "xp") {
      assert.ok(await p.locator("#chamarAgentes8").isHidden());
      assert.equal(
        await p.locator("[data-configurar=simulacao]:visible").count(),
        0,
      );
    }
    await coletar(0);
    await cancelar(cabecalho, 0);
    await coletar(1);
    await cancelar(centro, 1);
    await p.locator("#rodada").selectOption("0");
    await aceitar(centro, 0);
    await p.locator("#rodada").selectOption("1");
    await aceitar(cabecalho, 1);
    for (const tab of ["mesa", "equipe"]) {
      await p.locator("#abas [data-page=" + tab + "]").click();
      await cancelar(centro, 1);
    }
    await pronto();
    assert.equal(posts.length, 4);
    assert.equal(navegacoes, 3);
    assert.equal(p.url(), ORIGEM + "/");
    // Uma análise posterior à última coleta não pode habilitar uma simulação genérica na XP.
    geracao = 3;
    await p.reload();
    await pronto();
    assert.equal(await p.locator("#rodada").inputValue(), "2");
    if (modo === "xp") {
      assert.equal(await nomeBotao(p, "Simular com agentes").count(), 0);
      await nomeBotao(cabecalho, "Escolher coleta para análise").click();
      assert.equal(await p.locator("#rodada").inputValue(), "1");
      assert.equal(await confirmar.innerText(), "Confirmar análise");
      assert.match(await p.locator("#explica").innerText(), /14 finalistas/);
    } else {
      await nomeBotao(cabecalho, "Simular com agentes").click();
      assert.equal(await confirmar.innerText(), "Confirmar simulação");
      assert.ok(await p.locator("#universo").isVisible());
    }
    await p.locator("#cancelar").click();
    assert.equal(posts.length, 4);
    await pronto();
    console.log({
      modo,
      width,
      navegacoes,
      cancelamentos: 5,
      confirmacoes: 2,
      erros,
    });
  } catch (e) {
    console.error({
      modo,
      width,
      erros,
      posts,
      navegacoes,
      trecho: (await p.locator("body").innerText()).slice(0, 960),
    });
    throw e;
  } finally {
    await context.close();
  }
}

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
      "--host-resolver-rules=MAP * ~NOTFOUND",
    ],
  });
  try {
    for (const modo of ["xp", "publico"])
      for (const width of [1440, 390]) await verificar(browser, modo, width);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
