-- Esquema 1. Horas *_us em microssegundos UTC. Os retratos registram observações, não ticks.
CREATE TABLE rodadas (
 id TEXT PRIMARY KEY, inicio_us INTEGER NOT NULL, fim_us INTEGER NOT NULL CHECK(fim_us>=inicio_us),
 modo TEXT NOT NULL CHECK(modo IN ('simulacao','coleta')), versao TEXT NOT NULL,
 amplo INTEGER NOT NULL, politica_json TEXT NOT NULL, sha_json TEXT NOT NULL, sha_series TEXT,
 importado_us INTEGER NOT NULL
) WITHOUT ROWID;
CREATE INDEX rodadas_data ON rodadas(fim_us,id);
CREATE INDEX rodadas_versao ON rodadas(versao,fim_us);
CREATE TABLE retratos (
 rodada_id TEXT NOT NULL REFERENCES rodadas, simbolo TEXT NOT NULL, classe TEXT, moeda TEXT,
 fonte TEXT, negocio_us INTEGER, recebido_us INTEGER, fim_vela_us INTEGER,
 preco REAL, bid REAL, ask REAL, fonte_oferta TEXT, oferta_us INTEGER,
 valido INTEGER NOT NULL, referencia INTEGER NOT NULL, finalista INTEGER NOT NULL, motivo TEXT,
 PRIMARY KEY(rodada_id,simbolo)
) WITHOUT ROWID;
CREATE INDEX retratos_ativo ON retratos(simbolo,negocio_us);
CREATE TABLE leituras (
 rodada_id TEXT NOT NULL, simbolo TEXT NOT NULL, agente TEXT NOT NULL,
 direcao TEXT, motivo TEXT, confianca TEXT, fundamento TEXT, invalida TEXT,
 observado TEXT, limite TEXT, reavaliar TEXT, texto_confianca TEXT,
 PRIMARY KEY(rodada_id,simbolo,agente), FOREIGN KEY(rodada_id,simbolo) REFERENCES retratos
) WITHOUT ROWID;
CREATE INDEX por_agente ON leituras(agente,simbolo,rodada_id);
CREATE TABLE pareceres (
 rodada_id TEXT NOT NULL REFERENCES rodadas, id TEXT NOT NULL, autor TEXT NOT NULL,
 simbolo TEXT, lado TEXT, entrada REAL, stop REAL, alvo REAL, custo_bps REAL, rr REAL,
 tese TEXT, vetos_json TEXT NOT NULL, aprovada INTEGER NOT NULL CHECK(aprovada IN (0,1)),
 condicional_id TEXT, PRIMARY KEY(rodada_id,id), UNIQUE(rodada_id,autor),
 FOREIGN KEY(rodada_id,simbolo) REFERENCES retratos,
 CHECK (aprovada=0 OR simbolo IS NOT NULL)
) WITHOUT ROWID;
CREATE TABLE votos (
 rodada_id TEXT NOT NULL, proposta_id TEXT NOT NULL, avaliador TEXT NOT NULL,
 decisao TEXT NOT NULL CHECK(decisao IN ('aprovar','vetar')), motivo TEXT, objecao TEXT,
 PRIMARY KEY(rodada_id,proposta_id,avaliador),
 FOREIGN KEY(rodada_id,proposta_id) REFERENCES pareceres(rodada_id,id)
) WITHOUT ROWID;
CREATE TRIGGER voto_valido BEFORE INSERT ON votos
 WHEN NOT EXISTS (SELECT 1 FROM pareceres p WHERE p.rodada_id=new.rodada_id AND p.id=new.proposta_id
 AND p.simbolo IS NOT NULL AND p.autor<>new.avaliador)
 BEGIN SELECT RAISE(ABORT,'Voto próprio ou sem proposta'); END;
CREATE TABLE eventos (
 rodada_id TEXT NOT NULL REFERENCES rodadas, seq INTEGER NOT NULL, id TEXT, fato_id TEXT, simbolo TEXT,
 fonte TEXT, publicado_us INTEGER, consultado_us INTEGER, agendado_us INTEGER, titulo TEXT, url TEXT,
 PRIMARY KEY(rodada_id,seq)
) WITHOUT ROWID;
CREATE INDEX por_fato ON eventos(fato_id,consultado_us);
CREATE TABLE fontes (
 rodada_id TEXT NOT NULL REFERENCES rodadas, fonte TEXT NOT NULL, estado TEXT,
 PRIMARY KEY(rodada_id,fonte)
) WITHOUT ROWID;
CREATE TABLE fila (
 rodada_id TEXT NOT NULL REFERENCES rodadas, seq INTEGER NOT NULL, simbolo TEXT NOT NULL, autor TEXT,
 estado TEXT, motivo TEXT, gatilho TEXT, validade_us INTEGER, PRIMARY KEY(rodada_id,seq)
) WITHOUT ROWID;
-- Cada linha do Professor contém apenas o que já estava disponível ao final daquele corte.
CREATE TABLE calibracao (
 corte_id TEXT NOT NULL REFERENCES rodadas, versao TEXT NOT NULL, agente TEXT NOT NULL,
 leituras INTEGER NOT NULL, direcionais INTEGER NOT NULL, medidas INTEGER NOT NULL,
 acertos INTEGER NOT NULL, pendentes INTEGER NOT NULL, lacunas INTEGER NOT NULL, dias INTEGER NOT NULL,
 PRIMARY KEY(corte_id,versao,agente)
) WITHOUT ROWID;
CREATE INDEX calibracao_perfil ON calibracao(versao,agente,corte_id);
CREATE VIRTUAL TABLE busca USING fts5(rodada_id UNINDEXED, tipo UNINDEXED, ref UNINDEXED,
 simbolo UNINDEXED, agente UNINDEXED, texto, tokenize='unicode61 remove_diacritics 2');
CREATE VIEW resumo AS SELECT r.id,r.versao,r.fim_us,r.modo,
 (SELECT count(*) FROM retratos a WHERE a.rodada_id=r.id) AS ativos,
 (SELECT count(*) FROM retratos a WHERE a.rodada_id=r.id AND a.finalista=1) AS finalistas,
 (SELECT count(*) FROM leituras a WHERE a.rodada_id=r.id) AS leituras,
 (SELECT count(*) FROM pareceres a WHERE a.rodada_id=r.id AND a.simbolo IS NOT NULL) AS teses,
 (SELECT count(*) FROM votos a WHERE a.rodada_id=r.id) AS votos,
 (SELECT count(*) FROM pareceres a WHERE a.rodada_id=r.id AND a.aprovada=1) AS aprovadas
 FROM rodadas r;
CREATE VIEW memoria AS SELECT r.versao,r.fim_us AS disponivel_us,l.*
 FROM leituras l JOIN rodadas r ON r.id=l.rodada_id;
