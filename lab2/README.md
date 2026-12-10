# Lab 2 – OVS e regras OpenFlow à mão

Virtualização de Redes e SDN – ERSC – ESTG IPVC – 2026/2027

Topologia usada em todo o lab (`topologias/lab2.py`), arrancada a partir da pasta `lab2/` com:

```
sudo python3 topologias/lab2.py
```

| Host | IP | MAC | Ligado a |
|---|---|---|---|
| h1 | 10.0.0.1 | 00:00:00:00:00:01 | s1, porta 1 |
| h2 | 10.0.0.2 | 00:00:00:00:00:02 | s1, porta 2 |
| h3 | 10.0.0.3 | 00:00:00:00:00:03 | s2, porta 1 |
| h4 | 10.0.0.4 | 00:00:00:00:00:04 | s2, porta 2 |
| s1 ↔ s2 | — | — | porta 3 de cada switch |

Sem regras, o `pingall` falha por completo, porque os switches não têm controlador nem regras instaladas:

```
mininet> pingall
*** Results: 100% dropped (0/12 received)
```

---

## Parte A – Anatomia de uma regra

### A.1 – `dump-flows` depois do primeiro ping

Regras instaladas:

```
sh ovs-ofctl -O OpenFlow13 add-flow s1 "priority=100,in_port=1,actions=output:2"
sh ovs-ofctl -O OpenFlow13 add-flow s1 "priority=100,in_port=2,actions=output:1"
```

```
mininet> h1 ping -c 3 h2
64 bytes from 10.0.0.2: icmp_seq=1 ttl=64 time=0.773 ms
64 bytes from 10.0.0.2: icmp_seq=2 ttl=64 time=0.069 ms
64 bytes from 10.0.0.2: icmp_seq=3 ttl=64 time=0.088 ms
3 packets transmitted, 3 received, 0% packet loss

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 cookie=0x0, duration=18.717s, table=0, n_packets=5, n_bytes=378, priority=100,in_port="s1-eth1" actions=output:"s1-eth2"
 cookie=0x0, duration=13.489s, table=0, n_packets=5, n_bytes=378, priority=100,in_port="s1-eth2" actions=output:"s1-eth1"
```

| Campo | Valor (1.ª regra) | Significado |
|---|---|---|
| `table=0` | 0 | A regra está na tabela 0, onde começa o pipeline |
| `priority=100` | 100 | Prioridade usada quando várias regras coincidem |
| `in_port="s1-eth1"` | porta 1 | Match: apanha tudo o que entra pela porta do h1 |
| `actions=output:"s1-eth2"` | porta 2 | Envia esses pacotes para a porta do h2 |
| `n_packets` / `n_bytes` | 5 / 378 | Pacotes e bytes apanhados pela regra |
| `duration` | 18.7 s | Tempo desde que a regra foi instalada |

**Porque 5 pacotes e 378 bytes em cada sentido?** O ping enviou 3 pedidos ICMP e recebeu 3 respostas, mas antes disso houve resolução ARP. Em cada sentido passaram 3 pacotes ICMP (98 bytes cada, ou seja 294 bytes) e 2 pacotes ARP (42 bytes cada, ou seja 84 bytes): 3 + 2 = 5 pacotes e 294 + 84 = 378 bytes. As regras por porta não distinguem protocolos, por isso apanham tanto o ICMP como o ARP. Ao contrário do lab 1, aqui não há controlador: o primeiro pacote não é mais lento por ir ao controlador, porque as regras já estavam instaladas antes do ping.

### A.2 – Regra de prioridade 200 com `idle_timeout=10`

```
sh ovs-ofctl -O OpenFlow13 add-flow s1 "priority=200,in_port=1,idle_timeout=10,actions=drop"
```

```
mininet> h1 ping -c 3 h2
3 packets transmitted, 0 received, 100% packet loss

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 cookie=0x0, duration=138.331s, table=0, n_packets=5, n_bytes=378, priority=100,in_port="s1-eth2" actions=output:"s1-eth1"
 cookie=0x0, duration=25.722s, table=0, n_packets=0, n_bytes=0, priority=100,in_port="s1-eth1" actions=output:"s1-eth2"
 cookie=0x0, duration=22.281s, table=0, n_packets=6, n_bytes=420, idle_timeout=10, priority=200,in_port="s1-eth1" actions=drop
```

**Porque falha o ping:** os pacotes do h1 coincidem com duas regras, a de prioridade 100 (`output:2`) e a de prioridade 200 (`drop`). Ganha sempre a de prioridade mais alta, por isso tudo o que o h1 envia é descartado. Os contadores confirmam isto: a regra de drop tem `n_packets=6` (3 pedidos ICMP de 98 bytes e 3 pedidos ARP de 42 bytes, num total de 420 bytes), enquanto a regra `in_port=1,output:2` ficou com `n_packets=0`, porque nenhum pacote lá chegou.

