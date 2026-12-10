# TP1 Cibersegurança: API6:2023, Unrestricted Access to Sensitive Business Flows

Demonstração prática em ambiente local e controlado: uma loja com stock limitado ("drop") cujo fluxo de compra é abusado por automação, primeiro sem defesas, depois com defesas, e por fim com um ataque adaptado que contorna as defesas.

> **Aviso:** projeto didático. Correr apenas em ambiente local. Não usar contra sistemas reais.

## Ideia central

Cada pedido do bot é válido (autenticado, bem formado). Não há nenhum erro técnico a explorar: o problema é que o fluxo de compra não tem controlos de negócio proporcionais ao seu valor. É por isso que o risco é difícil de detetar com ferramentas clássicas.

| Ato | Cenário | Resultado esperado |
|---|---|---|
| 1 | Loja sem defesas, bot com 1 conta | O bot compra os 100 bilhetes em cerca de 1 s |
| 2 | Loja com defesas, o mesmo bot | 0 compras, pedidos bloqueados (403/429). O humano compra |
| 3 | Loja com defesas, enxame de 20 containers (bot2) | O enxame esgota o stock mesmo com as defesas ligadas |

## Ambiente

| Item | Valor |
|---|---|
| Sistema | Windows com WSL2, Ubuntu 24.04 LTS |
| Docker | Docker Desktop com integração WSL2 (versões em `evidences/versoes.txt`) |
| Imagem das aplicações | `python:3.12-slim` |
| Dependências da loja | `flask==3.0.3` (SQLite incluído no Python) |
| Dependências dos bots | `requests==2.32.3` |
| Porta | `5000` (loja) |

Para gerar o ficheiro de versões:

```bash
mkdir -p evidences
{
  echo "# Ambiente (gerado em $(date))"
  lsb_release -d
  uname -r
  docker --version
  docker compose version
  python3 --version
  git --version
  docker compose exec loja python --version
  docker compose exec loja pip freeze
} > evidences/versoes.txt 2>&1
```

## Estrutura

```
tp1-api6/
├── docker-compose.yml     serviços: loja, bot, bot2 (os bots só arrancam a pedido)
├── .env                   DEFENSES=on|off (lido automaticamente pelo Compose)
├── .env.example           modelo do .env, com os parâmetros opcionais
├── loja/
│   ├── app.py             API Flask (register, login, stock, buy, admin)
│   ├── templates/index.html   página com o contador de stock ao vivo
│   ├── Dockerfile
│   └── requirements.txt
├── bot/
│   ├── bot.py             Ato 1 e 2: uma conta, várias threads
│   ├── bot2.py            Ato 3: várias contas por container, espera a idade mínima
│   ├── Dockerfile
│   └── requirements.txt
├── detect.py              deteção por utilizador e por IP (rajadas)
├── detect_agregado.py     deteção agregada (muitas contas novas / compradores)
├── run_swarm.sh           lança N containers do bot2 em paralelo
├── run_all.sh             corre os 3 atos R vezes e gera a tabela de resultados
├── diag*.py               scripts de diagnóstico usados na análise do Ato 3
├── logs/                  access.jsonl e saídas dos ensaios (não vai para o git)
├── data/                  base de dados SQLite (não vai para o git)
└── evidences/             evidências guardadas (logs, ensaios, versões)
```

## Como arrancar

```bash
cd ~/tp1-api6
cp .env.example .env          # só se o .env ainda não existir
docker compose up -d --build loja
docker compose logs loja | grep "Loja a arrancar" | tail -1
```

A linha final tem de mostrar o modo (`DEFENSES=on` ou `DEFENSES=off`). Abrir **http://localhost:5000** no browser para ver a loja.

### Alternar entre sem defesas e com defesas

O valor fica no ficheiro `.env`, para não se perder entre comandos. Depois de o alterar, recriar a loja:

```bash
echo "DEFENSES=off" > .env        # Ato 1: loja vulnerável
# ou
echo "DEFENSES=on" > .env         # Ato 2 e 3: defesas ligadas
docker compose up -d --force-recreate loja
sleep 3
docker compose exec loja printenv DEFENSES     # confirmar antes de atacar
```

Confirmar sempre o modo antes de cada ensaio: um modo errado invalida o resultado.

### Parâmetros das defesas (opcionais, no `.env`)

| Variável | Por defeito | Efeito |
|---|---|---|
| `IDADE_MIN_CONTA` | 3 | Segundos que uma conta nova espera antes de poder comprar |
| `MAX_POR_CONTA` | 2 | Bilhetes por conta |
| `RATE_BUY` | 5 | Pedidos `/buy` por utilizador por janela |
| `RATE_JANELA` | 60 | Janela do rate limit (s) |
| `MAX_REGISTOS_IP` | 3 | Registos por IP por janela |
| `JANELA_REGISTO` | 600 | Janela dos registos (s) |

## Como correr cada ato

```bash
# Repor o stock e limpar o log antes de cada ensaio
rm -f logs/access.jsonl
curl -X POST localhost:5000/admin/reset
```

**Ato 1 (DEFENSES=off):**
```bash
docker compose run --rm --no-deps bot --url http://loja:5000 --accounts 1 --threads 20 --reset | tee logs/ato1_bot.txt
```

**Ato 2 (DEFENSES=on), o mesmo bot:**
```bash
docker compose run --rm --no-deps bot --url http://loja:5000 --accounts 1 --threads 20 --reset | tee logs/ato2_bot.txt
```
Usar `--no-deps` para o Compose não recriar a loja com a configuração por defeito.

