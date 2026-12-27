# Lab 3 – A primeira aplicação do controlador (Ryu)

Virtualização de Redes e SDN – ERSC – ESTG IPVC – 2026/2027

A topologia é a do lab 2 (dois switches, quatro hosts, portas fixas), agora ligada a um controlador remoto em `127.0.0.1:6653` (`topologias/lab3.py`). Usamos dois terminais na VM, ambos dentro da pasta `lab3/`:

```
# terminal 1 - controlador (arranca sempre primeiro)
ryu-manager --verbose <aplicação>

# terminal 2 - rede
sudo python3 topologias/lab3.py
```

| Host | IP | MAC | Ligado a |
|---|---|---|---|
| h1 | 10.0.0.1 | 00:00:00:00:00:01 | s1, porta 1 |
| h2 | 10.0.0.2 | 00:00:00:00:00:02 | s1, porta 2 |
| h3 | 10.0.0.3 | 00:00:00:00:00:03 | s2, porta 1 |
| h4 | 10.0.0.4 | 00:00:00:00:00:04 | s2, porta 2 |
| s1 ↔ s2 | — | — | porta 3 de cada switch |

---

## Parte A – Ler e correr o `simple_switch_13`

```
# terminal 1
ryu-manager --verbose ryu.app.simple_switch_13
# terminal 2
mininet> h1 ping -c 3 h3
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
```

**O que encontrámos no código:**

| No código | O que faz |
|---|---|
| `OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]` | A aplicação só negoceia OpenFlow 1.3 com os switches |
| `@set_ev_cls(EventOFPSwitchFeatures, CONFIG_DISPATCHER)` | Corre uma vez quando cada switch se liga e instala a regra table-miss |
| `add_flow()` | Junta as ações numa instrução `OFPIT_APPLY_ACTIONS`, constrói um `OFPFlowMod` e envia-o ao switch com `datapath.send_msg()` |
| `@set_ev_cls(EventOFPPacketIn, MAIN_DISPATCHER)` | Corre a cada PACKET_IN: aprende a origem, decide a porta de saída, instala uma regra (se souber o destino) e devolve o pacote com PACKET_OUT |
| `self.mac_to_port` | Dicionário `{dpid: {MAC: porta}}` com o que cada switch já aprendeu |

**Resultado do ping:**

```
mininet> h1 ping -c 3 h3
64 bytes from 10.0.0.3: icmp_seq=1 ttl=64 time=17.2 ms
64 bytes from 10.0.0.3: icmp_seq=2 ttl=64 time=0.920 ms
64 bytes from 10.0.0.3: icmp_seq=3 ttl=64 time=0.061 ms
3 packets transmitted, 3 received, 0% packet loss

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 cookie=0x0, duration=43.203s, table=0, n_packets=4, n_bytes=336, priority=1,in_port="s1-eth3",dl_src=00:00:00:00:00:03,dl_dst=00:00:00:00:00:01 actions=output:"s1-eth1"
 cookie=0x0, duration=43.199s, table=0, n_packets=3, n_bytes=238, priority=1,in_port="s1-eth1",dl_src=00:00:00:00:00:01,dl_dst=00:00:00:00:00:03 actions=output:"s1-eth3"
 cookie=0x0, duration=71.551s, table=0, n_packets=3, n_bytes=182, priority=0 actions=CONTROLLER:65535
```

### A.1 – Regra instalada quando o switch se liga

É a última linha do `dump-flows`, a **table-miss**:

```
priority=0 actions=CONTROLLER:65535
```

- **Prioridade 0**, a mais baixa possível, e **match vazio**: apanha qualquer pacote que não corresponda a mais nenhuma regra.
- **Ação `CONTROLLER:65535`**: envia o pacote ao controlador numa mensagem PACKET_IN. O 65535 (`OFPCML_NO_BUFFER`) indica que o pacote vai inteiro, sem ficar guardado num buffer do switch.

É instalada no `switch_features_handler`, ou seja, no momento em que o switch se liga ao controlador e antes de haver qualquer tráfego. Os contadores (3 pacotes, 182 bytes) correspondem exatamente aos pacotes que o s1 enviou ao controlador durante o ping: o pedido ARP (42 bytes), a resposta ARP (42 bytes) e o primeiro pedido ICMP (98 bytes). 42 + 42 + 98 = 182.

As duas regras de prioridade 1 foram aprendidas durante o ping. Fazem match em `in_port`, `dl_src` e `dl_dst` e não têm `idle_timeout`, por isso ficam no switch para sempre.

### A.2 – Log do Ryu durante o primeiro ping

**Arranque e ligação dos switches:**

```
connected socket:<...> address:('127.0.0.1', 55308)
hello ev <ryu.controller.ofp_event.EventOFPHello object ...>
move onto config mode
EVENT ofp_event->SimpleSwitch13 EventOFPSwitchFeatures
switch features ev version=0x4,...,OFPSwitchFeatures(auxiliary_id=0,capabilities=79,datapath_id=1,n_buffers=0,n_tables=254)
EVENT ofp_event->SimpleSwitch13 EventOFPSwitchFeatures
switch features ev version=0x4,...,OFPSwitchFeatures(auxiliary_id=0,capabilities=79,datapath_id=2,n_buffers=0,n_tables=254)
move onto main mode
```

