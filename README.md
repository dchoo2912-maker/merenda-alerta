# merenda-alerta

[Português](#português) | [English](#english)

## Português

Ferramenta gratuita e de código aberto que ajuda agricultores familiares a encontrar chamadas públicas de
compra de alimentos para a merenda escolar (PNAE).

**Veja as chamadas abertas:** https://dchoo2912-maker.github.io/merenda-alerta/

**O problema:** cada cidade publica suas chamadas no próprio diário oficial ou site. Por isso, agricultores e
cooperativas muitas vezes não ficam sabendo ou descobrem tarde demais.

**O que já funciona:** um programa em Python que busca, no [Querido Diário](https://queridodiario.org.br/),
publicações dos últimos 60 dias de cidades do estado de São Paulo e salva cidade, data, trechos e link do
documento original.

**Próximos passos:** separar as chamadas abertas das encerradas, identificar os prazos e, no futuro, publicar um
site gratuito com alertas.

**Como usar** (Python 3.9 ou mais recente, no Mac ou Linux; não precisa instalar mais nada):

```
python3 buscar_chamadas.py
```

Os resultados ficam em `data/chamadas_sp.json`. Se alguma página falhar, rode o programa de novo.

**Atenção:** o projeto está no começo. Nem todo resultado é uma chamada aberta, e a busca não cobre todas as
cidades. Confira sempre o documento oficial. Os trechos salvos podem conter dados pessoais, como CPF: não os
publique sem revisar.

**Licença:** [MIT](LICENSE).

## English

A free, open-source tool that helps family farmers in Brazil find public purchase calls for school-meal food
(PNAE, the national school-meal program).

**See the open calls (in Portuguese):** https://dchoo2912-maker.github.io/merenda-alerta/

**The problem:** each city publishes its calls in its own official gazette or website, so farmers and
cooperatives often miss them or find out too late.

**What works today:** a Python script that searches [Querido Diário](https://queridodiario.org.br/) for notices
from the last 60 days in São Paulo state cities, and saves the city, date, excerpts and link to the original
document.

**Next steps:** separate open calls from closed ones, find the deadlines and, later, publish a free website with
alerts.

**How to use** (Python 3.9 or newer, on Mac or Linux; nothing else to install):

```
python3 buscar_chamadas.py
```

Results are saved in `data/chamadas_sp.json`. If some pages fail, run the script again.

**Please note:** this project is at an early stage. Not every result is an open call, and the search does not
cover every city. Always check the official document. Saved excerpts may contain personal data, such as CPF
numbers: do not publish them without checking.

**License:** [MIT](LICENSE).
