<p align="center"><img src=".github/banner.it.svg" alt="doc-distiller: Da PDF, Word, Excel e immagini a specifiche con le fonti" width="100%"></p>

<p align="right"><a href="README.md">English</a> · <b>Italiano</b></p>

# doc-distiller

**Da una cartella di documenti a pochi file di testo che un'AI legge in fretta.** PDF (anche scansionati), Word, Excel e immagini diventano specifiche divise per argomento. Ogni dato porta la fonte e la pagina.

## Perché

Far rileggere a Claude dieci PDF a ogni domanda costa molto, e un riassunto perde proprio i dettagli che servono. Qui si tolgono le **ripetizioni**, non le specifiche: campi, valori ammessi, limiti e casi particolari restano tutti.

```mermaid
flowchart LR
    A[PDF, Word, Excel, immagini] --> B[Estrazione locale]
    B --> C[File per argomento, con le fonti]
    C --> D{Controllo di copertura}
    D -- manca qualcosa --> C
    D -- PASS --> E[Pronti da usare]
```

## Il risultato

```text
2.2 Limits
    - rate limit: 45 requests per minute per api_key [1 p.1]
    - session_ttl_minutes = 30 (idle sessions expire after that) [1 p.1]
    - payloads above 512 KB are rejected with error BOOKING_TOO_LARGE [1 p.1]
```

`[1 p.1]` vuol dire «documento 1, pagina 1»: chi ha un dubbio apre quella pagina e controlla.

```text
SOURCES_CURRENT/      i documenti in vigore
SOURCES_OBSOLETE/     le versioni superate, mai cancellate
distilled/
├── 00_INDEX.txt              sempre letto: dice quale file aprire
├── 01_SOURCES_CONFLICTS.txt  fonti, contraddizioni e come sono state risolte
└── 02_API.txt, 03_…          un file per argomento
```

## Il controllo

Uno script confronta il risultato con gli originali. Su un documento di prova di 3 pagine:

```text
coverage_check: 1 extracted source(s), 1 registry entr(ies), 1 id(s) cited, 0 visual page(s)/figure(s), 17 token(s) checked
RESULT: PASS — nothing the check can see was dropped. It does not read meaning:
prose rules and figure descriptions are still yours to verify.
```

Se manca una fonte, un identificativo, un percorso o un numero, il controllo fallisce e Claude corregge. Se due documenti si contraddicono e non c'è una regola chiara, **chiede a te** e registra la decisione.

## Installazione

I comandi sono gli stessi su Windows (PowerShell), macOS e Linux:

```bash
git clone https://github.com/MarcoLavoro/doc-distiller "$HOME/.claude/skills/doc-distiller"
```

Poi apri una sessione nuova di Claude Code. Per averla in un solo progetto, usa `.claude/skills/` dentro il progetto al posto di `$HOME/.claude/skills/`.

Per aggiornarla: `git -C "$HOME/.claude/skills/doc-distiller" pull`. Il nome della cartella deve restare `doc-distiller`.

Poi installa solo le librerie dei formati che ti servono. Per PDF, Word ed Excel:

```bash
pip install pymupdf python-docx openpyxl
```

L'elenco completo è in [`scripts/requirements.txt`](scripts/requirements.txt).

## Come si usa

Indica la cartella e chiedi:

- «trasforma questa documentazione in specifiche leggibili»
- «questo documento ha una versione nuova, aggiorna»
- «aggiungi questo file alle specifiche»
- «scrivi le istruzioni per far costruire il progetto a un'AI»

Non serve per un riassunto al volo di un solo documento.

## Prove

**La richiesta:** riassumere pochi documenti inventati, che in un punto si contraddicono e hanno una formula senza valore.

| Cosa ha fatto Claude | Senza skill | Con la skill |
|---|---|---|
| Ha tenuto tutti i 9 dati controllati | 3 su 3 | 3 su 3 |
| Ha segnalato la contraddizione tra due documenti | 3 su 3 | 3 su 3 |
| Non ha inventato il valore mancante | 3 su 3 | 3 su 3 |
| Ha messo la fonte accanto a ogni dato | 0 su 3 | **3 su 3** (37-42 citazioni) |

