# Lab 1 - Mininet

Virtualizacao de Redes e SDN - ERSC - ESTG IPVC - 2026/2027

## Parte 0 - Preparacao da VM

Usamos a imagem oficial do Mininet 2.3.0 (Ubuntu 20.04) no VirtualBox, com o
adaptador 1 em NAT e o adaptador 2 em Host-only para entrar por SSH.

Versoes instaladas:

| Componente   | Versao |
|--------------|--------|
| Mininet      | 2.3.0  |
| Open vSwitch | 2.13.1 |
| Ryu          | 4.34   |

O teste `sudo mn --test pingall` deu `Results: 0% dropped (2/2 received)`,
por isso o ambiente ficou a funcionar.

---

## Parte A - Primeiros passos no CLI

Arrancamos a rede com:

```
sudo mn --topo single,3 --mac
```

### A.1 - Topologia

Saida do comando `net`:

```
h1 h1-eth0:s1-eth1
h2 h2-eth0:s1-eth2
h3 h3-eth0:s1-eth3
s1 lo:  s1-eth1:h1-eth0 s1-eth2:h2-eth0 s1-eth3:h3-eth0
c0
```

Desenho da topologia:

```
                 c0 (controlador)
                  |
                  | OpenFlow
                  |
  h1 ---------- [s1] ---------- h3
 10.0.0.1         |           10.0.0.3
                  |
                  h2
               10.0.0.2
```

E uma topologia em estrela com 1 switch (s1) e 3 hosts. O h1 esta ligado a
porta 1 do switch, o h2 a porta 2 e o h3 a porta 3. O controlador c0 nao esta
ligado aos hosts, so fala com o switch atraves do OpenFlow.

### A.2 - Porque e que o primeiro ping e mais lento?

Primeiro vimos as regras do switch antes do ping:

```
mininet> sh ovs-ofctl dump-flows s1
```

Nao apareceu nada, ou seja, a tabela de fluxos estava vazia.

Depois fizemos o ping:

```
mininet> h1 ping -c 3 h2
64 bytes from 10.0.0.2: icmp_seq=1 ttl=64 time=1.75 ms
64 bytes from 10.0.0.2: icmp_seq=2 ttl=64 time=0.338 ms
64 bytes from 10.0.0.2: icmp_seq=3 ttl=64 time=0.097 ms
```

E voltamos a ver as regras (resumido):

```
n_packets=0, idle_timeout=60, arp, s1-eth2 -> s1-eth1, arp_op=2
n_packets=0, idle_timeout=60, arp, s1-eth2 -> s1-eth1, arp_op=1
n_packets=0, idle_timeout=60, arp, s1-eth1 -> s1-eth2, arp_op=2
n_packets=2, idle_timeout=60, icmp, 10.0.0.1 -> 10.0.0.2, icmp_type=8
n_packets=2, idle_timeout=60, icmp, 10.0.0.2 -> 10.0.0.1, icmp_type=0
```

O primeiro ping demorou 1.75 ms e os outros entre 0.1 e 0.3 ms. Isto acontece
porque no inicio o switch nao tem nenhuma regra. Quando chega um pacote que
nao corresponde a nenhuma regra, o switch:

1. envia o pacote ao controlador (PACKET_IN)
2. o controlador decide o que fazer e devolve o pacote (PACKET_OUT)
3. o controlador instala uma regra no switch (FLOW_MOD)

No primeiro ping isto acontece varias vezes (pedido ARP, resposta ARP, echo
request e echo reply), por isso demora mais. Nos pings seguintes o switch ja
tem as regras e encaminha os pacotes sozinho, sem ir ao controlador.

Os contadores provam isto: as regras ICMP tem `n_packets=2` e nao 3, porque o
primeiro pacote de cada sentido foi tratado pelo controlador e so os pacotes
2 e 3 usaram a regra. As regras ARP tem `n_packets=0` pela mesma razao.

Tambem reparamos que:
- as regras sao muito especificas (porta, MAC, IP e tipo de ICMP), ou seja, o
  controlador cria uma regra para cada fluxo
- as regras tem `idle_timeout=60`, por isso sao apagadas ao fim de 60 segundos
  sem trafego

### A.3 - Debito com iperf

```
mininet> iperf h1 h2
*** Iperf: testing TCP bandwidth between h1 and h2
*** Results: ['33.0 Gbits/sec', '33.2 Gbits/sec']
```

