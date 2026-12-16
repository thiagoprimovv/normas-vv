"""Gera o índice público do Diário a partir de uma transação somente para leitura."""

import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import unicodedata
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

# Lista positiva. Só referências de atos e palavras de interesse municipal podem
# chegar ao índice. Não use palavras extraídas automaticamente do acervo nesta lista.
TERMOS = """
prefeitura município municipal municipais vila velha poder executivo legislativo
câmara secretaria secretarias subsecretaria gabinete procuradoria controladoria
instituto autarquia fundação autarquias administração administrativa administrativo
administrativos públicas pública público públicos estado federal estadual ministério
serviço serviços urbanos urbanas urbano urbana semsu semed semsa semma semob semad
saúde educação assistência social direitos humanos cidadania trabalho emprego
renda empreendedorismo inovação tecnologia informação comunicação planejamento
desenvolvimento econômico sustentável economia fazenda finanças gestão pessoas
pessoal orçamento orçamentária orçamentário orçamentárias recursos receita despesas
crédito suplementar adicional créditos autorização abertura dotações diretrizes
tributária tributos tributário taxas taxa imposto impostos arrecadação fiscalização
iptu iss issqn itbi código tributação isenção desconto contribuição contribuições
financeiro financeira exercício regularização fundiária habitação habitações
infraestrutura obras manutenção construção ampliação drenagem pavimentação reforma
reformas engenharia urbanismo plano diretor uso ocupação solo calçadas acessibilidade
transporte coletivo escolar trânsito mobilidade ciclovia viária estacionamento
passageiros concessão permissão tarifa itinerário frota veículos segurança ordem
defesa civil guarda proteção prevenção emergência risco enchentes chuvas alagamentos
saneamento limpeza resíduos sólidos varrição coleta seletiva reciclagem iluminação
energia abastecimento água esgoto ambiental ambientais meio ambiente parques praças
jardins arborização árvores poda plantio áreas verdes licenciamento conservação
praias animais bem estar sustentabilidade educação infantil ensino fundamental
creche escolas escola rede alunos estudantes vagas matrícula matrículas magistério
professores alimentação merenda calendário letivo pedagógico cultura patrimônio
histórico turismo esporte esportes lazer eventos feira feiras projeto projetos
teatro centro cultural sítio histórico prainha construção novo utilidade declara
desapropriação imóvel fins via amigável judicial área
cultural artística artes esportiva incentivo atividades comunidade participação
infância adolescência crianças adolescentes juventude idosos deficiência inclusão
igualdade mulher mulheres conselhos conselho fundo fundos conferência tutelar
programa programas ações atenção básica unidades unidade atendimento saúde mental
hospital vigilância sanitária vacinação medicamentos farmacêutica equipamentos
materiais insumos produtos aquisição compras contratação prestação fornecimento
contratos contrato contratual aditivo aditamento termo termos execução valor
objeto extrato preços preço registro pesquisa ata atas licitação licitações
licitatório pregão eletrônico eletrônica concorrência dispensa inexigibilidade
credenciamento chamada chamamento edital editais aviso avisos abertura resultado
julgamento homologação adjudicação recurso suspensão revogação prorrogação vigência
prazo prazos repasse pagamento pagamentos convênio convênios acordo cooperação
parceria fomento colaboração instrumentos instrumento processo processos seletivo
simplificado concurso seleção classificação convocação nomeação nomear exoneração
exonerar designação designar comissão permanente especial sindicância disciplinar
servidor servidores funcional carreira cargos cargo funções função gratificação
vencimentos remuneração previdência aposentadoria licença férias afastamento
lotações alteração alterações jornada expediente ponto facultativo feriado
reunião assembleia ordinária extraordinária audiência consulta sessão pauta
diário oficial edição publicação publicações publicado publicada republicação
retificação errata anexo anexos artigo capítulo seção inciso parágrafo único
norma normas legislação lei leis complementar orgânica emenda decreto decretos
portaria portarias resolução instrução normativa regulamento regulamentação
regulamenta dispõe autoriza cria define estabelece institui altera revoga aprova
concede torna resolve vigor providências outras redação relativo referente
destinados destinada coordenação gerenciamento controle acompanhamento
monitoramento avaliação sistema sistemas formação capacitação qualidade melhoria
execução implementação implantação recuperação modernização conservação operação
período exercício planejamento estratégico integrada integral quantidade
"""
ARTIGOS_E_PREPOSICOES = """
a o as os de da do das dos em na no nas nos por pelo pela pelos pelas e ou a à às
para com sem sobre que ao aos entre até seu sua seus suas um uma outras outros
"""
LIGACOES = frozenset(ARTIGOS_E_PREPOSICOES.split())
VOCABULARIO = frozenset(TERMOS.split()) | LIGACOES
REFERENCIA = re.compile(
    r"(?<!\w)(?:lei(?:\s+complementar)?|decreto|portaria|resolução|instrução\s+normativa|"
    r"edital|contrato|pregão(?:\s+eletrônico)?|concorrência|convênio|emenda|ata|chamamento)"
    r"\s+(?:[nN](?:[º°o.]|úmero)?\.?\s*)?"
    r"(?:[0-9]{1,3}\.[0-9]{3}|[0-9]{1,5})\s*/\s*(?:19|20)[0-9]{2}(?![\w/]|[.-]\d)",
    re.IGNORECASE,
)
TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)
SCHEMA = """
CREATE TABLE resumo (json TEXT NOT NULL);
CREATE TABLE edicoes(id TEXT PRIMARY KEY,numero TEXT,data TEXT,paginas INTEGER,sem_texto INTEGER);
CREATE INDEX por_data ON edicoes(data,numero);
CREATE TABLE paginas(edicao TEXT REFERENCES edicoes(id),pagina INTEGER,impressa TEXT,
    PRIMARY KEY(edicao,pagina));
CREATE VIRTUAL TABLE trechos_diario USING fts5(
    edicao UNINDEXED, pagina UNINDEXED, texto, tokenize='unicode61 remove_diacritics 2');
CREATE TABLE referencias(edicao TEXT, pagina INTEGER, trecho INTEGER PRIMARY KEY,
    FOREIGN KEY(edicao,pagina) REFERENCES paginas(edicao,pagina));
CREATE INDEX por_pagina ON referencias(edicao,pagina,trecho);
CREATE TABLE publicacoes(
    tipo INTEGER, numero TEXT, ano INTEGER, orgao TEXT, edicao TEXT, pagina INTEGER,
    PRIMARY KEY(numero,ano,tipo,orgao,edicao,pagina),
    FOREIGN KEY(edicao,pagina) REFERENCES paginas(edicao,pagina));
"""
AVISO = (
    "Somente trechos filtrados. Reticências indicam cortes. A busca não abrange nomes, "
    "identificadores, todas as palavras ou a íntegra. Pode haver lacunas. "
    "Confira a edição e a página no portal oficial."
)