| Linha | Significado |
|---|---|
| `connected socket ... address:('127.0.0.1', ...)` | Um switch abriu uma ligação TCP ao controlador na porta 6653 |
| `hello ev` / `move onto config mode` | Troca de mensagens HELLO, em que se negoceia a versão (0x4 = OpenFlow 1.3). A ligação passa ao estado CONFIG |
| `EventOFPSwitchFeatures ... datapath_id=1` | O switch s1 envia as suas características (identificador 1, 254 tabelas, sem buffers). É este evento que faz correr o `switch_features_handler`, que instala a table-miss |
| `... datapath_id=2` | O mesmo para o s2 |
| `move onto main mode` | A ligação passa ao estado MAIN, onde passa a receber PACKET_IN |

**Durante o primeiro ping** (formato: `packet in <dpid> <MAC origem> <MAC destino> <porta de entrada>`):

```
EVENT ofp_event->SimpleSwitch13 EventOFPPacketIn
packet in 1 00:00:00:00:00:01 ff:ff:ff:ff:ff:ff 1
EVENT ofp_event->SimpleSwitch13 EventOFPPacketIn
packet in 2 00:00:00:00:00:01 ff:ff:ff:ff:ff:ff 3
EVENT ofp_event->SimpleSwitch13 EventOFPPacketIn
packet in 2 00:00:00:00:00:03 00:00:00:00:00:01 1
EVENT ofp_event->SimpleSwitch13 EventOFPPacketIn
packet in 1 00:00:00:00:00:03 00:00:00:00:00:01 3
EVENT ofp_event->SimpleSwitch13 EventOFPPacketIn
packet in 1 00:00:00:00:00:01 00:00:00:00:00:03 1
EVENT ofp_event->SimpleSwitch13 EventOFPPacketIn
packet in 2 00:00:00:00:00:01 00:00:00:00:00:03 3
```

| # | Linha | O que aconteceu |
|---|---|---|
| 1 | `packet in 1 ...:01 ff:ff:ff:ff:ff:ff 1` | Pedido ARP do h1 ("quem tem 10.0.0.3?") chega ao s1 pela porta 1. O controlador aprende `h1 → porta 1` no s1. O destino é broadcast, por isso manda fazer FLOOD |
| 2 | `packet in 2 ...:01 ff:ff:ff:ff:ff:ff 3` | O mesmo pedido chega ao s2 pela porta 3. O controlador aprende `h1 → porta 3` no s2 e volta a fazer FLOOD, o que leva o pedido até ao h3 e ao h4 |
| 3 | `packet in 2 ...:03 ...:01 1` | Resposta ARP do h3 chega ao s2 pela porta 1. O controlador aprende `h3 → porta 1`. Como já sabe que o h1 está na porta 3, **instala uma regra** no s2 e envia o pacote pela porta 3 |
| 4 | `packet in 1 ...:03 ...:01 3` | A resposta chega ao s1 pela porta 3. O controlador aprende `h3 → porta 3` no s1, instala uma regra e envia o pacote para a porta 1 (h1) |
| 5 | `packet in 1 ...:01 ...:03 1` | Primeiro pedido ICMP do h1 chega ao s1. O destino (h3) já é conhecido, por isso instala a regra `h1 → h3` no s1 |
| 6 | `packet in 2 ...:01 ...:03 3` | O mesmo pedido chega ao s2, onde é instalada a regra `h1 → h3` |

A partir daqui não há mais PACKET_IN: a resposta ao primeiro ping e os pings 2 e 3 já encontram regras nos dois switches. É por isso que o RTT cai de **17,2 ms** no 1.º ping para **0,92 ms** e **0,061 ms** nos seguintes. O primeiro tem de passar duas vezes pelo controlador em cada switch (ARP e ICMP), e os outros são tratados diretamente pelo switch.

Os contadores das regras confirmam isto. A regra `h1 → h3` do s1 tem 3 pacotes e 238 bytes: 2 pedidos ICMP (2 × 98 bytes), porque o primeiro foi entregue pelo controlador com PACKET_OUT, e 1 pedido ARP unicast posterior (42 bytes).

### A.3 – Porque é que o primeiro pacote vai em FLOOD e não gera regra

No primeiro pacote, o controlador ainda não sabe em que porta está o MAC de destino (no caso do ARP, o destino é mesmo o broadcast `ff:ff:ff:ff:ff:ff`). A única forma de garantir que o pacote chega é enviá-lo por todas as portas, com `OFPP_FLOOD`, num PACKET_OUT.

A aplicação só instala uma regra quando conhece a porta de saída (`if out_port != ofproto.OFPP_FLOOD`). Se instalasse uma regra de FLOOD:
- Todos os pacotes seguintes para esse destino continuariam a ser inundados pela rede, mesmo depois de o destino ser conhecido, porque o switch nunca mais os enviaria ao controlador.
- Esses pacotes deixariam de gerar PACKET_IN, e o controlador perdia a oportunidade de os observar e de instalar a regra correta.

Por isso o FLOOD é feito só uma vez, pacote a pacote. A regra definitiva só aparece quando a resposta revela onde está o destino.

### A.4 – Porque é que `mac_to_port` é indexado pelo `dpid`

Um único controlador gere vários switches, e o mesmo MAC está em portas diferentes em cada um deles. No log vê-se isso com o h1, que está na **porta 1 do s1** (`packet in 1 ...:01 ... 1`) e é visto na **porta 3 do s2** (`packet in 2 ...:01 ... 3`), a ligação ao s1. Se houvesse uma única tabela MAC → porta para todos os switches, a entrada do h1 seria sobrescrita a cada PACKET_IN e o controlador mandaria os pacotes para a porta errada. Com `mac_to_port[dpid]`, cada switch tem a sua própria tabela de aprendizagem, identificada pelo seu `datapath_id` (1 para o s1, 2 para o s2).