**O que acontece passados 10 segundos:** o `idle_timeout=10` faz com que o switch apague a regra automaticamente depois de 10 segundos sem nenhum pacote que lhe corresponda. Enquanto o h1 continua a tentar resolver o ARP, o contador é refrescado e a regra mantém-se. Quando o h1 deixa de enviar, a regra desaparece sozinha, sem ninguém lhe tocar. A partir daí volta a valer a regra de prioridade 100 e o ping funciona outra vez:

```
mininet> h1 ping -c 3 h2
64 bytes from 10.0.0.2: icmp_seq=1 ttl=64 time=0.494 ms
64 bytes from 10.0.0.2: icmp_seq=2 ttl=64 time=0.070 ms
64 bytes from 10.0.0.2: icmp_seq=3 ttl=64 time=0.103 ms
3 packets transmitted, 3 received, 0% packet loss
```

**Contadores por porta (`dump-ports`)**, depois do ping bloqueado:

```
port "s1-eth1": rx pkts=8, bytes=672, drop=0 ...  tx pkts=5, bytes=378
port "s1-eth2": rx pkts=5, bytes=378, drop=0 ...  tx pkts=5, bytes=378
port "s1-eth3": rx pkts=0, bytes=0 ...            tx pkts=0, bytes=0
```

A porta 1 recebeu mais 3 pacotes do que a porta 2 enviou (672 − 378 = 294 bytes, ou seja 3 pacotes ICMP de 98 bytes). São os pings descartados pela regra de prioridade 200. O campo `drop=0` da porta não os conta, porque refere-se a descartes da própria interface e não a descartes feitos por regras OpenFlow. A porta 3 (ligação a s2) está a zero, porque nenhuma regra envia tráfego para lá.

### A.3 – O que apagou `del-flows s1 "in_port=1"`

```
mininet> sh ovs-ofctl -O OpenFlow13 del-flows s1 "in_port=1"
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 cookie=0x0, duration=59.242s, table=0, n_packets=5, n_bytes=378, priority=100,in_port="s1-eth2" actions=output:"s1-eth1"
```

O `del-flows` com um match apaga **todas** as regras cujo match inclua `in_port=1`, independentemente da prioridade e das ações. Foi apagada a regra `priority=100,in_port=1,actions=output:2` e teria sido apagada também a regra de drop, se ainda existisse (já tinha expirado pelo `idle_timeout`). Ficou apenas a regra `in_port=2,actions=output:1`, porque o seu match não inclui `in_port=1`. Para apagar só uma regra específica, com a mesma prioridade e o mesmo match exato, seria preciso usar `del-flows --strict`.

---

## Parte B – Encaminhamento L2 à mão

Em cada passo, as tabelas foram limpas com `del-flows s1` e `del-flows s2` e as regras aplicadas de uma vez a partir dos ficheiros em `regras/`:

```
sh ovs-ofctl -O OpenFlow13 add-flows s1 regras/<passo>_s1.flows
sh ovs-ofctl -O OpenFlow13 add-flows s2 regras/<passo>_s2.flows
```

### B.1 – Encaminhamento por porta (só h1 ↔ h3)

`regras/b1_s1.flows`:
```
priority=100,in_port=1,actions=output:3
priority=100,in_port=3,actions=output:1
```

`regras/b1_s2.flows`:
```
priority=100,in_port=1,actions=output:3
priority=100,in_port=3,actions=output:1
```

```
mininet> pingall
h1 -> X h3 X
h2 -> X X X
h3 -> h1 X X
h4 -> X X X
*** Results: 83% dropped (2/12 received)

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 n_packets=18, n_bytes=924, priority=100,in_port="s1-eth1" actions=output:"s1-eth3"
 n_packets=12, n_bytes=672, priority=100,in_port="s1-eth3" actions=output:"s1-eth1"
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s2
 n_packets=12, n_bytes=672, priority=100,in_port="s2-eth1" actions=output:"s2-eth3"
 n_packets=18, n_bytes=924, priority=100,in_port="s2-eth3" actions=output:"s2-eth1"
```

Só o h1 e o h3 comunicam, e os outros hosts ficam isolados, porque as suas portas não têm regras. Foram precisas **2 regras por switch**.

A regra `in_port=1` de s1 apanhou mais 6 pacotes do que a regra no sentido contrário (924 − 672 = 252 bytes = 6 × 42 bytes de ARP). São os pedidos ARP do h1 à procura do h2 e do h4 durante o `pingall`. Como a regra envia **tudo** o que entra pela porta 1 para a porta 3, sem olhar para o destino, esses pedidos chegaram ao h3, que os ignorou. Esta é a principal limitação do encaminhamento por porta: não distingue destinos.