ESPECIES = {
    "LEI": 1,
    "LEI ORDINÁRIA": 1,
    "LEI COMPLEMENTAR": 4,
    "EMENDA À LEI ORGÂNICA": 3,
    "DECRETO": 6,
    "PORTARIA": 9,
}
MESES = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]
# Título em linha própria, antes de remover os dados pessoais. Uma busca FTS por
# número também encontra citações e não é evidência de publicação do ato.
CABECALHO_NORMA = re.compile(
    r"^[ \t]*(?P<tipo>LEI(?: ORDINÁRIA| COMPLEMENTAR)?|EMENDA À LEI ORGÂNICA|DECRETO|PORTARIA)"
    r"(?:[ \t]+(?P<orgao>SEM[A-Z]{1,6}|PGM|CGM|IPVV|CMVV))?[ \t]+"
    r"N[.º°O]*[ \t]*(?P<numero>[0-9]{1,3}\.[0-9]{3}|[0-9]{1,5})(?P<sufixo>-[A-Z])?"
    r"(?:[ \t]*/[ \t]*(?P<ano>(?:19|20)[0-9]{2}))?"
    r"(?:[ \t]*,?[ \t]+DE\s+(?P<dia>[0-9]{1,2})\s+DE\s+(?P<mes>[A-ZÇ]+)\s+DE\s+(?P<data_ano>(?:19|20)[0-9]{2}))?"
    r"[ \t]*\.?[ \t]*$",
    re.MULTILINE,
)
SINAIS = {
    1: r"FAÇO\s+SABER|SANCIONO|PROMULG[AO]|ART\.?\s*1[º°o]",
    3: r"PROMULG[AO]|ART\.?\s*1[º°o]",
    6: r"D\s*E\s*C\s*R\s*E\s*T\s*A\b|[OA]\s+PREFEIT[OA]\s+MUNICIPAL|ART\.?\s*1[º°o]",
    9: r"R\s*E\s*S\s*O\s*L\s*V\s*E\b|ART\.?\s*1[º°o]",
}
AVISO_CORRECAO = re.compile(
    r"\b(?:ERRATA|RETIFICAÇÃO|REPUBLICA[ÇC][AÃ]O|REPUBLICA-SE|MINUTA|ANEXO|"
    r"ONDE SE LÊ|LEIA-SE)\b",
    re.IGNORECASE,
)
INTRODUZ_CITACAO = re.compile(
    r"\b(?:NOS TERMOS D[OA]|FICA REVOGAD[OA]|ALTERA [OA])$", re.IGNORECASE
)