---

## Parte B – O nosso switch de aprendizagem

Aplicação escrita de raiz em `apps/learning_switch.py`, a partir do esqueleto do enunciado:

| TODO | O que fizemos |
|---|---|
| 1 | Table-miss no `switch_features_handler`: prioridade 0, `OFPMatch()` vazio, ação `OFPActionOutput(OFPP_CONTROLLER, OFPCML_NO_BUFFER)` |
| 2 | `add_flow` constrói um `OFPFlowMod` (tabela, prioridade, match, instruções e `idle_timeout`) e envia-o com `dp.send_msg()` |
| 3 | `self.mac_to_port[dp.id][eth.src] = in_port` |
| 4 | Se `eth.dst` já está em `mac_to_port[dp.id]`, usa essa porta; senão `OFPP_FLOOD` |
| 5 | Só quando a porta é conhecida: regra de prioridade 1 com match `in_port`, `eth_src`, `eth_dst` e `idle_timeout=30` |
| 6 | `OFPPacketOut` com o pacote, e com `data` só quando `buffer_id == OFP_NO_BUFFER` |

A aplicação regista no log cada decisão (`PACKET_IN ...` e `FLOW_MOD ...`).

```
# terminal 1
ryu-manager --verbose apps/learning_switch.py
# terminal 2
sudo python3 topologias/lab3.py
```

### Critérios de sucesso

**1. O `pingall` dá 0% de perdas** ✅

```
mininet> pingall
h1 -> h2 h3 h4
h2 -> h1 h3 h4
h3 -> h1 h2 h4
h4 -> h1 h2 h3
*** Results: 0% dropped (12/12 received)
```

Durante o `pingall` o controlador recebeu 32 PACKET_IN, 16 de cada switch (confirmado pelo contador da table-miss, `n_packets=16` em s1 e em s2). Excerto do log, para o primeiro par h1 → h3:

```
PACKET_IN s1 porta 1: 00:00:00:00:00:01 -> ff:ff:ff:ff:ff:ff, saida FLOOD
PACKET_IN s2 porta 3: 00:00:00:00:00:01 -> ff:ff:ff:ff:ff:ff, saida FLOOD
PACKET_IN s2 porta 1: 00:00:00:00:00:03 -> 00:00:00:00:00:01, saida 3
  FLOW_MOD s2: in_port=1 00:00:00:00:00:03 -> 00:00:00:00:00:01 => output:3
PACKET_IN s1 porta 3: 00:00:00:00:00:03 -> 00:00:00:00:00:01, saida 1
  FLOW_MOD s1: in_port=3 00:00:00:00:00:03 -> 00:00:00:00:00:01 => output:1
PACKET_IN s1 porta 1: 00:00:00:00:00:01 -> 00:00:00:00:00:03, saida 3
  FLOW_MOD s1: in_port=1 00:00:00:00:00:01 -> 00:00:00:00:00:03 => output:3
PACKET_IN s2 porta 3: 00:00:00:00:00:01 -> 00:00:00:00:00:03, saida 1
  FLOW_MOD s2: in_port=3 00:00:00:00:00:01 -> 00:00:00:00:00:03 => output:1
```

O pedido ARP (broadcast) é inundado nos dois switches. A resposta ARP e o primeiro ICMP já têm destino conhecido e geram uma regra em cada switch por onde passam.

`dump-flows` depois do `pingall` (excerto de s1, 10 regras aprendidas + table-miss):

```
 cookie=0x0, duration=4.909s, table=0, n_packets=2, n_bytes=196, idle_timeout=30, priority=1,in_port="s1-eth2",dl_src=00:00:00:00:00:02,dl_dst=00:00:00:00:00:01 actions=output:"s1-eth1"
 cookie=0x0, duration=4.905s, table=0, n_packets=1, n_bytes=98, idle_timeout=30, priority=1,in_port="s1-eth1",dl_src=00:00:00:00:00:01,dl_dst=00:00:00:00:00:02 actions=output:"s1-eth2"
 ...
 cookie=0x0, duration=10.172s, table=0, n_packets=16, n_bytes=952, priority=0 actions=CONTROLLER:65535
```

O s1 tem 10 regras aprendidas, uma por cada sentido de cada par de hosts cujo tráfego passa por ele. Há 12 sentidos possíveis com 4 hosts, menos h3 → h4 e h4 → h3, que ficam só no s2.

**2. Depois do primeiro ping, os seguintes já não geram PACKET_IN** ✅

Logo a seguir ao `pingall` fizemos `h1 ping -c 5 h4`. O log do Ryu não mostrou **nenhuma** linha nova: os 5 pings foram tratados pelas regras já instaladas, sem passar pelo controlador.

**3. As regras aprendidas desaparecem cerca de 30 s depois de parar o tráfego** ✅

Passado mais de 30 segundos sem tráfego:

```
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 cookie=0x0, duration=77.760s, table=0, n_packets=16, n_bytes=952, priority=0 actions=CONTROLLER:65535
```

Só resta a table-miss. Todas as regras aprendidas foram apagadas pelo switch quando o `idle_timeout=30` expirou.

### Respostas da Parte B

