// Observação temporária do fluxo público. Apenas totais de temas saem deste processo.
'use strict';

const fs = require('node:fs');
const { performance } = require('node:perf_hooks');
const URL_JETSTREAM =
    'wss://jetstream.us-east.bsky.network/xrpc/network.bsky.jetstream.subscribeEvents' +
    '?collections=app.bsky.feed.post&kinds=commit';

function filtro(simbolos) {
    const aliases = {
        'BTC-USD': /\b(bitcoin|btc)\b/i, 'ETH-USD': /\bethereum\b/i,
        'SOL-USD': /\bsolana\b/i, 'AVAX-USD': /\bavax\b/i,
        'LINK-USD': /\bchainlink\b/i, 'BCH-USD': /\bbitcoin cash\b/i,
        'ADA-USD': /\bcardano\b/i, 'LTC-USD': /\blitecoin\b/i,
        'DOGE-USD': /\bdogecoin\b/i, 'XRP-USD': /\bxrp\b/i,
        'NVDA': /\bnvidia\b/i, 'PETR4.SA': /\bpetrobr[aá]s\b/i,
        'BOVA11.SA': /\bibov(espa)?\b/i, 'GC=F': /\bgold futures\b/i,
        'CL=F': /\bwti\b|\bcrude oil\b/i, 'BRL=X': /\busd\/?brl\b/i,
        'EURUSD=X': /\beur\/?usd\b/i, 'GBPUSD=X': /\bgbp\/?usd\b/i,
        'DX-Y.NYB': /\bdxy\b/i, '^VIX': /\bvix\b/i, '^TNX': /\btreasury yield\b/i,
    };
    const nomes = Object.entries(aliases).filter(([s]) => simbolos.includes(s));
    const codigos = new Map();
    const totais = Object.fromEntries(nomes.map(([s]) => [s, 0]));
    for (const s of simbolos) {
        if (/^[A-Z0-9-]+(?:\.SA)?$/.test(s)) {
            const codigo = s.replace(/(\.SA|-USD)$/, '');
            // Cashtags ambíguas não contam para dois instrumentos.
            codigos.set(codigo, codigos.has(codigo) ? null : s);
        }
    }
    for (const s of codigos.values()) if (s) totais[s] = 0;
    function somar(texto) {
        const ativos = new Set();
        for (const [s, re] of nomes) if (re.test(texto)) ativos.add(s);
        for (const match of texto.matchAll(/\$([A-Z0-9]+(?:-[AB])?)\b|\b([A-Z]{4}\d{1,2})\b/gi)) {
            const s = codigos.get((match[1] || match[2]).toUpperCase());
            if (s) ativos.add(s);
        }
        for (const s of ativos) totais[s] += 1;
    }
    return { totais, somar };
}

function escutar(simbolos) {
    const { totais, somar } = filtro(simbolos);
    let inicio, timer, fim = false, posts = 0;
    const socket = new WebSocket(URL_JETSTREAM, ['xrpc.v1.json']);
    function encerrar(ok) {
        if (fim) return;
        fim = true;
        clearTimeout(timer);
        const data = ok && posts ? {ok, posts, totais} : {ok: false, posts: 0};
        process.stdout.write(JSON.stringify(data), () => process.exit(0));
        socket.close();
    }
    timer = setTimeout(() => encerrar(false), 3500);
    socket.onopen = () => {
        clearTimeout(timer);
        inicio = performance.now();
        timer = setTimeout(() => encerrar(true), 10000);
    };
    socket.onmessage = ({data}) => {
        if (fim || performance.now() - inicio >= 10000) return;
        let p;
        try { p = JSON.parse(data).payload; } catch { return; }
        if (p?.operation !== 'create' || p.collection !== 'app.bsky.feed.post'
                || typeof p.record?.text !== 'string') return;
        posts += 1;
        somar(p.record.text);
    };
    socket.onerror = socket.onclose = () => encerrar(false);
}

if (require.main === module) escutar(JSON.parse(fs.readFileSync(0, 'utf8')));
module.exports = { filtro };