def identificar_publicacoes(texto):
    """Devolve apenas as chaves de atos com cabeçalho e abertura reconhecíveis."""
    texto = unicodedata.normalize("NFC", texto.replace("\r", ""))
    titulos = list(CABECALHO_NORMA.finditer(texto))
    for i, titulo in enumerate(titulos):
        tipo = ESPECIES[titulo["tipo"]]
        orgao = titulo["orgao"] or ""
        if (orgao and tipo != 9) or not (titulo["ano"] or titulo["data_ano"]):
            continue
        if titulo["dia"]:
            try:
                date(
                    int(titulo["data_ano"]),
                    MESES.index(titulo["mes"].lower()) + 1,
                    int(titulo["dia"]),
                )
            except ValueError:
                continue
        anterior = texto[max(0, titulo.start() - 120) : titulo.start()].strip()
        fim = titulos[i + 1].start() if i + 1 < len(titulos) else len(texto)
        abertura = texto[titulo.end() : min(fim, titulo.end() + 2200)].strip()
        if (
            AVISO_CORRECAO.search(anterior)
            or INTRODUZ_CITACAO.search(anterior)
            or AVISO_CORRECAO.match(abertura)
        ):
            continue
        if not re.search(SINAIS[1 if tipo == 4 else tipo], abertura, re.IGNORECASE):
            continue
        numero = str(int(titulo["numero"].replace(".", ""))) + (titulo["sufixo"] or "")
        yield tipo, numero, int(titulo["ano"] or titulo["data_ano"]), orgao


def trechos_publicos(texto):
    """Seleciona sequências de palavras contíguas. Descarta texto livre e números avulsos."""
    texto = unicodedata.normalize("NFC", " ".join(texto.split()))
    partes = []
    bloco = []

    def fechar():
        while bloco and bloco[-1].lower() in LIGACOES:
            bloco.pop()
        if bloco:
            partes.append(" ".join(bloco))
        bloco.clear()

    def palavras(fragmento):
        fim = 0
        for item in TOKEN.finditer(fragmento):
            separador = fragmento[fim : item.start()]
            fim = item.end()
            palavra = item[0]
            if separador and not separador.isspace():
                fechar()
            if palavra.lower() not in VOCABULARIO:
                fechar()
            elif bloco or palavra.lower() not in LIGACOES:
                bloco.append(palavra)
        fechar()

    fim = 0
    for ato in REFERENCIA.finditer(texto):
        palavras(texto[fim : ato.start()])
        partes.append(ato[0])
        fim = ato.end()
    palavras(texto[fim:])
    return " … ".join(partes)