**1. Comparação com as regras escritas à mão na prática 2**

| | Lab 2 (à mão, B.2) | Lab 3 (controlador) |
|---|---|---|
| Quem instala | Nós, com `ovs-ofctl add-flows` | O controlador, com FLOW_MOD |
| Quando | Antes de haver tráfego (proativo) | Quando aparece o primeiro pacote de cada par (reativo) |
| Match | Só `dl_dst` | `in_port` + `dl_src` + `dl_dst` |
| Regras por switch | 5 fixas (4 MAC + ARP) | Uma por cada sentido de cada par que comunica (10 em s1 depois do `pingall`) |
| ARP | Regra `arp,actions=flood` | Sem regra própria: o broadcast vai ao controlador, que manda fazer FLOOD com PACKET_OUT |
| Pacotes sem regra | `priority=0,actions=drop` | `priority=0,actions=CONTROLLER:65535` (table-miss) |
| Expiração | Nunca | `idle_timeout=30` |

**O que é igual:** a estrutura das regras (tabela 0, prioridade, match e `actions=output:<porta>`), o facto de o encaminhamento ser feito por endereço MAC e o resultado final, em que cada pacote sai apenas pela porta do destino. O formato do `dump-flows` é exatamente o mesmo, porque para o switch é indiferente quem escreveu a regra.

**O que mudou:** as regras deixaram de ser escritas por nós e passaram a ser geradas automaticamente a partir do tráfego real. São mais específicas (um fluxo por sentido e por par de hosts, em vez de uma regra por destino) e por isso há mais regras, mas só existem para os pares que realmente comunicam e desaparecem quando deixam de ser usadas. Acrescentar um host novo não exige nenhuma alteração: o controlador aprende-o sozinho.

**2. RTT do primeiro ping e dos seguintes**

Com as regras já expiradas:

```
mininet> h1 ping -c 5 h4
64 bytes from 10.0.0.4: icmp_seq=1 ttl=64 time=14.7 ms
64 bytes from 10.0.0.4: icmp_seq=2 ttl=64 time=0.817 ms
64 bytes from 10.0.0.4: icmp_seq=3 ttl=64 time=0.102 ms
64 bytes from 10.0.0.4: icmp_seq=4 ttl=64 time=0.063 ms
64 bytes from 10.0.0.4: icmp_seq=5 ttl=64 time=0.069 ms

mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1
 n_packets=6, n_bytes=476, idle_timeout=30, priority=1,in_port="s1-eth1",dl_src=00:00:00:00:00:01,dl_dst=00:00:00:00:00:04 actions=output:"s1-eth3"
 n_packets=6, n_bytes=476, idle_timeout=30, priority=1,in_port="s1-eth3",dl_src=00:00:00:00:00:04,dl_dst=00:00:00:00:00:01 actions=output:"s1-eth1"
 n_packets=18, n_bytes=1148, priority=0 actions=CONTROLLER:65535
```

Log do Ryu durante este ping (as únicas linhas novas):

```
PACKET_IN s1 porta 1: 00:00:00:00:00:01 -> 00:00:00:00:00:04, saida 3
  FLOW_MOD s1: in_port=1 00:00:00:00:00:01 -> 00:00:00:00:00:04 => output:3
PACKET_IN s2 porta 3: 00:00:00:00:00:01 -> 00:00:00:00:00:04, saida 2
  FLOW_MOD s2: in_port=3 00:00:00:00:00:01 -> 00:00:00:00:00:04 => output:2
PACKET_IN s2 porta 2: 00:00:00:00:00:04 -> 00:00:00:00:00:01, saida 3
  FLOW_MOD s2: in_port=2 00:00:00:00:00:04 -> 00:00:00:00:00:01 => output:3
PACKET_IN s1 porta 3: 00:00:00:00:00:04 -> 00:00:00:00:00:01, saida 1
  FLOW_MOD s1: in_port=3 00:00:00:00:00:04 -> 00:00:00:00:00:01 => output:1
```

O primeiro ping (**14,7 ms**) é cerca de 200 vezes mais lento do que os seguintes (**0,06 a 0,8 ms**). Como as regras tinham expirado, o pedido ICMP caiu na table-miss em cada switch. O switch enviou-o ao controlador (PACKET_IN), a aplicação Python processou-o, instalou a regra (FLOW_MOD) e devolveu o pacote (PACKET_OUT). A resposta do h4 passou pelo mesmo processo no sentido contrário. São quatro idas ao controlador no total, duas por switch. Os pings seguintes já encontram as regras e são encaminhados diretamente pelo switch, sem sair do kernel.

A table-miss de s1 passou de 16 para 18 pacotes (+196 bytes = 2 × 98 bytes de ICMP): só o pedido e a resposta do primeiro ping foram ao controlador. Desta vez não houve FLOOD nem ARP no controlador. O h1 ainda tinha o MAC do h4 na cache ARP, e o controlador ainda tinha o h4 em `mac_to_port`: o `idle_timeout` apaga as regras no switch, mas não a memória da aplicação. Por isso o controlador instalou as regras logo no primeiro pacote.

**3. Sem o `return` do LLDP, ou sem `idle_timeout`**