O debito foi de cerca de 33 Gbit/s, que e muito mais do que uma placa de rede
normal (1 ou 10 Gbit/s). Isto acontece porque nao existe nenhum cabo real:

- os hosts sao processos dentro da mesma VM e os links sao interfaces virtuais
  (pares veth), por isso enviar um pacote e so copiar dados na memoria
- os links nao tem limite de largura de banda, atraso nem perdas, porque nao
  usamos a opcao `--link tc`
- depois do primeiro pacote o trafego ja nao passa pelo controlador

O unico limite e o CPU e a memoria da VM, por isso este valor muda de PC para
PC e nao representa uma rede real. Para simular links reais e preciso usar o
TCLink com bw, delay e loss (Parte B).

### A.4 - pingall com o link s1-h1 em baixo

```
mininet> link s1 h1 down
mininet> pingall
*** Ping: testing ping reachability
h1 -> X X
h2 -> X h3
h3 -> X h2
*** Results: 66% dropped (2/6 received)

mininet> link s1 h1 up
mininet> pingall
*** Ping: testing ping reachability
h1 -> h2 h3
h2 -> h1 h3
h3 -> h1 h2
*** Results: 0% dropped (6/6 received)
```

Com o link s1-h1 em baixo o h1 fica isolado. Falham os 4 pings que envolvem o
h1 (h1->h2, h1->h3, h2->h1 e h3->h1), por isso da 66% de perdas. O h2 e o h3
continuam a comunicar porque o caminho entre eles nao usa esse link.

Como a topologia e em estrela, cada host so tem uma ligacao ao switch e nao
existe outro caminho. Quando voltamos a ligar o link a rede volta a funcionar
a 100%.

---

## Parte B - Topologias com a API Python

Ficheiros:
- `topologias/dois_sites.py` - topologia com dois sites ligados por um link WAN
- `experiencias/medir.py` - script que corre as experiencias e grava o CSV
- `experiencias/resultados.csv` - resultados das medicoes

### B.1 - Validar o modelo (bw=10, delay=20ms)

Previsao (antes de medir):
- RTT a1-b1: o delay de 20 ms e aplicado em cada sentido do link s1-s2, por
  isso o RTT deve ser cerca de 2 x 20 = 40 ms
- Debito: o link esta limitado a 10 Mbit/s, por isso o iperf deve dar um
  pouco menos (cerca de 9.5 Mbit/s) por causa dos cabecalhos TCP/IP e do
  arranque lento do TCP

Medicao (`sudo python3 dois_sites.py`):

```
mininet> a1 ping -c 10 b1
rtt min/avg/max/mdev = 40.656/41.388/42.182/0.412 ms

mininet> iperf a1 b1
*** Results: ['9.44 Mbits/sec', '11.7 Mbits/sec']
```

| Metrica | Previsto    | Medido      |
|---------|-------------|-------------|
| RTT     | ~40 ms      | 41.4 ms     |
| Debito  | ~9.5 Mbit/s | 9.44 Mbit/s |

A medicao ficou muito perto da previsao. O RTT deu mais 1.4 ms do que o
previsto por causa do processamento no switch e nas interfaces virtuais
(os links dos hosts nao tem delay configurado mas nao sao instantaneos).

O debito ficou abaixo de 10 Mbit/s por causa dos cabecalhos e do controlo
de congestionamento do TCP. O valor do cliente (11.7 Mbit/s) e maior do que
o link porque o cliente conta os dados que escreveu no socket, incluindo os
que ainda estavam em buffers. O valor certo e o do servidor (9.44 Mbit/s),
que conta o que chegou realmente.

### B.2 - Plano de experiencias

Nao corremos as 27 combinacoes. Escolhemos um caso base (bw=10, delay=20ms,
loss=0) e variamos um parametro de cada vez, mantendo os outros iguais. Assim
conseguimos ver o efeito de cada parametro sozinho:

- perda: 0, 1 e 5 % (bw=10, delay=20ms)
- atraso: 5, 20 e 50 ms (bw=10, loss=0)
- largura de banda: 1, 10 e 100 Mbit/s (delay=20ms, loss=0)