def estado_sem_jornal(origem):
    """Uma origem WAL fechada pode ficar sem os auxiliares exigidos pelo SQLite."""
    st = origem.stat()
    if any(Path(str(origem) + fim).exists() for fim in ("-wal", "-journal", "-shm")):
        return None
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def criar(origem, destino):
    origem = origem.resolve()
    if origem == destino.resolve():
        raise ValueError("O índice público exige outro arquivo.")
    destino.parent.mkdir(exist_ok=True, parents=True)
    estado = estado_sem_jornal(origem)
    uri = origem.as_uri() + "?mode=ro"
    # Com WAL ativo, o SQLite lê as transações confirmadas normalmente. Quando
    # fechado, evite criar -shm e -wal na montagem que só permite leitura.
    if estado is not None:
        uri += "&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as fonte:
        fonte.execute("PRAGMA query_only=ON")
        fonte.execute("PRAGMA trusted_schema=OFF")
        fonte.execute("BEGIN")
        edicoes = fonte.execute(
            "SELECT id,numero,data,paginas,sem_texto FROM edicoes ORDER BY id"
        ).fetchall()
        coleta = fonte.execute(
            "SELECT executada_em,desde,ate,listadas,novas,falhas FROM coletas "
            "ORDER BY executada_em DESC LIMIT 1"
        ).fetchone()
        if not edicoes:
            raise ValueError("Sem edições para publicar.")
        for chave, numero, dia, total, vazias in edicoes:
            if not (
                re.fullmatch("[0-9a-f]{64}", chave)
                and re.fullmatch(r"[0-9]{1,6}(?: EXTRA)?", numero)
                and date.fromisoformat(dia).isoformat() == dia
                and 0 <= vazias <= total <= 10000
                and total > 0
            ):
                raise ValueError("Metadados de edição inválidos.")
        ultima = None
        if coleta:
            ultima = {
                "executada_em": datetime.fromisoformat(coleta[0]).isoformat(),
                "desde": date.fromisoformat(coleta[1]).isoformat(),
                "ate": date.fromisoformat(coleta[2]).isoformat(),
                "listadas": int(coleta[3]),
                "novas": int(coleta[4]),
                "falhas": int(coleta[5]),
            }
        h = hashlib.sha256(Path(__file__).read_bytes())
        h.update(json.dumps([edicoes, ultima]).encode())
        marca = h.hexdigest()
        if destino.exists():
            with closing(sqlite3.connect(destino.resolve().as_uri() + "?mode=ro", uri=True)) as ant:
                anterior = json.loads(ant.execute("SELECT json FROM resumo").fetchone()[0])
                if anterior["edicoes"] > len(edicoes):
                    raise ValueError("A origem perdeu edições. Revisão necessária.")
                if anterior["versao"] == marca:
                    return anterior
        fd, arquivo = tempfile.mkstemp(dir=destino.parent, suffix=".part")
        os.close(fd)
        tmp = Path(arquivo)
        try:
            with closing(sqlite3.connect(tmp)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                db.executescript(SCHEMA)
                with db:
                    db.executemany("INSERT INTO edicoes VALUES(?,?,?,?,?)", edicoes)
                    totais = {e[0]: e[3] for e in edicoes}
                    for ed, num, imp, pagina in fonte.execute(
                        "SELECT edicao,pagina,impressa,texto FROM paginas"
                    ):
                        if not 1 <= num <= totais[ed] or (
                            imp is not None and not re.fullmatch(r"[0-9]{1,5}", imp)
                        ):
                            raise ValueError("Paginação inválida.")
                        db.execute("INSERT INTO paginas VALUES(?,?,?)", (ed, num, imp))
                        for ato in identificar_publicacoes(pagina):
                            db.execute(
                                "INSERT OR IGNORE INTO publicacoes VALUES(?,?,?,?,?,?)",
                                (*ato, ed, num),
                            )
                    if db.execute("SELECT count(*) FROM paginas").fetchone()[0] != sum(
                        totais.values()
                    ):
                        raise ValueError("Há páginas ausentes.")
                    for ed, num, corpo in fonte.execute(
                        "SELECT edicao,pagina,corpo FROM busca ORDER BY rowid"
                    ):
                        texto = trechos_publicos(corpo)
                        if not texto:
                            continue
                        if re.search(r"[0-9@]", REFERENCIA.sub("", texto)):
                            raise ValueError("Trecho fora do padrão público.")
                        row = db.execute(
                            "INSERT INTO trechos_diario VALUES(?,?,?)", (ed, num, texto)
                        )
                        db.execute(
                            "INSERT INTO referencias VALUES(?,?,?)", (ed, num, row.lastrowid)
                        )
                    n = db.execute("SELECT count(*) FROM referencias").fetchone()[0]
                    if not n:
                        raise ValueError("Nenhum trecho liberado.")
                    datas = [e[2] for e in edicoes]
                    resumo = {
                        "origem": "diario_oficial_filtrado",
                        "versao": marca,
                        "gerado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "primeira": min(datas),
                        "ultima": max(datas),
                        "edicoes": len(edicoes),
                        "paginas": sum(totais.values()),
                        "paginas_sem_texto": sum(e[4] for e in edicoes),
                        "blocos_publicos": n,
                        "ultima_coleta_automatica": ultima,
                        "limite": AVISO,
                    }
                    db.execute(
                        "INSERT INTO resumo VALUES(?)", (json.dumps(resumo, ensure_ascii=False),)
                    )
                    db.execute(
                        "INSERT INTO trechos_diario(trechos_diario) VALUES('integrity-check')"
                    )
                if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Índice inconsistente.")
            if estado is not None and estado_sem_jornal(origem) != estado:
                raise RuntimeError("O Diário mudou durante a leitura. Repita a publicação.")
            tmp.chmod(0o644)
            tmp.replace(destino)
            return resumo
        finally:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("origem", type=Path)
    parser.add_argument("destino", type=Path)
    args = parser.parse_args()
    print(json.dumps(criar(args.origem, args.destino), ensure_ascii=False))