- **Sem o `return` do LLDP:** os pacotes LLDP, usados para descobrir a topologia e enviados para o endereço multicast `01:80:c2:00:00:0e`, seriam tratados como tráfego normal. O controlador aprenderia o MAC de origem do LLDP, que é o de uma porta de switch e não de um host, poluindo a tabela `mac_to_port`. Além disso, como o destino nunca é conhecido, o LLDP seria inundado por todas as portas, quando é um protocolo só de ligação local que nunca deve ser reencaminhado. Com uma aplicação de descoberta de topologia ativa, isso faria cada switch ver ligações que não existem. Na nossa rede não se nota diferença, porque nem o Mininet nem a nossa aplicação enviam LLDP, mas a aplicação ficaria errada assim que alguém ativasse a descoberta de topologia.
- **Sem `idle_timeout`:** as regras nunca expiram (era o que acontecia com o `simple_switch_13` na Parte A). A tabela do switch cresce sem limite, com uma regra por cada par de hosts que alguma vez comunicou. Mais grave: se um host mudar de porta ou um link mudar, as regras antigas continuam a mandar o tráfego para a porta errada. Como esses pacotes encontram sempre uma regra, nunca chegam ao controlador, e ele nunca tem oportunidade de corrigir o erro: o tráfego fica num buraco negro até alguém apagar as regras à mão. Com o `idle_timeout`, as regras que deixam de ser usadas desaparecem e a aprendizagem recomeça.

---

## Parte C – Firewall proativa com política em JSON

`apps/firewall.py` junta os dois modos num só controlador:

| Tabela | Prioridade | Match | Instrução | Instalada |
|---|---|---|---|---|
| 0 | 100 | Tráfego proibido pela política | Nenhuma (descartar) | Proativamente, quando o switch se liga |
| 0 | 0 | Tudo | `goto_table:1` | Proativamente |
| 1 | 1 | `in_port`, `eth_src`, `eth_dst` aprendidos | `output:<porta>` | Reativamente, a partir de PACKET_IN |
| 1 | 0 | Tudo (table-miss) | `output:CONTROLLER` | Proativamente |

A política está em `politicas/firewall.json`, separada do código:

```json
[
  {"proto": "tcp", "src": "10.0.0.1", "dst": "10.0.0.3", "dst_port": 22, "action": "deny"},
  {"proto": "icmp", "src": "10.0.0.2", "dst": "10.0.0.4", "action": "deny"}
]
```

A função `install_acl()` lê o JSON e, para cada entrada, constrói um match com os pré-requisitos do OpenFlow: `eth_type=0x0800` para poder usar `ipv4_src`/`ipv4_dst`, e `ip_proto` para poder usar `tcp_dst` ou `udp_dst` (o TODO do UDP também ficou feito). As regras de bloqueio são enviadas sem instruções, o que no OpenFlow 1.3 equivale a descartar.

Ao ligar, o controlador regista a ACL instalada em cada switch:

```
  ACL s1: {'proto': 'tcp', 'src': '10.0.0.1', 'dst': '10.0.0.3', 'dst_port': 22, 'action': 'deny'}
  ACL s1: {'proto': 'icmp', 'src': '10.0.0.2', 'dst': '10.0.0.4', 'action': 'deny'}
s1 ligou-se: ACL na tabela 0, table-miss na tabela 1
```

### Testes

```
mininet> h3 python3 -m http.server 22 &
mininet> h1 curl -m 3 10.0.0.3:22
curl: (28) Connection timed out after 3002 milliseconds
mininet> h2 curl -m 3 10.0.0.3:22
<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN" ...>
<title>Directory listing for /</title>
...
mininet> h2 ping -c 2 h4
2 packets transmitted, 0 received, 100% packet loss
mininet> h1 ping -c 2 h4
64 bytes from 10.0.0.4: icmp_seq=1 ttl=64 time=16.3 ms
64 bytes from 10.0.0.4: icmp_seq=2 ttl=64 time=0.620 ms
2 packets transmitted, 2 received, 0% packet loss
```

| Teste | Esperado | Obtido |
|---|---|---|
| `h1 curl 10.0.0.3:22` | Bloqueado (regra TCP) | ✅ Timeout |
| `h2 curl 10.0.0.3:22` | Permitido | ✅ Página HTML |
| `h2 ping h4` | Bloqueado (regra ICMP) | ✅ 100% de perdas |
| `h1 ping h4` | Permitido | ✅ 0% de perdas |

### C.1 – Contadores da tabela 0 depois dos testes

```
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1 table=0
 cookie=0x0, duration=96.675s, table=0, n_packets=2, n_bytes=148, priority=100,tcp,nw_src=10.0.0.1,nw_dst=10.0.0.3,tp_dst=22 actions=drop
 cookie=0x0, duration=96.675s, table=0, n_packets=2, n_bytes=196, priority=100,icmp,nw_src=10.0.0.2,nw_dst=10.0.0.4 actions=drop
 cookie=0x0, duration=96.675s, table=0, n_packets=32, n_bytes=2866, priority=0 actions=goto_table:1
```

- **Regra TCP (h1 → h3:22): 2 pacotes, 148 bytes.** São 2 segmentos SYN de 74 bytes: a tentativa de ligação do `curl` e uma retransmissão antes do timeout de 3 s. A ligação nunca chegou a ser estabelecida.
- **Regra ICMP (h2 → h4): 2 pacotes, 196 bytes.** São os 2 pedidos de eco do `ping -c 2` (2 × 98 bytes).
- **`goto_table:1`: 32 pacotes.** É todo o restante tráfego (ARP, o HTTP do h2 e os pings do h1), que segue para o encaminhamento na tabela 1.