Con così pochi documenti Claude non ha perso niente neanche senza skill. La differenza è poter controllare: con la skill ogni dato dice da dove viene, senza c'è una sola riga di fonte per file. Il risultato è anche più lungo: 6-8 mila caratteri invece di circa 4 mila. Le raccolte grandi, dove è più facile perdere dati, non sono state provate.

**Lo script di estrazione** ha letto PDF, Word ed Excel, e ha segnalato schemi, immagini, revisioni e formule senza valore.

**Parte da sola?** 3 volte su 3.

**Quanto consuma:** circa il 25% in più a richiesta.

> [!NOTE]
> Le prove sono piccole apposta, per non sprecare token: 3 con la skill e 3 senza per ogni caso, con Sonnet, su progetti e richieste inventati in italiano. Sono un indizio, non una dimostrazione. I voti li ha dati un giudice automatico, poi sono stati ricontrollati sulle risposte e sui file. In queste prove Claude non aveva il terminale, quindi lo script è stato provato a parte. Fatte il 29 dicembre 2026 con Claude Code 2.1.358 su Windows.

## Cosa c'è dentro

| File | A cosa serve |
|---|---|
| [`SKILL.md`](SKILL.md) | I principi e il percorso |
| [`scripts/extract_text.py`](scripts/extract_text.py) | Estrae il testo e segnala pagine scansionate e figure |
| [`scripts/coverage_check.py`](scripts/coverage_check.py) | Controlla che non manchi nulla |
| [`scripts/measure_tokens.py`](scripts/measure_tokens.py) | Stima il peso di ogni file |
| [`references/`](references) | Formato dei file, aggiornamenti, estrazione, file di istruzioni |

## Requisiti e limiti

- Python 3.9 o successivo. L'estrazione avviene sul tuo computer, senza servizi esterni. I testi e le pagine che Claude legge passano invece dal modello, come in ogni sessione.
- `pymupdf` ha licenza AGPL-3.0 o commerciale: controlla che vada bene per il tuo caso.
- La cartella `_extracted/` contiene i testi in chiaro: tienila fuori da git, e cancellala se i documenti sono riservati.
- Il controllo vede identificativi e numeri, non il significato delle frasi: una rilettura resta utile.
- Provata su Windows, non ancora su macOS e Linux.

## Le altre skill

| Skill | Cosa fa |
|---|---|
| [`cleanup-discipline`](https://github.com/MarcoLavoro/cleanup-discipline) | Pulizia di fine lavoro e controllo dei segreti nei commit |
| [`precision`](https://github.com/MarcoLavoro/precision) | Una fonte per ogni dato, niente «funziona» senza averlo eseguito |
| [`project-mapper`](https://github.com/MarcoLavoro/project-mapper) | Usa e aggiorna la mappa di un progetto |
| [`project-mapper-setup`](https://github.com/MarcoLavoro/project-mapper-setup) | Crea la mappa di un progetto |
| [`unity-project-mapper`](https://github.com/MarcoLavoro/unity-project-mapper) | Usa e aggiorna la mappa di un progetto Unity |
| [`unity-project-mapper-setup`](https://github.com/MarcoLavoro/unity-project-mapper-setup) | Crea la mappa di un progetto Unity |
| [`workflow-audit`](https://github.com/MarcoLavoro/workflow-audit) | Misura dove finiscono i token nelle sessioni |
| [`workflow-principles`](https://github.com/MarcoLavoro/workflow-principles) | Dodici regole per impostare il lavoro |

## Licenza

Copyright (c) 2026 MarcoLavoro. [PolyForm Strict 1.0.0](LICENSE.md): puoi usare la skill per scopi non commerciali. Non puoi ridistribuirla, modificarla né crearne opere derivate.