### B.2 – Encaminhamento por MAC de destino + ARP

`regras/b2_s1.flows`:
```
priority=100,dl_dst=00:00:00:00:00:01,actions=output:1
priority=100,dl_dst=00:00:00:00:00:02,actions=output:2
priority=100,dl_dst=00:00:00:00:00:03,actions=output:3
priority=100,dl_dst=00:00:00:00:00:04,actions=output:3
priority=50,arp,actions=flood
```

`regras/b2_s2.flows`:
```
priority=100,dl_dst=00:00:00:00:00:01,actions=output:3
priority=100,dl_dst=00:00:00:00:00:02,actions=output:3
priority=100,dl_dst=00:00:00:00:00:03,actions=output:1
priority=100,dl_dst=00:00:00:00:00:04,actions=output:2
priority=50,arp,actions=flood
```

```
mininet> pingall
h1 -> h2 h3 h4
h2 -> h1 h3 h4
h3 -> h1 h2 h4
h4 -> h1 h2 h3
*** Results: 0% dropped (12/12 received)

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 n_packets=8, n_bytes=672, priority=100,dl_dst=00:00:00:00:00:01 actions=output:"s1-eth1"
 n_packets=8, n_bytes=672, priority=100,dl_dst=00:00:00:00:00:02 actions=output:"s1-eth2"
 n_packets=4, n_bytes=392, priority=100,dl_dst=00:00:00:00:00:03 actions=output:"s1-eth3"
 n_packets=4, n_bytes=392, priority=100,dl_dst=00:00:00:00:00:04 actions=output:"s1-eth3"
 n_packets=5, n_bytes=210, priority=50,arp actions=FLOOD
```

Foram precisas **5 regras por switch**: uma por cada MAC de destino e uma para o ARP.

**Porque é precisa a regra de ARP:** antes de enviar um ping, o host tem de descobrir o MAC do destino. Para isso envia um pedido ARP para o endereço de broadcast `ff:ff:ff:ff:ff:ff`. Nenhuma das regras por MAC apanha esse endereço, por isso, sem a regra de ARP, o pedido é descartado e o ping nunca chega a ser enviado. A regra `arp,actions=flood` envia os pedidos ARP para todas as portas, para que o host certo os receba e responda. A regra de ARP de s1 apanhou 5 pacotes (5 × 42 = 210 bytes), que são os pedidos broadcast do `pingall`.

Para o confirmar, retirámos a regra de ARP dos dois switches e apagámos a cache ARP do h1:

```
mininet> sh ovs-ofctl -O OpenFlow13 del-flows s1 arp
mininet> sh ovs-ofctl -O OpenFlow13 del-flows s2 arp
mininet> h1 ip neigh flush all
mininet> h1 ping -c 2 h3
From 10.0.0.1 icmp_seq=1 Destination Host Unreachable
From 10.0.0.1 icmp_seq=2 Destination Host Unreachable
2 packets transmitted, 0 received, +2 errors, 100% packet loss
```

O h1 não consegue resolver o MAC do h3 e o ping falha, embora as regras por MAC continuem lá.

### B.3 – Regra por omissão

Aos ficheiros do B.2 foi acrescentada, em cada switch, a regra:

```
priority=0,actions=drop
```

(ficheiros `regras/b3_s1.flows` e `regras/b3_s2.flows`)

**1.º teste – ping para um IP que não existe:**

```
mininet> h1 ping -c 3 10.0.0.9
From 10.0.0.1 icmp_seq=1 Destination Host Unreachable
3 packets transmitted, 0 received, +3 errors, 100% packet loss

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 n_packets=3, n_bytes=126, priority=50,arp actions=FLOOD
 n_packets=0, n_bytes=0, priority=0 actions=drop
```

A regra de drop ficou com **0 pacotes**. Como ninguém tem o IP 10.0.0.9, o h1 nunca recebe resposta ARP e por isso nunca chega a enviar os pings. Só enviou 3 pedidos ARP (3 × 42 = 126 bytes), que foram apanhados pela regra de ARP.

**2.º teste – com um MAC falso para 10.0.0.9:**