O tráfego bloqueado é descartado na tabela 0, antes de chegar à tabela 1, por isso **nunca gera PACKET_IN**. No log do Ryu não aparece nenhuma linha para o SYN do h1 nem para o ICMP do h2. Já o ARP entre esses hosts passou normalmente, porque a política só bloqueia tráfego IP específico:

```
PACKET_IN s1 porta 2: 00:00:00:00:00:02 -> ff:ff:ff:ff:ff:ff, saida FLOOD
PACKET_IN s2 porta 3: 00:00:00:00:00:02 -> ff:ff:ff:ff:ff:ff, saida FLOOD
PACKET_IN s2 porta 2: 00:00:00:00:00:04 -> 00:00:00:00:00:02, saida 3
  FLOW_MOD s2 tabela 1: in_port=2 00:00:00:00:00:04 -> 00:00:00:00:00:02 => output:3
PACKET_IN s1 porta 3: 00:00:00:00:00:04 -> 00:00:00:00:00:02, saida 2
  FLOW_MOD s1 tabela 1: in_port=3 00:00:00:00:00:04 -> 00:00:00:00:00:02 => output:2
```

(o h2 resolveu o MAC do h4 por ARP, mas os pings que se seguiram foram descartados na tabela 0).

### C.2 – Porque é que a ACL é proativa e o encaminhamento reativo

**A ACL é proativa** porque é conhecida à partida: depende apenas da política (quem não pode falar com quem), e não de onde estão os hosts nem do tráfego que vai aparecer. As vantagens de a instalar logo que o switch se liga:
- **É aplicada desde o primeiro pacote.** Não há nenhuma janela em que o tráfego proibido passe enquanto o controlador decide.
- **Não depende do controlador.** Se o controlador falhar ou ficar lento, as regras de bloqueio continuam no switch.
- **Protege o controlador.** O tráfego bloqueado é descartado no switch e nunca gera PACKET_IN, por isso um atacante não consegue sobrecarregar o controlador com tráfego proibido.

**O encaminhamento é reativo** porque depende de informação que só se conhece com o tráfego: em que porta está cada MAC. Essa informação pode mudar (um host que muda de porta, um link que cai). Aprendê-la a partir dos PACKET_IN permite:
- Instalar regras só para os pares que realmente comunicam, poupando espaço na tabela do switch.
- Adaptar-se automaticamente a hosts novos ou que mudam de sítio, sem configuração manual.

Separar as duas coisas em tabelas diferentes (ACL na 0, encaminhamento na 1) permite ainda mudar a política sem tocar nas regras aprendidas, e vice-versa.

### C.3 – Alterar o JSON e reiniciar o controlador

Mudámos a porta bloqueada de 22 para 80 no JSON e reiniciámos apenas o controlador, deixando o Mininet a correr:

```
sed -i 's/"dst_port": 22/"dst_port": 80/' politicas/firewall.json
```

```
mininet> sh ovs-ofctl -O OpenFlow13 dump-flows s1 table=0
 cookie=0x0, duration=208.378s, table=0, n_packets=2, n_bytes=148, priority=100,tcp,nw_src=10.0.0.1,nw_dst=10.0.0.3,tp_dst=22 actions=drop
 cookie=0x0, duration=16.191s, table=0, n_packets=0, n_bytes=0, priority=100,tcp,nw_src=10.0.0.1,nw_dst=10.0.0.3,tp_dst=80 actions=drop
 cookie=0x0, duration=16.191s, table=0, n_packets=2, n_bytes=196, priority=100,icmp,nw_src=10.0.0.2,nw_dst=10.0.0.4 actions=drop
 cookie=0x0, duration=16.191s, table=0, n_packets=32, n_bytes=2866, priority=0 actions=goto_table:1
```

**As regras antigas não desaparecem.** A regra da porta 22 continua lá (`duration=208s`, de antes do reinício) ao lado da nova regra da porta 80 (`duration=16s`). Agora a porta 22 e a porta 80 estão as duas bloqueadas, o que já não corresponde à política. As regras com match e prioridade iguais (ICMP e `goto_table`) foram simplesmente substituídas: a `duration` voltou a zero, mas os contadores mantiveram-se.

Isto acontece porque as regras vivem no switch e não no controlador. Quando o controlador reinicia, o switch volta a ligar-se e a aplicação faz `OFPFC_ADD` das regras do JSON novo, mas nada lhe diz para apagar as que já lá estavam.

**Para as apagar sem reiniciar o Mininet**, o controlador teria de as remover antes de instalar a ACL nova. Há duas formas:

1. **Apagar a tabela 0 inteira** no início de `install_acl()`:
   ```python
   dp.send_msg(parser.OFPFlowMod(datapath=dp, table_id=0, command=ofp.OFPFC_DELETE,
                                 out_port=ofp.OFPP_ANY, out_group=ofp.OFPG_ANY,
                                 match=parser.OFPMatch()))
   ```
2. **Marcar as regras da ACL com um `cookie`** (por exemplo `cookie=0xAC1`) e, antes de reinstalar, apagar só as regras com esse cookie, usando `OFPFC_DELETE` com `cookie=0xAC1` e `cookie_mask=0xFFFFFFFFFFFFFFFF`. É a forma mais segura, porque só apaga as regras da ACL e deixa intactas as outras regras da mesma tabela. Permite também recarregar a política sem sequer reiniciar o controlador (o primeiro desafio do enunciado).

---

## Parte D – Reagir a eventos da rede

