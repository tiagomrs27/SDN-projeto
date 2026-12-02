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

(a preencher)

## Parte C - Sem controlador, regras a mao e controlador remoto

(a preencher)
