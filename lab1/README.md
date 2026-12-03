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

### C1 - Rede sem controlador

```
sudo mn --topo single,3 --mac --controller none

mininet> pingall
h1 -> X X
h2 -> X X
h3 -> X X
*** Results: 100% dropped (0/6 received)

mininet> sh ovs-ofctl dump-flows s1
(vazio)

mininet> sh ovs-vsctl get-fail-mode s1
secure
```

O pingall falha a 100% porque o switch nao tem nenhuma regra na tabela de
fluxos e tambem nao tem controlador a quem perguntar o que fazer.

A politica que o switch segue esta definida no fail-mode, que o Mininet poe
em `secure`. Neste modo, quando o switch nao tem controlador, nao faz nada
sozinho: so usa as regras que ja tem na tabela. Como a tabela esta vazia,
todos os pacotes sao descartados (incluindo os pedidos ARP, por isso os
hosts nem conseguem descobrir os MACs uns dos outros).

A alternativa seria o fail-mode `standalone`, em que o switch passa a
funcionar como um switch normal de aprendizagem (L2) quando perde o
controlador.

Isto mostra a ideia principal do SDN: o switch so executa (plano de dados) e
quem decide e o controlador (plano de controlo). Sem controlador e sem
regras, o switch nao sabe o que fazer aos pacotes.

### C2 - Fazer de controlador a mao

**Regras por porta**

```
mininet> sh ovs-ofctl add-flow s1 in_port=1,actions=output:2
mininet> sh ovs-ofctl add-flow s1 in_port=2,actions=output:1
mininet> pingall
h1 -> h2 X
h2 -> h1 X
h3 -> X X
*** Results: 66% dropped (2/6 received)

mininet> sh ovs-ofctl dump-flows s1
cookie=0x0, duration=19.960s, table=0, n_packets=7, n_bytes=406, in_port="s1-eth1" actions=output:"s1-eth2"
cookie=0x0, duration=19.939s, table=0, n_packets=7, n_bytes=406, in_port="s1-eth2" actions=output:"s1-eth1"
```

Com estas duas regras o h1 e o h2 comunicam e o h3 fica isolado, porque nao
existe nenhuma regra para a porta 3 e o switch descarta os pacotes que nao
correspondem a nenhuma regra.

Cada regra tem 7 pacotes e nao so os pings entre h1 e h2. Isto acontece
porque a regra apanha tudo o que entra pela porta 1, sem olhar para o
destino: pedidos ARP, pings para o h2 e tambem as tentativas do h1 de chegar
ao h3, que vao parar ao h2 (que as ignora). Na pratica estas regras
funcionam como um cabo virtual entre a porta 1 e a porta 2.

**Regra unica com actions=normal**

```
mininet> sh ovs-ofctl del-flows s1
mininet> sh ovs-ofctl add-flow s1 actions=normal
mininet> pingall
h1 -> h2 h3
h2 -> h1 h3
h3 -> h1 h2
*** Results: 0% dropped (6/6 received)

mininet> sh ovs-ofctl dump-flows s1
cookie=0x0, duration=1.030s, table=0, n_packets=16, n_bytes=1344, actions=NORMAL
```

**Diferenca entre as duas abordagens**

|                | Regras por porta (`output:N`)        | `actions=normal`                                    |
|----------------|--------------------------------------|-----------------------------------------------------|
| Quem decide    | Nos (fazemos de controlador)         | O proprio switch                                    |
| Como funciona  | Encaminhamento fixo, porta a porta   | Switch L2 normal: aprende MACs e faz flood          |
| Resultado      | So h1-h2, h3 isolado                 | Todos comunicam                                     |
| Controlo       | Total, decidimos o que passa         | Nenhum, o switch decide sozinho                     |

Com as regras `output:N` o switch e "burro": faz so o que as regras mandam e
nos controlamos exatamente quem fala com quem (por isso conseguimos isolar o
h3). Isto e o modelo SDN, so que feito a mao.

Com `actions=normal` o encaminhamento volta a ser decidido dentro do switch,
como numa rede tradicional (aprendizagem de MACs). E mais simples e tudo
funciona, mas perdemos o controlo: nao da para isolar o h3 nem aplicar
politicas, a nao ser que se juntem regras mais especificas com prioridade
maior.

### C3 - Controlador remoto (Ryu)

Usamos 3 terminais:

```
# terminal 1 - controlador
ryu-manager ryu.app.simple_switch_13

# terminal 2 - captura
sudo tcpdump -i lo -w ~/lab1-openflow.pcap tcp port 6653

# terminal 3 - rede
sudo mn --topo single,3 --mac --controller remote,ip=127.0.0.1,port=6653 --switch ovsk,protocols=OpenFlow13
```

Ping e regras instaladas:

```
mininet> h1 ping -c 3 h2
64 bytes from 10.0.0.2: icmp_seq=1 ttl=64 time=12.7 ms
64 bytes from 10.0.0.2: icmp_seq=2 ttl=64 time=0.384 ms
64 bytes from 10.0.0.2: icmp_seq=3 ttl=64 time=0.115 ms

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
n_packets=4, n_bytes=336, priority=1,in_port="s1-eth2",dl_src=00:00:00:00:00:02,dl_dst=00:00:00:00:00:01 actions=output:"s1-eth1"
n_packets=3, n_bytes=238, priority=1,in_port="s1-eth1",dl_src=00:00:00:00:00:01,dl_dst=00:00:00:00:00:02 actions=output:"s1-eth2"
n_packets=3, n_bytes=182, priority=0 actions=CONTROLLER:65535
```

Saida do Ryu (um `packet in` por cada PACKET_IN, formato: dpid origem destino porta):

```
packet in 1 00:00:00:00:00:01 ff:ff:ff:ff:ff:ff 1
packet in 1 00:00:00:00:00:02 00:00:00:00:00:01 2
packet in 1 00:00:00:00:00:01 00:00:00:00:00:02 1
```

**Mensagens OpenFlow no Wireshark (filtro `openflow_v4`)**

Primeiro, quando o switch se liga ao controlador:

1. `OFPT_HELLO` (nos dois sentidos) - negociam a versao do OpenFlow (1.3)
2. `OFPT_FEATURES_REQUEST` / `OFPT_FEATURES_REPLY` - o controlador pergunta
   ao switch quem e (datapath id, numero de tabelas, capacidades)
3. `OFPT_PORT_STATUS` e `OFPT_MULTIPART_REQUEST (PORT_DESC)` - informacao
   sobre as portas do switch
4. `OFPT_FLOW_MOD` - o Ryu instala logo a regra table-miss (prioridade 0,
   `actions=CONTROLLER`)
5. `OFPT_ECHO_REQUEST` / `OFPT_ECHO_REPLY` - keepalive periodico para ver se
   a ligacao continua ativa

Depois, quando o h1 faz o primeiro ping:

| Pacote | Mensagem   | O que e                                                        |
|--------|------------|----------------------------------------------------------------|
| 32     | PACKET_IN  | ARP request do h1 (broadcast), sem regra no switch              |
| 34     | PACKET_OUT | O Ryu manda fazer flood. Nao ha FLOW_MOD porque e broadcast     |
| 36     | PACKET_IN  | ARP reply do h2 para o h1                                       |
| 37     | FLOW_MOD   | O Ryu ja conhece os dois MACs e instala a regra h2 -> h1        |
| 39     | PACKET_OUT | O ARP reply segue para o h1                                     |
| 41     | PACKET_IN  | Primeiro echo request (ICMP) do h1 para o h2                    |
| 42     | FLOW_MOD   | Regra h1 -> h2                                                  |

A partir daqui nao ha mais PACKET_IN: o echo reply e os pings 2 e 3 usam as
regras que ja estao no switch. Por isso o primeiro ping demorou 12.7 ms e os
outros menos de 0.4 ms. (Com o Ryu o primeiro ping e mais lento do que com o
controlador do Mininet na Parte A, 1.75 ms, porque o Ryu e feito em Python.)

**Regras instaladas pelo Ryu**

- `priority=0, actions=CONTROLLER` - regra table-miss. Tudo o que nao
  corresponde a outra regra vai para o controlador. No OpenFlow 1.3 sem esta
  regra o switch descartava os pacotes. Tem 3 pacotes, que sao os 3 PACKET_IN.
- `priority=1` com `in_port`, `dl_src` e `dl_dst` - uma regra por cada par de
  MACs e sentido. Sao regras so de nivel 2 (MACs), por isso servem para todo
  o trafego entre esses hosts (ARP, ICMP, TCP...). Nao tem idle_timeout, por
  isso ficam permanentes.

Comparando com o controlador por omissao do Mininet (Parte A), que instalava
uma regra para cada fluxo exato (com IPs e tipo ICMP) e com idle_timeout=60,
o simple_switch_13 do Ryu funciona como um learning switch L2 simples.



---

## Desafios

### Nivel 1 - Falha de ligacao (linear,4)

    sudo mn --topo linear,4 --mac

    h1 - s1 - s2 - s3 - s4 - h4