```
mininet> h1 arp -s 10.0.0.9 00:00:00:00:00:09
mininet> h1 ping -c 5 10.0.0.9
5 packets transmitted, 0 received, 100% packet loss

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 n_packets=0, n_bytes=0, priority=100,dl_dst=00:00:00:00:00:01 actions=output:"s1-eth1"
 n_packets=0, n_bytes=0, priority=100,dl_dst=00:00:00:00:00:02 actions=output:"s1-eth2"
 n_packets=0, n_bytes=0, priority=100,dl_dst=00:00:00:00:00:03 actions=output:"s1-eth3"
 n_packets=0, n_bytes=0, priority=100,dl_dst=00:00:00:00:00:04 actions=output:"s1-eth3"
 n_packets=3, n_bytes=126, priority=50,arp actions=FLOOD
 n_packets=5, n_bytes=490, priority=0 actions=drop
```

Com uma entrada ARP estática, o h1 já envia os pings, com MAC de destino `00:00:00:00:00:09`. Nenhuma regra por MAC corresponde a esse endereço, por isso os pacotes caem na regra por omissão. Ela descartou **5 pacotes / 490 bytes**, exatamente os 5 pings (5 × 98 bytes).

### Respostas da Parte B

**1. Ficheiros e número de regras**

| Passo | s1 | s2 | Ficheiros |
|---|---|---|---|
| B.1 – por porta (h1 ↔ h3) | 2 | 2 | `b1_s1.flows`, `b1_s2.flows` |
| B.2 – por MAC + ARP | 5 | 5 | `b2_s1.flows`, `b2_s2.flows` |
| B.3 – B.2 + regra por omissão | 6 | 6 | `b3_s1.flows`, `b3_s2.flows` |

**2. Vantagem do encaminhamento por MAC quando se acrescenta um host**

No encaminhamento por porta, cada regra liga uma porta de entrada a uma porta de saída, ou seja, descreve pares de hosts. Para acrescentar um host novo é preciso rever as regras de todas as portas que comunicam com ele, e o número de regras cresce com o número de pares. No encaminhamento por MAC, cada regra só diz "para chegar a este MAC, sai por esta porta", independentemente de onde vem o pacote. Acrescentar um host novo é apenas acrescentar uma regra em cada switch, com o MAC dele e a porta na sua direção, sem tocar em nenhuma regra existente. O número de regras cresce de forma linear com o número de hosts.

**3. O que faria um switch "de verdade" sem as regras de ARP**

Um switch Ethernet tradicional é um switch de aprendizagem. Quando recebe um broadcast, como um pedido ARP, envia-o automaticamente por todas as portas (flooding). Ao mesmo tempo, aprende o MAC de origem de cada pacote e a porta por onde entrou, e preenche a sua tabela MAC sozinho. Por isso não precisa de nenhuma regra manual. Numa rede SDN, o switch não toma decisões próprias: quem faz esse trabalho é o **controlador**. Quando chega um pacote sem regra (por exemplo, o primeiro pedido ARP), o switch envia-o ao controlador (PACKET_IN). O controlador decide o que fazer, por exemplo inundar o pedido ou responder diretamente, e instala as regras necessárias (FLOW_MOD). Nesta parte fomos nós a fazer de controlador.

---

## Desafio (nível 1) – Mínimo de regras

A rede completa da Parte B pode funcionar com **uma única regra por switch**:

`regras/desafio_minimo_s1.flows` e `regras/desafio_minimo_s2.flows`:
```
priority=10,actions=flood
```

```
mininet> pingall
h1 -> h2 h3 h4
h2 -> h1 h3 h4
h3 -> h1 h2 h4
h4 -> h1 h2 h3
*** Results: 0% dropped (12/12 received)

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 cookie=0x0, duration=23.596s, table=0, n_packets=48, n_bytes=3360, priority=10 actions=FLOOD
```

A ação `flood` envia cada pacote por todas as portas do switch, exceto aquela por onde entrou. Assim, qualquer pacote acaba por chegar a todos os hosts, incluindo o destino, e o ARP também funciona sem uma regra própria.

**Comparação:**

| Versão | Regras por switch | Hosts ligados | Para onde vai cada pacote |
|---|---|---|---|
| Por porta (B.1) | 2 | Só h1 ↔ h3 | Para a porta definida, sem olhar para o destino |
| Por porta, rede completa | 3 | Todos | Cada porta de entrada tem de sair pelas outras duas, o que equivale a um flood |
| Por MAC (B.2) | 5 | Todos | Só para a porta do destino |
| Flood (desafio) | 1 | Todos | Para todas as portas |

A versão com flood usa o menor número de regras, mas tem custos. Cada pacote chega a todos os hosts, e não apenas ao destino. Isso desperdiça largura de banda e deixa qualquer host ver o tráfego dos outros, o que é um problema de privacidade e de segurança. Além disso, só funciona porque esta topologia não tem ciclos: numa rede com ciclos, como o anel do lab 1, o flood faria os pacotes circular indefinidamente (uma broadcast storm). O encaminhamento por MAC precisa de mais regras, mas envia cada pacote apenas para onde ele tem de ir.