**Ato 3 (DEFENSES=on), enxame:**
```bash
./run_swarm.sh 20 | tee logs/ato3_resultado.txt
```
Cada container regista 3 contas, espera 3,5 s e compra 2 bilhetes por conta. Com 20 containers são 60 contas e até 120 tentativas para 100 bilhetes.

**Os três atos, 3 repetições cada, com tabela-resumo** (demora alguns minutos; não usar o browser entretanto):
```bash
./run_all.sh 3
cat evidences/ensaios/resumo.md
```

### Deteção sobre os logs

```bash
python3 detect.py logs/access.jsonl             # por utilizador (rajada) e por IP (registos)
python3 detect_agregado.py logs/access.jsonl    # agregada (muitas contas novas e compradores)
```

Cada pedido deixa uma linha em `logs/access.jsonl`, com o motivo do bloqueio quando existe:
```bash
grep -o '"motivo": "[a-z_]*"' logs/access.jsonl | sort | uniq -c
```

## Defesas implementadas (`DEFENSES=on`)

| Camada | O que faz | Resposta | Motivo no log |
|---|---|---|---|
| Rate limit por utilizador | Máx. 5 pedidos `/buy` por minuto por conta | 429 | `rate_limit_utilizador` |
| Limite de negócio | Máx. 2 bilhetes por conta | 403 | `limite_por_conta` |
| Fricção no registo | Máx. 3 registos por IP em 10 min | 429 | `limite_registos_ip` |
| Idade mínima da conta | A conta só compra 3 s depois de criada | 403 | `conta_recente` |

O rate limit é a primeira camada e esconde as restantes: só os primeiros pedidos de cada conta chegam às camadas seguintes. Para as ver isoladas é preciso relaxar as anteriores (por exemplo `IDADE_MIN_CONTA=0` no `.env`, ou `RATE_BUY` alto).

## Resultados (3 repetições por ato)

| Ato | Cenário | Tempo | Bilhetes do atacante | `detect.py` | `detect_agregado.py` |
|---|---|---|---|---|---|
| 1 | Sem defesas, 1 conta | 1,04 / 1,07 / 1,09 s | 100 / 100 / 100 | 1 alerta (bot) | 0 |
| 2 | Com defesas, 1 conta | 4,77 / 7,42 / 7,39 s | 0 / 0 / 0 (2000 pedidos enviados, todos bloqueados) | 1 alerta (bot) | 0 |
| 3 | Com defesas, enxame de 20 containers | 12 / 11 / 13 s | 100 / 79 / 100 (50 / 43 / 51 contas com compras) | **0** | **2** |

Leitura: as defesas travam o ataque simples. O enxame contorna-as, e a deteção por utilizador não o vê, porque cada conta faz só 2 pedidos. A deteção agregada vê-o e não alerta nos atos 1 e 2.

Os ficheiros completos de cada ensaio estão em `evidences/ensaios/`.

## Limitações conhecidas

- **Rotas `/admin/reset` e `/admin/stats` sem autenticação.** Aceitável numa demo local. Em produção ficariam fora da API pública e autenticadas.
- **Rate limit e contadores em memória.** Perdem-se ao reiniciar o container e não funcionam com várias instâncias. Em produção usar um armazenamento partilhado, como o Redis.
- **Servidor de desenvolvimento do Flask** (o aviso a vermelho no arranque). Em produção usar `gunicorn` atrás de um proxy.
- **Limite por IP.** Funciona porque cada container do enxame tem o seu IP. Num atacante real os IPs vêm de proxies residenciais ou botnets, e o controlo não chega.
- **Deteção.** O `detect.py` apanha o bot de uma conta, mas também alertou o utilizador humano que clicou várias vezes (falso positivo). O limiar tem de ser calibrado. A regra por utilizador não vê o enxame (falso negativo). A regra agregada tem custo: num lançamento real muitos utilizadores legítimos também se registam e compram ao mesmo tempo, por isso a resposta deve ser gradual (pedir verificação adicional antes de bloquear).
- **Variabilidade do Ato 3.** O ataque é probabilístico: em duas de oito corridas o enxame obteve menos de 100 bilhetes (79 numa delas). Na única corrida anómala cujo log foi guardado há um recuo de 3,7 s nos timestamps, seguido de recusas por `conta_recente`. Numa corrida monitorizada o relógio do ambiente (WSL2) recuou três vezes cerca de 3,7 s. A explicação é coerente com os dados mas não foi provada para a segunda ocorrência, cujo log não foi guardado. Como a idade da conta é calculada com `time.time()`, a melhoria seria usar um relógio monotónico (`time.monotonic()`).

## Melhorias propostas

1. Verificação forte na criação de conta (email ou telemóvel) e antiguidade mínima da conta.
2. Deteção agregada com limiares calibrados e resposta gradual.
3. Desafio de verificação humana (CAPTCHA ou prova de trabalho) no fluxo de compra.
4. Alterar o modelo de negócio do fluxo: fila de espera ou sorteio, em vez de "o mais rápido ganha".
5. Contadores num armazenamento partilhado e relógio monotónico.

## Reprodução a partir do zero

```bash
git clone <repositório> tp1-api6 && cd tp1-api6
cp .env.example .env
mkdir -p data logs
docker compose up -d --build loja
docker compose build bot bot2
./run_all.sh 3
```