Ping continuo de h1 para h4 e, ao fim de 5 s, o link s2-s3 e desligado
durante 10 s:

    mininet> h1 ping -O -c 40 h4 > /tmp/ping.txt &
    mininet> py [__import__('time').sleep(5), net.configLinkStatus('s2','s3','down'), __import__('time').sleep(10), net.configLinkStatus('s2','s3','up'), __import__('time').sleep(30)]
    mininet> sh cat /tmp/ping.txt
    64 bytes from 10.0.0.4: icmp_seq=1 ttl=64 time=12.0 ms
    64 bytes from 10.0.0.4: icmp_seq=2 ttl=64 time=2.85 ms
    ...
    64 bytes from 10.0.0.4: icmp_seq=6 ttl=64 time=0.126 ms
    no answer yet for icmp_seq=7
    no answer yet for icmp_seq=8
    ...
    no answer yet for icmp_seq=16
    64 bytes from 10.0.0.4: icmp_seq=17 ttl=64 time=1.21 ms
    64 bytes from 10.0.0.4: icmp_seq=18 ttl=64 time=0.128 ms
    ...
    64 bytes from 10.0.0.4: icmp_seq=40 ttl=64 time=0.122 ms

    --- 10.0.0.4 ping statistics ---
    40 packets transmitted, 30 received, 25% packet loss, time 39812ms

Usamos o `py` para fazer tudo num so comando, porque a escrever os comandos
a mao o ping acabava antes de o link ser desligado.

O que aconteceu:
- pings 1 a 6: funcionam normalmente (o 1.o e mais lento porque vai ao
  controlador)
- pings 7 a 16: perdem-se todos. Sao 10 pings, exatamente os 10 segundos em
  que o link esteve em baixo
- a partir do ping 17: volta a funcionar logo que o link e reposto

Na topologia linear so existe um caminho entre h1 e h4, por isso quando o
link s2-s3 cai nao ha alternativa e todo o trafego se perde. O controlador
por omissao do Mininet tambem nao faz nada: as regras continuam instaladas
no switch e mandam os pacotes para a porta que esta em baixo. Quando o link
volta, as mesmas regras voltam a funcionar e o ping recupera sem o
controlador ter de intervir.

Para a rede recuperar sozinha seria preciso uma topologia com caminhos
redundantes e um controlador que detetasse a falha (por exemplo pelos
eventos de PORT_STATUS) e instalasse regras por outro caminho, ou grupos
fast_failover no OpenFlow.

### Nivel 2 - Data center em miniatura (fat-tree k=4)

Ficheiro: `topologias/fattree.py`

A fat-tree com k=4 tem 4 pods. Cada pod tem 2 switches de agregacao e 2 de
edge, e cada edge tem 2 hosts. Por cima ha 4 switches core:

| Camada     | Formula   | Quantidade |
|------------|-----------|------------|
| Core       | (k/2)^2   | 4          |
| Agregacao  | k x k/2   | 8          |
| Edge       | k x k/2   | 8          |
| Hosts      | k^3/4     | 16         |
| Links      |           | 48         |

Ligacoes:
- cada edge liga as 2 agregacoes do seu pod e a 2 hosts (100 Mbit/s)
- a agregacao i de cada pod liga aos core i*2 e i*2+1 (10 Mbit/s), por isso
  cada core fica ligado a uma agregacao de cada pod

Demos dpids explicitos aos switches porque o Mininet tira o dpid dos
numeros do nome, e c1, a1 e e1 ficavam todos com dpid 1.

Validacao (`sudo python3 fattree.py`):

    *** Validacao: 20 switches (4 core, 8 agregacao, 8 edge), 16 hosts, 48 links

    mininet> net
    h1 h1-eth0:e1-eth3
    h2 h2-eth0:e1-eth4
    ...
    a1 lo:  a1-eth1:c1-eth1 a1-eth2:c2-eth1 a1-eth3:e1-eth1 a1-eth4:e2-eth1
    a2 lo:  a2-eth1:c3-eth1 a2-eth2:c4-eth1 a2-eth3:e1-eth2 a2-eth4:e2-eth2
    ...
    c1 lo:  c1-eth1:a1-eth1 c1-eth2:a3-eth1 c1-eth3:a5-eth1 c1-eth4:a7-eth1
    ...
    e1 lo:  e1-eth1:a1-eth3 e1-eth2:a2-eth3 e1-eth3:h1-eth0 e1-eth4:h2-eth0
    ...

O `net` confirma a estrutura: o c1 liga a a1, a3, a5 e a7 (uma agregacao
por pod), o a1 liga a c1, c2, e1 e e2, e o e1 liga a a1, a2, h1 e h2. Os
links core-agregacao ficaram a 10 Mbit/s e os outros a 100 Mbit/s.

Nao corremos o pingall porque a fat-tree tem muitos ciclos (cada edge tem 2
caminhos para cima e cada agregacao tem 2 cores). Sem STP ou um controlador
que conheca a topologia, os pedidos ARP (broadcast) ficavam a circular para
sempre e criavam uma tempestade de broadcast. E por isso que nos data
centers reais com fat-tree se usa SDN ou ECMP para escolher os caminhos.