À aplicação da Parte C (`apps/firewall.py`) acrescentámos:

1. **`port_status_handler` (PORT_STATUS):** regista cada mudança de porta. Quando uma porta é removida ou o link fica em baixo (`OFPPS_LINK_DOWN`), esquece os MACs aprendidos nessa porta em `mac_to_port` e envia dois `OFPFC_DELETE` para a tabela 1: um apaga as regras com `out_port` igual a essa porta, o outro apaga as que fazem match em `in_port` igual a essa porta. A table-miss não é afetada, porque sai para CONTROLLER e tem match vazio.
2. **`flow_removed_handler` (FLOW_REMOVED):** as regras aprendidas passaram a ser instaladas com `flags=OFPFF_SEND_FLOW_REM`, por isso o switch avisa o controlador sempre que uma delas é removida. A aplicação regista o motivo (`idle_timeout`, `hard_timeout` ou `apagada`), o match, os pacotes, os bytes e a duração.
3. **Registo em ficheiro:**
   ```
   ryu-manager --log-file logs/ryu.log apps/firewall.py
   ```

Teste realizado:

```
mininet> h1 ping -c 3 h4
64 bytes from 10.0.0.4: icmp_seq=1 ttl=64 time=34.4 ms
64 bytes from 10.0.0.4: icmp_seq=2 ttl=64 time=0.723 ms
64 bytes from 10.0.0.4: icmp_seq=3 ttl=64 time=0.064 ms
mininet> link s1 s2 down
mininet> h1 ping -c 2 h4
2 packets transmitted, 0 received, 100% packet loss
mininet> link s1 s2 up
mininet> h1 ping -c 3 h4
64 bytes from 10.0.0.4: icmp_seq=1 ttl=64 time=18.5 ms
64 bytes from 10.0.0.4: icmp_seq=2 ttl=64 time=1.20 ms
64 bytes from 10.0.0.4: icmp_seq=3 ttl=64 time=0.107 ms
```

O excerto completo do log está em `logs/ryu.log`.

### D.1 – Log com um link a cair e a voltar

```
s1 porta 3 MODIFY (link em cima)
s1 porta 3 MODIFY (link em baixo)
  s1: esquecidos 1 MACs da porta 3 e apagadas as regras da tabela 1 que a usam
s2 porta 3 MODIFY (link em cima)
s2 porta 3 MODIFY (link em baixo)
  s2: esquecidos 1 MACs da porta 3 e apagadas as regras da tabela 1 que a usam
regra removida (apagada) s2: OFPMatch(oxm_fields={'in_port': 3, 'eth_src': '00:00:00:00:00:01', 'eth_dst': '00:00:00:00:00:04'}) pacotes=2 bytes=196 duracao=4s
regra removida (apagada) s2: OFPMatch(oxm_fields={'in_port': 2, 'eth_src': '00:00:00:00:00:04', 'eth_dst': '00:00:00:00:00:01'}) pacotes=3 bytes=294 duracao=4s
regra removida (apagada) s1: OFPMatch(oxm_fields={'in_port': 3, 'eth_src': '00:00:00:00:00:04', 'eth_dst': '00:00:00:00:00:01'}) pacotes=3 bytes=294 duracao=4s
regra removida (apagada) s1: OFPMatch(oxm_fields={'in_port': 1, 'eth_src': '00:00:00:00:00:01', 'eth_dst': '00:00:00:00:00:04'}) pacotes=2 bytes=196 duracao=4s
PACKET_IN s2 porta 2: 00:00:00:00:00:04 -> 00:00:00:00:00:01, saida FLOOD
PACKET_IN s2 porta 2: 00:00:00:00:00:04 -> 00:00:00:00:00:01, saida FLOOD
PACKET_IN s2 porta 2: 00:00:00:00:00:04 -> 00:00:00:00:00:01, saida FLOOD
PACKET_IN s1 porta 1: 00:00:00:00:00:01 -> 00:00:00:00:00:04, saida FLOOD
PACKET_IN s1 porta 1: 00:00:00:00:00:01 -> 00:00:00:00:00:04, saida FLOOD
s1 porta 3 MODIFY (link em baixo)
  s1: esquecidos 0 MACs da porta 3 e apagadas as regras da tabela 1 que a usam
s1 porta 3 MODIFY (link em cima)
s2 porta 3 MODIFY (link em cima)
PACKET_IN s1 porta 1: 00:00:00:00:00:01 -> 00:00:00:00:00:04, saida FLOOD
PACKET_IN s2 porta 3: 00:00:00:00:00:01 -> 00:00:00:00:00:04, saida 2
  FLOW_MOD s2 tabela 1: in_port=3 00:00:00:00:00:01 -> 00:00:00:00:00:04 => output:2
PACKET_IN s2 porta 2: 00:00:00:00:00:04 -> ff:ff:ff:ff:ff:ff, saida FLOOD
PACKET_IN s1 porta 3: 00:00:00:00:00:04 -> ff:ff:ff:ff:ff:ff, saida FLOOD
PACKET_IN s1 porta 1: 00:00:00:00:00:01 -> 00:00:00:00:00:04, saida 3
  FLOW_MOD s1 tabela 1: in_port=1 00:00:00:00:00:01 -> 00:00:00:00:00:04 => output:3
PACKET_IN s2 porta 2: 00:00:00:00:00:04 -> 00:00:00:00:00:01, saida 3
  FLOW_MOD s2 tabela 1: in_port=2 00:00:00:00:00:04 -> 00:00:00:00:00:01 => output:3
PACKET_IN s1 porta 3: 00:00:00:00:00:04 -> 00:00:00:00:00:01, saida 1
  FLOW_MOD s1 tabela 1: in_port=3 00:00:00:00:00:04 -> 00:00:00:00:00:01 => output:1
```