Juntamos ainda 2 experiencias com atraso e perda ao mesmo tempo (delay 5ms e
50ms com loss=1%), porque a teoria diz que o efeito do atraso no TCP so
aparece quando ha perdas. No total sao 9 combinacoes, cada uma repetida 3
vezes (27 medicoes, ~11 minutos), para ver se os resultados sao estaveis.

Para cada combinacao o script cria a rede, faz um pingAll para instalar as
regras, mede o RTT com `ping -c 10` e o debito com `iperf` durante 10 s, e
grava tudo no `resultados.csv`. O script nao abre o CLI.

Para repetir: `sudo python3 experiencias/medir.py` (a partir da pasta lab1/)

### B.3 - Resultados e analise

Medias das 3 repeticoes:

| bw (Mbit/s) | delay | loss | RTT medio (ms) | Debito medio (Mbit/s) | Desvio padrao |
|-------------|-------|------|----------------|-----------------------|---------------|
| 10          | 20ms  | 0%   | 41.5           | 9.48                  | 0.01          |
| 10          | 20ms  | 1%   | 41.3           | 4.57                  | 0.65          |
| 10          | 20ms  | 5%   | 41.5           | 1.41                  | 0.23          |
| 10          | 5ms   | 0%   | 11.2           | 9.51                  | 0.01          |
| 10          | 50ms  | 0%   | 101.5          | 9.37                  | 0.01          |
| 1           | 20ms  | 0%   | 41.5           | 0.96                  | 0.00          |
| 100         | 20ms  | 0%   | 41.5           | 90.0                  | 0.36          |
| 10          | 5ms   | 1%   | 10.9           | 9.36                  | 0.09          |
| 10          | 50ms  | 1%   | 101.4          | 1.97                  | 0.67          |

**Como varia o debito TCP com a perda?**

A perda tem um efeito enorme. So 1% de perda corta o debito para menos de
metade (9.48 -> 4.57 Mbit/s) e com 5% fica em 1.41 Mbit/s, ou seja, cerca de
15% da capacidade do link. Isto acontece porque o TCP pensa que cada pacote
perdido e sinal de congestionamento e reduz a janela de envio para metade.
Com perdas frequentes a janela nunca chega a crescer o suficiente para
encher o link.

Com perdas os resultados tambem variam mais entre repeticoes (desvio padrao
de 0.65 contra 0.01 sem perdas), porque as perdas sao aleatorias.

**Como varia o debito TCP com o atraso (mantendo a largura de banda)?**

Depende de haver perdas ou nao:

- Sem perdas, o atraso quase nao mexe no debito (9.51 / 9.48 / 9.37 Mbit/s
  para 5 / 20 / 50 ms). A janela do TCP cresce ate encher o link, so demora
  um pouco mais a la chegar quando o RTT e maior.
- Com 1% de perda, o atraso tem muito impacto (9.36 / 4.57 / 1.97 Mbit/s).
  O TCP precisa de pelo menos um RTT para recuperar de cada perda, por isso
  quanto maior o RTT mais tempo passa com a janela pequena.

Isto confirma a formula de Mathis, que diz que o debito do TCP com perdas e
aproximadamente:

```
debito = (MSS / RTT) x (1.22 / sqrt(p))
```

Ou seja, o debito e inversamente proporcional ao RTT. Passar de 20 para 50 ms
(RTT 2.45x maior) baixou o debito 2.3x (4.57 -> 1.97), muito perto do que a
formula preve. Com 5 ms a formula da mais do que 10 Mbit/s, por isso o limite
passa a ser o proprio link (9.36 Mbit/s).

**Outras observacoes**

- Largura de banda: o debito acompanha sempre o limite do link (0.96 / 9.48 /
  90.0 Mbit/s), ficando 4 a 10% abaixo por causa dos cabecalhos TCP/IP.
- O RTT so depende do atraso (cerca de 2 x delay + 1 ms). A perda e a
  largura de banda nao o alteram.
- Com loss=5% o ping teve em media 13% de perdas e nao 5%. Isto e porque o
  Mininet aplica a perda nas duas pontas do link: o pedido e a resposta podem
  ambos perder-se, por isso a perda de ida e volta e ~1-(0.95 x 0.95) = 9.75%
  (com so 10 pings o valor varia bastante). Isto tambem quer dizer que o TCP
  perde ACKs, o que ajuda a explicar porque o debito cai tanto.
## Parte C - Sem controlador, regras a mao e controlador remoto

(a preencher)