**Interpretação:**
1. **O link cai.** O `link s1 s2 down` desliga a porta 3 dos dois switches, e cada um envia PORT_STATUS com motivo MODIFY. O primeiro evento ainda reporta o link em cima (a porta foi desativada administrativamente), o seguinte já reporta `link em baixo`.
2. **O controlador limpa o estado.** No s1 esquece o MAC do h4, aprendido na porta 3, e no s2 o do h1. Depois apaga as regras da tabela 1 que usam essa porta. O switch confirma cada remoção com um FLOW_REMOVED de motivo `apagada`, que inclui o tráfego que a regra encaminhou até ali (por exemplo, `h4 → h1` no s1: 3 pacotes, 294 bytes, que são as 3 respostas ICMP).
3. **Durante a falha**, o `h1 ping h4` falha. Como o controlador já não sabe onde está o h4, os pedidos do h1 chegam ao controlador e são inundados (`saida FLOOD`), mas não há caminho até ao s2. Do lado do s2, o h4 envia pedidos ARP unicast para confirmar o MAC do h1, que também são inundados sem chegar ao destino.
4. **O link volta.** O PORT_STATUS reporta `link em cima` nas duas portas 3. No ping seguinte, o controlador reaprende tudo do zero: inunda o primeiro pedido, aprende onde estão o h1 e o h4 e reinstala as quatro regras. O primeiro ping depois da recuperação demora 18,5 ms, e os seguintes voltam a 1,2 ms e 0,1 ms.

### D.2 – Log com regras a expirar

Passados cerca de 30 segundos sem tráfego depois do último ping:

```
regra removida (idle_timeout) s1: OFPMatch(oxm_fields={'in_port': 1, 'eth_src': '00:00:00:00:00:01', 'eth_dst': '00:00:00:00:00:04'}) pacotes=2 bytes=196 duracao=32s
regra removida (idle_timeout) s1: OFPMatch(oxm_fields={'in_port': 3, 'eth_src': '00:00:00:00:00:04', 'eth_dst': '00:00:00:00:00:01'}) pacotes=2 bytes=196 duracao=32s
regra removida (idle_timeout) s2: OFPMatch(oxm_fields={'in_port': 3, 'eth_src': '00:00:00:00:00:01', 'eth_dst': '00:00:00:00:00:04'}) pacotes=3 bytes=238 duracao=32s
regra removida (idle_timeout) s2: OFPMatch(oxm_fields={'in_port': 2, 'eth_src': '00:00:00:00:00:04', 'eth_dst': '00:00:00:00:00:01'}) pacotes=2 bytes=196 duracao=32s
```

As quatro regras do par h1 ↔ h4 expiraram por `idle_timeout`, 32 segundos depois de terem sido criadas (cerca de 2 s de tráfego e mais 30 s sem nada). O FLOW_REMOVED diz quanto tráfego cada regra encaminhou durante a sua vida:

| Switch | Regra | Pacotes | Bytes | O que foi |
|---|---|---|---|---|
| s1 | h1 → h4 | 2 | 196 | 2 pedidos ICMP (o 1.º foi entregue pelo controlador) |
| s1 | h4 → h1 | 2 | 196 | 2 respostas ICMP |
| s2 | h1 → h4 | 3 | 238 | 2 pedidos ICMP (2 × 98) + 1 pacote ARP (42) |
| s2 | h4 → h1 | 2 | 196 | 2 respostas ICMP |

Isto é a base de uma aplicação de monitorização: sem precisar de pedir estatísticas, o controlador fica a saber o volume de cada fluxo no momento em que ele termina.

### D.3 – Sem o TODO do PORT_STATUS, o que acontece nos 30 s seguintes a uma mudança de porta?

Sem o tratamento do PORT_STATUS, o controlador não sabe que a porta mudou. As regras da tabela 1 que saem pela porta afetada continuam no switch, e `mac_to_port` continua a dizer que os hosts estão lá. Consequências:
- **O tráfego que corresponde às regras antigas continua a ser enviado para a porta afetada** e perde-se em silêncio. Como encontra uma regra, nunca chega ao controlador, e o controlador nunca é avisado.
- **As regras só desaparecem quando o `idle_timeout` expirar**, ou seja, 30 segundos depois de o tráfego parar. Pior: se o host continuar a tentar (como um ping contínuo), cada pacote refresca o contador de inatividade e a regra **nunca** expira enquanto houver tentativas. O tráfego fica preso num buraco negro.
- **Mesmo depois de as regras expirarem**, `mac_to_port` continua com a porta antiga, por isso o controlador volta a instalar regras para a porta errada.

Na nossa topologia isto nota-se pouco, porque só há um caminho entre s1 e s2: com o link em baixo, o tráfego perder-se-ia de qualquer forma. Mas se um host mudasse de porta, ou se houvesse um segundo link entre os switches, o tráfego ficaria perdido durante pelo menos 30 segundos quando podia ser reencaminhado logo. Com o nosso handler, no momento em que o link cai, as regras são apagadas e a aprendizagem recomeça no pacote seguinte.
